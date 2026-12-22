@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
python gerar.py --abrir
if errorlevel 1 pause
