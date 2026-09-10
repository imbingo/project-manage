@echo off
setlocal
cd /d "%~dp0"
rem Application assets include assets\project_manage.ico; build_setup.ps1 supplies --icon.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_setup.ps1" %*
if errorlevel 1 pause
