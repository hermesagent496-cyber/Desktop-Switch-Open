# Build the Desktop Switch MSIX package from the current repo code.
# Local test identity comes from packaging\AppxManifest.xml; for a real
# Store submission the Identity/Publisher are replaced by Partner Center.
# Requires: Python 3.11, PyInstaller, Pillow, winsdk, Windows SDK (makeappx).
# Optional: -SignThumbprint signs the .msix for local sideload testing.
param(
    [string]$Python = '',
    [string]$OutRoot = '.\build\store-package',
    [string]$SignThumbprint = ''
)
$ErrorActionPreference = 'Stop'
$Repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $Repo
if (-not $Python -or -not (Test-Path $Python)) { $Python = (Get-Command python -ErrorAction Stop).Source }

# winsdk is imported lazily by core.py only in packaged mode; it must be
# bundled. If it is not installed globally, install into a local target.
& $Python -c "import winsdk" 2>$null
if ($LASTEXITCODE -ne 0) {
    $target = Join-Path $Repo 'build\winsdk-target'
    & $Python -m pip install --target $target winsdk
    $env:PYTHONPATH = $target
    Write-Host "winsdk installed into $target"
}

$sdk = Get-ChildItem 'C:\Program Files (x86)\Windows Kits\10\bin' -Directory |
    Sort-Object Name -Descending |
    Where-Object { Test-Path (Join-Path $_.FullName 'x64\makeappx.exe') } |
    Select-Object -First 1
if (-not $sdk) { throw 'Windows SDK makeappx.exe not found' }
$makeappx = Join-Path $sdk.FullName 'x64\makeappx.exe'
$signtool = Join-Path $sdk.FullName 'x64\signtool.exe'
Write-Host "SDK: $($sdk.Name)"

$dist = Join-Path $OutRoot 'dist'
$distWd = Join-Path $OutRoot 'dist-wd'
$pkg = Join-Path $OutRoot 'pkg'
foreach ($d in @($dist, $distWd, $pkg)) { New-Item -ItemType Directory -Force $d | Out-Null }

& $Python -m PyInstaller --noconfirm --onedir --windowed --name 'Desktop Switch' `
    --collect-submodules PIL --collect-submodules winsdk `
    --distpath $dist --workpath (Join-Path $OutRoot 'work') desktopswitch.pyw
if ($LASTEXITCODE -ne 0) { throw 'main PyInstaller build failed' }

& $Python -m PyInstaller --noconfirm --onefile --windowed --name watchdog `
    --collect-submodules winsdk `
    --distpath $distWd --workpath (Join-Path $OutRoot 'work-wd') watchdog.py
if ($LASTEXITCODE -ne 0) { throw 'watchdog PyInstaller build failed' }

Copy-Item (Join-Path $dist 'Desktop Switch\*') $pkg -Recurse -Force
Copy-Item (Join-Path $distWd 'watchdog.exe') $pkg -Force
Copy-Item '.\icons' $pkg -Recurse -Force
& $Python '.\scripts\make_assets.py' (Join-Path $pkg 'Assets')
Copy-Item '.\packaging\AppxManifest.xml' $pkg -Force

# Version in the manifest must match core.APP_VERSION (x.y.0.0).
$msix = Join-Path $OutRoot 'DesktopSwitch.msix'
& $makeappx pack /d $pkg /p $msix /o
if ($LASTEXITCODE -ne 0) { throw 'makeappx pack failed' }

if ($SignThumbprint) {
    & $signtool sign /fd SHA256 /sha1 $SignThumbprint $msix
    if ($LASTEXITCODE -ne 0) { throw 'signtool failed' }
    Write-Host "Signed: $msix (test sideload only; Store re-signs)"
} else {
    Write-Host "Unsigned: $msix (Store re-signs on submission)"
}
Write-Host "Done: $msix"
