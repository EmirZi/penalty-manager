@echo off
chcp 65001 >nul
net session >nul 2>&1 || (powershell -Command "Start-Process '%~f0' -Verb RunAs" & exit /b)
set PORT=5000
if exist "%~dp0.env" for /f "tokens=2 delims==" %%a in ('findstr /b "PORT=" "%~dp0.env"') do set PORT=%%a
netsh advfirewall firewall delete rule name="Penalty Manager" >nul 2>&1
netsh advfirewall firewall add rule name="Penalty Manager" dir=in action=allow protocol=TCP localport=%PORT% profile=any
echo Порт %PORT% открыт для входящих подключений.
pause
