# Instala mi-notch para el usuario actual (sin permisos de administrador).
#
#   1. Busca Python 3.11 o superior.
#   2. Crea .venv e instala las dependencias (requirements.txt).
#   3. Si el Modo de programador está activado, registra el paquete local (para leer los avisos de
#      Windows). Si no, mi-notch funciona igual, pero sin los avisos de otras apps.
#   4. Crea el acceso directo "mi-notch" en el escritorio y abre la app.
#
# Uso: doble clic en instalar.bat, o en PowerShell:
#   powershell -ExecutionPolicy Bypass -File instalar.ps1
# Volver a ejecutarlo es seguro (actualiza lo necesario). Para quitarlo: desinstalar.ps1.

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
Set-Location $root

function Paso($texto) { Write-Host "`n==> $texto" -ForegroundColor Cyan }

# ---- 1. Python
Paso "Buscando Python 3.11 o superior"
$python = $null
foreach ($cand in @(@("py", "-3"), @("python"), @("python3"))) {
    try {
        $exe = $cand[0]; $args0 = @($cand | Select-Object -Skip 1)
        $ver = & $exe @args0 -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($LASTEXITCODE -eq 0 -and $ver) {
            $maj, $min = $ver.Trim().Split(".")
            if ([int]$maj -eq 3 -and [int]$min -ge 11) { $python = $cand; break }
        }
    } catch { }
}
if (-not $python) {
    Write-Host "No se encontró Python 3.11+. Instálalo desde https://www.python.org/downloads/ (marca 'Add python.exe to PATH')" -ForegroundColor Yellow
    Write-Host "o con:  winget install Python.Python.3.13" -ForegroundColor Yellow
    exit 1
}
Write-Host "Python $ver"

# ---- 2. Entorno y dependencias
$venvPy = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    Paso "Creando el entorno .venv"
    $exe = $python[0]; $args0 = @($python | Select-Object -Skip 1)
    & $exe @args0 -m venv (Join-Path $root ".venv")
    if ($LASTEXITCODE -ne 0) { throw "No se pudo crear .venv" }
}
Paso "Instalando dependencias (puede tardar unos minutos la primera vez)"
& $venvPy -m pip install --disable-pip-version-check -q --upgrade pip
& $venvPy -m pip install --disable-pip-version-check -q -r (Join-Path $root "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "Falló la instalación de dependencias" }

# ---- 3. Paquete local (avisos de Windows)
$dev = 0
try {
    $dev = (Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\AppModelUnlock" -ErrorAction Stop).AllowDevelopmentWithoutDevLicense
} catch { }
if ($dev -eq 1) {
    Paso "Registrando el paquete local (para leer los avisos de Windows)"
    & $venvPy -W ignore (Join-Path $root "tools\make_runtime.py") | Out-Null
    $estado = & $venvPy -W ignore (Join-Path $root "tools\make_manifest.py")
    $registrado = Get-AppxPackage -Name "MiNotch.Local" -ErrorAction SilentlyContinue
    $verManifiesto = ([xml](Get-Content (Join-Path $root "AppxManifest.xml") -Raw)).Package.Identity.Version
    if ($estado -eq "cambiado" -or -not $registrado -or $registrado.InstallLocation -ne $root -or "$($registrado.Version)" -ne $verManifiesto) {
        if ($registrado -and $registrado.InstallLocation -ne $root) {
            # Registrado desde otra carpeta: quitar el anterior antes de registrar este.
            $registrado | Remove-AppxPackage
        }
        Add-AppxPackage -Register (Join-Path $root "AppxManifest.xml")
    }
    Write-Host "Paquete registrado. Al abrir, acepta el permiso de notificaciones."
} else {
    Write-Host "`nModo de programador desactivado: mi-notch funcionará, pero sin los avisos de otras apps." -ForegroundColor Yellow
    Write-Host "Para tenerlos: Configuración > Sistema > Avanzado > Para programadores > Modo de programador," -ForegroundColor Yellow
    Write-Host "y vuelve a ejecutar este instalador." -ForegroundColor Yellow
}

# ---- 4. Acceso directo y arranque
Paso "Creando el acceso directo del escritorio"
& $venvPy -W ignore (Join-Path $root "tools\make_shortcut.py") 2>$null

if (Get-Process -Name "AsusOSD" -ErrorAction SilentlyContinue) {
    Write-Host "`nEquipo ASUS: si quieres ocultar el aviso propio de ASUS (Bloq Num, brillo), ejecuta como administrador:" -ForegroundColor Yellow
    Write-Host "  powershell -ExecutionPolicy Bypass -File `"$root\tools\instalar_guardia_asus.ps1`"" -ForegroundColor Yellow
}

Paso "Abriendo mi-notch"
& (Join-Path $root ".venv\Scripts\pythonw.exe") (Join-Path $root "abrir-mi-notch.pyw")
Write-Host "`nListo. mi-notch está en la parte superior de la pantalla. Ajustes: clic derecho en el icono de la bandeja." -ForegroundColor Green
