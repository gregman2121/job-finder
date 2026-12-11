"""The 6 AM run must survive a failing triage, and the report must show triage when it works.  Run: py test_triage.py"""
import job_finder as jf
import triage

JOB = {"id": "x1", "title": "Automation Engineer", "company": "Acme", "location": "Remote: US", "url": "https://a.b",
       "description": "", "salary_min": None, "salary_max": None, "posted": "", "source": "Himalayas"}


jf.TRACKER = jf.HERE / "no-tracker-in-tests.csv"  # the backlog step must never read the real tracker


def test_failure_is_not_fatal():
    jf.CFG["triage"] = True
    for err in (RuntimeError("busy"), SystemExit("no key")):
        def boom(jobs, err=err):
            raise err
        triage.triage = boom
        j = dict(JOB)
        jf.add_triage([j])  # must not raise
        assert "triage" not in j


def test_report_shows_fit():
    triage.triage = lambda jobs: {"x1": {"fit": 82, "reason": "Strong HL7 match.", "model": "m"}}
    j = dict(JOB)
    jf.add_triage([j])
    assert "- **LLM fit:** 82/100. Strong HL7 match." in jf.entry(1, 70, ["remote"], j)
    assert not any("LLM fit" in l for l in jf.entry(1, 70, ["remote"], dict(JOB)))


def test_missed_jobs_get_retried():
    import json
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as d:
        jf.TRACKER, jf.CACHE, triage.CACHE = Path(d) / "t.csv", Path(d) / "c.json", Path(d) / "tr.json"
        today = jf.dt.date.today().isoformat()
        jf.TRACKER.write_text("id,found,status\n"
                              f"miss,{today},new\nscored,{today},new\nold,2000-01-01,new\nskipped,{today},skip\n",
                              encoding="utf-8-sig")
        jf.CACHE.write_text(json.dumps({i: dict(JOB, id=i) for i in ("miss", "scored", "old", "skipped")}))
        triage.CACHE.write_text(json.dumps({"scored:abc": {"fit": 50, "reason": "r", "model": "m"}}))
        asked = []
        triage.triage = lambda jobs: asked.extend(j["id"] for j in jobs) or {}
        jf.add_triage([dict(JOB)])
        assert asked == ["x1", "miss"]  # today's job plus the recent unscored one, nothing else


if __name__ == "__main__":
    test_failure_is_not_fatal()
    test_report_shows_fit()
    test_missed_jobs_get_retried()
    print("ok")
