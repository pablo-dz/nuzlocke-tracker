@echo off
setlocal
rem Open from Explorer; use the installed Python launcher if available.
pushd "%~dp0" || exit /b 1
if exist .venv\Scripts\python.exe goto existing
where py >nul 2>&1
if errorlevel 1 goto fallback
py -3 scripts\launch_tracker.py
set "result=%errorlevel%"
goto finished
:existing
.venv\Scripts\python.exe scripts\launch_tracker.py
set "result=%errorlevel%"
goto finished
:fallback
where python >nul 2>&1
if errorlevel 1 goto missing
python scripts\launch_tracker.py
set "result=%errorlevel%"
goto finished
:missing
echo Python 3.11 or newer is required. See README.md.
set "result=1"
:finished
popd
if not "%result%"=="0" pause
exit /b %result%
