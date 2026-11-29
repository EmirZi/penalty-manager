@echo off
chcp 65001 >nul
net session >nul 2>&1 || (powershell -Command "Start-Process '%~f0' -Verb RunAs" & exit /b)
cd /d "%~dp0"
if not exist venv\Scripts\pythonw.exe (echo Сначала один раз запустите start.bat & pause & exit /b 1)
schtasks /create /tn "PenaltyManager" /tr "\"%~dp0venv\Scripts\pythonw.exe\" \"%~dp0app.py\"" /sc onstart /ru SYSTEM /rl highest /f
schtasks /run /tn "PenaltyManager"
echo Готово: сайт запущен без окна и будет стартовать вместе с Windows.
pause
