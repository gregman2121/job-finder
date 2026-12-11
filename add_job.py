"""Add one job found by hand (Indeed connector, email alert) to tracker.csv, skipping duplicates.

    .venv\\Scripts\\python.exe add_job.py --title "..." --company "..." --location "Remote" --pay-max 165000 --url "..." --notes "Via Indeed connector. ..."

Uses job_finder's id formula (company|title), so the same job can't be added twice, and dashboard.write_tracker
for the atomic write + tracker.csv.bak. Prints ADDED <id> or SKIP <id> (already tracked).
"""
import argparse
import datetime as dt
import hashlib
import json

import dashboard


def mark_seen(job_id):
    """The finder skips only jobs in seen.json, so without this it re-adds the same job as a second row."""
    seen = dashboard.jf.load_seen()
    if job_id not in seen:
        dashboard.jf.SEEN_FILE.write_text(json.dumps(sorted(seen | {job_id})), encoding="utf-8")


def add(title, company, location, pay_max, url, notes):
    job_id = hashlib.sha1(f"{company}|{title}".lower().encode()).hexdigest()[:12]
    mark_seen(job_id)
    rows = dashboard.read_tracker()
    if any(r["id"] == job_id or (r["title"].lower(), r["company"].lower()) == (title.lower(), company.lower()) for r in rows):
        return "SKIP", job_id
    new = {"id": job_id, "found": dt.date.today().isoformat(), "score": "", "title": title, "company": company,
           "location": location, "pay_max": str(pay_max or ""), "url": url, "status": "new", "notes": notes}
    if rows:
        new = {k: new.get(k, "") for k in rows[0]}  # keep the tracker's own column order
    dashboard.write_tracker(rows + [new])
    return "ADDED", job_id


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for a in ("--title", "--company", "--location", "--url"):
        p.add_argument(a, required=True)
    p.add_argument("--pay-max", type=int, default=0)
    p.add_argument("--notes", default="Via Indeed connector.")
    a = p.parse_args()
    print(*add(a.title, a.company, a.location, a.pay_max, a.url, a.notes))
