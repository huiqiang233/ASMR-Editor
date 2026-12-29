@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run setup.bat first.
  pause
  exit /b 1
)
echo This optional step installs NVIDIA CUDA 12.8 and cuDNN 9.8 runtime wheels ONLY
echo into this tool's .venv. No global CUDA or system PATH changes.
echo This may download roughly 1 GB or more; already downloaded Whisper models remain.
choice /C YN /M "Install these optional NVIDIA runtime libraries"
if errorlevel 2 exit /b 0
".venv\Scripts\python.exe" -m pip install --only-binary=:all: nvidia-cublas-cu12==12.8.4.1 nvidia-cuda-runtime-cu12==12.8.90 nvidia-cudnn-cu12==9.8.0.87
if errorlevel 1 (
  echo Runtime installation failed. Check the message above.
  pause
  exit /b 1
)
echo Installation complete. Restart ASMR Editor and run gpu-check.bat to verify.
pause
