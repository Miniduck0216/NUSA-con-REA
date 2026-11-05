#Requires -RunAsAdministrator
# Quita el ayudante que oculta el aviso de ASUS. El aviso de ASUS vuelve a salir como antes.

$taskName = "mi-notch - ocultar aviso de ASUS"
Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" |
    Where-Object { $_.CommandLine -like "*asus_osd_guard.ps1*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
$dest = Join-Path $env:ProgramFiles "mi-notch"
Remove-Item -Path (Join-Path $dest "asus_osd_guard.ps1") -Force -ErrorAction SilentlyContinue
if ((Test-Path $dest) -and -not (Get-ChildItem $dest)) { Remove-Item $dest -Force }
Write-Host "Ayudante quitado."
