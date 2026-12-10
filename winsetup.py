"""Windows side of the setup wizard: the user environment variable for the Gemini key and the daily
scheduled task. Kept apart from dashboard.py so it can be tested without Flask and swapped out in tests."""
import os


def set_user_env(name, value):
    """Save a user environment variable (HKCU\\Environment, like setx) and tell running programs it changed,
    so new windows and the daily task see it. Also set it for this running dashboard."""
    import ctypes
    import winreg  # Windows only
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
    result = ctypes.c_ulong()
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x1A, 0, "Environment", 2, 5000, ctypes.byref(result))
    os.environ[name] = value


class TaskError(Exception):
    """Task Scheduler refused or PowerShell failed; the message is one sentence for the setup page."""


def ps_quote(value):
    """A PowerShell single-quoted literal: nothing inside is expanded, a quote is doubled."""
    text = str(value)
    for q in "'\u2018\u2019\u201a\u201b":  # PowerShell treats the curly single quotes as quotes too
        text = text.replace(q, q + q)
    return "'" + text + "'"


UTF8_OUT = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "  # else a name like Muller-with-umlaut arrives garbled

LIST_TASKS = UTF8_OUT + """@(Get-ScheduledTask | Where-Object { $_.Actions.Arguments -match 'job_finder\\.py' } | ForEach-Object {
  $n = (Get-ScheduledTaskInfo -TaskName $_.TaskName -TaskPath $_.TaskPath).NextRunTime
  [pscustomobject]@{ Name = $_.TaskName; Path = $_.TaskPath; Args = $_.Actions[0].Arguments
    Dir = $_.Actions[0].WorkingDirectory; Time = $(if ("$($_.Triggers[0].StartBoundary)".Length -ge 16) { "$($_.Triggers[0].StartBoundary)".Substring(11, 5) } else { '' })
    Next = $(if ($n) { $n.ToString('yyyy-MM-dd HH:mm') } else { '' }) } }) | ConvertTo-Json"""


def powershell(script, run):
    import subprocess
    try:
        r = run(["powershell", "-NoProfile", "-NonInteractive", "-Command", UTF8_OUT + script],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        raise TaskError("Windows PowerShell didn't answer, so the daily run couldn't be checked.")
    if r.returncode:
        raise TaskError("Windows wouldn't set up the daily run (" + (r.stderr or "").strip()[:100] + ").")
    return r.stdout or ""


def same_dir(a, b):
    return os.path.normcase(os.path.normpath(str(a))) == os.path.normcase(os.path.normpath(str(b)))


def find_daily_task(app_dir, run=None):
    """The task that runs job_finder.py in app_dir, whatever it's called, or None. Never make a second one."""
    import json
    import subprocess
    out = powershell(LIST_TASKS, run or subprocess.run).strip()
    try:
        tasks = json.loads(out) if out else []
    except ValueError:
        raise TaskError("Windows gave an answer about the daily run that couldn't be read.")
    for t in tasks if isinstance(tasks, list) else [tasks]:  # PowerShell 5 turns a one-item array into an object
        if "job_finder.py" in (t.get("Args") or "") and same_dir(t.get("Dir") or "", app_dir):
            return {"name": t["Name"], "path": t["Path"], "next_run": t.get("Next", ""), "time": t.get("Time", "")}
    return None


def create_daily_task(app_dir, pythonw, at, run=None):
    """A per-user daily task at HH:MM that also runs at next logon if the PC was off. Returns find_daily_task()."""
    import subprocess
    run = run or subprocess.run
    powershell(
        f"$a = New-ScheduledTaskAction -Execute {ps_quote(pythonw)} -Argument '-X utf8 job_finder.py' "
        f"-WorkingDirectory {ps_quote(app_dir)}; $t = New-ScheduledTaskTrigger -Daily -At {ps_quote(at)}; "
        f"$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries; "
        f"Register-ScheduledTask -TaskName 'Job finder daily' -Action $a -Trigger $t -Settings $s | Out-Null", run)
    return find_daily_task(app_dir, run)


def set_task_time(task, at, run=None):
    """Move an existing task (yours keeps its name) to a new daily time."""
    import subprocess
    run = run or subprocess.run
    powershell(f"Set-ScheduledTask -TaskName {ps_quote(task['name'])} -TaskPath {ps_quote(task['path'])} "
               f"-Trigger (New-ScheduledTaskTrigger -Daily -At {ps_quote(at)}) | Out-Null", run)
    return {**task, "time": at}
