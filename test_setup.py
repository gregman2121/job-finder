"""Setup wizard, install helpers and pronouns. Run: python test_setup.py"""
import re

import letters
import triage


def test_he_is_unchanged():
    for t in (triage.RULES, letters.WRITE_RULES, letters.WHY_RULES, *letters.FOLLOWUP_RULES.values()):
        assert letters.for_reader(t, "he") == t


def test_they_and_she():
    out = letters.for_reader(triage.RULES, "they")
    assert not re.search(r"\b(he|him|his)\b", out, re.I), out
    assert "do they meet" in out and "they lack" in out and "they want" in out
    assert "something they are ready to learn" in letters.for_reader(letters.WRITE_RULES, "they")
    she = letters.for_reader(letters.WRITE_RULES, "she")
    assert "her chosen story if she gave one" in she and not re.search(r"\b(he|him|his)\b", she)
    for t in (letters.WHY_RULES, *letters.FOLLOWUP_RULES.values()):
        assert not re.search(r"\b(he|him|his)\b", letters.for_reader(t, "they"), re.I)


def test_triage_cache_key_unchanged_for_author():
    # the cache key hashes the rules text; with no "pronoun" in config it must be the original text
    assert "pronoun" not in letters.jf.CFG or letters.jf.CFG["pronoun"] == "he"
    assert letters.for_reader(triage.RULES) == triage.RULES


def answers(**kw):
    a = {"titles": "Automation Engineer, SRE", "salary_min": "115k", "state": "ut", "relocate": False, "places": "",
         "industry": "", "skills": "python, sql", "gaps": "", "pronoun": "they"}
    a.update(kw)
    return a


def test_build_config():
    import json, pathlib, setup
    cfg = json.loads((pathlib.Path(__file__).parent / "config.json").read_text(encoding="utf-8"))
    mine = setup.build_config(answers(), cfg)
    assert mine["searches"] == ["automation engineer", "sre"] and mine["salary_min"] == 115000
    assert mine["preferred_places"] == [", ut"] and mine["pronoun"] == "they"
    moved = setup.build_config(answers(relocate=True, places="Florida, Tampa"), cfg)
    assert moved["preferred_places"] == ["florida", "tampa"]


def test_save_config_merges():
    import json, pathlib, setup, tempfile
    with tempfile.TemporaryDirectory() as d:
        p = pathlib.Path(d) / "my_config.json"
        p.write_text(json.dumps({"auto_rules": [1], "followup_pitch": "x", "salary_min": 1}), encoding="utf-8")
        setup.save_config({"salary_min": 115000}, p)
        assert json.loads(p.read_text(encoding="utf-8")) == {"auto_rules": [1], "followup_pitch": "x", "salary_min": 115000}
        setup.save_config({"a": 1}, pathlib.Path(d) / "new.json")  # no file yet
        assert json.loads((pathlib.Path(d) / "new.json").read_text(encoding="utf-8")) == {"a": 1}


KW = {"base_url": "http://127.0.0.1:5000", "environ_base": {"REMOTE_ADDR": "127.0.0.1"}}


def fresh_app(d):
    """Point the app at an empty temp folder (a friend's brand-new install) and return a test client."""
    import pathlib
    import dashboard
    d = pathlib.Path(d)
    dashboard.jf.HERE, dashboard.jf.TRACKER = d, d / "tracker.csv"
    dashboard.letters.KITS, dashboard.letters.FACTS = d / "kits", d / "my_facts.md"
    dashboard.triage.CACHE = d / "triage.json"
    return dashboard.app.test_client()


def test_empty_install_goes_to_setup():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        c = fresh_app(d)
        r = c.get("/", **KW)
        assert r.status_code == 302 and r.location.endswith("/setup/1"), (r.status_code, r.location)
        for n in range(1, 6):
            assert c.get(f"/setup/{n}", **KW).status_code == 200, n
        assert c.get("/settings", **KW).status_code == 200


