@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" dashboard_server.py
) else (
  py -3 dashboard_server.py
)
pause
