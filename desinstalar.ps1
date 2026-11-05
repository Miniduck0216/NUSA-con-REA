# Quita mi-notch del usuario actual: cierra la app, quita el paquete local, el acceso directo
# y el inicio con Windows. No borra esta carpeta ni tus datos (%LOCALAPPDATA%\mi-notch).
# Uso: powershell -ExecutionPolicy Bypass -File desinstalar.ps1

$root = $PSScriptRoot
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*$root*main.py*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Get-AppxPackage -Name "MiNotch.Local" -ErrorAction SilentlyContinue | Remove-AppxPackage
$desktop = [Environment]::GetFolderPath("Desktop")
Remove-Item (Join-Path $desktop "mi-notch.lnk") -ErrorAction SilentlyContinue
Remove-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "MiNotch" -ErrorAction SilentlyContinue
Write-Host "mi-notch quitado. Puedes borrar esta carpeta. Tus datos siguen en $env:LOCALAPPDATA\mi-notch (bórrala si no los quieres)."
Write-Host "Si instalaste el ayudante de ASUS, quítalo como administrador con tools\desinstalar_guardia_asus.ps1."
