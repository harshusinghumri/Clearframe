@echo off
setlocal
cd /d "%~dp0"
title Clearframe
where python.exe >nul 2>nul || goto missing
where ffmpeg.exe >nul 2>nul || goto missing
where ffprobe.exe >nul 2>nul || goto missing
python -B app.py
if errorlevel 1 pause
exit /b
:missing
echo Clearframe requires Python, FFmpeg and FFprobe. See README.txt.
pause
