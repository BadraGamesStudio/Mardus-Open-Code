@echo off
title Mardus Code - Dev
cd /d "%~dp0"
python mardus_code_app.py %*
if errorlevel 1 pause
