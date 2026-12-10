@echo off
rem Job finder installer: double-click. Uses install.ps1 next to this file, or downloads it from GitHub.
set "PS=powershell -NoProfile -ExecutionPolicy Bypass"
if exist "%~dp0install.ps1" (
  %PS% -File "%~dp0install.ps1"
) else (
  %PS% -Command "[Net.ServicePointManager]::SecurityProtocol = 'Tls12'; $f = Join-Path $env:TEMP 'jobfinder-install.ps1'; Invoke-WebRequest 'https://raw.githubusercontent.com/gregman2121/job-finder/main/install.ps1' -OutFile $f -UseBasicParsing; & $f; exit $LASTEXITCODE"
)
if errorlevel 1 pause
