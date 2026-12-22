@echo off
setlocal
pushd "%~dp0" || exit /b 1
where py >nul 2>&1
if errorlevel 1 (
    python -I install.py --open
) else (
    py -3 -I install.py --open
)
set "rc=%errorlevel%"
if not "%rc%"=="0" echo Setup failed. Check that Python 3.10+ and pip are available.
popd
pause
exit /b %rc%
