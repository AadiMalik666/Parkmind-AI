@echo off
title ParkMind AI - localhost
cd /d "%~dp0"
echo Starting ParkMind AI on localhost ...
echo The exact address will be printed below - use that address in your browser.
py run_localhost.py
if errorlevel 1 python run_localhost.py
pause