def test_search_step_saves_and_moves_on():
    import json, pathlib, tempfile
    with tempfile.TemporaryDirectory() as d:
        c = fresh_app(d)
        r = c.post("/setup/1", data={**answers(), "relocate": "no"}, **KW)
        assert r.status_code == 302 and r.location.endswith("/setup/2")
        mine = json.loads((pathlib.Path(d) / "my_config.json").read_text(encoding="utf-8"))
        assert mine["pronoun"] == "they" and mine["salary_min"] == 115000
        assert c.get("/", **KW).status_code == 200  # set up: no more redirect


def test_fresh_search_form_starts_blank_and_checks_answers():
    import pathlib, tempfile
    with tempfile.TemporaryDirectory() as d:
        c = fresh_app(d)
        page = c.get("/setup/1", **KW).get_data(as_text=True)
        assert "name=titles type=text value=''" in page and "Choose your state" in page
        page = c.post("/setup/1", data={**answers(), "titles": " ", "relocate": "no"}, **KW).get_data(as_text=True)
        assert "at least one job title" in page and not (pathlib.Path(d) / "my_config.json").exists()
        page = c.post("/setup/1", data={**answers(), "state": "", "relocate": "no"}, **KW).get_data(as_text=True)
        assert "Choose the state" in page and not (pathlib.Path(d) / "my_config.json").exists()


def test_settings_links_to_setup():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        c = fresh_app(d)
        assert "/setup/1" in c.get("/settings", **KW).get_data(as_text=True)


def test_key_is_trimmed_and_bad_key_explained():
    import io, urllib.error, urllib.request
    seen, real = [], urllib.request.urlopen

    def refuse(req, timeout=0):
        seen.append(req.get_header("X-goog-api-key"))
        raise urllib.error.HTTPError(req.full_url, 400, "bad", {}, io.BytesIO(b"API key not valid"))
    urllib.request.urlopen = refuse
    try:
        ok, msg = letters.test_key("  'abc'  ")
    finally:
        urllib.request.urlopen = real
    assert not ok and seen == ["abc"] and "isn't valid" in msg, (ok, seen, msg)


def test_key_step_saves_only_a_working_key():
    import tempfile
    import dashboard
    saved, real_test, real_set = [], letters.test_key, dashboard.winsetup.set_user_env
    dashboard.winsetup.set_user_env = lambda name, value: saved.append((name, value))
    try:
        with tempfile.TemporaryDirectory() as d:
            c = fresh_app(d)
            letters.test_key = lambda key: (False, "Google says this key isn't valid.")
            page = c.post("/setup/2", data={"key": "nope", "action": "save"}, **KW).get_data(as_text=True)
            assert saved == [] and "isn&#x27;t valid" in page, page[-400:]
            letters.test_key = lambda key: (True, "Works.")
            r = c.post("/setup/2", data={"key": " abc ", "action": "save"}, **KW)
            assert saved == [("GEMINI_API_KEY", "abc")] and r.location.endswith("/setup/3")
            r = c.post("/setup/2", data={"action": "skip"}, **KW)
            assert r.location.endswith("/setup/3") and len(saved) == 1
    finally:
        letters.test_key, dashboard.winsetup.set_user_env = real_test, real_set


def test_facts_step_drafts_then_saves():
    import json, os, pathlib, tempfile
    import dashboard
    calls, real_llm, had = [], letters.llm, os.environ.pop("GEMINI_API_KEY", None)
    letters.llm = lambda system, prompt, **kw: calls.append((system, prompt, kw)) or "## Current role\n- Drafted"
    try:
        with tempfile.TemporaryDirectory() as d:
            c = fresh_app(d)
            facts = pathlib.Path(d) / "my_facts.md"
            page = c.get("/setup/3", **KW).get_data(as_text=True)
            assert "sent to Google" in page and "disabled" in page  # no key: no drafting
            os.environ["GEMINI_API_KEY"] = "k"
            page = c.post("/setup/3", data={"action": "draft", "resume": "Jane, built X"}, **KW).get_data(as_text=True)
            assert "- Drafted" in page and not facts.exists() and "Jane, built X" in calls[0][1]
            assert calls[0][2].get("model") == "gemini"
            r = c.post("/setup/3", data={"action": "save", "facts": "## Current role\n- Mine"}, **KW)
            assert r.location.endswith("/setup/4") and "- Mine" in facts.read_text(encoding="utf-8")
            assert json.loads((pathlib.Path(d) / "my_config.json").read_text(encoding="utf-8"))["triage"] is True
    finally:
        letters.llm = real_llm
        os.environ.pop("GEMINI_API_KEY", None)
        if had:
            os.environ["GEMINI_API_KEY"] = had


