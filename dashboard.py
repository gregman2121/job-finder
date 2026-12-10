"""Local job dashboard: your tracker as a page, with a Cover letter button on each job.

Runs only on this computer (127.0.0.1) unless DASHBOARD_KEY is set; then your phone can reach it too, with
the key (see guard()). Nothing here applies to jobs: you read the letter, check the flags, download the
Word file and apply yourself.

    .venv\\Scripts\\python.exe dashboard.py      then open http://127.0.0.1:5000
"""
import csv
import hmac
import ipaddress
import json
import logging
import mimetypes
import os
import socket
import subprocess
import sys
import shutil
import threading
import time
import html
import re
import urllib.parse
import datetime as dt
from pathlib import Path

from flask import Flask, abort, make_response, redirect, request, send_file, url_for

import job_finder as jf
import letters
import setup
import triage
import winsetup

app = Flask(__name__)
# Windows' MIME table may not know .docx; without this Flask sends application/octet-stream and Android saves ".bin"
mimetypes.add_type("application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx")


class HideQuery(logging.Filter):
    """Keep the phone's ?key=... (or any query string) out of dashboard.log."""
    def filter(self, rec):
        rec.args = tuple(re.sub(r"\?\S*", "?***", a) if isinstance(a, str) else a for a in (rec.args or ()))
        return True


logging.getLogger("werkzeug").addFilter(HideQuery())
PORT = 5000
# Set the DASHBOARD_KEY user environment variable to open the dashboard to your home network (phone);
# without it, it stays on this PC only.
KEY = os.environ.get("DASHBOARD_KEY", "")
HOST = "0.0.0.0" if KEY else "127.0.0.1"


def lan_ip():
    """This PC's address on the home network: the one its internet route uses (a UDP 'connect' sends nothing)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]


def tailscale(cmd):
    """Connect ("up") or disconnect ("down") Tailscale along with the dashboard, so the phone link only works
    while the dashboard runs. Only with DASHBOARD_KEY set and "tailscale_with_dashboard": true."""
    if not (KEY and jf.CFG.get("tailscale_with_dashboard")):
        return
    exe = shutil.which("tailscale") or r"C:\Program Files\Tailscale\tailscale.exe"
    try:
        r = subprocess.run([exe, cmd], capture_output=True, text=True, timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        print(f"tailscale {cmd}: exit {r.returncode} {r.stderr.strip()[:200]}")
    except (OSError, subprocess.TimeoutExpired) as e:  # no Tailscale: the dashboard still runs on this PC
        print(f"tailscale {cmd} failed: {e}")


def tailscale_ips():
    """This PC's Tailscale addresses (100.64.0.0/10), so the phone works from anywhere, not just home wifi."""
    cgnat = ipaddress.ip_network("100.64.0.0/10")
    return [ip for ip in socket.gethostbyname_ex(socket.gethostname())[2] if ipaddress.ip_address(ip) in cgnat]


LAN_IPS = [*tailscale_ips(), lan_ip()] if KEY else []


def phone_ips():
    """Address shown on the page: Tailscale if it is up right now (even if it came up after start), else LAN."""
    return ([*tailscale_ips(), *LAN_IPS] if KEY else [])[:1]
ALLOWED_HOSTS = {f"{h}:{PORT}" for h in ["127.0.0.1", "localhost", *LAN_IPS]}
RESUMES = [(jf.HERE / p).resolve() for p in jf.CFG.get("resume_files", [])]
STATUSES = ["new", "applied", "skip", "rejected", "interview"]
BOARD_HOSTS = ("himalayas.app", "jobicy.com", "remoteok.com", "remotive.com", "golf-jobs.com")  # aggregators, not employers
SORTS = {  # column -> sort key; jobs with no score or pay sort as 0
    "score": lambda r: int(r["score"]) if r["score"].isdigit() else 0,
    "pay": lambda r: int(r["pay_max"]) if r["pay_max"].isdigit() else 0,
    "fit": lambda r: r["fit"] + 1 if "fit" in r else 0,  # +1 so a real 0 still sorts above "not triaged"
    "found": lambda r: r["found"],
    "company": lambda r: r["company"].lower(),
    "status": lambda r: r["status"],
}

