$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Engine = Join-Path (Split-Path -Parent $Here) "r1_engine"
$VenvPython = Join-Path $Here ".venv\Scripts\python.exe"
$WheelHash = "c6f8a42baac939a0af53a8e1cd9d48ec2bf0051917e7c19083e156a6506493d9"
$AssetsHash = "4f0da9f5143a1258131c5b55f77bdf170c0f9bce8a9f18dd41b3678df779eac9"

$Py = Get-Command py -ErrorAction SilentlyContinue
if (-not $Py) { throw "Python Launcher py.exe not found. Install Python 3.11 x64." }
& py -3.11 -c 'import sys; assert sys.version_info[:2] == (3,11), sys.version'
if ($LASTEXITCODE -ne 0) { throw "Python 3.11 is required." }
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { throw "Git for Windows is required." }

if (-not (Test-Path (Join-Path $Engine ".git"))) {
    if (Test-Path $Engine) { throw "Engine directory exists but is not a Git checkout: $Engine" }
    git clone https://github.com/clonetimer/autodrive.git $Engine
    if ($LASTEXITCODE -ne 0) { throw "Failed to clone frozen engine." }
    git -C $Engine checkout --detach e748d0ec1622905d765404a30bbb39a9f171cb61
    if ($LASTEXITCODE -ne 0) { throw "Failed to checkout frozen engine." }
}
$env:PYTHONPATH = $Here
& py -3.11 -c 'from contract import check_source; import sys; check_source(sys.argv[1])' $Engine
if ($LASTEXITCODE -ne 0) { throw "Frozen source commit/tree validation failed." }

if (-not (Test-Path $VenvPython)) {
    & py -3.11 -m venv (Join-Path $Here ".venv")
    if ($LASTEXITCODE -ne 0) { throw "Failed to create virtual environment." }
}
$Tmp = Join-Path $env:TEMP ("autodrive-studio-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $Tmp | Out-Null
try {
    & $VenvPython -m pip download --only-binary=:all: --no-deps --dest $Tmp metadrive-simulator==0.4.3
    if ($LASTEXITCODE -ne 0) { throw "Failed to download MetaDrive wheel." }
    $Wheel = Join-Path $Tmp "metadrive_simulator-0.4.3-py3-none-any.whl"
    if ((Get-FileHash $Wheel -Algorithm SHA256).Hash.ToLower() -ne $WheelHash) { throw "MetaDrive wheel SHA-256 mismatch." }

    & $VenvPython -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.5.1
    if ($LASTEXITCODE -ne 0) { throw "Failed to install CPU PyTorch." }
    & $VenvPython -m pip install numpy==1.26.4 opencv-python==4.10.0.84 gymnasium==1.2.3 PyYAML pillow packaging pettingzoo tensorboard $Wheel
    if ($LASTEXITCODE -ne 0) { throw "Failed to install Python dependencies." }
    & $VenvPython -m pip check
    if ($LASTEXITCODE -ne 0) { throw "Python dependency check failed." }

    $Assets = Join-Path $Tmp "assets.zip"
    Invoke-WebRequest -Uri "https://github.com/metadriverse/metadrive/releases/download/MetaDrive-0.4.3/assets.zip" -OutFile $Assets
    if ((Get-FileHash $Assets -Algorithm SHA256).Hash.ToLower() -ne $AssetsHash) { throw "MetaDrive assets SHA-256 mismatch." }

    $VerifyScript = Join-Path $Tmp "verify_assets.py"
    $VerifyCode = @"
import importlib.util
import pathlib
import sys
from src.utils.metadrive_assets import asset_inventory
from src.datasets.download import safe_extract_zip
archive = pathlib.Path(sys.argv[1])
asset_inventory(archive, "0.4.3")
target = pathlib.Path(importlib.util.find_spec("metadrive").origin).parent
safe_extract_zip(archive, target)
assert (target / "assets/version.txt").read_text().strip() == "0.4.3"
"@
    Set-Content -Path $VerifyScript -Value $VerifyCode -Encoding UTF8
    Push-Location $Engine
    try {
        & $VenvPython $VerifyScript $Assets
        if ($LASTEXITCODE -ne 0) { throw "Failed to verify or install MetaDrive assets." }
    } finally { Pop-Location }

    & $VenvPython -c 'from comparison import check_models,check_comparison_models; import sys; check_models(sys.argv[1]); check_comparison_models(sys.argv[1])' (Join-Path $Here "models")
    if ($LASTEXITCODE -ne 0) { throw "R1 or DAgger model files missing or SHA-256 mismatch." }
    Write-Host "Installation completed. Run .\start_studio.ps1, open the local URL, then run Environment Check."
} finally {
    Remove-Item -Recurse -Force $Tmp -ErrorAction SilentlyContinue
}
