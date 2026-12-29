@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
rem Query only installed Python interpreter paths. Do not install a runtime.
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=0"
set "PYLAUNCHER_ALLOW_INSTALL="
set "PYLAUNCHER_ALWAYS_INSTALL="
set "SELECTED_EXE="
if not exist ".venv\Scripts\python.exe" goto discover
".venv\Scripts\python.exe" check_runtime.py
if errorlevel 1 goto invalidvenv
goto install

:discover
rem Optional manual override: setup.bat "C:\Path With Spaces\python.exe"
if "%~1"=="" goto autodiscover
set "CANDIDATE=%~1"
call :check_candidate
if not defined SELECTED_EXE goto noruntime
goto create

:autodiscover
rem Prefer 3.13, then 3.12, then 3.11. Try real PATH executables first.
rem py/pymanager are used only for listing; never use runtime tags to launch.
for %%N in (13 12 11) do (
  if not defined SELECTED_EXE call :try_path %%N
  if not defined SELECTED_EXE call :try_inventory py %%N
  if not defined SELECTED_EXE call :try_inventory pymanager %%N
)
if not defined SELECTED_EXE goto noruntime

:create
echo Detected interpreter: "%SELECTED_EXE%"
"%SELECTED_EXE%" check_runtime.py
if errorlevel 1 goto noruntime
"%SELECTED_EXE%" -m venv .venv
if errorlevel 1 goto failedvenv
if not exist ".venv\Scripts\python.exe" goto failedvenv
".venv\Scripts\python.exe" check_runtime.py
if errorlevel 1 goto invalidvenv

:install
".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements.txt
if errorlevel 1 goto failedinstall
".venv\Scripts\python.exe" -c "import tkinter, numpy, av, ctranslate2, onnxruntime, faster_whisper; print('Dependency imports OK.')"
if errorlevel 1 goto failedimport
echo Setup complete. Run start.bat. FFmpeg is also required.
pause
exit /b 0

:try_path
for /f "delims=" %%P in ('where.exe python.exe 2^>nul') do (
  if not defined SELECTED_EXE (
    set "CANDIDATE=%%P"
    call :check_candidate %~1
  )
)
exit /b 0

:try_inventory
where.exe %~1 >nul 2>&1
if errorlevel 1 exit /b 0
rem Typical legacy/new output:
rem  -V:3.13 * C:\Program Files\Python313\python.exe
rem  -3.12-64   C:\Python312\python.exe
rem Keep everything after the first token (the tag), including path spaces.
for /f "tokens=1,*" %%A in ('%~1 -0p 2^>nul') do (
  if not defined SELECTED_EXE (
    set "CANDIDATE=%%B"
    call :clean_inventory %~2
  )
)
exit /b 0

:clean_inventory
if not defined CANDIDATE exit /b 0
rem Optional default marker, optional leading blanks and optional quotes.
set "CANDIDATE=%CANDIDATE:"=%"
if "%CANDIDATE:~0,1%"=="*" set "CANDIDATE=%CANDIDATE:~1%"
for /f "tokens=*" %%P in ("%CANDIDATE%") do set "CANDIDATE=%%P"
call :check_candidate %~1
exit /b 0

:check_candidate
if defined SELECTED_EXE exit /b 0
if not defined CANDIDATE exit /b 0
if /i not "%CANDIDATE:~-4%"==".exe" exit /b 0
if not exist "%CANDIDATE%" exit /b 0
rem Do not execute Microsoft Store stubs. Actual runtimes are listed by py.
if /i not "%CANDIDATE:WindowsApps=%"=="%CANDIDATE%" exit /b 0
"%CANDIDATE%" check_runtime.py %~1 >nul 2>&1
if not errorlevel 1 set "SELECTED_EXE=%CANDIDATE%"
exit /b 0

:noruntime
echo No supported installed Python path found. Requires regular CPython 3.13, 3.12 or 3.11 x64.
echo Get your installed path with: python -c "import sys; print(sys.executable)"
echo Or list installed paths: py -0p
echo Then run: setup.bat "C:\Full Path\python.exe"
echo No Python runtime has been installed by this script.
pause
exit /b 1

:failedvenv
echo Could not create the local virtual environment. Check the displayed Python path, folder permissions and free space.
pause
exit /b 1

:invalidvenv
echo Existing .venv is broken or incompatible. Rename only this tool's .venv and rerun setup.bat.
echo Original media and model caches do not need to be removed.
pause
exit /b 1

:failedinstall
echo Dependency setup failed. Check the error above, your network and retry.
pause
exit /b 1

:failedimport
echo Installed dependency or Tk import failed. Check the error above.
pause
exit /b 1
