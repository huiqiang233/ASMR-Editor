@echo off
cd /d "%~dp0"
runtime\python.exe -I -u portable_check.py
pause
