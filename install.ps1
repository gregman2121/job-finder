# Job finder installer for Windows. Run through install.cmd (double-click), not directly.
# Installs Python if needed, copies the app into %LOCALAPPDATA%\JobFinder (never touching your jobs, settings,
# facts or letters), sets up its packages, makes Desktop and Start menu shortcuts and opens the setup page.
# Running it again updates the app the same way.
# Test switches (environment variables): JOBFINDER_DIR = install folder, JOBFINDER_SOURCE = local source folder
# instead of downloading, JOBFINDER_SHORTCUT_DIR = one folder for the shortcut, JOBFINDER_NO_LAUNCH = 1 to not open it.

$Repo = 'gregman2121/job-finder'
$Log = Join-Path $env:TEMP 'jobfinder-install.log'

# Your data: never copied over, whatever the download contains. First path segment, or a top-level file pattern.
$DataFolders = @('my_config.json', 'my_facts.md', 'seen.json', 'jobs_cache.json', 'triage.json', 'claude_usage.json',
                 'kits', 'letters', 'reports', 'drafts', '.venv', '.git', '__pycache__')
$DataFilePatterns = @('tracker.csv*', '*.log', '*.tmp')

function Say([string]$Message) {
    Write-Host $Message
    Add-Content -LiteralPath $Log -Value $Message
}

function Test-DataPath([string]$Rel) {
    $parts = $Rel -split '[\\/]'
    if ($DataFolders -contains $parts[0]) { return $true }
    if ($parts.Count -eq 1) { foreach ($p in $DataFilePatterns) { if ($Rel -like $p) { return $true } } }
    return $false
}

function Copy-AppFiles {
    # Copy every app file from $From into $To, folders included. Skips data paths; never deletes anything.
    param([string]$From, [string]$To)
    # .NET keeps the base path exactly as given, so a short 8.3 path (C:\Users\RUNNER~1\...) can't skew $rel
    $base = New-Object IO.DirectoryInfo ([IO.Path]::GetFullPath($From).TrimEnd('\'))
    if (-not $base.Exists) { throw "The downloaded app folder is missing: $From" }
    New-Item -ItemType Directory -Force -Path $To | Out-Null
    $base.EnumerateFiles('*', [IO.SearchOption]::AllDirectories) | ForEach-Object {
        $rel = $_.FullName.Substring($base.FullName.Length + 1)
        if (-not (Test-DataPath $rel)) {
            $target = Join-Path $To $rel
            New-Item -ItemType Directory -Force -Path (Split-Path $target) | Out-Null
            Copy-Item -LiteralPath $_.FullName -Destination $target -Force
        }
    }
}

function Find-Python {
    # A Python 3.9 or newer: the py launcher first, then python on PATH. Skips the Microsoft Store stub in
    # WindowsApps, and judges by exit code: in PS 5.1 a native program's stderr would otherwise stop the script.
    $ErrorActionPreference = 'Continue'
    foreach ($cmd in @(@('py', '-3'), @('python'))) {
        $found = Get-Command $cmd[0] -CommandType Application -ErrorAction SilentlyContinue |
            Where-Object { $_.Source -notmatch '\\WindowsApps\\' } | Select-Object -First 1
        if ($found) {
            $rest = @($cmd | Select-Object -Skip 1)
            $exe = & $found.Source @rest -c "import sys; print(sys.executable if sys.version_info >= (3, 9) else '')" 2>$null
            if ($LASTEXITCODE -eq 0 -and $exe) { return ([string]$exe).Trim() }
        }
    }
    return $null
}

function Test-Venv([string]$VenvPy) {
    $ErrorActionPreference = 'Continue'  # a broken venv prints to stderr; that must mean "repair", not "stop"
    if (-not (Test-Path -LiteralPath $VenvPy)) { return $false }
    & $VenvPy --version *> $null
    return ($LASTEXITCODE -eq 0)
}

function Install-Python {
    $winget = Get-Command winget -ErrorAction SilentlyContinue
    if (-not $winget) {
        Start-Process 'https://www.python.org/downloads/windows/'
        throw 'Python is needed and this PC has no winget to install it. Install Python from the page that just opened, then run install.cmd again.'
    }
    Say 'Installing Python 3.13 (a minute or two)...'
    & $winget.Source install -e --id Python.Python.3.13 --scope user --accept-source-agreements --accept-package-agreements
    if ($LASTEXITCODE -ne 0) { throw "winget couldn't install Python (code $LASTEXITCODE). Install it from python.org, then run install.cmd again." }
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
}

function Get-AppSource {
    # The latest release, or the main branch if there is no release yet. Returns the unpacked folder.
    if ($env:JOBFINDER_SOURCE) { return $env:JOBFINDER_SOURCE }
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    try {
        $tag = (Invoke-RestMethod "https://api.github.com/repos/$Repo/releases/latest" -UseBasicParsing).tag_name
        $url = "https://github.com/$Repo/archive/refs/tags/$tag.zip"
    } catch {
        $url = "https://github.com/$Repo/archive/refs/heads/main.zip"
    }
    $tmp = Join-Path $env:TEMP ('jobfinder-' + [guid]::NewGuid())
    New-Item -ItemType Directory -Path $tmp | Out-Null
    $zip = Join-Path $tmp 'app.zip'
    Say "Downloading $url"
    Invoke-WebRequest $url -OutFile $zip -UseBasicParsing
    Expand-Archive -LiteralPath $zip -DestinationPath (Join-Path $tmp 'x')
    return (Get-ChildItem -LiteralPath (Join-Path $tmp 'x') -Directory | Select-Object -First 1).FullName
}

function New-Shortcut([string]$Folder, [string]$AppDir, [string]$Pythonw) {
    New-Item -ItemType Directory -Force -Path $Folder | Out-Null
    $link = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $Folder 'Job finder.lnk'))
    $link.TargetPath = $Pythonw
    $link.Arguments = '"' + (Join-Path $AppDir 'open_dashboard.pyw') + '"'
    $link.WorkingDirectory = $AppDir
    $link.IconLocation = Join-Path $AppDir 'assets\dashboard.ico'
    $link.Save()
}

