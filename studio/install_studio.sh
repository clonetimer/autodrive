#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ENGINE="$HERE/../r1_engine"
if [ ! -d "$ENGINE/.git" ]; then
  if [ -e "$ENGINE" ]; then echo "请使用不存在的源码目录或原有 Git checkout"; exit 2; fi
  git clone https://github.com/clonetimer/autodrive.git "$ENGINE"
  git -C "$ENGINE" checkout --detach e748d0ec1622905d765404a30bbb39a9f171cb61
fi
python3.11 -m venv "$HERE/.venv"
"$HERE/.venv/bin/python" -m pip install --upgrade pip
"$HERE/.venv/bin/python" -m pip install -r "$ENGINE/requirements-metadrive.txt"
"$HERE/.venv/bin/python" -m pip check
"$HERE/.venv/bin/python" -m metadrive.pull_asset
echo "请运行 bash start_studio.sh 并点击环境自检。"
