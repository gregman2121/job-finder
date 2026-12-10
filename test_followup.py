"""Follow-up clock: reads applied/follow-up dates out of the free-text notes. Run: python test_followup.py"""
import datetime as dt

import dashboard as d


def row(notes, found="2026-10-01", status="applied"):
    return {"notes": notes, "found": found, "status": status, "title": "Systems Engineer"}


# the note shapes already in the tracker, plus the ones the dashboard now writes
assert d.last_touch(row("Applied 2026-10-30 with cover letter. Follow up Fri 2026-11-13.")) == ("2026-10-30", "applied")
assert d.last_touch(row("2026-10-28: applied. Ask $130-150K")) == ("2026-10-28", "applied")
assert d.last_touch(row("applied 2026-11-13; follow up 2026-11-25")) == ("2026-11-13", "applied")
assert d.last_touch(row("Follow-up sent 2026-11-06 (Greg). applied 2026-10-24")) == ("2026-11-06", "followed up")
assert d.last_touch(row("2026-12-01: applied | 2026-12-09: followed up")) == ("2026-12-09", "followed up")
assert d.last_touch(row("Via Indeed connector. $145-168k")) == ("2026-10-01", "found")  # no date: fall back
# a planned "Follow up Fri <date>" is not a follow-up sent
assert d.last_touch(row("Applied 2026-11-10. Follow up Tue 2026-11-24.")) == ("2026-11-10", "applied")

today = dt.date.today()
old, fresh = (today - dt.timedelta(days=8)).isoformat(), (today - dt.timedelta(days=2)).isoformat()
assert d.due(row(f"{old}: applied"))
assert not d.due(row(f"{fresh}: applied"))
assert not d.due(row(f"{old}: applied | {fresh}: followed up"))
assert not d.due(row(f"{old}: applied", status="rejected"))
assert "Following up: Systems Engineer" in d.followup_text(row("2026-12-02: applied"))
assert "I applied on December 2 for" in d.followup_text(row("2026-12-02: applied"))
assert "I applied on December 2 for" in d.followup_text(row("2026-12-02: applied | 2026-12-09: followed up"))
assert "I recently applied for" in d.followup_text(row("Via Indeed connector"))

# the model writer, with llm() stubbed: saved into the kit, read back by the job page, LinkedIn kept to 300 chars
import tempfile
import time
from pathlib import Path

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    d.jf.TRACKER, d.jf.HERE = tmp / "tracker.csv", tmp
    d.letters.KITS, d.letters.FACTS = tmp / "kits", tmp / "my_facts.md"
    d.letters.KITS.mkdir()
    d.letters.FACTS.write_text("# Facts\n\n## Contact\nAlex Sample\n(555) 010-0000\n\n## Work\n- Python\n", encoding="utf-8")
    (d.letters.KITS / "j1.md").write_text("# Eng at Acme\n\n## Posting\n\nWe want Python.\n", encoding="utf-8")
    d.jf.TRACKER.write_text("id,found,score,title,company,location,pay_max,url,status,notes\n"
                            "j1,2026-11-01,80,Eng,Acme,Remote,,https://a.b,applied,2026-11-02: applied\n", encoding="utf-8-sig")
    seen = []

    def fake_llm(system, prompt, json_out=False, say=None, model="", effort=""):
        seen.append(prompt)
        d.letters.llm.used = "stub"
        return '{"flags": []}' if json_out else ("Subject: Following up\n\nHi [first name],\n\nStill reviewing?"
                                                if "email" in system else "Hi [first name], " + "x" * 400)
    d.letters.llm = fake_llm
    out = d.letters.write_followup("j1", "email", "2026-11-02", model="gemini")
    assert out["text"].endswith("Alex Sample\n(555) 010-0000") and not out["flags"]
    assert "November 2" in seen[0] and "555" not in seen[0]  # date goes in, phone number never does
    out = d.letters.write_followup("j1", "linkedin", "2026-11-02", model="gemini")
    assert out["text"].endswith("Thanks, Alex") and out["flags"][-1]["sentence"] == "(length)"
    kit = (d.letters.KITS / "j1.md").read_text(encoding="utf-8")
    assert d.latest_followup(kit, "email")[1].startswith("Subject: Following up")
    assert d.latest_followup(kit, "linkedin")[1].endswith("Thanks, Alex")
    c = d.app.test_client()
    kw = {"base_url": "http://127.0.0.1:5000", "environ_base": {"REMOTE_ADDR": "127.0.0.1"}}
    page = c.get("/job/j1", **kw).get_data(as_text=True)
    assert "Write LinkedIn note" in page and "Copy note" in page and "Trim it" in page
    assert c.post("/job/j1/followup", data={"kind": "nope"}, **kw).status_code == 400
    c.post("/job/j1/followup", data={"kind": "email", "model": "gemini"}, **kw)
    for _ in range(50):
        if d.RUNS["j1"]["done"]:
            break
        time.sleep(0.1)
    assert d.RUNS["j1"]["error"] is None, d.RUNS["j1"]["error"]
print("ok")
