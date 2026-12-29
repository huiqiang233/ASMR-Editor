@echo off
cd /d "%~dp0"
runtime\python.exe -I -u install_dependencies.py %*
pause
