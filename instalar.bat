@echo off
rem Doble clic para instalar mi-notch (ejecuta instalar.ps1 sin cambiar la política de PowerShell).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar.ps1"
pause
