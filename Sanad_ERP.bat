@echo off
start /min "" "%~dp0run_server.bat"
timeout /t 3 >nul
start msedge --app=http://localhost:8501
