$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Engine = Join-Path (Split-Path -Parent $Here) "r1_engine"
$Python = Join-Path $Here ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "Studio is not installed. Run .\install_studio.ps1 first." }
if (-not (Test-Path (Join-Path $Engine ".git"))) { throw "Frozen engine checkout is missing. Rerun .\install_studio.ps1." }
& $Python (Join-Path $Here "studio.py") --engine $Engine --models (Join-Path $Here "models") --workspace (Join-Path (Split-Path -Parent $Here) "studio_runs") --no-browser @args
exit $LASTEXITCODE