# Look from the design-taste-frontend skill: dealt palette moss-sand, type Geist, radius soft (2026-11-18).
CSS = """
:root{--p-bg:#ddd6c6;--p-surface:#d2cab8;--p-ink:#2a2a26;--p-muted:#55534b;--p-accent:#4f6238;--p-accent-ink:#fff;
--p-action:#4f6238;--p-action-ink:#fff;--p-inv-bg:#2a2a26;--p-inv-surface:#353430;--p-inv-ink:#ddd6c6;--p-inv-muted:#a39e92;
--p-inv-action:#ddd6c6;--p-inv-action-ink:#2a2a26;
--font:"Geist",system-ui,"Segoe UI",sans-serif;--mono:"Geist Mono",ui-monospace,Consolas,monospace;
--ground:var(--p-surface);--card:var(--p-bg);--ink:var(--p-ink);--muted:var(--p-muted);--action:var(--p-action);
--action-ink:var(--p-action-ink);--warn:#8a3b12;--step:var(--p-ink);
--line:color-mix(in srgb,var(--ink) 14%,transparent);--edge:color-mix(in srgb,var(--ink) 30%,transparent);
--r-lg:20px;--r-md:12px;--r-sm:8px;--m-in:140ms;--m-out:200ms;--m-press:90ms;--m-ease:cubic-bezier(.2,.8,.2,1);
--gut:24px;--top:64px}
@media (prefers-color-scheme:dark){:root{--ground:var(--p-inv-bg);--card:var(--p-inv-surface);--ink:var(--p-inv-ink);
--muted:var(--p-inv-muted);--action:var(--p-inv-action);--action-ink:var(--p-inv-action-ink);--warn:#f0956a;--step:var(--p-inv-bg)}}
@media (max-width:639px){:root{--gut:16px;--top:56px}}
*{box-sizing:border-box}html,body{margin:0}
body{background:var(--ground);color:var(--ink);font:400 16px/1.6 var(--font);-webkit-font-smoothing:antialiased;
font-variant-numeric:tabular-nums;caret-color:var(--action)}
::selection{background:color-mix(in srgb,var(--action) 30%,transparent)}
.wrap{max-width:1040px;margin:0 auto;padding:0 var(--gut)}
.top{position:sticky;top:0;z-index:10;background:color-mix(in srgb,var(--ground) 72%,transparent);
-webkit-backdrop-filter:blur(20px) saturate(160%);backdrop-filter:blur(20px) saturate(160%);
box-shadow:0 1px 0 color-mix(in srgb,var(--ink) 8%,transparent)}
@media (prefers-reduced-transparency:reduce){.top{background:var(--ground);backdrop-filter:none;-webkit-backdrop-filter:none}}
.top .wrap{height:var(--top);display:flex;align-items:center;justify-content:space-between;gap:12px}
.brand{font-weight:500;font-size:20px;letter-spacing:-.02em;color:var(--ink);text-decoration:none}
main{padding:32px 0 64px}
h1{font-weight:500;font-size:32px;line-height:1.15;letter-spacing:-.025em;margin:0 0 8px}
h2{font-weight:500;font-size:20px;line-height:1.3;letter-spacing:-.01em;margin:0 0 16px}
@media (max-width:639px){h1{font-size:26px}main{padding:24px 0 48px}}
p{margin:0 0 16px}.muted{color:var(--muted)}.small{font-size:14px}.label{font-size:13px;font-weight:500;color:var(--muted)}
.mono{font-family:var(--mono)}
.card{background:var(--card);border:1px solid var(--line);border-radius:var(--r-lg);padding:24px;margin:0 0 16px}
@media (max-width:639px){.card{padding:16px;border-radius:var(--r-md)}}
.row{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:0 0 16px}
.scroll{flex-wrap:nowrap;overflow-x:auto;padding:2px 2px 4px;scrollbar-width:none}.scroll::-webkit-scrollbar{display:none}
/* segmented control: one track, the chosen option sits raised in it (filters, sort, a job's status) */
.seg{display:inline-flex;gap:2px;padding:3px;border-radius:calc(var(--r-sm) + 3px);
background:color-mix(in srgb,var(--ink) 8%,transparent);flex:none}
.seg>.btn{min-height:38px;padding:0 14px;font-size:15px;border:0;background:transparent;color:var(--muted);border-radius:var(--r-sm)}
.seg>.btn[aria-current]{background:var(--card);color:var(--ink);
box-shadow:0 1px 2px color-mix(in srgb,#000 18%,transparent),0 0 0 1px var(--line)}
.seg>.btn[disabled]{cursor:default}
@media (max-width:639px){.scroll{-webkit-mask-image:linear-gradient(90deg,#000 85%,transparent);
mask-image:linear-gradient(90deg,#000 85%,transparent);padding-right:32px}}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:44px;padding:0 24px;
border-radius:var(--r-sm);border:1px solid transparent;font:500 16px/1 var(--font);text-decoration:none;cursor:pointer;
white-space:nowrap;-webkit-tap-highlight-color:transparent;flex:none;
transition:transform var(--m-out) var(--m-ease),background-color var(--m-out) var(--m-ease),border-color var(--m-out) var(--m-ease)}
.btn--primary{background:var(--action);color:var(--action-ink)}
.btn--secondary{background:transparent;color:var(--ink);border-color:var(--edge)}
.btn--sm{min-height:40px;padding:0 16px;font-size:15px}
.btn[aria-current]{background:var(--ink);color:var(--card);border-color:var(--ink)}
@media (hover:hover) and (pointer:fine){
.btn:hover{transform:translateY(-1px);transition-duration:var(--m-in)}
.btn--primary:hover{background:color-mix(in srgb,var(--action) 86%,var(--step))}
.btn--secondary:not([aria-current]):hover{background:color-mix(in srgb,var(--ink) 6%,transparent);border-color:color-mix(in srgb,var(--ink) 55%,transparent)}
a.job:hover{border-color:var(--edge);background:color-mix(in srgb,var(--ink) 3%,var(--card));transition-duration:var(--m-in)}
.seg>.btn:not([aria-current]):hover{background:color-mix(in srgb,var(--ink) 7%,transparent);transform:none}}
a.job:active{transform:scale(.995);transition-duration:var(--m-press)}
.btn:active{transform:translateY(1px) scale(.985);transition-duration:var(--m-press)}
:focus-visible{outline:2px solid var(--action);outline-offset:2px}
@media (max-width:639px){.stack{flex-direction:column;align-items:stretch}.stack>.btn,.stack>form>.btn,.stack>button{width:100%}}
.jobs{display:grid;gap:12px}
a.job{display:grid;grid-template-columns:56px 1fr;gap:16px;align-items:start;padding:20px 24px;background:var(--card);
border:1px solid var(--line);border-radius:var(--r-lg);color:var(--ink);text-decoration:none;
transition:transform 180ms var(--m-ease),border-color var(--m-out) var(--m-ease),box-shadow var(--m-out) var(--m-ease)}
@media (max-width:639px){a.job{grid-template-columns:44px 1fr;gap:12px;padding:16px;border-radius:var(--r-md)}}
.score{font:500 18px/44px var(--mono);text-align:center;border-radius:var(--r-sm);background:var(--ground);height:44px}
.score.hi{background:var(--ink);color:var(--card)}
.job h3{font-weight:500;font-size:17px;line-height:1.35;margin:0 0 4px}
.job .meta{font-size:14px;color:var(--muted);margin:0}
.tag{display:inline-block;font-size:13px;font-weight:500;line-height:1.6;padding:0 10px;border-radius:999px;border:1px solid var(--edge);color:var(--ink)}
label.field{display:block;margin:0 0 16px}label.field>span{display:block;font-size:13px;font-weight:500;color:var(--muted);margin:0 0 6px}
textarea,select,input{width:100%;font:400 16px/1.5 var(--font);color:var(--ink);background:var(--ground);
border:1px solid var(--edge);border-radius:var(--r-sm);padding:10px 12px;min-height:48px;
transition:border-color var(--m-in) var(--m-ease),box-shadow var(--m-in) var(--m-ease)}
textarea{min-height:76px;resize:vertical}
main a:not(.btn):not(.job){color:var(--action);text-decoration:underline;text-underline-offset:3px}
.btn:disabled{opacity:.45;cursor:not-allowed}
ol.steps{margin:0 0 20px;padding-left:1.4em}ol.steps li{margin-bottom:8px;padding-left:4px}
textarea:focus,select:focus,input:focus{outline:none;border-color:var(--action);box-shadow:0 0 0 3px color-mix(in srgb,var(--action) 25%,transparent)}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.rule{display:grid;grid-template-columns:1.3fr 1fr 1fr;gap:12px;align-items:end;padding:16px 0 0;border-top:1px solid var(--line)}
.rule label.field{margin:0 0 16px}
@media (max-width:639px){.grid2{grid-template-columns:1fr}.rule{grid-template-columns:1fr 1fr;column-gap:12px;row-gap:0}
.rule>label:first-child{grid-column:1/-1}.fill>.btn{flex:1 1 auto}}
.flag{background:color-mix(in srgb,var(--warn) 10%,var(--card));border:1px solid color-mix(in srgb,var(--warn) 40%,transparent);
border-radius:var(--r-sm);padding:12px 16px;margin:0 0 12px}
.ok{border:1px solid color-mix(in srgb,var(--action) 40%,transparent);padding:12px 16px;border-radius:var(--r-sm);
background:color-mix(in srgb,var(--action) 10%,var(--card));margin:0 0 16px}
.job .pay{color:var(--ink);font-weight:500}
.peek{display:block;font-weight:400;font-size:14px;color:var(--muted);margin-top:2px;
flex-basis:100%;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
details summary{flex-wrap:wrap}details[open] .peek{display:none}
pre{white-space:pre-wrap;font:400 16px/1.7 var(--font);margin:0}
details summary{cursor:pointer;font-weight:500;min-height:44px;display:flex;align-items:center}
details[open] summary{margin-bottom:12px}
progress{width:100%;height:8px;accent-color:var(--action);margin:0 0 16px}
ul.steps{margin:0 0 16px;padding-left:20px;color:var(--muted);font-size:15px}
@media (prefers-reduced-motion:reduce){*{transition:none!important}}
"""


def btn(label, href, kind="secondary", extra=""):
    """A link that looks and acts like a button (the dashboard has no plain text links)."""
    return f"<a class='btn btn--{kind}' href='{html.escape(href)}'{extra}>{label}</a>"


def page(title, body, refresh=0, actions=""):
    meta = f"<meta http-equiv=refresh content={refresh}>" if refresh else ""
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8>{meta}<meta name=viewport "
            f"content='width=device-width,initial-scale=1,viewport-fit=cover'><title>{html.escape(title)}</title>"
            f"<meta name=theme-color content='#d2cab8' media='(prefers-color-scheme: light)'>"
            f"<meta name=theme-color content='#2a2a26' media='(prefers-color-scheme: dark)'>"
            f"<link rel=preconnect href='https://fonts.googleapis.com'><link rel=preconnect href='https://fonts.gstatic.com' crossorigin>"
            f"<link rel=stylesheet href='https://fonts.googleapis.com/css2?family=Geist:wght@400..700&family=Geist+Mono:wght@400..500&display=swap'>"
            f"<style>{CSS}</style></head><body><header class=top><div class=wrap>"
            f"<a class=brand href='/'>Job finder</a><div class=row style='margin:0'>{actions}</div></div></header>"
            f"<main><div class=wrap>{body}</div></main>"
            "<script>addEventListener('pagehide',()=>navigator.sendBeacon('/closed'));"
            # the phone reaches the dashboard over plain http, where navigator.clipboard is blocked,
            # so copy through a selected textarea instead
            "function copyText(b,id){const e=document.getElementById(id),t=document.createElement('textarea');"
            "t.value=e.value??e.textContent;document.body.appendChild(t);t.select();"
            "document.execCommand('copy');t.remove();b.textContent='Copied';}</script></body></html>")


CLOSE_GRACE = 8  # seconds: a reload, link or form post loads a new page well inside this
NAV_GAP = 2  # the browser sends the old page's close beacon just AFTER the next page arrives
LAST_HIT = [0.0]


@app.after_request
def note_hit(resp):
    if request.path != "/closed":
        LAST_HIT[0] = time.time()
    return resp


