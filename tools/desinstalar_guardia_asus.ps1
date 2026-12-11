#Requires -RunAsAdministrator
# Quita el ayudante que oculta el aviso de ASUS. El aviso de ASUS vuelve a salir como antes.

$taskName = "mi-notch - ocultar aviso de ASUS"
Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" |
    Where-Object { $_.CommandLine -like "*asus_osd_guard.ps1*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
# El ayudante dejó la ventana del aviso con una región vacía (invisible). Devolverle su región normal;
# si no se puede, reiniciar AsusOSD para que la vuelva a crear.
Add-Type -Namespace MiNotch -Name Restore -MemberDefinition @'
[DllImport("user32.dll", CharSet = CharSet.Unicode)]
public static extern IntPtr FindWindowW(string className, string title);
[DllImport("user32.dll")]
public static extern int SetWindowRgn(IntPtr hWnd, IntPtr hRgn, bool redraw);
'@
$hwnd = [MiNotch.Restore]::FindWindowW("CNewOsd", [NullString]::Value)
if ($hwnd -ne [IntPtr]::Zero) {
    if ([MiNotch.Restore]::SetWindowRgn($hwnd, [IntPtr]::Zero, $true) -eq 0) {
        $osd = Get-Process -Name "AsusOSD" -ErrorAction SilentlyContinue
        if ($osd) {
            $exe = $osd.Path
            $osd | Stop-Process -Force
            Start-Sleep -Milliseconds 800
            if ($exe) { Start-Process $exe }
        }
    }
}

$dest = Join-Path $env:ProgramFiles "mi-notch"
Remove-Item -Path (Join-Path $dest "asus_osd_guard.ps1") -Force -ErrorAction SilentlyContinue
if ((Test-Path $dest) -and -not (Get-ChildItem $dest)) { Remove-Item $dest -Force }
Write-Host "Ayudante quitado."