function Install-JobFinder {
    $AppDir = if ($env:JOBFINDER_DIR) { $env:JOBFINDER_DIR } else { Join-Path $env:LOCALAPPDATA 'JobFinder' }
    Say "Job finder installer. Log: $Log"

    $python = Find-Python
    if (-not $python) { Install-Python; $python = Find-Python }
    if (-not $python) { throw 'Python installed, but this window cannot see it yet. Close this window and run install.cmd again.' }
    Say "Python: $python"

    $source = Get-AppSource
    Say "Copying the app to $AppDir (your jobs and settings are kept)..."
    Copy-AppFiles -From $source -To $AppDir

    $venvPy = Join-Path $AppDir '.venv\Scripts\python.exe'
    if (-not (Test-Venv $venvPy)) {
        Say 'Setting up the app''s own Python...'
        & $python -m venv --clear (Join-Path $AppDir '.venv')
        if ($LASTEXITCODE -ne 0) { throw 'Could not set up the app''s Python folder.' }
    }
    Say 'Installing packages...'
    & $venvPy -m pip install --disable-pip-version-check -q -r (Join-Path $AppDir 'requirements-letters.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Could not install the packages. Check your internet connection and run install.cmd again.' }

    $pythonw = Join-Path $AppDir '.venv\Scripts\pythonw.exe'
    $folders = if ($env:JOBFINDER_SHORTCUT_DIR) { @($env:JOBFINDER_SHORTCUT_DIR) } else {
        @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')) }
    foreach ($f in $folders) { New-Shortcut $f $AppDir $pythonw }
    Say 'Made the "Job finder" shortcut on your Desktop and in the Start menu.'

    if ($env:JOBFINDER_NO_LAUNCH -ne '1') {
        Start-Process -FilePath $pythonw -ArgumentList ('"' + (Join-Path $AppDir 'open_dashboard.pyw') + '"') -WorkingDirectory $AppDir
        Say 'Done. The setup page is opening in your browser.'
    } else {
        Say 'Done.'
    }
}

if ($MyInvocation.InvocationName -ne '.') {  # dot-sourced by the tests: define the functions only
    $ErrorActionPreference = 'Stop'
    try {
        Install-JobFinder
    } catch {
        Say ''
        Say ('Something went wrong: ' + $_.Exception.Message)
        Say "Details are in $Log. Send that file to whoever gave you this installer."
        exit 1
    }
}
