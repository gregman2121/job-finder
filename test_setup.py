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


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("ok")
