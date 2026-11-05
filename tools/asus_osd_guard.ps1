# Ayudante de mi-notch: saca de la pantalla el aviso de ASUS (ventana "CNewOsd" de AsusOSD.exe).
#
# Por qué existe: AsusOSD.exe corre como administrador y Windows (UIPI) no deja que mi-notch, que corre
# como usuario normal, oculte o mueva sus ventanas. Este script tan pequeño es lo único que corre con
# permisos de administrador; no lee teclado, no usa red y no toca ninguna otra ventana.
#
# Se instala con tools\instalar_guardia_asus.ps1 en "C:\Program Files\mi-notch" (carpeta que solo un
# administrador puede modificar) y arranca al iniciar sesión mediante una tarea programada.

Add-Type -Namespace MiNotch -Name Win -MemberDefinition @'
[DllImport("user32.dll", CharSet = CharSet.Unicode)]
public static extern IntPtr FindWindowW(string className, string title);
[DllImport("user32.dll")]
public static extern bool IsWindowVisible(IntPtr hWnd);
[DllImport("user32.dll")]
public static extern bool ShowWindow(IntPtr hWnd, int cmd);
[DllImport("user32.dll")]
public static extern bool SetWindowPos(IntPtr hWnd, IntPtr after, int x, int y, int cx, int cy, uint flags);
[DllImport("user32.dll")]
public static extern int SetWindowRgn(IntPtr hWnd, IntPtr hRgn, bool redraw);
[DllImport("user32.dll")]
public static extern int GetWindowRgn(IntPtr hWnd, IntPtr hRgn);
[DllImport("gdi32.dll")]
public static extern IntPtr CreateRectRgn(int l, int t, int r, int b);
'@

$hwnd = [IntPtr]::Zero
$foundAt = [DateTime]::MinValue
$probe = [MiNotch.Win]::CreateRectRgn(0, 0, 0, 0)  # solo para leer la región actual de la ventana
while ($true) {
    # Volver a buscar la ventana cada 5 s por si AsusOSD se reinicia.
    if ($hwnd -eq [IntPtr]::Zero -or ((Get-Date) - $foundAt).TotalSeconds -gt 5) {
        # [NullString]::Value y no $null: PowerShell convierte $null en "" y FindWindowW buscaría
        # una ventana SIN título (la de ASUS tiene título) y nunca la encontraría.
        $hwnd = [MiNotch.Win]::FindWindowW("CNewOsd", [NullString]::Value)
        $foundAt = Get-Date
    }
    # Región vacía: Windows no dibuja nada de la ventana aunque ASUS la vuelva a mostrar y a mover.
    # Así no llega a verse ni un instante (mover/ocultar solo actúa después de que aparece).
    # 1 = NULLREGION; si ASUS cambiara la región, se vuelve a vaciar.
    if ($hwnd -ne [IntPtr]::Zero -and [MiNotch.Win]::GetWindowRgn($hwnd, $probe) -ne 1) {
        [void][MiNotch.Win]::SetWindowRgn($hwnd, [MiNotch.Win]::CreateRectRgn(0, 0, 0, 0), $true)
    }
    if ($hwnd -ne [IntPtr]::Zero -and [MiNotch.Win]::IsWindowVisible($hwnd)) {
        # Fuera de la vista y oculta. 0x15 = SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE.
        [void][MiNotch.Win]::SetWindowPos($hwnd, [IntPtr]::Zero, -32000, -32000, 0, 0, 0x15)
        [void][MiNotch.Win]::ShowWindow($hwnd, 0)
    }
    Start-Sleep -Milliseconds 15
}
