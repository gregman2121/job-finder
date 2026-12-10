# Windows install and setup wizard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A friend double-clicks `install.cmd`, and a browser wizard takes them from nothing to their first ranked job list plus a daily automatic run, without help.

**Architecture:** `install.cmd` (batch wrapper around embedded PowerShell) installs Python if needed, copies the app into `%LOCALAPPDATA%\JobFinder` without touching data files, builds `.venv`, makes shortcuts and opens the dashboard. The dashboard gets a `/setup` wizard (5 steps) whose Windows side effects (user environment variable, scheduled task) live in a new Flask-free module `winsetup.py`. Prompt pronouns come from `my_config.json`, defaulting to the author's exact current text.

**Tech Stack:** Python 3.9+ stdlib, Flask, python-docx, PowerShell 5.1, Windows Task Scheduler (`Register-ScheduledTask`), winget.

**Spec:** `docs/superpowers/specs/2026-12-10-windows-install-design.md`

## Global Constraints

- App folder for friends: `%LOCALAPPDATA%\JobFinder`. Never Program Files. The author's repo folder keeps working in place.
- Install copies files in; it never deletes or overwrites a data file (my_config.json, tracker.csv*, seen.json, jobs_cache.json, my_facts.md, kits/, letters/, reports/, triage.json, *.log, claude_usage.json, drafts/).
- The Gemini key is stored only in `HKCU\Environment\GEMINI_API_KEY` (and the running process), never in a file.
- A config with no `"pronoun"` key means `"he"`, and every prompt renders byte-for-byte as it does today for `"he"`.
- Never create a second daily task: any task whose action runs `job_finder.py` with the app folder as working directory counts as the daily task, whatever its name.
- Every wizard error is one plain sentence saying what to do, never a traceback.
- Scripted tracker edits go through `dashboard.write_tracker`; tests and demos use temp folders, never the real tracker.
- Python 3.9 floor for the app (`str.removeprefix`); installer installs `Python.Python.3.13` with `--scope user`.
- Publishing a GitHub Release is outward-facing: ask Greg first.

## Review Focus

1. **Re-running install.cmd over an existing install** with a tracker, facts and letters in place: every data file must be byte-identical afterwards. Test in Task 8.
2. **A fresh, empty app folder** (no tracker.csv, seen.json, jobs_cache.json, my_facts.md, my_config.json): `/` must redirect to `/setup`, every wizard page must render, and the settings page must not crash. Test in Task 3.
3. **The author's install** (my_config.json present, no `"pronoun"`, existing "Job Finder (7 AM)" task): no wizard redirect, triage cache keys unchanged, daily-run step shows the existing task and offers only a time change. Tests in Tasks 1, 3, 6.
4. **A bad or revoked Gemini key pasted with stray spaces or quotes**: trimmed, tested, and a failure shows one sentence, nothing saved. Test in Task 4.
5. **PowerShell missing a cmdlet or Task Scheduler refusing** (e.g. a locked-down PC): the daily-run step shows a plain sentence and a manual fallback line, and the wizard still continues. Test in Task 6.

---

### Task 1: Pronouns from config

