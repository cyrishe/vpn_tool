#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -x .venv/bin/python ]]; then
  for candidate in python3.13 python3.12 python3.11 python3; do
    if command -v "$candidate" >/dev/null && "$candidate" -c 'import sys; assert sys.version_info >= (3, 11)' 2>/dev/null; then
      "$candidate" -m venv .venv
      break
    fi
  done
fi
if [[ ! -x .venv/bin/python ]]; then
  echo '请先安装 Python 3.11 或更新版本。' >&2
  exit 1
fi
if [[ ! -f .venv/.regional-installed || service/requirements-runtime.txt -nt .venv/.regional-installed ]]; then
  .venv/bin/python -m pip install -r service/requirements-runtime.txt
  touch .venv/.regional-installed
fi
cd service
exec ../.venv/bin/python -m control_plane.local