def test_facts_without_key_leaves_triage_off():
    import os, pathlib, tempfile
    had = os.environ.pop("GEMINI_API_KEY", None)
    try:
        with tempfile.TemporaryDirectory() as d:
            c = fresh_app(d)
            c.post("/setup/3", data={"action": "save", "facts": "x"}, **KW)
            assert not (pathlib.Path(d) / "my_config.json").exists()
    finally:
        if had:
            os.environ["GEMINI_API_KEY"] = had


def fake_run(out, code=0, seen=None):
    import subprocess
    def run(cmd, **kw):
        if seen is not None:
            seen.append(cmd)
        return subprocess.CompletedProcess(cmd, code, out, "Access is denied." if code else "")
    return run


def task_json(d, name="Job Finder (7 AM)"):
    import json
    return json.dumps({"Name": name, "Path": "\\", "Args": "-X utf8 job_finder.py", "Dir": str(d),
                       "Next": "2026-12-11 06:00", "Time": "06:00"})


def test_find_daily_task():
    import json, pathlib, tempfile, winsetup
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        t = winsetup.find_daily_task(d, run=fake_run(task_json(d)))
        assert t == {"name": "Job Finder (7 AM)", "path": "\\", "next_run": "2026-12-11 06:00", "time": "06:00"}
        other = json.dumps([json.loads(task_json(d / "elsewhere", "Other")), json.loads(task_json(str(d).upper() + "\\"))])
        assert winsetup.find_daily_task(d, run=fake_run(other))["path"] == "\\"  # case and trailing slash ignored
        assert winsetup.find_daily_task(d, run=fake_run(task_json(d / "elsewhere"))) is None
        assert winsetup.find_daily_task(d, run=fake_run("")) is None  # no tasks at all
        try:
            winsetup.find_daily_task(d, run=fake_run("", code=1))
            raise AssertionError("expected TaskError")
        except winsetup.TaskError as e:
            assert str(e)


def test_create_task_escapes_quotes():
    import pathlib, winsetup
    seen = []
    d = pathlib.Path("C:/Users/o'brien/JobFinder")
    winsetup.create_daily_task(d, d / ".venv/Scripts/pythonw.exe", "07:30", run=fake_run(task_json(d), seen=seen))
    script = seen[0][-1]
    assert "o''brien" in script and "Register-ScheduledTask" in script and "'07:30'" in script
    assert "StartWhenAvailable" in script


def test_daily_step_reuses_existing_task():
    import tempfile
    import dashboard
    real = (dashboard.winsetup.find_daily_task, dashboard.winsetup.create_daily_task, dashboard.winsetup.set_task_time)
    made, moved = [], []
    try:
        with tempfile.TemporaryDirectory() as d:
            c = fresh_app(d)
            task = {"name": "Job Finder (7 AM)", "path": "\\", "next_run": "2026-12-11 06:00", "time": "06:00"}
            dashboard.winsetup.find_daily_task = lambda app_dir: task
            dashboard.winsetup.create_daily_task = lambda *a: made.append(a)
            dashboard.winsetup.set_task_time = lambda t, at: moved.append(at) or {**t, "time": at}
            page = c.get("/setup/4", **KW).get_data(as_text=True)
            assert "Job Finder (7 AM)" in page and "2026-12-11 06:00" in page
            r = c.post("/setup/4", data={"at": "08:15", "action": "save"}, **KW)
            assert moved == ["08:15"] and made == [] and r.location.endswith("/setup/5")
            dashboard.winsetup.find_daily_task = lambda app_dir: None
            dashboard.winsetup.create_daily_task = lambda app_dir, py, at: made.append(at) or task
            assert "Set it up" in c.get("/setup/4", **KW).get_data(as_text=True)
            c.post("/setup/4", data={"at": "07:00", "action": "save"}, **KW)
            assert made == ["07:00"]

            def refuse(*a):
                raise dashboard.winsetup.TaskError("Windows wouldn't make the task.")
            dashboard.winsetup.find_daily_task = refuse
            page = c.get("/setup/4", **KW).get_data(as_text=True)
            assert "make the task" in page and "Task Scheduler" in page and "/setup/5" in page
    finally:
        dashboard.winsetup.find_daily_task, dashboard.winsetup.create_daily_task, dashboard.winsetup.set_task_time = real


