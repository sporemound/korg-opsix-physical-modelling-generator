@echo off
cd /d "%~dp0"
python opsix_pm_generator.py
if errorlevel 1 pause
