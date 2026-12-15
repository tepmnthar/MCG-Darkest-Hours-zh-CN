@echo off
setlocal
pushd "%~dp0" || exit /b 1
where py >nul 2>&1
if errorlevel 1 (
    python -X utf8 build.py
) else (
    py -3 -X utf8 build.py
)
set "result=%errorlevel%"
popd
if not "%result%"=="0" (
    echo Packaging failed. Check the message above and Python 3.10+.
    pause
)
exit /b %result%
