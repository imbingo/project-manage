@echo off
setlocal
cd /d "%~dp0"
if exist "..\.venv\Scripts\python.exe" (
    "..\.venv\Scripts\python.exe" bootstrap.py %*
) else (
    where py >nul 2>nul
    if errorlevel 1 (
        python bootstrap.py %*
    ) else (
        py -3 bootstrap.py %*
    )
)
set RESULT=%ERRORLEVEL%
if not "%RESULT%"=="0" pause
exit /b %RESULT%
