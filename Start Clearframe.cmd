@echo off
setlocal
cd /d "%~dp0"
title Clearframe
where python.exe >nul 2>nul || goto missing
where ffmpeg.exe >nul 2>nul || echo Install FFmpeg to enable video cleanup.
where ffprobe.exe >nul 2>nul || echo Install FFprobe to enable video cleanup.
if not exist lama.onnx echo For image reconstruction, run python download_model.py once. See README.md.
python -B app.py
if errorlevel 1 pause
exit /b
:missing
echo Clearframe requires Python. See README.md for setup instructions.
pause
