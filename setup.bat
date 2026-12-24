@echo off
rem One-time setup on Windows: virtual environment, libraries, German voice, "gtutor" command.
cd /d "%~dp0"
set PY=python
where py >nul 2>nul && set PY=py -3
%PY% -c "import sys; sys.exit(sys.version_info < (3, 10))" || (
    echo Python 3.10 or newer is needed. Install it with: winget install Python.Python.3.12
    goto :error
)
%PY% -c "import sys; sys.exit(sys.maxsize <= 2**32)" || (
    echo This is a 32-bit Python. The app needs the 64-bit one. Install it with: winget install Python.Python.3.12
    goto :error
)
if not exist .venv\Scripts\python.exe (
    %PY% -m venv .venv || goto :error
)
.venv\Scripts\python -m pip install --upgrade pip || goto :error
.venv\Scripts\python -m pip install --require-hashes -r requirements.lock || .venv\Scripts\python -m pip install -r requirements.txt || goto :error
rem The voices and the speech checker can be downloaded later (gtutor update): the app works without them.
.venv\Scripts\python tools\download_voice.py || echo Couldn't download the German voice now: run "gtutor update" later.
.venv\Scripts\python tools\download_voice.py zh_CN-huayan-medium || echo Couldn't download the Chinese voice now: run "gtutor update" later.
.venv\Scripts\python tools\download_speech_model.py || echo Couldn't download the speech checker now: run "gtutor update" later.

rem Put bin\ on the user PATH so "gtutor" starts the app from any terminal.
rem Read and write the raw registry value, so entries like %%USERPROFILE%%\... stay unexpanded.
powershell -NoProfile -ExecutionPolicy Bypass -Command "$bin = (Resolve-Path 'bin').Path; $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment', $true); $p = [string]$key.GetValue('Path', '', 'DoNotExpandEnvironmentNames'); if (($p -split ';') -contains $bin) { Write-Host 'gtutor is already on your PATH.' } else { $new = if ($p) { $p.TrimEnd(';') + ';' + $bin } else { $bin }; $key.SetValue('Path', $new, 'ExpandString'); [Environment]::SetEnvironmentVariable('GTUTOR_SETUP', '1', 'User'); [Environment]::SetEnvironmentVariable('GTUTOR_SETUP', $null, 'User'); Write-Host 'Added gtutor to your PATH.' }" || goto :error

echo.
echo Setup finished. Open a NEW terminal and type: gtutor
echo (or double-click run.bat)
exit /b 0

:error
echo Setup failed - see the messages above.
exit /b 1
