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
print("ok")
