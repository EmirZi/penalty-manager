@echo off
chcp 65001 >nul
schtasks /end /tn "PenaltyManager" >nul 2>&1
taskkill /f /im pythonw.exe >nul 2>&1
echo Сайт остановлен.
pause