class FakeProc:
    def __init__(self, lines, code):
        self.stdout, self.code = iter(lines), code

    def wait(self):
        return self.code


def run_first_search(c, lines, code):
    import subprocess, time
    import dashboard
    real = subprocess.Popen
    dashboard.subprocess.Popen = lambda *a, **kw: FakeProc(lines, code)
    try:
        dashboard.RUNS.pop("__search__", None)
        r = c.post("/setup/5", **KW)
        assert r.location.endswith("/setup/5")
        for _ in range(50):
            if dashboard.RUNS["__search__"]["done"]:
                break
            time.sleep(0.05)
        return c.get("/setup/5", **KW).get_data(as_text=True)
    finally:
        dashboard.subprocess.Popen = real


def test_first_search_shows_progress_and_result():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        c = fresh_app(d)
        page = run_first_search(c, ["Searching Remotive\n", "84 new jobs\n"], 0)
        assert "Searching Remotive" in page and "84 new jobs" in page and "See my jobs" in page
        page = run_first_search(c, ["boom\n"], 1)
        assert "The search stopped early" in page and "boom" in page and "Try again" in page


def test_settings_shows_setup_status():
    import os, tempfile
    import dashboard
    real, had = dashboard.winsetup.find_daily_task, os.environ.pop("GEMINI_API_KEY", None)
    try:
        with tempfile.TemporaryDirectory() as d:
            c = fresh_app(d)
            dashboard.winsetup.find_daily_task = lambda app_dir: None
            page = c.get("/settings", **KW).get_data(as_text=True)
            assert "Gemini key: not set" in page and "Not set up" in page and "/setup/4" in page
            assert "Optional extras" in page and "Tailscale" in page
            dashboard.winsetup.find_daily_task = lambda app_dir: {"name": "Job finder daily", "path": "\\",
                                                                   "next_run": "x", "time": "07:00"}
            os.environ["GEMINI_API_KEY"] = "k"
            page = c.get("/settings", **KW).get_data(as_text=True)
            assert "Gemini key: set" in page and "Job finder daily" in page
    finally:
        dashboard.winsetup.find_daily_task = real
        os.environ.pop("GEMINI_API_KEY", None)
        if had:
            os.environ["GEMINI_API_KEY"] = had


def test_task_output_problems_are_task_errors():
    import pathlib, subprocess, winsetup
    seen = []
    def run_with(out):
        def run(cmd, **kw):
            seen.append(kw)
            return subprocess.CompletedProcess(cmd, 0, out, "")
        return run
    assert winsetup.find_daily_task(pathlib.Path("."), run=run_with(None)) is None  # no crash: just no task
    try:
        winsetup.find_daily_task(pathlib.Path("."), run=run_with("not json"))
        raise AssertionError("expected TaskError")
    except winsetup.TaskError:
        pass
    assert seen[0].get("encoding") == "utf-8"
    assert "OutputEncoding" in winsetup.LIST_TASKS


def test_new_task_runs_on_battery():
    import pathlib, winsetup
    seen = []
    d = pathlib.Path("C:/x")
    winsetup.create_daily_task(d, d / "pythonw.exe", "07:00", run=fake_run(task_json(d), seen=seen))
    assert "-AllowStartIfOnBatteries" in seen[0][-1] and "-DontStopIfGoingOnBatteries" in seen[0][-1]


