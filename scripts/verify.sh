#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -x .venv/bin/python ]]; then
  echo '请先创建 .venv 并安装 service/requirements.txt。' >&2
  exit 1
fi
for script in scripts/*.sh service/gateway/bootstrap.sh; do bash -n "$script"; done
.venv/bin/python -m pip check
.venv/bin/python -m pytest -q service/tests
for source in service/control_plane/web/*.js; do node --check "$source"; done
node --test service/tests/test_probe.cjs
(
  cd macos/RegionalVPNClient
  swiftc -parse-as-library -swift-version 6 -target "$(uname -m)-apple-macos14.0" -typecheck \
    Sources/RegionalVPNClientCore/Console.swift Sources/RegionalVPNClientApp/*.swift
  swift test
  swift build -c release
)
./scripts/build-windows.sh
