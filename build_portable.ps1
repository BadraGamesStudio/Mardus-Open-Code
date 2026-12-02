# Build Mardus Code as a real Electron desktop app with an embedded Chromium browser.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host ""
Write-Host "  Mardus Code - building desktop EXE" -ForegroundColor Cyan
Write-Host ""

$engineDir = Join-Path $PSScriptRoot "electron\engine"
New-Item -ItemType Directory -Force -Path $engineDir | Out-Null

Write-Host "[1/4] Checking build dependencies..." -ForegroundColor Yellow
python -m pip install --quiet --upgrade pyinstaller edge-tts

Write-Host "[2/4] Building local engine..." -ForegroundColor Yellow
python -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --windowed `
    --name "MardusCodeEngine" `
    --icon "app\favicon.ico" `
    --add-data "app;app" `
    --add-data "harness-reference;harness-reference" `
    --hidden-import "harness_protocol" `
    --hidden-import "edge_tts" `
    --collect-submodules "edge_tts" `
    --version-file "version_info.txt" `
    --distpath $engineDir `
    --workpath "$PSScriptRoot\build-engine" `
    mardus_code_app.py

if (-not (Test-Path (Join-Path $engineDir "MardusCodeEngine.exe"))) {
    throw "Engine build failed."
}

Write-Host "[3/4] Assembling Electron app..." -ForegroundColor Yellow
$distRoot = Join-Path $PSScriptRoot "dist-electron"
$packed = Join-Path $distRoot "MardusCode-win32-x64"
$electronDist = Join-Path $PSScriptRoot "electron\node_modules\electron\dist"
if (-not (Test-Path (Join-Path $electronDist "electron.exe"))) {
    throw "Electron runtime is missing. Run: cd electron; node node_modules\electron\install.js"
}

if (Test-Path $distRoot) {
    Remove-Item $distRoot -Recurse -Force -ErrorAction SilentlyContinue
}
New-Item -ItemType Directory -Force -Path $packed | Out-Null
Copy-Item -Path (Join-Path $electronDist "*") -Destination $packed -Recurse -Force

$exe = Join-Path $packed "electron.exe"
$appExe = Join-Path $packed "MardusCode.exe"
if (-not (Test-Path $exe)) { throw "Could not copy the Electron runtime." }
Move-Item -LiteralPath $exe -Destination $appExe -Force

$appRes = Join-Path $packed "resources\app"
New-Item -ItemType Directory -Force -Path $appRes | Out-Null
Copy-Item -LiteralPath "electron\main.js" -Destination $appRes -Force
Copy-Item -LiteralPath "electron\preload.js" -Destination $appRes -Force
Copy-Item -LiteralPath "electron\package.json" -Destination $appRes -Force

$engineOut = Join-Path $appRes "engine"
New-Item -ItemType Directory -Force -Path $engineOut | Out-Null
Copy-Item -LiteralPath (Join-Path $engineDir "MardusCodeEngine.exe") -Destination $engineOut -Force

# Remove the default Electron launcher now that resources\app exists.
$defaultApp = Join-Path $packed "resources\default_app.asar"
if (Test-Path $defaultApp) { Remove-Item $defaultApp -Force -ErrorAction SilentlyContinue }

# Set the Windows icon and version metadata when rcedit is available.
$rcedit = Join-Path $PSScriptRoot "electron\node_modules\rcedit\bin\rcedit-x64.exe"
if (Test-Path $rcedit) {
    $icon = Join-Path $PSScriptRoot "app\favicon.ico"
    & $rcedit $appExe `
        --set-icon $icon `
        --set-file-version "2.1.0.0" `
        --set-product-version "2.1.0.0" `
        --set-version-string "ProductName" "Mardus Code" `
        --set-version-string "FileDescription" "Mardus Code" `
        --set-version-string "CompanyName" "Mardus Code" `
        --set-version-string "OriginalFilename" "MardusCode.exe" | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "Could not apply the Windows icon/version metadata (rcedit exit $LASTEXITCODE)."
    }
}

Copy-Item -LiteralPath "README.md" -Destination (Join-Path $packed "README.md") -Force -ErrorAction SilentlyContinue
Copy-Item -LiteralPath "app\favicon.ico" -Destination (Join-Path $packed "MardusCode.ico") -Force -ErrorAction SilentlyContinue

Write-Host "[4/4] Creating portable ZIP..." -ForegroundColor Yellow
$zip = Join-Path (Split-Path $PSScriptRoot -Parent) "MardusCode-portable.zip"
if (Test-Path -LiteralPath $zip) {
    for ($i = 0; $i -lt 5; $i++) {
        try {
            Remove-Item -LiteralPath $zip -Force -ErrorAction Stop
            break
        } catch {
            Start-Sleep -Milliseconds 900
            if ($i -eq 4) { throw "Could not replace the existing ZIP: $($_.Exception.Message)" }
        }
    }
}
Compress-Archive -Path $packed -DestinationPath $zip -CompressionLevel Optimal -Force

$size = [math]::Round(((Get-ChildItem $packed -Recurse -File | Measure-Object Length -Sum).Sum) / 1MB, 1)
$zipSize = [math]::Round((Get-Item $zip).Length / 1MB, 1)
Write-Host ""
Write-Host "  DONE: $packed" -ForegroundColor Green
Write-Host "  MardusCode.exe + resources\app + embedded engine ($size MB)" -ForegroundColor Green
Write-Host "  ZIP: $zip ($zipSize MB)" -ForegroundColor Green
Write-Host ""