@app.post("/closed")
def closed():
    """A page on this PC was closed or left. If no page loads within CLOSE_GRACE and no letter is being
    written, stop the dashboard. Phones don't count, so closing the tab there keeps it running.
    A page served within NAV_GAP before the beacon means the browser just navigated, not closed.
    shortcut: two PC tabs open, closing one stops both, and a tab closed under 2 s after loading
    leaves it running; add a heartbeat if either ever matters."""
    if request.remote_addr not in ("127.0.0.1", "::1"):
        return "", 204
    left = time.time()

    def maybe_stop():
        if LAST_HIT[0] < left - NAV_GAP and not any(not r["done"] for r in RUNS.values()):
            tailscale("down")
            os._exit(0)
    threading.Timer(CLOSE_GRACE, maybe_stop).start()
    return "", 204


def read_tracker():
    if not jf.TRACKER.exists():  # dashboard opened before the first finder run
        return []
    with jf.TRACKER.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_tracker(rows):
    if not rows:
        raise ValueError("refusing to write an empty tracker")
    # write a temp file and swap it in, so a crash mid-write can't empty the tracker
    tmp = jf.TRACKER.with_suffix(".csv.tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()), quoting=csv.QUOTE_MINIMAL)
        w.writeheader()
        w.writerows(rows)
    shutil.copy2(jf.TRACKER, jf.TRACKER.with_suffix(".csv.bak"))
    os.replace(tmp, jf.TRACKER)


def fits():
    """{job id: {"fit", "reason", "model"}} from triage.json. A job scored under an older prompt too: newest wins."""
    return {k.split(":")[0]: v for k, v in triage.load().items()}


def find_row(job_id):
    for r in read_tracker():
        if r["id"] == job_id:
            return r
    abort(404)


LIST_KEYS = ("status", "days", "sort", "dir")  # the job list's filter and sort, remembered in a cookie


@app.route("/")
def index():
    if not setup_done():  # a brand-new install: the wizard first
        return redirect("/setup/1")
    # Plain "/" (back from a job, the brand link) returns to the last filter and sort you picked
    if not request.args and request.cookies.get("list"):
        saved = urllib.parse.parse_qs(request.cookies["list"])
        q = {k: saved[k][0] for k in LIST_KEYS if k in saved}
        if q:
            return redirect("/?" + urllib.parse.urlencode(q))
    show = request.args.get("status", "new")
    days = int(request.args.get("days", 14))
    since = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    every = read_tracker()
    waiting = [r for r in every if due(r)]
    rows = [r for r in every if (show == "all" or r["status"] == show) and r["found"] >= since]
    llm = fits()
    for r in rows:
        if r["id"] in llm:
            r["fit"] = llm[r["id"]]["fit"]
    # Click a column header to sort by it; click it again to flip the order. Default: newest first.
    sort = request.args.get("sort", "found") if request.args.get("sort") in SORTS else "found"
    desc = request.args.get("dir", "desc") != "asc"
    rows.sort(key=lambda r: (SORTS[sort](r), r["found"]), reverse=desc)  # ties: newest first
    if sort in ("score", "pay", "fit"):  # jobs with no score or pay listed stay at the bottom either way
        rows = [r for r in rows if SORTS[sort](r)] + [r for r in rows if not SORTS[sort](r)]
    if show == "followup":  # however old the job, longest wait first; the sort buttons don't apply
        rows = sorted(waiting, key=lambda r: last_touch(r)[0])
    q = lambda **kw: "?" + "&".join(f"{k}={v}" for k, v in {"status": show, "days": days, "sort": sort,
                                                                "dir": "desc" if desc else "asc", **kw}.items())
    status_btns = "".join(
        btn(f"Follow up ({len(waiting)})" if s == "followup" else s.capitalize(), q(status=s),
            extra=" aria-current=page" if s == show else "") for s in ["followup", *STATUSES, "all"])
    sort_btns = "".join(  # tap the active one again to flip the order
        btn(label + ((" ↓" if desc else " ↑") if key == sort else ""),
            q(sort=key, dir=("asc" if desc else "desc") if key == sort else "desc"),
            extra=" aria-current=true" if key == sort else "")
        for key, label in (("found", "Newest"), ("score", "Score"), ("fit", "LLM fit"), ("pay", "Pay"),
                           ("company", "Company")))

    def card(r):
        pay = f"<span class=pay>${int(r['pay_max']):,}</span>" if r["pay_max"].isdigit() else "Pay not listed"
        hi = " hi" if r["score"].isdigit() and int(r["score"]) >= 80 else ""
        fit = f" · LLM fit {r['fit']}" if "fit" in r else ""
        tag = f" · <span class=tag>{html.escape(r['status'])}</span>" if show == "all" else ""  # the tab already says it
        return (f"<a class=job href='{url_for('job', job_id=r['id'])}'><div class='score{hi}'>{html.escape(r['score'] or '–')}</div>"
                f"<div><h3>{html.escape(r['title'][:110])}</h3>"
                f"<p class=meta>{html.escape(r['company'])} · {html.escape(r['location'][:40])}</p>"
                f"<p class=meta>{pay} · {touched(r) if show == 'followup' else ago(r['found'])}{fit}{tag}</p>"
                f"</div></a>")
    phone = "".join(f"<p class='muted small'>On your phone: <span class=mono>http://{ip}:{PORT}</span></p>"
                    for ip in phone_ips())
    summary = (f"{len(rows)} application{'' if len(rows) == 1 else 's'} with no news for {FOLLOW_UP_DAYS}+ days. Longest wait first."
               if show == "followup" else f"{len(rows)} {html.escape(show)} jobs from the last {days} days")
    sort_row = ("" if show == "followup" else
                f"<div class='row scroll'><span class=label>Sort</span><nav class=seg aria-label=Sort>{sort_btns}</nav></div>")
    empty = "Nobody is waiting on a follow-up." if show == "followup" else "Nothing here yet."
    body = page("Job finder", f"<h1>Jobs</h1><p class=muted>{summary}</p>{phone}"
                f"<div class='row scroll'><nav class=seg aria-label=Status>{status_btns}</nav></div>{sort_row}"
                f"<div class=jobs>{''.join(card(r) for r in rows) or f'<div class=card>{empty}</div>'}</div>",
                actions=btn("Settings", "/settings"))
    resp = make_response(body)
    resp.set_cookie("list", urllib.parse.urlencode({k: request.args[k] for k in LIST_KEYS if k in request.args}),
                    max_age=365 * 86400, httponly=True, samesite="Lax")
    return resp


FOLLOW_UP_DAYS = 7
# Notes are free text, written by hand and by the dashboard: "Applied 2026-10-30 ...", "2026-12-10: applied",
# "Follow-up sent 2026-11-06", "2026-12-10: followed up".
APPLIED_RE = re.compile(r"(?i)\bapplied\D{0,20}?(\d{4}-\d{2}-\d{2})|(\d{4}-\d{2}-\d{2}):\s*applied")
SENT_RE = re.compile(r"(?i)follow-?up sent\D{0,5}(\d{4}-\d{2}-\d{2})|(\d{4}-\d{2}-\d{2}):\s*followed up")


def last_touch(row):
    """(ISO date, what) of your last contact with the employer: newest follow-up sent, else the applied date
    in the notes, else the day the job was found (older rows don't always say when you applied)."""
    sent = [a or b for a, b in SENT_RE.findall(row["notes"])]
    if sent:
        return max(sent), "followed up"
    applied = [a or b for a, b in APPLIED_RE.findall(row["notes"])]
    return (min(applied), "applied") if applied else (row["found"], "found")


def due(row):
    """An application with no news for FOLLOW_UP_DAYS since your last contact."""
    cutoff = (dt.date.today() - dt.timedelta(days=FOLLOW_UP_DAYS)).isoformat()
    return row["status"] == "applied" and last_touch(row)[0] <= cutoff


def followup_text(row):
    """A ready-to-send follow-up. The middle paragraph is followup_pitch in my_config.json (yours, git-ignored)."""
    applied = [a or b for a, b in APPLIED_RE.findall(row["notes"])]  # the applied date, even after a follow-up
    d = dt.date.fromisoformat(min(applied)) if applied else None
    opener = f"I applied on {d:%B} {d.day} for {row['title']}" if d else f"I recently applied for {row['title']}"
    pitch = jf.CFG.get("followup_pitch", "")
    return "\n\n".join(filter(None, [
        f"Subject: Following up: {row['title']}", "Hi [first name],",
        f"{opener} and wanted to check where things stand.", pitch,
        "Is the team still reviewing candidates? I'd welcome a conversation.", letters.contact_block()]))


def touched(row):
    """'applied 9d ago' / 'followed up 8d ago' / 'found 20d ago' (no applied date in the notes)."""
    when, what = last_touch(row)
    return f"{what} {ago(when).lower()}"


def ago(day):
    """'Today', 'Yesterday', '3d ago' for an ISO date; anything unparseable comes back as-is."""
    try:
        n = (dt.date.today() - dt.date.fromisoformat(day)).days
    except ValueError:
        return html.escape(day)
    return "Today" if n <= 0 else "Yesterday" if n == 1 else f"{n}d ago"


def latest_followup(kit_text, kind):
    """The newest saved follow-up of one kind ("email"/"linkedin") in a kit: (when, text, flags text) or None.
    New sections go just above '## Posting', so the last match is the newest."""
    found = re.findall(rf"^## Follow-up {kind} \(([^)]*)\)\n\n(.*?)\n\n### Fact-check flags\n\n(.*?)\n\n",
                       kit_text, re.M | re.S)
    return found[-1] if found else None


def latest_letter(kit_text):
    """The newest Gemini '## Cover letter' section in a kit: (when, letter, flags text, Word file path).
    New sections go just above '## Posting', so the last one in the file is the newest."""
    secs = []
    for sec in re.split(r"^(?=## )", kit_text, flags=re.M):  # one '## ' section at a time
        m = re.match(r"## Cover letter \(([^)]*)\)\n\n(.*?)\n### Fact-check flags\n\n(.*?)\n\nWord file: (.*?)\n",
                     sec, re.S)
        if m:
            secs.append(m.groups())
    if not secs:
        return None, None, None, None
    when, letter, flags, path = secs[-1]
    return when, letter.strip(), flags.strip(), (Path(path) if path != "not made" else None)


@app.before_request
def guard():
    """Only known host names (stops DNS-rebinding pages), no form posts from other websites, and a key for
    any device that isn't this PC. Open http://<PC address>:5000/?key=<DASHBOARD_KEY> once on the phone."""
    if request.host not in ALLOWED_HOSTS and KEY:  # Tailscale may have connected after the dashboard started
        ALLOWED_HOSTS.update(f"{ip}:{PORT}" for ip in tailscale_ips())
    if request.host not in ALLOWED_HOSTS:
        abort(403)
    origin = request.headers.get("Origin")
    if request.method == "POST" and origin and origin != f"http://{request.host}":
        abort(403)
    if request.remote_addr in ("127.0.0.1", "::1"):
        return None
    if KEY and hmac.compare_digest(request.args.get("key", ""), KEY):
        resp = redirect(request.path)
        resp.set_cookie("key", KEY, max_age=365 * 86400, httponly=True, samesite="Strict")
        return resp
    if not (KEY and hmac.compare_digest(request.cookies.get("key", ""), KEY)):
        abort(403)


SKIP_ASK = (" onclick=\"const r=prompt('Why are you skipping this one? (optional)');"
            "if(r===null)return false;this.form.reason.value=r\"")


@app.route("/job/<job_id>")
def job(job_id):
    row = find_row(job_id)
    kit = letters.KITS / f"{job_id}.md"
    if not kit.exists():
        try:
            jf.make_kit(job_id)
        except SystemExit:
            pass
    text = kit.read_text(encoding="utf-8") if kit.exists() else ""
    notes = letters.read_kit(job_id)[2] if text else {k: "" for k in letters.INPUT_KEYS}
    posting = text.split("## Posting", 1)[1].strip() if "## Posting" in text else "(No kit: job isn't in the cache.)"
    when, letter, flags, _ = latest_letter(text)
    status_btns = "".join(
        f"<button class='btn btn--secondary btn--sm' name=status value={s}"
        # Skip asks why (optional); Cancel keeps the current status
        f"{SKIP_ASK if s == 'skip' else ''}"
        f"{' aria-current=true disabled' if s == row['status'] else ''}>{s.capitalize()}</button>" for s in STATUSES)
    fields = "".join(
        f"<label class=field><span>{html.escape(k)}"
        f"{' (leave blank and it gets drafted for you)' if i == 0 else ''}</span><textarea name='{i}' rows=2>"
        f"{html.escape(notes.get(k, ''))}</textarea></label>" for i, k in enumerate(letters.INPUT_KEYS))
    out = ""
    if letter:
        def flag(line):  # each flag can be saved to the facts file, so the next check knows the answer
            m = re.match(r'- "(.*)": (.*)$', line)
            claim = m.group(1) if m else line[2:]
            return (f"<form method=post action='{url_for('add_fact', job_id=job_id)}' class=flag>"
                    f"{html.escape(line[2:])}<textarea name=fact rows=2 aria-label='Fact to save'>{html.escape(claim)}"
                    f"</textarea><div class='row stack'>"
                    f"<button class='btn btn--secondary btn--sm' name=true value=1>True: save as a fact</button>"
                    f"<button class='btn btn--secondary btn--sm' name=true value=0>Not true: never claim</button>"
                    f"</div></form>")
        flag_html = "".join(flag(l) for l in flags.splitlines()
                            if l.startswith("- ") and l != "- none") or "<div class=ok>No flags: every claim matched your facts file.</div>"
        dl = (btn("Download Word file", url_for("download", job_id=job_id))
              + "<button class='btn btn--secondary' type=button onclick=\"copyText(this,'letter')\">Copy letter text</button>")
        out = (f"<div class=card><h2>Your cover letter</h2><p class='label'>Written {html.escape(when)}</p>"
               f"<p class=label>Fact-check</p>{flag_html}<div class='row stack'>{dl}</div>"
               f"<pre id=letter>{html.escape(letter)}</pre></div>")
    err = request.args.get("error")
    run = RUNS.get(job_id)
    if run and run["done"]:  # finished since the last refresh: show its error once, the letter shows below
        RUNS.pop(job_id)
        err = err or run["error"]
        run = None
    err_html = f"<div class=flag>{html.escape(err)}</div>" if err else ""
    msg_html = f"<div class=ok>{html.escape(request.args['msg'])}</div>" if request.args.get("msg") else ""
    notes_html = f"<p class='muted small'>Notes: {html.escape(row['notes'])}</p>" if row["notes"] else ""
    letters.refresh_usage()  # so the usage line below isn't days old
    picker = (f"<div class=grid2><label class=field><span>Model</span>"
              f"{select('model', letters.MODELS, jf.CFG.get('letter_model', 'gemini'), MODEL_LABELS)}</label>"
              f"<label class=field><span>Effort</span>"
              f"{select('effort', ['', *letters.EFFORTS], jf.CFG.get('letter_effort', ''), EFFORT_LABELS)}</label></div>"
              f"<p class='muted small'>{html.escape(letters.usage_line())}</p>")
    progress = ""
    if run:  # still writing: a status box instead of the form, and the page refreshes itself every 3 s
        secs = int((dt.datetime.now() - run["start"]).total_seconds())
        lines = "".join(f"<li>{html.escape(l)}</li>" for l in run["lines"]) or "<li>Starting...</li>"
        progress = (f"<div class=card><h2>Writing your {run['label']}... <span class=mono>{secs // 60}:{secs % 60:02d}"
                    f"</span></h2><progress></progress><ul class=steps>{lines}</ul>"
                    f"<p class='muted small'>Claude: under a minute. Gemini: 1 to 3 minutes. This page updates by "
                    f"itself; you can leave and come back.</p></div>")
    if run and run["label"] == "cover letter":
        write_card = progress
    else:
        write_card = (f"<div class=card><h2>Cover letter</h2><form method=post action='{url_for('generate', job_id=job_id)}'>"
                      f"{fields}{picker}"
                      f"<div class='row stack'><button class='btn btn--primary'>Write cover letter</button>"
                      f"{btn('Letter settings', '/settings')}</div></form></div>")
    follow_html = ""
    if row["status"] == "applied":  # the job here is the follow-up, not a letter
        head = ("Time to follow up" if due(row) else "Follow-up") + f" <span class='muted small'>· {touched(row)}</span>"
        drafts = ""
        for kind, label in (("email", "Email"), ("linkedin", "LinkedIn note")):
            saved = latest_followup(text, kind)
            if not saved and kind == "linkedin":
                continue
            when, body, flags = saved or ("template, no model", followup_text(row), "")
            flag_lines = [l[2:] for l in flags.splitlines() if l.startswith("- ") and l != "- none"]
            size = f" · {len(body)} of {letters.LINKEDIN_LIMIT} characters" if kind == "linkedin" else ""
            drafts += (f"<label class=field><span>{label} ({html.escape(when)}){size}</span>"
                       f"<textarea id=fu-{kind} rows={4 if kind == 'linkedin' else 12}>{html.escape(body)}</textarea></label>"
                       + "".join(f"<div class=flag>{html.escape(l)}</div>" for l in flag_lines)
                       + f"<div class=row><button class='btn btn--secondary btn--sm' type=button "
                       f"onclick=\"copyText(this,'fu-{kind}')\">Copy {'note' if kind == 'linkedin' else 'email'}</button></div>")
        writer = ("" if run else
                  f"<form method=post action='{url_for('write_followup', job_id=job_id)}'>{picker}"
                  f"<div class='row stack'><button class='btn btn--secondary' name=kind value=email>Write email</button>"
                  f"<button class='btn btn--secondary' name=kind value=linkedin>Write LinkedIn note</button></div></form>")
        follow_html = (progress if run and run["label"] != "cover letter" else "") + (
            f"<div class=card><h2>{head}</h2><p class='muted small'>Fill in the name, then send the email, or the "
            f"LinkedIn note as a connection request to their recruiter.</p>{drafts}{writer}"
            f"<form method=post action='{url_for('followed', job_id=job_id)}' class='row stack' style='margin:0'>"
            f"<button class='btn btn--primary'>I sent it</button></form></div>")
    pay = f"${int(row['pay_max']):,}" if row["pay_max"].isdigit() else "pay not listed"
    t = fits().get(job_id)
    fit_html = (f"<div class=card><p class=label>LLM fit</p><p style='margin:0'><span class=mono>{t['fit']}/100</span> · "
                f"{html.escape(t['reason'])}</p></div>" if t else "")
    search = ""  # board link (no employer posting found): one tap to the company's own careers page instead
    if urllib.parse.urlparse(row["url"]).netloc.lower().removeprefix("www.") in BOARD_HOSTS:
        q = urllib.parse.quote_plus(f"{row['company']} careers {row['title']}")
        search = (f"<a class='btn btn--primary' href='https://www.google.com/search?q={html.escape(q)}' target=_blank "
                  f"rel=noopener>Find on their site ↗</a>")
    links = (search + f"<a class='btn btn--secondary' href='{html.escape(row['url'])}' target=_blank rel=noopener>Open posting ↗</a>"
             + "".join(btn(f"Resume ({p.suffix[1:].upper()})", url_for("resume", i=i)) for i, p in enumerate(RESUMES)))
    return page(row["title"], f"<h1>{html.escape(row['title'])}</h1>"
                f"<p class=muted>{html.escape(row['company'])} · {html.escape(row['location'])} · {pay} · score "
                f"<span class=mono>{html.escape(row['score'] or '–')}</span></p>"
                f"{fit_html}<div class='row fill'>{links}</div>"
                f"<form method=post action='{url_for('status', job_id=job_id)}' class='row scroll'>"
                f"<span class=label>Status</span><div class=seg role=group aria-label=Status>{status_btns}</div>"
                f"<input type=hidden name=reason></form>{notes_html}{msg_html}{err_html}{follow_html}"
                # read the job before writing for it: posting first, then the letter you have, then the writer
                f"<details class=card><summary>Job posting<span class=peek>{html.escape(' '.join(posting.split())[:240].rsplit(' ', 1)[0])}…"
                f"</span></summary><pre>{html.escape(posting)}</pre></details>"
                f"{'' if run else out}{write_card}",
                refresh=3 if run else 0, actions=btn("← All jobs", "/"))


RUNS = {}  # job_id -> {"start", "label", "lines", "done", "error"}: drafts being written in the background


def start_run(job_id, label, task):
    """Run task(say, model, effort) in a background thread with the model/effort picked in the form, and go
    straight back to the job page, which shows progress. One run per job at a time."""
    if job_id in RUNS and not RUNS[job_id]["done"]:
        return redirect(url_for("job", job_id=job_id))  # already writing (double tap)
    model = request.form.get("model") if request.form.get("model") in letters.MODELS else None
    effort = request.form.get("effort") if request.form.get("effort") in letters.EFFORTS else ""
    run = RUNS[job_id] = {"start": dt.datetime.now(), "label": label, "lines": [], "done": False, "error": None}

    def work():
        try:
            task(say=run["lines"].append, model=model, effort=effort)
        except (RuntimeError, SystemExit) as e:
            run["error"] = str(e)
        except Exception as e:  # anything unexpected still ends the run, so the page stops spinning
            run["error"] = f"{type(e).__name__}: {e}"
        run["done"] = True
    threading.Thread(target=work, daemon=True).start()
    return redirect(url_for("job", job_id=job_id))


@app.post("/job/<job_id>/generate")
def generate(job_id):
    find_row(job_id)
    if not (letters.KITS / f"{job_id}.md").exists():
        return redirect(url_for("job", job_id=job_id, error="No kit for this job, so there's no posting to write from."))
    if not (job_id in RUNS and not RUNS[job_id]["done"]):
        letters.save_notes(job_id, {k: request.form.get(str(i), "") for i, k in enumerate(letters.INPUT_KEYS)})
    return start_run(job_id, "cover letter", lambda **kw: letters.write_letter(job_id, **kw))


@app.post("/job/<job_id>/followup")
def write_followup(job_id):
    """Write a follow-up email or LinkedIn note with the same model choice as letters."""
    row = find_row(job_id)
    kind = request.form.get("kind")
    if kind not in letters.FOLLOWUP_RULES:
        abort(400)
    applied = [a or b for a, b in APPLIED_RE.findall(row["notes"])]
    sent = [a or b for a, b in SENT_RE.findall(row["notes"])]
    return start_run(job_id, "LinkedIn note" if kind == "linkedin" else "follow-up email",
                     lambda **kw: letters.write_followup(job_id, kind, min(applied, default=""),
                                                         max(sent, default=""), **kw))


@app.route("/job/<job_id>/download")
def download(job_id):
    kit = letters.KITS / f"{job_id}.md"
    path = latest_letter(kit.read_text(encoding="utf-8"))[3] if kit.exists() else None
    if not path or not path.exists():
        abort(404, "No Word file for this job yet. Write the letter first.")
    return send_file(path, as_attachment=True, download_name=path.name)


def select(name, options, chosen, labels):
    opts = "".join(f"<option value='{o}'{' selected' if o == chosen else ''}>{labels.get(o, o)}</option>"
                   for o in options)
    return f"<select name={name}>{opts}</select>"


MODEL_LABELS = {"auto": "Auto (paces your Claude usage)", "sonnet": "Claude Sonnet", "haiku": "Claude Haiku",
                "opus": "Claude Opus", "gemini": "Gemini (free)", "": "(remove this rule)"}
EFFORT_LABELS = {"": "Default effort", **{e: f"{e} effort" for e in letters.EFFORTS}}


@app.route("/settings", methods=["GET", "POST"])
def settings():
    """Edit the default model/effort and the Auto rules. Saved to my_config.json (yours, git-ignored)."""
    msg = ""
    letters.refresh_usage()
    if request.method == "POST":
        f = request.form
        rules = []
        for i in range(20):
            model = f.get(f"model{i}", "")
            if model not in letters.MODELS[1:]:  # blank = removed; "auto" can't be a rule
                continue
            try:
                floor = float(f.get(f"min{i}", ""))
            except ValueError:
                continue
            effort = f.get(f"effort{i}", "") if f.get(f"effort{i}", "") in letters.EFFORTS else ""
            rules.append({"model": model, "min_per_day": max(0.0, min(floor, 100.0)), "effort": effort})
        try:
            cutoff = max(1.0, min(float(f.get("cutoff", 95)), 100.0))
        except ValueError:
            cutoff = 95.0
        if not rules:
            msg = "Keep at least one rule. Nothing was saved."
        else:
            mine_path = jf.HERE / "my_config.json"
            mine = json.loads(mine_path.read_text(encoding="utf-8")) if mine_path.exists() else {}
            new = {"auto_rules": sorted(rules, key=lambda r: -r["min_per_day"]), "auto_five_hour_cutoff": cutoff,
                   "letter_model": f.get("default_model") if f.get("default_model") in letters.MODELS else "auto",
                   "letter_effort": f.get("default_effort") if f.get("default_effort") in letters.EFFORTS else ""}
            mine.update(new)
            tmp = mine_path.with_suffix(".json.tmp")  # swap in whole, so a crash can't leave half a config
            tmp.write_text(json.dumps(mine, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, mine_path)
            jf.CFG.update(new)
            msg = "Saved."
    rows = letters.auto_rules() + [{"model": "", "min_per_day": "", "effort": ""}] * 2  # 2 spare rows to add
    trs = "".join(
        f"<div class=rule><label class=field><span>Model</span>"
        f"{select(f'model{i}', ['', *letters.MODELS[1:]], r['model'], MODEL_LABELS)}</label>"
        f"<label class=field><span>Min. % a day left</span><input name=min{i} type=number min=0 "
        f"max=100 step=0.5 inputmode=decimal value='{r['min_per_day']}'></label>"
        f"<label class=field><span>Effort</span>"
        f"{select(f'effort{i}', ['', *letters.EFFORTS], r.get('effort', ''), EFFORT_LABELS)}</label></div>"
        for i, r in enumerate(rows))
    note = (f"<div class={'ok' if msg == 'Saved.' else 'flag'}>{html.escape(msg)}</div>" if msg else "")
    phone = "".join(f"<p class=muted>Phone address: <span class=mono>http://{ip}:{PORT}</span></p>" for ip in phone_ips())
    body = (f"<h1>Settings</h1>{note}"
            f"<div class=card><h2>Setup</h2>{setup_status()}<div class='row stack' style='margin:0'>"
            f"{btn('Run setup again', '/setup/1')}</div></div>"
            f"<h2 style='margin-top:32px'>Letters</h2><p class=muted>{html.escape(letters.usage_line())}</p>"
            f"<form method=post><div class=card><h2>Default for new letters</h2><div class=grid2>"
            f"<label class=field><span>Model</span>"
            f"{select('default_model', letters.MODELS, jf.CFG.get('letter_model', 'gemini'), MODEL_LABELS)}</label>"
            f"<label class=field><span>Effort</span>"
            f"{select('default_effort', ['', *letters.EFFORTS], jf.CFG.get('letter_effort', ''), EFFORT_LABELS)}</label>"
            f"</div><p class='muted small' style='margin:0'>You can still change it on each job page.</p></div>"
            f"<div class=card><h2>Auto rules</h2>"
            f"<p>Auto works out how much of your weekly Claude limit is left per day until it resets. A fresh week "
            f"is about 14% a day; late in a week with plenty left it climbs, and it drops as you use Claude.</p>"
            f"<p>It uses the first rule from the top that is still covered. Choose \"(remove this rule)\" to delete "
            f"one, or fill in a blank row to add one.</p>{trs}"
            f"<div class=rule style='grid-template-columns:1fr'><label class=field><span>Switch to Gemini when the "
            f"5-hour window is at least (% full)</span><input name=cutoff type=number min=1 max=100 step=1 "
            f"inputmode=numeric value='{jf.CFG.get('auto_five_hour_cutoff', 95)}'></label></div></div>"
            f"<div class='row stack'><button class='btn btn--primary'>Save settings</button>{btn('Cancel', '/')}</div>"
            f"</form><div class=card style='margin-top:32px'><h2>Dashboard</h2>{phone}"
            f"<p class='muted small'>Stopping it also disconnects Tailscale, so your phone loses access until the "
            f"desktop shortcut starts it again.</p><form method=post action='/quit' class='row stack' style='margin:0'>"
            f"<button class='btn btn--secondary'>Stop dashboard</button></form></div>")
    return page("Settings", body, actions=btn("← All jobs", "/"))


# ---- Setup wizard: a friend's first run, five steps, each saves as it goes and can be reopened ----

SETUP_STEPS = ["search", "key", "facts", "daily", "first"]
STEP_TITLES = ["Your search", "Gemini key", "Your facts", "Daily run", "First search"]


def setup_done():
    """Step 1 saved (my_config.json has your searches); until then '/' sends you to the wizard. Other steps may
    write my_config.json first (triage on), so the file existing isn't enough."""
    try:
        return "searches" in json.loads((jf.HERE / "my_config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False


def setup_status():
    """The setup items as lines for the Settings page: key, facts, daily run."""
    key = "set" if os.environ.get("GEMINI_API_KEY") else "not set"
    facts = "saved" if letters.FACTS.exists() else "not written yet"
    try:
        task = winsetup.find_daily_task(jf.HERE)
        daily = (f"{html.escape(task['name'])} at {html.escape(task['time'])}" if task
                 else "Not set up. <a href='/setup/4'>Set it up</a>")
    except winsetup.TaskError:
        daily = "Couldn't check. <a href='/setup/4'>Open the daily run step</a>"
    return (f"<p class=muted>Gemini key: {key}. Facts file: {facts}.</p><p class=muted>Daily run: {daily}.</p>"
            "<details><summary>Optional extras</summary>"
            "<p><b>Use it from your phone.</b> Set a passphrase: open PowerShell and run <span class=mono>setx "
            "DASHBOARD_KEY \"your-long-passphrase\"</span> (no spaces or &amp; # ? + in it), then stop and restart the "
            "dashboard. Open the phone address shown below once with <span class=mono>?key=your-long-passphrase"
            "</span> on the end. If the phone can't reach it, install Tailscale (tailscale.com) on both the PC and "
            "the phone and sign in to the same account on each.</p>"
            "<p><b>Letters from Claude.</b> If you pay for Claude and have Claude Code installed and signed in, pick "
            "Sonnet, Haiku or Opus in the model list. It uses your Claude plan, not an API key.</p></details>")


def wizard_page(n, body, refresh=0):
    """The frame every step shares: the five steps as a row you can jump around in, then the step itself."""
    steps = "".join(btn(f"{i}. {t}", f"/setup/{i}", extra=" aria-current=step" if i == n else "")
                    for i, t in enumerate(STEP_TITLES, 1))
    return page(f"Setup: {STEP_TITLES[n - 1]}", f"<div class='row scroll'><nav class=seg aria-label='Setup steps'>{steps}"
                f"</nav></div><h1>{STEP_TITLES[n - 1]}</h1>{body}", refresh=refresh,
                actions=btn("Skip setup", "/") if setup_done() else "")


def nav_row(n, next_label="Next"):
    """Back link and the step's submit button."""
    back = btn("Back", f"/setup/{n - 1}") if n > 1 else ""
    return f"<div class='row stack'><button class='btn btn--primary'>{next_label}</button>{back}</div>"


def field(label, name, value="", hint="", kind="text"):
    tip = f" <span class=muted>({html.escape(hint)})</span>" if hint else ""
    return (f"<label class=field><span>{html.escape(label)}{tip}</span>"
            f"<input name={name} type={kind} value='{html.escape(str(value), quote=True)}'></label>")


def search_answers():
    """Today's settings as step 1's answers, so reopening the wizard shows what you chose."""
    if not setup_done():  # a friend's first run: nothing of the author's carried over
        return {"titles": "", "salary_min": "100k", "state": "", "relocate": False, "places": "", "industry": "",
                "skills": "", "gaps": "", "pronoun": "they"}
    c, home = jf.CFG, jf.CFG.get("col", {}).get("home_name", "")
    home = home.upper() if home.upper() in setup.CFG["col"]["states"] else ""  # older configs say "Utah"
    places = c.get("preferred_places", [])
    relocate = bool(places) and places != [f", {home.lower()}"]
    industry = c["packs"][0] if c.get("packs") else ", ".join(c.get("dream_terms", []))
    return {"titles": ", ".join(c.get("searches", [])) or "automation engineer, devops engineer",
            "salary_min": str(c.get("salary_min", 100000)), "state": home, "relocate": relocate,
            "places": ", ".join(places) if relocate else "", "industry": industry,
            "skills": ", ".join(c.get("skills", [])), "gaps": ", ".join(c.get("gaps", [])),
            "pronoun": c.get("pronoun", "he")}


def step_search():
    if request.method == "POST":
        f = request.form
        a = {k: f.get(k, "") for k in ("titles", "salary_min", "state", "places", "industry", "skills", "gaps", "pronoun")}
        a["relocate"] = f.get("relocate") == "yes"
        was, fresh = search_answers(), not setup_done()
        state_changed = fresh or a["state"].upper() != was["state"].upper()
        problem = ("Add at least one job title." if not setup.words(a["titles"]) else
                   "Choose the state you live in." if state_changed and a["state"].upper() not in setup.CFG["col"]["states"]
                   else "")
        if problem:
            return wizard_page(1, f"<div class=flag>{problem}</div>" + search_form(a))
        try:
            mine = setup.build_config(a, setup.CFG)
        except ValueError:
            return wizard_page(1, "<div class=flag>The minimum pay should be a number, like 95000 or 95k.</div>"
                               + search_form(a))
        if not fresh:  # re-running setup: only rewrite the answers you changed, so hand-tuned settings stay
            same = lambda *keys: all(str(a[k]).strip().lower() == str(was[k]).strip().lower() for k in keys)
            groups = {("titles",): ("title_tiers", "searches", "title_exclude"), ("salary_min",): ("salary_min",),
                      ("state",): ("col",), ("relocate", "places", "state"): ("preferred_places", "preferred_label"),
                      ("industry",): ("packs", "dream_terms", "dream_label"), ("skills",): ("skills",),
                      ("gaps",): ("gaps",), ("pronoun",): ("pronoun",)}
            for fields, keys in groups.items():
                if same(*fields):
                    for k in keys:
                        mine.pop(k, None)
        setup.save_config(mine, jf.HERE / "my_config.json")
        jf.layer(jf.CFG, mine)  # the running dashboard uses the new answers right away
        return redirect("/setup/2")
    return wizard_page(1, search_form(search_answers()))


def search_form(a):
    states = sorted(setup.CFG["col"]["states"])
    packs = ", ".join(setup.PACKS) or "none"
    return ("<form method=post><p class=muted>What you're looking for. Each answer changes how jobs are scored; "
            "you can change them later in Settings.</p><div class=card>"
            + field("Job titles you want", "titles", a["titles"], "comma-separated")
            + "<div class=grid2>" + field("Lowest yearly pay you'd take", "salary_min", a["salary_min"], "like 95k")
            + f"<label class=field><span>State you live in</span>"
            + select("state", ["", *states], a["state"].upper(), {"": "Choose your state"}) + "</label></div>"
            + f"<div class=grid2><label class=field><span>Willing to move for the right job?</span>"
            + select("relocate", ["no", "yes"], "yes" if a["relocate"] else "no", {"no": "No", "yes": "Yes"})
            + "</label>" + field("If yes, where would you most like to go?", "places", a["places"], "blank = anywhere")
            + "</div>" + field("Dream industry", "industry", a["industry"], f"optional; built-in: {packs}")
            + field("Your main skills and tools", "skills", a["skills"], "comma-separated")
            + field("Tools you don't know, that should lower a job's score", "gaps", a["gaps"], "optional")
            + "<label class=field><span>How should the AI refer to you when it reads jobs for you?</span>"
            + select("pronoun", setup.PRONOUNS, a.get("pronoun", "he"), {"he": "He", "she": "She", "they": "They"})
            + "</label></div>" + nav_row(1, "Save and continue") + "</form>")


def step_key():
    note = ""
    if request.method == "POST":
        if request.form.get("action") == "skip":
            return redirect("/setup/3")
        key = letters.clean_key(request.form.get("key", ""))
        works, msg = letters.test_key(key)
        if works:
            try:
                winsetup.set_user_env("GEMINI_API_KEY", key)
            except OSError:
                return wizard_page(2, "<div class=flag>The key works, but Windows wouldn't save it. Set a user "
                                      "environment variable named GEMINI_API_KEY to it yourself, then continue.</div>"
                                   + key_form())
            return redirect("/setup/3")
        note = f"<div class=flag>{html.escape(msg)}</div>"
    elif os.environ.get("GEMINI_API_KEY"):
        note = "<div class=ok>A key is already saved. Paste a new one only if you want to replace it.</div>"
    return wizard_page(2, note + key_form())


def key_form():
    return ("<form method=post><p class=muted>Google's Gemini reads each job and your facts to give it a fit score, "
            "and writes cover letters and follow-ups. It's free; you only need a Google account.</p>"
            "<div class=card><ol class=steps>"
            "<li>Open <a href='https://aistudio.google.com/apikey' target=_blank rel=noopener>aistudio.google.com/apikey</a> "
            "and sign in with your Google account. If it asks you to accept the terms, accept them.</li>"
            "<li>Click <b>Create API key</b>. If it asks for a project, pick the one it offers.</li>"
            "<li>Click the copy button next to the long key that appears (it starts with <span class=mono>AIza</span>).</li>"
            "<li>Paste it below and press <b>Test and save</b>.</li></ol>"
            "<label class=field><span>Your Gemini API key</span><input name=key type=password autocomplete=off "
            "spellcheck=false></label>"
            "<p class='muted small'>It's saved in your Windows user settings, not in a file. Treat it like a password: "
            "don't post it or send it to anyone.</p></div>"
            "<div class='row stack'><button class='btn btn--primary' name=action value=save>Test and save</button>"
            "<button class='btn btn--secondary' name=action value=skip>Skip for now</button>"
            f"{btn('Back', '/setup/1')}</div>"
            "<p class='muted small'>Without a key you still get jobs and scores, but no LLM fit, cover letters or "
            "follow-up drafts.</p></form>")


def enable_triage_if_ready():
    """LLM fit needs a key and a facts file; once both exist, switch it on for this person."""
    if os.environ.get("GEMINI_API_KEY") and letters.FACTS.exists():
        setup.save_config({"triage": True}, jf.HERE / "my_config.json")
        jf.CFG["triage"] = True


def step_facts():
    f, note = request.form, ""
    template = (Path(__file__).parent / "facts.example.md").read_text(encoding="utf-8")
    if request.method == "POST" and f.get("action") == "skip":
        return redirect("/setup/4")
    if request.method == "POST" and f.get("action") == "save":
        text = f.get("facts", "").replace("\r\n", "\n")
        if text.strip() == template.strip() or "Your Name" in text:
            note = ("<div class=flag>This is still the example. Put in your own details (your name and contact "
                    "line too), or press Skip for now.</div>")
        else:
            letters.FACTS.write_text(text, encoding="utf-8")
            enable_triage_if_ready()
            return redirect("/setup/4")
    if note:
        text = f.get("facts", "")
    elif letters.FACTS.exists():
        text = letters.FACTS.read_text(encoding="utf-8")
    else:
        text = template
    if request.method == "POST" and f.get("action") == "draft":
        try:
            text = letters.draft_facts(f.get("resume", ""))
            note = "<div class=ok>Drafted. Read every line, fix anything wrong, then save.</div>"
        except (Exception, SystemExit) as e:  # one sentence, never a traceback
            note = f"<div class=flag>Couldn't draft it ({html.escape(str(e)[:120])}). Try again, or fill it in yourself.</div>"
    has_key = bool(os.environ.get("GEMINI_API_KEY"))
    return wizard_page(3, note + (
        "<p class=muted>The letter writer only claims what's in this file, and a checker flags anything that isn't. "
        "Be specific and honest.</p>"
        "<form method=post><div class=card><h2>Start from your resume</h2>"
        "<label class=field><span>Paste your resume text</span><textarea name=resume rows=6></textarea></label>"
        f"<div class='row stack' style='margin:0'><button class='btn btn--secondary' name=action value=draft"
        f"{'' if has_key else ' disabled'}>Draft from my resume</button></div>"
        "<p class='muted small'>Your resume is sent to Google's free Gemini to draft this."
        f"{'' if has_key else ' Add a Gemini key in step 2 to use this.'}</p></div>"
        f"<div class=card><h2>Your facts</h2><textarea name=facts rows=18 class=mono>{html.escape(text)}</textarea></div>"
        "<div class='row stack'><button class='btn btn--primary' name=action value=save>Save and continue</button>"
        "<button class='btn btn--secondary' name=action value=skip>Skip for now</button>"
        f"{btn('Back', '/setup/2')}</div><p class='muted small'>Without facts you get jobs and scores, but no LLM fit "
        "or letters.</p></form>"))


def pythonw():
    """The windowless Python next to the one running the dashboard (the .venv's, for an installed copy)."""
    exe = Path(sys.executable)
    return exe.with_name("pythonw.exe") if exe.with_name("pythonw.exe").exists() else exe


MANUAL_TASK = ("Open Task Scheduler, choose Create Basic Task, pick Daily, and set it to start <span class=mono>"
               "{py}</span> with arguments <span class=mono>-X utf8 job_finder.py</span>, starting in <span class=mono>"
               "{dir}</span>.")


def step_daily():
    note, task = "", None
    try:
        task = winsetup.find_daily_task(jf.HERE)
        if request.method == "POST":
            at = request.form.get("at", "")
            if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at):
                raise winsetup.TaskError("Pick a time, like 07:00.")
            if task and at != task["time"]:
                winsetup.set_task_time(task, at)
            elif task:
                pass  # same time: leave the task alone
            else:
                winsetup.create_daily_task(jf.HERE, pythonw(), at)
            return redirect("/setup/5")
    except winsetup.TaskError as e:
        manual = MANUAL_TASK.format(py=html.escape(str(pythonw())), dir=html.escape(str(jf.HERE)))
        if task:  # it exists: never tell anyone to make a second one
            manual = (f"open Task Scheduler, double-click <b>{html.escape(task['name'])}</b>, and change its time on "
                      "the Triggers tab.")
        return wizard_page(4, f"<div class=flag>{html.escape(str(e))}</div><div class=card><p>You can do it by hand "
                              f"instead: {manual}</p></div><div class='row stack'>{btn('Continue', '/setup/5')}"
                              f"{btn('Back', '/setup/3')}</div>")
    if task:
        intro = (f"<p>Already set up: <b>{html.escape(task['name'])}</b> runs every day at {html.escape(task['time'])}. "
                 f"Next run: {html.escape(task['next_run'] or 'not scheduled')}.</p>"
                 "<p class=muted>Change the time below, or just continue.</p>")
        label, at = "Save time and continue", task["time"] or "07:00"
    else:
        intro = ("<p>The search can run by itself every morning, so new jobs are waiting when you open this page. "
                 "If the computer is off at that time, it runs the next time you sign in.</p>")
        label, at = "Set it up", "07:00"
    return wizard_page(4, note + f"<form method=post><div class=card>{intro}"
                          f"<label class=field><span>Time of day</span><input name=at type=time value='{at}'></label></div>"
                          f"<div class='row stack'><button class='btn btn--primary' name=action value=save>{label}</button>"
                          f"{btn('Skip', '/setup/5')}{btn('Back', '/setup/3')}</div></form>")


def start_search():
    """Run job_finder.py like the daily task does, keeping its output lines for the progress page."""
    if "__search__" in RUNS and not RUNS["__search__"]["done"]:
        return
    run = RUNS["__search__"] = {"start": dt.datetime.now(), "label": "First search", "lines": [], "done": False,
                                "error": None}

    def work():
        try:
            proc = subprocess.Popen([sys.executable, "-u", "-X", "utf8", str(Path(jf.__file__))], cwd=jf.HERE,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                    errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            for line in proc.stdout:
                if line.strip():
                    run["lines"] = (run["lines"] + [line.rstrip()])[-200:]
            if proc.wait():
                run["error"] = "stopped"
        except OSError as e:
            run["error"] = str(e)
        run["done"] = True
    threading.Thread(target=work, daemon=True).start()


def step_first():
    if request.method == "POST":
        start_search()
        return redirect("/setup/5")
    run = RUNS.get("__search__")
    if not run:
        return wizard_page(5, "<form method=post><div class=card><p>Everything's ready. The first search checks every "
                              "job board and scores what it finds. It takes a few minutes; you can watch it here.</p></div>"
                              "<div class='row stack'><button class='btn btn--primary'>Find my first jobs</button>"
                              f"{btn('Back', '/setup/4')}</div></form>")
    log = "".join(f"<div>{html.escape(l)}</div>" for l in run["lines"][-12 if not run["done"] else -5:])
    log = f"<div class='card mono small'>{log or 'Starting…'}</div>"
    if not run["done"]:
        return wizard_page(5, f"<p>Searching… this page updates by itself.</p>{log}", refresh=3)
    if run["error"]:
        return wizard_page(5, f"<div class=flag>The search stopped early. Press Try again.</div>{log}"
                              "<form method=post class='row stack'><button class='btn btn--primary'>Try again</button>"
                              f"{btn('Back', '/setup/4')}</form>")
    return wizard_page(5, f"<div class=ok>Done. Your jobs are ready.</div>{log}"
                          f"<div class='row stack'>{btn('See my jobs', '/', 'primary')}</div>")


@app.route("/setup")
@app.route("/setup/<int:n>", methods=["GET", "POST"])
def setup_wizard(n=1):
    if not 1 <= n <= len(SETUP_STEPS):
        abort(404)
    if n == 1:
        return step_search()
    if n == 2:
        return step_key()
    if n == 3:
        return step_facts()
    if n == 4:
        return step_daily()
    return step_first()


@app.route("/resume/<int:i>")
def resume(i):
    """Your resume files (resume_files in my_config.json), for uploading from the phone."""
    if i >= len(RESUMES) or not RESUMES[i].exists():
        abort(404, "Resume file not found. Check resume_files in my_config.json.")
    return send_file(RESUMES[i], as_attachment=True, download_name=RESUMES[i].name)


@app.post("/job/<job_id>/status")
def status(job_id):
    new = request.form.get("status")
    if new not in STATUSES:
        abort(400)
    reason = " ".join(request.form.get("reason", "").split())  # one line, so the CSV row stays one row
    rows = read_tracker()
    for r in rows:
        if r["id"] == job_id:
            r["status"] = new
            if reason or new == "applied":  # the applied date starts the follow-up clock
                r["notes"] = " | ".join(filter(None, [r["notes"], f"{dt.date.today()}: {new}" + (f": {reason}" if reason else "")]))
    write_tracker(rows)
    return redirect(url_for("job", job_id=job_id))


@app.post("/job/<job_id>/followed")
def followed(job_id):
    """You sent a follow-up: note the date, which restarts the FOLLOW_UP_DAYS clock."""
    rows = read_tracker()
    for r in rows:
        if r["id"] == job_id:
            r["notes"] = " | ".join(filter(None, [r["notes"], f"{dt.date.today()}: followed up"]))
            write_tracker(rows)
            return redirect(url_for("job", job_id=job_id, msg=f"Noted. It comes back to Follow up in "
                                    f"{FOLLOW_UP_DAYS} days if there's still no news."))
    abort(404)


@app.post("/job/<job_id>/fact")
def add_fact(job_id):
    fact = " ".join(request.form.get("fact", "").split())
    if not fact:
        return redirect(url_for("job", job_id=job_id, error="The fact was empty, so nothing was saved."))
    is_true = request.form.get("true") == "1"
    letters.add_fact(fact, is_true)
    where = "Confirmed by Greg" if is_true else "Not yet (never claim these)"
    return redirect(url_for("job", job_id=job_id, msg=f"Saved to my_facts.md under '{where}'. "
                            "The next letter and fact-check will use it."))


@app.post("/quit")
def quit_app():
    """Stop the dashboard (it runs in the background when started from the desktop shortcut)."""
    threading.Timer(0.5, lambda: (tailscale("down"), os._exit(0))).start()  # after this page reaches the phone
    return page("Stopped", "<h1>Dashboard stopped</h1><p class=muted>You can close this tab. "
                "Use the desktop shortcut to start it again.</p>")


if __name__ == "__main__":
    tailscale("up")
    letters.refresh_usage()
    app.run(host=HOST, port=PORT, debug=False)