def test_odd_pasted_keys_get_a_sentence():
    for key in ("\u201cAIzaFAKE\u201d", "AIza\u200bFAKE", "AIzaé"):
        ok, msg = letters.test_key(key) if key != "AIza\u200bFAKE" else (None, None)
        if key == "AIza\u200bFAKE":
            continue
        assert ok is False and msg, (key, ok, msg)
    import urllib.request
    seen, real = [], urllib.request.urlopen

    def capture(req, timeout=0):
        seen.append(req.get_header("X-goog-api-key"))
        raise OSError("offline")
    urllib.request.urlopen = capture
    try:
        letters.test_key("\u201cAIza\u200bFAKE\u201d ")
    finally:
        urllib.request.urlopen = real
    assert seen == ["AIzaFAKE"], seen


def test_resaving_search_keeps_untouched_answers():
    import json, pathlib, tempfile
    import dashboard
    mine = {"searches": ["automation engineer"], "salary_min": 100000, "col": {"home": 98.864, "home_name": "Utah"},
            "preferred_places": ["florida", ", fl", "melbourne, fl"], "preferred_label": "Florida",
            "skills": ["python"], "gaps": [], "packs": [], "dream_terms": ["golf"], "dream_label": "golf"}
    saved = {k: dashboard.jf.CFG.get(k) for k in mine}
    try:
        with tempfile.TemporaryDirectory() as d:
            c = fresh_app(d)
            cfg = pathlib.Path(d) / "my_config.json"
            cfg.write_text(json.dumps(mine), encoding="utf-8")
            dashboard.jf.CFG.update(json.loads(json.dumps(mine)))
            a = dashboard.search_answers()
            form = {**a, "relocate": "yes" if a["relocate"] else "no", "salary_min": "120k"}
            r = c.post("/setup/1", data=form, **KW)
            assert r.status_code == 302, r.get_data(as_text=True)[-300:]
            after = json.loads(cfg.read_text(encoding="utf-8"))
            assert after["salary_min"] == 120000
            for k in ("col", "preferred_places", "preferred_label", "searches", "dream_terms"):
                assert after[k] == mine[k], k
            assert "title_tiers" not in after and "title_exclude" not in after
    finally:
        dashboard.jf.CFG.update(saved)


def test_config_without_search_answers_is_not_setup():
    import pathlib, tempfile
    with tempfile.TemporaryDirectory() as d:
        c = fresh_app(d)
        (pathlib.Path(d) / "my_config.json").write_text('{"triage": true}', encoding="utf-8")
        assert c.get("/", **KW).location.endswith("/setup/1")


def test_facts_template_is_not_saved_and_can_be_skipped():
    import pathlib, tempfile
    with tempfile.TemporaryDirectory() as d:
        c = fresh_app(d)
        facts = pathlib.Path(d) / "my_facts.md"
        template = (pathlib.Path(__file__).parent / "facts.example.md").read_text(encoding="utf-8")
        page = c.post("/setup/3", data={"action": "save", "facts": template}, **KW).get_data(as_text=True)
        assert not facts.exists() and "still the example" in page
        assert "Skip for now" in page
        r = c.post("/setup/3", data={"action": "skip"}, **KW)
        assert r.location.endswith("/setup/4") and not facts.exists()


def test_existing_task_time_change():
    import tempfile
    import dashboard
    real = (dashboard.winsetup.find_daily_task, dashboard.winsetup.set_task_time)
    moved = []
    task = {"name": "Job Finder (7 AM)", "path": "\\", "next_run": "x", "time": "06:00"}
    try:
        with tempfile.TemporaryDirectory() as d:
            c = fresh_app(d)
            dashboard.winsetup.find_daily_task = lambda app_dir: task
            dashboard.winsetup.set_task_time = lambda t, at: moved.append(at)
            r = c.post("/setup/4", data={"at": "06:00", "action": "save"}, **KW)
            assert moved == [] and r.location.endswith("/setup/5")

            def refuse(t, at):
                raise dashboard.winsetup.TaskError("Windows wouldn't change it.")
            dashboard.winsetup.set_task_time = refuse
            page = c.post("/setup/4", data={"at": "08:00", "action": "save"}, **KW).get_data(as_text=True)
            assert "change its time" in page and "Create Basic Task" not in page
    finally:
        dashboard.winsetup.find_daily_task, dashboard.winsetup.set_task_time = real


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("ok")
