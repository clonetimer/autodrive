#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ENGINE="$HERE/../r1_engine"
if [ ! -d "$ENGINE/.git" ] && [ ! -f "$ENGINE/.git" ]; then
  if [ -e "$ENGINE" ]; then echo "需要独立冻结源码目录"; exit 2; fi
  git clone https://github.com/clonetimer/autodrive.git "$ENGINE"
  git -C "$ENGINE" checkout --detach e748d0ec1622905d765404a30bbb39a9f171cb61
fi
PYTHONPATH="$HERE" python3.11 -c 'from contract import check_source; import sys; check_source(sys.argv[1])' "$ENGINE"
python3.11 -m venv "$HERE/.venv"
PY="$HERE/.venv/bin/python"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
"$PY" -m pip download --only-binary=:all: --no-deps --dest "$TMP" metadrive-simulator==0.4.3
echo "c6f8a42baac939a0af53a8e1cd9d48ec2bf0051917e7c19083e156a6506493d9  $TMP/metadrive_simulator-0.4.3-py3-none-any.whl" | sha256sum -c -
"$PY" -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.5.1
"$PY" -m pip install numpy==1.26.4 opencv-python==4.10.0.84 gymnasium==1.2.3 PyYAML pillow packaging pettingzoo tensorboard "$TMP/metadrive_simulator-0.4.3-py3-none-any.whl"
"$PY" -m pip check
curl --fail --location --retry 3 --output "$TMP/assets.zip" https://github.com/metadriverse/metadrive/releases/download/MetaDrive-0.4.3/assets.zip
echo "4f0da9f5143a1258131c5b55f77bdf170c0f9bce8a9f18dd41b3678df779eac9  $TMP/assets.zip" | sha256sum -c -
(cd "$ENGINE" && "$PY" - "$TMP/assets.zip" <<'PY'
import importlib.util,pathlib,sys
from src.utils.metadrive_assets import asset_inventory
from src.datasets.download import safe_extract_zip
p=pathlib.Path(sys.argv[1]);asset_inventory(p,"0.4.3")
target=pathlib.Path(importlib.util.find_spec("metadrive").origin).parent
safe_extract_zip(p,target)
assert (target/"assets/version.txt").read_text().strip()=="0.4.3"
PY
)
PYTHONPATH="$HERE" "$PY" -c 'from comparison import check_models,check_comparison_models; import sys; check_models(sys.argv[1]);check_comparison_models(sys.argv[1])' "$HERE/models"
echo "安装完成，请运行 bash start_studio.sh，然后点击环境自检。"
