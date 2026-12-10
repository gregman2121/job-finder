# Windows install and setup wizard: design

Date: 2026-12-10. Status: approved by Greg 2026-12-10.

## Intent

Friends of the author, mostly non-technical Windows users, should be able to install job-finder and get
their first ranked job list without the author's help. "Don't babysit them" is the bar: every step that
today needs a terminal, a text editor, or Windows settings must either happen automatically or be a
plain, illustrated step in the browser.

## Goals

- One download from the GitHub Releases page (`install.cmd`), double-click, done. No Python knowledge.
- After install, the dashboard opens on a setup wizard that covers everything the README covers today:
  job preferences, the facts file, the Gemini API key, and the daily automatic run.
- Running `install.cmd` again updates the app and never touches the user's data.
- The author's own install (this repo folder, already configured) keeps working unchanged.

## Non-goals

- macOS / Linux installers. The README instructions stay for them.
- Code signing. Users click through one SmartScreen warning ("More info" -> "Run anyway"); the wizard's
  README section shows that screen so it isn't a surprise.
- A bundled Python (PyInstaller). Rejected for antivirus false positives (see Approaches).
- Auto-update. Re-running `install.cmd` is the update.
- Phone access (Tailscale, `DASHBOARD_KEY`) and Claude Code letters in the wizard. They stay optional,
  documented on the Settings page, off by default.

## Anti-goals (a failure even if it technically works)

- An install that loses or overwrites a user's tracker, config, facts or letters.
- A wizard a friend can't finish without texting the author: any step that ends in a raw error or
  traceback instead of a sentence saying what to do.
- Secrets in files: the Gemini key lives in the user environment variable, never in my_config.json.
- A daily task that silently never runs (e.g. scheduled for a time the PC is always asleep, with no
  catch-up), leaving the user with an empty dashboard and no explanation.

## Constraints (from the code as it is)

- Everything is read and written next to the code (`jf.HERE`): config, tracker, kits, letters, logs.
  So the app must live in a folder the user can write: `%LOCALAPPDATA%\JobFinder`. Never Program Files.
- User data files are all git-ignored and not in the release zip (my_config.json, tracker.csv*,
  seen.json, jobs_cache.json, my_facts.md, kits/, letters/, reports/, triage.json, logs). Copying the
  new code over the folder therefore never overwrites them. The installer must copy, not mirror/delete.
- Deps: Python 3.9+ standard library for the pipeline; `flask` and `python-docx` for the dashboard and
  Word letters (requirements-letters.txt).
- `GEMINI_API_KEY` is read from the environment by letters.py; triage and letters skip or error without it.
- Today's first-run setup is `setup.py`, an `input()` questionnaire writing my_config.json.
- The LLM prompts (WRITE_RULES, triage RULES, FOLLOWUP_RULES) and facts.example.md say "he/his" for the
  candidate. Fine for the author, wrong for friends.

## Approaches

- **A. Real installer (PyInstaller exe inside an Inno Setup installer).** Truest double-click experience,
  no Python needed. Rejected: unsigned PyInstaller builds are commonly flagged or quarantined by antivirus,
  which is exactly the babysitting to avoid; most work; every update needs a rebuild.
- **B. `install.cmd` that installs Python if needed and the app from GitHub. (Chosen by Greg.)** One
  SmartScreen click, a console window for about a minute, then the browser wizard. No bundled exe for
  antivirus to flag. Re-run to update. About a third of A's work.
- **C. Better README only.** Friends still install Python and type commands. Fails the bar.

## Design

### 1. install.cmd (repo root, also attached to each GitHub Release)

A `.cmd` file whose body runs PowerShell 5.1 (`powershell -NoProfile -ExecutionPolicy Bypass`) on an
embedded script, so the friend only double-clicks. Steps, each printing one plain line:

1. Find Python 3.9+ (`py -3`, then `python`). If missing, install it per-user with
   `winget install -e --id Python.Python.3.13 --scope user` (winget lives at
   `%LOCALAPPDATA%\Microsoft\WindowsApps\winget.exe`). If winget is missing too, open the python.org
   download page and tell the user to run install.cmd again afterwards.
2. Download the latest release's source zip from GitHub (`/releases/latest`), falling back to `main`.
3. Extract to a temp folder, then copy into `%LOCALAPPDATA%\JobFinder` (create if missing), overwriting
   code files only by virtue of the data files not being in the zip. Never delete anything.
4. Create or reuse `.venv` there; `pip install -r requirements-letters.txt`.
5. Desktop and Start menu shortcuts "Job finder" -> `.venv\Scripts\pythonw.exe open_dashboard.pyw`,
   icon `assets\dashboard.ico`.
6. Start the dashboard (the shortcut target), which opens the browser.
7. On any failure: print what failed in one sentence, where the log is, and keep the window open
   (`pause`) so the friend can screenshot it.

