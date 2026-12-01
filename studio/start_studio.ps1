$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Engine = Join-Path (Split-Path -Parent $Here) "r1_engine"
$Python = Join-Path $Here ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "尚未安装工作台。请先运行 .\install_studio.ps1。" }
if (-not (Test-Path (Join-Path $Engine ".git"))) { throw "冻结引擎目录不存在，请重新运行安装脚本。" }
& $Python (Join-Path $Here "studio.py") --engine $Engine --models (Join-Path $Here "models") --workspace (Join-Path (Split-Path -Parent $Here) "studio_runs") --no-browser @args
exit $LASTEXITCODE
