$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Engine = Join-Path (Split-Path -Parent $Here) "r1_engine"
$VenvPython = Join-Path $Here ".venv\Scripts\python.exe"
$WheelHash = "c6f8a42baac939a0af53a8e1cd9d48ec2bf0051917e7c19083e156a6506493d9"
$AssetsHash = "4f0da9f5143a1258131c5b55f77bdf170c0f9bce8a9f18dd41b3678df779eac9"

$Py = Get-Command py -ErrorAction SilentlyContinue
if (-not $Py) { throw "未找到 Python Launcher。请安装 Python 3.11 x64，并启用 py.exe。" }
& py -3.11 -c "import sys; assert sys.version_info[:2] == (3,11), sys.version"
if ($LASTEXITCODE -ne 0) { throw "需要 Python 3.11。" }
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { throw "需要 Git for Windows。" }

if (-not (Test-Path (Join-Path $Engine ".git"))) {
    if (Test-Path $Engine) { throw "冻结引擎目录已存在但不是 Git checkout：$Engine" }
    git clone https://github.com/clonetimer/autodrive.git $Engine
    if ($LASTEXITCODE -ne 0) { throw "克隆冻结引擎失败。" }
    git -C $Engine checkout --detach e748d0ec1622905d765404a30bbb39a9f171cb61
    if ($LASTEXITCODE -ne 0) { throw "冻结引擎 checkout 失败。" }
}
$env:PYTHONPATH = $Here
py -3.11 -c "from contract import check_source; import sys; check_source(sys.argv[1])" $Engine
if ($LASTEXITCODE -ne 0) { throw "冻结源码版本/工作区校验失败。" }

if (-not (Test-Path $VenvPython)) {
    py -3.11 -m venv (Join-Path $Here ".venv")
    if ($LASTEXITCODE -ne 0) { throw "创建虚拟环境失败。" }
}
$Tmp = Join-Path $env:TEMP ("autodrive-studio-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $Tmp | Out-Null
try {
    & $VenvPython -m pip download --only-binary=:all: --no-deps --dest $Tmp metadrive-simulator==0.4.3
    if ($LASTEXITCODE -ne 0) { throw "下载 MetaDrive wheel 失败。" }
    $Wheel = Join-Path $Tmp "metadrive_simulator-0.4.3-py3-none-any.whl"
    if ((Get-FileHash $Wheel -Algorithm SHA256).Hash.ToLower() -ne $WheelHash) { throw "MetaDrive wheel SHA-256 不匹配。" }

    & $VenvPython -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.5.1
    if ($LASTEXITCODE -ne 0) { throw "安装 CPU PyTorch 失败。" }
    & $VenvPython -m pip install numpy==1.26.4 opencv-python==4.10.0.84 gymnasium==1.2.3 PyYAML pillow packaging pettingzoo tensorboard $Wheel
    if ($LASTEXITCODE -ne 0) { throw "安装 Python 依赖失败。" }
    & $VenvPython -m pip check
    if ($LASTEXITCODE -ne 0) { throw "依赖冲突检查失败。" }

    $Assets = Join-Path $Tmp "assets.zip"
    Invoke-WebRequest -Uri "https://github.com/metadriverse/metadrive/releases/download/MetaDrive-0.4.3/assets.zip" -OutFile $Assets
    if ((Get-FileHash $Assets -Algorithm SHA256).Hash.ToLower() -ne $AssetsHash) { throw "MetaDrive assets SHA-256 不匹配。" }
    Push-Location $Engine
    try {
        @'
import importlib.util,pathlib,sys
from src.utils.metadrive_assets import asset_inventory
from src.datasets.download import safe_extract_zip
archive=pathlib.Path(sys.argv[1])
asset_inventory(archive,"0.4.3")
target=pathlib.Path(importlib.util.find_spec("metadrive").origin).parent
safe_extract_zip(archive,target)
assert (target/"assets/version.txt").read_text().strip()=="0.4.3"
'@ | & $VenvPython - $Assets
        if ($LASTEXITCODE -ne 0) { throw "校验或安装 MetaDrive assets 失败。" }
    } finally { Pop-Location }

    & $VenvPython -c "from comparison import check_models,check_comparison_models; import sys; check_models(sys.argv[1]);check_comparison_models(sys.argv[1])" $Here\models
    if ($LASTEXITCODE -ne 0) { throw "R1 / DAgger 模型文件缺失或哈希不匹配。" }
    Write-Host "安装完成。请运行 .\start_studio.ps1，然后在浏览器中打开显示的本地地址并执行环境自检。"
} finally {
    Remove-Item -Recurse -Force $Tmp -ErrorAction SilentlyContinue
}
