@echo off
rem Runs Sanad from the folder this file is in (no hard-coded paths).
cd /d "%~dp0"
set "PY=python"
if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
"%PY%" -m tools.pwa_setup
"%PY%" -m streamlit run app.py --server.headless=true
