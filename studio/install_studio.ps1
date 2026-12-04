$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Engine = Join-Path (Split-Path -Parent $Here) "r1_engine"
$VenvPython = Join-Path $Here ".venv\Scripts\python.exe"
$WheelHash = "c6f8a42baac939a0af53a8e1cd9d48ec2bf0051917e7c19083e156a6506493d9"
$AssetsHash = "4f0da9f5143a1258131c5b55f77bdf170c0f9bce8a9f18dd41b3678df779eac9"

function Save-VerifiedDownload {
    param([string]$Uri, [string]$OutputPath, [string]$ExpectedHash, [string]$Label)
    $Curl = Get-Command curl.exe -ErrorAction SilentlyContinue
    for ($Attempt = 1; $Attempt -le 3; $Attempt++) {
        $Downloaded = $false
        try {
            if ($Curl) {
                & $Curl.Source --fail --location --no-progress-meter --connect-timeout 20 --max-time 240 --output $OutputPath $Uri
                $Downloaded = ($LASTEXITCODE -eq 0)
            } else {
                Invoke-WebRequest -Uri $Uri -OutFile $OutputPath -TimeoutSec 240
                $Downloaded = $true
            }
        } catch {
            Write-Warning "$Label download failed. $($_.Exception.Message)"
        }
        if ($Downloaded -and (Test-Path -LiteralPath $OutputPath) -and
            (Get-FileHash -LiteralPath $OutputPath -Algorithm SHA256).Hash.ToLowerInvariant() -eq $ExpectedHash) {
            return
        }
        if ($Attempt -lt 3) {
            Write-Warning "$Label download or SHA-256 verification failed. Retrying ($Attempt/3)."
            Start-Sleep -Seconds $Attempt
        }
    }
    throw "$Label failed SHA-256 verification or could not be downloaded after three attempts."
}

# uv owns Python discovery, installation and the project virtual environment.
$UvCommand = Get-Command uv.exe -ErrorAction SilentlyContinue
if (-not $UvCommand) {
    Write-Host "uv not found; installing the official Astral uv tool..."
    $Installer = Join-Path $env:TEMP "uv-install.ps1"
    Invoke-WebRequest -Uri "https://astral.sh/uv/install.ps1" -OutFile $Installer
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $Installer
    if ($LASTEXITCODE -ne 0) { throw "Failed to install uv. Install it from https://docs.astral.sh/uv/getting-started/installation/ and rerun." }
    $env:Path = "$env:USERPROFILE\.local\bin;$env:LOCALAPPDATA\uv\bin;$env:Path"
    $UvCommand = Get-Command uv.exe -ErrorAction SilentlyContinue
}
if (-not $UvCommand) { throw "uv.exe not found after installation. Reopen PowerShell and rerun." }
$Uv = $UvCommand.Source
$UvVersion = & $Uv --version
if ($LASTEXITCODE -ne 0) { throw "uv could not start." }
Write-Host "Using $UvVersion"

if (-not (Get-Command git.exe -ErrorAction SilentlyContinue)) { throw "Git for Windows is required." }
if (-not (Test-Path (Join-Path $Engine ".git"))) {
    if (Test-Path $Engine) { throw "Engine directory exists but is not a Git checkout: $Engine" }
    git clone https://github.com/clonetimer/autodrive.git $Engine
    if ($LASTEXITCODE -ne 0) { throw "Failed to clone frozen engine." }
    git -C $Engine checkout --detach e748d0ec1622905d765404a30bbb39a9f171cb61
    if ($LASTEXITCODE -ne 0) { throw "Failed to checkout frozen engine." }
}

& $Uv python install 3.11
if ($LASTEXITCODE -ne 0) { throw "uv failed to install Python 3.11." }
$BasePython = & $Uv python find 3.11
if ($LASTEXITCODE -ne 0 -or -not (Test-Path "$BasePython")) { throw "uv could not locate its managed Python 3.11." }
$env:PYTHONPATH = $Here
& $BasePython -c 'from contract import check_source; import sys; check_source(sys.argv[1])' $Engine
if ($LASTEXITCODE -ne 0) { throw "Frozen source commit/tree validation failed." }

if (-not (Test-Path $VenvPython)) {
    & $Uv venv --python $BasePython (Join-Path $Here ".venv")
    if ($LASTEXITCODE -ne 0) { throw "uv failed to create .venv." }
}
if (-not (Test-Path $VenvPython)) { throw "uv environment is missing .venv\Scripts\python.exe." }

$Tmp = Join-Path $env:TEMP ("autodrive-studio-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $Tmp | Out-Null
try {
    # uv manages the interpreter/environment and installs the verified wheel.
    # uv pip intentionally has no "download" subcommand, so fetch the exact PyPI artifact
    # from its release metadata, then verify both PyPI's digest and the frozen project digest.
    $Release = Invoke-RestMethod -Uri "https://pypi.org/pypi/metadrive-simulator/0.4.3/json"
    $WheelInfo = @($Release.urls | Where-Object { $_.filename -eq "metadrive_simulator-0.4.3-py3-none-any.whl" }) | Select-Object -First 1
    if (-not $WheelInfo) { throw "MetaDrive 0.4.3 wheel not found in PyPI release metadata." }
    if ($WheelInfo.digests.sha256.ToLower() -ne $WheelHash) { throw "PyPI MetaDrive wheel digest differs from the frozen expected digest." }
    $Wheel = Join-Path $Tmp $WheelInfo.filename
    Save-VerifiedDownload $WheelInfo.url $Wheel $WheelHash 'MetaDrive wheel'

    & $Uv pip install --python $VenvPython --index-url https://download.pytorch.org/whl/cpu torch==2.5.1
    if ($LASTEXITCODE -ne 0) { throw "uv failed to install CPU PyTorch." }
    & $Uv pip install --python $VenvPython numpy==1.26.4 opencv-python==4.10.0.84 gymnasium==1.2.3 PyYAML pillow packaging pettingzoo tensorboard $Wheel
    if ($LASTEXITCODE -ne 0) { throw "uv failed to install Python dependencies." }
    & $Uv pip check --python $VenvPython
    if ($LASTEXITCODE -ne 0) { throw "uv dependency check failed." }

    $Assets = Join-Path $Tmp "assets.zip"
    Save-VerifiedDownload 'https://github.com/metadriverse/metadrive/releases/download/MetaDrive-0.4.3/assets.zip' $Assets $AssetsHash 'MetaDrive assets'

    $VerifyScript = Join-Path $Tmp "verify_assets.py"
    $VerifyCode = @"
import importlib.util
import pathlib
import sys
sys.path.insert(0, sys.argv[2])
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
        & $VenvPython $VerifyScript $Assets $Engine
        if ($LASTEXITCODE -ne 0) { throw "Failed to verify or install MetaDrive assets." }
    } finally { Pop-Location }

    & $VenvPython -c 'from comparison import check_models,check_comparison_models; import sys; check_models(sys.argv[1]); check_comparison_models(sys.argv[1])' (Join-Path $Here "models")
    if ($LASTEXITCODE -ne 0) { throw "R1 or DAgger model files missing or SHA-256 mismatch." }
    Write-Host "Installation completed. Run .\start_studio.ps1, open the local URL, then run Environment Check."
} finally {
    Remove-Item -Recurse -Force $Tmp -ErrorAction SilentlyContinue
}
