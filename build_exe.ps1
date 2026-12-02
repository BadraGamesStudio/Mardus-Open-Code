# Build MardusCode.exe (single-file Windows app)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host ""
Write-Host "  Mardus Code - building MardusCode.exe" -ForegroundColor Cyan
Write-Host ""

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Python 3 is not installed or not on PATH. Install it from https://www.python.org/downloads/"
}

Write-Host "[1/3] Checking PyInstaller..." -ForegroundColor Yellow
python -m pip install --upgrade --quiet pyinstaller
python -c "import PyInstaller; print('      PyInstaller', PyInstaller.__version__)"

Write-Host "[2/3] Cleaning previous build..." -ForegroundColor Yellow
function Remove-PathWithRetry($target, $recurse) {
    for ($i = 0; $i -lt 10; $i++) {
        if (-not (Test-Path $target)) { return }
        try {
            if ($recurse) { Remove-Item $target -Recurse -Force -ErrorAction Stop }
            else { Remove-Item $target -Force -ErrorAction Stop }
            return
        } catch {
            if ($i -eq 9) {
                # Windows Defender can briefly lock the folder. Move it aside
                # instead of failing the whole build.
                $altName = (Split-Path $target -Leaf) + '.locked-' + [guid]::NewGuid().ToString('N').Substring(0, 6)
                try {
                    Rename-Item -LiteralPath $target -NewName $altName -ErrorAction Stop
                    Write-Host "      Moved locked folder to $altName" -ForegroundColor Yellow
                    return
                } catch {
                    throw "Could not remove or move $target : $($_.Exception.Message)"
                }
            }
            Start-Sleep -Milliseconds 800
        }
    }
}
Remove-PathWithRetry "build" $true
Remove-PathWithRetry "dist\MardusCode.exe" $false
Remove-PathWithRetry "MardusCode.exe" $false
New-Item -ItemType Directory -Force -Path "dist" | Out-Null

Write-Host "[3/3] Packaging (this can take a minute)..." -ForegroundColor Yellow
python -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --windowed `
    --name "MardusCode" `
    --icon "app\favicon.ico" `
    --add-data "app;app" `
    --add-data "harness-reference;harness-reference" `
    --hidden-import "harness_protocol" `
    --version-file "version_info.txt" `
    mardus_code_app.py

if (-not (Test-Path "dist\MardusCode.exe")) {
    throw "Build failed: dist\MardusCode.exe was not created."
}

Copy-Item -LiteralPath "dist\MardusCode.exe" -Destination "MardusCode.exe" -Force

$size = [math]::Round((Get-Item "MardusCode.exe").Length / 1MB, 1)
Write-Host ""
Write-Host "  DONE: MardusCode.exe ($size MB) + app\ + chromium\" -ForegroundColor Green
Write-Host "  Copy the whole folder to another PC, then double-click MardusCode.exe." -ForegroundColor Green
Write-Host ""
