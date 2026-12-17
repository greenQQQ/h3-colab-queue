@echo off
rem Double-click: opens the Colab H3 status page (this computer only).
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
python dashboard.py
pause