**Files:**
- Modify: `letters.py` (add `for_reader`, apply in `llm()` and in `write_followup`'s NOTES line)
- Modify: `triage.py` (use `letters.for_reader(RULES)` in both the cache key and the call)
- Modify: `facts.example.md` (neutral headings: "Things you built or run", "Skills you can claim")
- Create: `test_setup.py`

**Interfaces:**
- Produces: `letters.for_reader(text: str, pronoun: str | None = None) -> str`. `pronoun` defaults to `jf.CFG.get("pronoun", "he")`. Values: `"he"`, `"she"`, `"they"`.

- [ ] **Step 1: Write the failing tests** in `test_setup.py`:

```python
def test_he_is_unchanged():
    for t in (triage.RULES, letters.WRITE_RULES, letters.WHY_RULES, *letters.FOLLOWUP_RULES.values()):
        assert letters.for_reader(t, "he") == t

def test_they_and_she():
    out = letters.for_reader(triage.RULES, "they")
    assert not re.search(r"\b(he|him|his)\b", out, re.I)
    assert "do they meet" in out and "they lack" in out and "they want" in out
    assert "something they are ready to learn" in letters.for_reader(letters.WRITE_RULES, "they")
    she = letters.for_reader(letters.WRITE_RULES, "she")
    assert "her chosen story if she gave one" in she and not re.search(r"\b(he|him|his)\b", she)

def test_triage_cache_key_unchanged_for_author():
    # key = id + sha1(rules + prompt)[:10]; with no "pronoun" in config the rules text is the original
    assert letters.for_reader(triage.RULES) == triage.RULES
```

- [ ] **Step 2: Run** `python test_setup.py` — expected: AttributeError, `for_reader` missing.
- [ ] **Step 3: Implement `for_reader`.** For `"he"` return `text` unchanged. Otherwise apply, in order: verb phrases first for `"they"` (`"does he"→"do they"`, `"he is"→"they are"`, `"he lacks"→"they lack"`, `"he wants"→"they want"`, `"he meet"`-style forms only as needed to pass the test), then whole-word, case-preserving swaps (`he/him/his/himself` → `she/her/her/herself` or `they/them/their/themselves`). Apply it to `system` in `llm()`, to the NOTES string in `write_followup`, and in `triage.triage()` to `RULES` before both the hash and the `gemini()` call.
- [ ] **Step 4: Run** `python test_setup.py`, `python test_triage.py`, `python test_followup.py` — all print `ok`.
- [ ] **Step 5: Commit** `git commit -m "Prompts: pronoun from config, author's text unchanged"`

### Task 2: setup.py answers -> config, merged

**Files:**
- Modify: `setup.py` (split `main()`), Test: `test_setup.py`

**Interfaces:**
- Produces: `setup.build_config(answers: dict, cfg: dict) -> dict` where `answers` keys are `titles, salary_min, state, relocate (bool), places, industry, skills, gaps, pronoun` (all strings except `relocate`). Returns the same keys `main()` writes today, plus `"pronoun"`.
- Produces: `setup.save_config(new: dict, path: Path) -> None`: read existing JSON if present, `update()` with `new`, write via `.tmp` + `os.replace`.

- [ ] **Step 1: Failing tests:** `build_config` with `titles="Automation Engineer, SRE"`, `salary_min="115k"`, `state="ut"`, `relocate=False` gives `searches == ["automation engineer", "sre"]`, `salary_min == 115000`, `preferred_places == [", ut"]`, `pronoun == "they"` when passed; `save_config` over a file holding `{"auto_rules": [1], "followup_pitch": "x"}` keeps both keys.
- [ ] **Step 2: Run** `python test_setup.py` — FAIL, names missing.
- [ ] **Step 3: Implement** both; `main()` collects answers with `ask()` (add question 8: pronoun, default `he`) and calls them. Doctests in `allowed_exclusions` still pass.
- [ ] **Step 4: Run** `python test_setup.py` and `python -m doctest setup.py` — pass.
- [ ] **Step 5: Commit** `git commit -m "setup.py: build_config/save_config, merge instead of overwrite"`

### Task 3: Wizard shell and step 1 ("Your search")

**Files:**
- Modify: `dashboard.py` (routes `/setup` and `/setup/<int:step>`, redirect in `index()`), Test: `test_setup.py`

**Interfaces:**
- Consumes: `setup.build_config`, `setup.save_config` (Task 2).
- Produces: `dashboard.SETUP_STEPS = ["search", "key", "facts", "daily", "first"]`; `dashboard.setup_done() -> bool` (true when `jf.HERE / "my_config.json"` exists); `GET/POST /setup/<n>` for n in 1..5, each page with a step counter "Step n of 5", Back and Next; `page()`/`btn()` reused.

- [ ] **Step 1: Failing tests** (temp folder as `jf.HERE`/`jf.TRACKER`, test client like test_tracker.py): empty folder → `GET /` is 302 to `/setup/1`; `GET /setup/1..5` all 200; `GET /settings` 200; POST step 1 with the fields writes my_config.json with `pronoun` and redirects to `/setup/2`; with my_config.json present `GET /` is 200 (no redirect).
- [ ] **Step 2: Run** — FAIL (404s).
- [ ] **Step 3: Implement.** Step 1 form = the 8 answers with setup.py's defaults (state select, relocate checkbox revealing places, pronoun as a 3-option `.seg`). `index()` redirects when `not setup_done()`, before the cookie logic. Steps 2-5 render placeholder cards until Tasks 4-7 fill them. Reading `jf.CFG` after save: call `jf.layer(jf.CFG, new)` so the running app sees the answers.
- [ ] **Step 4: Run** all test files — pass.
- [ ] **Step 5: Commit** `git commit -m "Dashboard: setup wizard shell and search step"`

### Task 4: Step 2, Gemini key

**Files:**
- Create: `winsetup.py`; Modify: `letters.py`, `dashboard.py`; Test: `test_setup.py`

**Interfaces:**
- Produces: `winsetup.set_user_env(name: str, value: str) -> None` (writes `HKCU\Environment` with `winreg`, `REG_SZ`, then broadcasts `WM_SETTINGCHANGE` via `ctypes` `SendMessageTimeoutW(HWND_BROADCAST, 0x1A, 0, "Environment", 2, 5000, ...)`, and sets `os.environ[name]`). Raises `OSError` off Windows.
- Produces: `letters.test_key(key: str) -> tuple[bool, str]`: one Gemini call ("Reply OK") with that key; `(True, "Works.")` or `(False, "<one sentence>")` for HTTP 400/403 ("Google says this key isn't valid. Copy it again from AI Studio."), 429 ("The key works but Gemini is busy. Try again in a minute."), network error ("Couldn't reach Google. Check your internet connection.").

- [ ] **Step 1: Failing tests:** with `urllib.request.urlopen` patched to raise `HTTPError(400)`, `test_key("  'abc'  ")` returns `(False, ...)` and the request header carried `abc` (trimmed, quotes stripped); POST `/setup/2` with a failing key saves nothing (patched `winsetup.set_user_env` not called) and shows the sentence; with a passing key it is called once with `("GEMINI_API_KEY", "abc")`; "Skip for now" goes to step 3.
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.** Page copy: numbered steps (1. Open aistudio.google.com/apikey and sign in with Google. 2. Click "Create API key". 3. Copy the key. 4. Paste it here and press Test and save.) plus "Without a key: no LLM fit, cover letters or follow-up drafts. Everything else works." Refactor `gemini()` to accept an optional `key` argument for `test_key`.
- [ ] **Step 4: Run** all tests — pass.
- [ ] **Step 5: Commit** `git commit -m "Setup wizard: Gemini key step with test and user env save"`

### Task 5: Step 3, facts

**Files:** Modify: `letters.py`, `dashboard.py`; Test: `test_setup.py`

**Interfaces:**
- Produces: `letters.draft_facts(resume: str, say=lambda m: None) -> str`: one `llm()` call (model from `choose(None, None, say)`) with rules: output exactly the section headings of facts.example.md, only facts in the resume, Contact block copied verbatim, "Not yet" left with one placeholder line.
- Produces: `dashboard.enable_triage_if_ready() -> None`: when `os.environ.get("GEMINI_API_KEY")` and `letters.FACTS.exists()`, `setup.save_config({"triage": True}, ...)` and update `jf.CFG`.

- [ ] **Step 1: Failing tests:** with `letters.llm` stubbed, POST `/setup/3` action `draft` with resume text returns the page with the stub output in the textarea and nothing written; action `save` writes my_facts.md; with the env var set, saving sets `"triage": true` in my_config.json; without it, `triage` stays absent. The page shows "Your resume is sent to Google's free Gemini to draft this." next to the draft button, and the button is disabled with no key.
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.** Draft runs synchronously (one call, under a minute); textarea prefilled from my_facts.md if it exists, else facts.example.md.
- [ ] **Step 4: Run** all tests — pass.
- [ ] **Step 5: Commit** `git commit -m "Setup wizard: facts step with resume draft"`

### Task 6: Step 4, daily run

**Files:** Modify: `winsetup.py`, `dashboard.py`; Test: `test_setup.py`

**Interfaces:**
- Produces: `winsetup.find_daily_task(app_dir: Path, run=subprocess.run) -> dict | None`: runs PowerShell `Get-ScheduledTask | ... | ConvertTo-Json` and returns `{"name", "path", "next_run", "time"}` for the first task whose action arguments contain `job_finder.py` and whose working directory resolves to `app_dir`. `None` if none. Raises `winsetup.TaskError(sentence)` on PowerShell failure.
- Produces: `winsetup.create_daily_task(app_dir: Path, pythonw: Path, at: str, run=subprocess.run) -> dict` ("HH:MM"; `Register-ScheduledTask -TaskName "Job finder daily"` with `New-ScheduledTaskTrigger -Daily -At`, `New-ScheduledTaskAction -Execute pythonw -Argument "-X utf8 job_finder.py" -WorkingDirectory app_dir`, `New-ScheduledTaskSettingsSet -StartWhenAvailable`), returns `find_daily_task(...)`.
- Produces: `winsetup.set_task_time(task: dict, at: str, run=subprocess.run) -> dict` (`Set-ScheduledTask` with a new daily trigger on the found task's name/path).
- All three pass arguments to PowerShell as `-Command` with values escaped by single-quote doubling; never build the command from unescaped input.

- [ ] **Step 1: Failing tests** with a fake `run` returning canned JSON: the author's shape (`pyw.exe`, args `-X utf8 job_finder.py`, workdir = app_dir) is found under its own name; a task for another folder is ignored; a non-zero exit raises `TaskError`; `/setup/4` with an existing task shows its name and a time field and never calls `create_daily_task`; with none, POST creates one at the posted time; with `TaskError`, the page shows the sentence plus the manual line ("Open Task Scheduler and create a daily task that runs …") and a Next button.
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.** Default time 07:00. Page shows `next_run` read back from Windows as proof.
- [ ] **Step 4: Run** all tests — pass. Then on this PC, read-only: `python -c "import winsetup,pathlib;print(winsetup.find_daily_task(pathlib.Path('.').resolve()))"` prints the "Job Finder (7 AM)" task.
- [ ] **Step 5: Commit** `git commit -m "Setup wizard: daily run step, reuses an existing task"`

### Task 7: Step 5 first search, and Settings additions

**Files:** Modify: `dashboard.py`; Test: `test_setup.py`

**Interfaces:**
- Consumes: `winsetup.find_daily_task`, `winsetup.create_daily_task` (Task 6); `start_run`-style progress (existing `RUNS`).
- Produces: `POST /setup/5` starts `sys.executable -X utf8 job_finder.py` in `jf.HERE` as a subprocess, streaming stdout lines into `RUNS["__search__"]["lines"]`; `GET /setup/5` shows progress with the 3-second refresh while running, and on finish links to `/` (or shows the last 5 lines on non-zero exit with "The search stopped early. Press Try again.").

- [ ] **Step 1: Failing tests:** with `subprocess.Popen` patched to a fake emitting two lines and exit 0, POST then GET `/setup/5` shows both lines and, once done, a "See my jobs" link; exit 1 shows "The search stopped early"; `/settings` shows "Run setup again", the daily task name or "Not set up" with a "Set it up" link to `/setup/4`, and "Gemini key: set"/"not set".
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement.** Settings also gets a collapsed `<details>` "Optional extras" with step-by-step text for phone access (Tailscale, DASHBOARD_KEY) and Claude Code letters, moved from README wording.
- [ ] **Step 4: Run** all tests — pass. Manually in a scratch copy with an empty folder: run the wizard end to end in the browser pane (fake facts, skip key), screenshot each step.
- [ ] **Step 5: Commit** `git commit -m "Setup wizard: first search with progress; settings status"`

### Task 8: install.cmd

**Files:** Create: `install.cmd`, `install.ps1`; Test: `test_install.py`; Modify: `.github/workflows/tests.yml` (add `python test_setup.py`, `python test_install.py`)

**Interfaces:**
- `install.cmd`: three lines; runs `powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"` if it sits next to it, else downloads `install.ps1` from `https://raw.githubusercontent.com/gregman2121/job-finder/main/install.ps1` to `%TEMP%` and runs that; ends with `pause` on non-zero exit.
- `install.ps1` functions (dot-sourceable for tests, main body runs only when not dot-sourced):
  - `Find-Python` → path to a Python ≥ 3.9 (`py -3`, then `python`), or `$null`.
  - `Install-Python` → `winget install -e --id Python.Python.3.13 --scope user --accept-source-agreements --accept-package-agreements`; if winget is missing, open `https://www.python.org/downloads/windows/` and exit with "Install Python, then run install.cmd again."
  - `Copy-AppFiles -From <dir> -To <dir>` → `Copy-Item -Recurse -Force` of the source tree; never `Remove-Item`; skips the `.git` folder.
  - `Get-AppSource` → downloads `https://github.com/gregman2121/job-finder/archive/refs/tags/<latest>.zip` (latest tag from `https://api.github.com/repos/gregman2121/job-finder/releases/latest`), falling back to `.../archive/refs/heads/main.zip`; extracts to a temp folder; returns the inner folder.
  - Main: Find/Install Python → Get-AppSource → Copy-AppFiles to `$env:LOCALAPPDATA\JobFinder` → `python -m venv .venv` if `.venv\Scripts\python.exe` is missing or fails `--version` → `pip install -r requirements-letters.txt` → Desktop and Start menu `.lnk` via `WScript.Shell` (target `.venv\Scripts\pythonw.exe`, args `open_dashboard.pyw`, workdir app folder, icon `assets\dashboard.ico`) → start the shortcut target. Each step prints one line; any error prints one sentence plus "Log: <path>" and exits 1.

- [ ] **Step 1: Failing test** `test_install.py` (Windows only, skips elsewhere): build a temp "existing install" with `tracker.csv`, `my_config.json`, `my_facts.md`, `kits/a.md`, `dashboard.py` (old content); a temp "source" with a new `dashboard.py` and `README.md`; run `powershell -NoProfile -Command ". '<repo>\install.ps1'; Copy-AppFiles -From '<src>' -To '<dst>'"`; assert every data file is byte-identical, `dashboard.py` is new, `README.md` exists.
- [ ] **Step 2: Run** `python test_install.py` — FAIL (no install.ps1).
- [ ] **Step 3: Implement** `install.cmd` and `install.ps1` as specified.
- [ ] **Step 4: Run** `python test_install.py` — pass. Then a full run on this PC against a scratch target by setting `$env:JOBFINDER_DIR` (install.ps1 uses it instead of `%LOCALAPPDATA%\JobFinder` when set, for testing) to a scratchpad folder: the dashboard opens on `/setup/1`. Delete the scratch shortcut afterwards.
- [ ] **Step 5: Commit** `git commit -m "install.cmd: per-user install that never touches your data"`

### Task 9: README and release

**Files:** Modify: `README.md`; Create: `assets/smartscreen.png` (screenshot of the "Windows protected your PC" → More info → Run anyway screen, taken when running the scratch install in Task 8)

- [ ] **Step 1:** Add "Install on Windows" right under the screenshots: 1. Download `install.cmd` from the latest Release. 2. Double-click; on the blue warning click "More info" then "Run anyway" (screenshot). 3. Wait about a minute; the setup page opens in your browser. Re-run `install.cmd` any time to update; your jobs and settings are kept. Keep the developer quick start below it.
- [ ] **Step 2:** Run all five test files locally; push; confirm the GitHub Actions run is green.
- [ ] **Step 3: Ask Greg**, then `gh release create v1.0.0 install.cmd --title "v1.0.0" --notes "<3 lines>"` and confirm the release page lists `install.cmd`.
- [ ] **Step 4: Commit** `git commit -m "README: Windows install"` (before the release step).
