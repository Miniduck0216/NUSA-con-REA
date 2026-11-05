#Requires -RunAsAdministrator
# Instala el ayudante que oculta el aviso de ASUS (ver asus_osd_guard.ps1).
# Ejecutar en PowerShell abierto como administrador:
#   powershell -ExecutionPolicy Bypass -File "<ruta>\tools\instalar_guardia_asus.ps1"
# Quitar: tools\desinstalar_guardia_asus.ps1

$ErrorActionPreference = "Stop"
$taskName = "mi-notch - ocultar aviso de ASUS"
$dest = Join-Path $env:ProgramFiles "mi-notch"
$script = Join-Path $dest "asus_osd_guard.ps1"

# Parar la copia que ya esté en marcha: guarda el script viejo en memoria y, como la tarea no admite
# dos instancias, Start-ScheduledTask se rechazaría (0x800710E0) y seguiría corriendo la versión vieja.
Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" |
    Where-Object { $_.CommandLine -like "*asus_osd_guard.ps1*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

# Carpeta de Program Files: hereda permisos que solo dejan escribir a administradores.
New-Item -ItemType Directory -Force -Path $dest | Out-Null
Copy-Item -Path (Join-Path $PSScriptRoot "asus_osd_guard.ps1") -Destination $script -Force

$user = "$env:USERDOMAIN\$env:USERNAME"
$action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$script`""
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal `
    -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskName $taskName

Write-Host "Instalado: $script"
Write-Host "Tarea programada: '$taskName' (al iniciar sesión, con permisos de administrador). Ya está en marcha."