### 2. Setup wizard in the dashboard (`/setup`)

`/` redirects to `/setup` while setup isn't finished (no `my_config.json`). The author's install already
has one, so it never sees the wizard unless opened from Settings. Each step saves as it goes, has Back /
Next, and can be reopened later from Settings. Same visual system as the rest of the dashboard.

1. **Your search.** The seven setup.py questions as a form (titles, pay floor, home state, relocation +
   places, dream industry or pack, skills, gaps), with the same defaults. setup.py's logic is refactored
   into a function that takes answers and returns the my_config dict; the CLI keeps working on top of it.
2. **Gemini key (free).** Numbered steps with what the user will see at each one: open
   aistudio.google.com/apikey, sign in with Google, "Create API key", copy it. Paste field and a
   "Test key" button that makes one tiny Gemini call and says "Works" or what went wrong (bad key,
   network). On success the key is saved to the user environment (`HKCU\Environment\GEMINI_API_KEY`,
   plus a settings-change broadcast) and to the running process. "Skip for now" is allowed; the page
   says what won't work without it (LLM fit, letters, follow-up writer).
3. **Your facts.** Explains why the facts file matters (letters can only say what's here). Two ways in:
   paste your resume and "Draft my facts" (one Gemini call that turns the resume into the facts format,
   available only with a working key), or start from the blank template. Either way the user edits the
   text in a big textarea and saves it to my_facts.md. Skippable.
4. **Daily run.** "Look for new jobs every day at [7:00 AM]". First looks for an existing task whose
   action runs `job_finder.py` with this app folder as its working directory, under any name (the
   author's is "Job Finder (7 AM)", via `pyw.exe -X utf8 job_finder.py`, currently firing at 6:00 AM). If
   one exists, the step shows it and only offers to change its time; it never creates a second task,
   since two runs would both write tracker.csv. Otherwise it creates a per-user scheduled task
   "Job finder daily" running `.venv\Scripts\pythonw.exe job_finder.py` in the app folder, with
   "run as soon as possible after a missed start" so a sleeping PC catches up, via PowerShell
   `Register-ScheduledTask` (no admin needed for the current user). Shows the task's next run time
   read back from Windows as proof.
5. **First search.** "Find my first jobs" starts job_finder.py in the background (takes 3-4 minutes) with
   live progress lines on the page (same pattern as the letter writer), then lands on the job list.

### 3. Settings page additions

- "Run setup again" link.
- Daily run status: next run time and last result, read from Windows, for whichever task runs this
  folder's job_finder.py (same detection as wizard step 4); a "Fix it" button only when none exists.
- Gemini key status (set / not set / last test result) with a link back to wizard step 2.
- Optional extras, collapsed: phone access (Tailscale + DASHBOARD_KEY) and Claude Code letters, as
  step-by-step text. No automation for these.

### 4. Pronouns

Decided by Greg (2026-12-10): ask during setup instead of rewording for everyone. Wizard step 1 asks
"How should the AI refer to you? he / she / they", saved as `"pronoun"` in my_config.json. The prompts
(triage RULES, WRITE_RULES, WHY_RULES, FOLLOWUP_RULES) fill their pronouns from it. A config with no
`"pronoun"` key means "he", and for "he" each prompt must render byte-for-byte the same text as today, so
the author's triage cache stays valid and the README's AUC measurement still describes the live prompt.
A test asserts that. facts.example.md uses neutral wording ("Things you built or run").

### 5. README

New top-level "Install on Windows" section: download install.cmd from Releases, the SmartScreen click
(screenshot), what happens next. The existing developer quick start stays below it.

## Calls made after review (Claude's, correct any)

- Wizard step 1 merges its answers into my_config.json (as the Settings page already does), keeping other
  keys such as `auto_rules` and `followup_pitch`. The setup.py CLI gets the same merge instead of
  rewriting the whole file.
- The wizard turns on `"triage": true` once a working Gemini key and my_facts.md both exist; triage is off
  by default, so friends would otherwise never see LLM fit.
- "Draft my facts" says in one line that the pasted resume is sent to Google's free Gemini tier.
- The first run must work from an empty folder (no tracker.csv, seen.json, cache); the plan includes a
  test of exactly that.
- No GitHub Release exists yet, so install.cmd falls back to `main` until one is published.

## Left to the builder

- Exact copy for each wizard step and error message (plain, specific, no jargon).
- Whether the wizard's "finished" flag is just "my_config.json exists" or a separate marker.
- How to detect a missing/broken venv on re-install and rebuild it.
- Tests: the setup.py refactor (answers -> config dict), the `/` -> `/setup` redirect rule, and that
  install's copy step never removes or overwrites a data file (testable as a PowerShell/Python function
  over a temp folder).
- Publishing the GitHub Release is an outward action: ask Greg before running it.
