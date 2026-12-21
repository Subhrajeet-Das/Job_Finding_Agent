@echo off
setlocal
cd /d "%~dp0"
echo ============================================================
echo Job Finding Agent - Windows setup
echo ============================================================
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_windows.ps1"
set "SETUP_EXIT=%ERRORLEVEL%"
if not "%SETUP_EXIT%"=="0" pause
exit /b %SETUP_EXIT%
