#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -x .venv/bin/python ]]; then
  echo '请先创建 .venv 并安装 service/requirements.txt。' >&2
  exit 1
fi
for script in scripts/*.sh scripts/check-mac-browser.command service/gateway/bootstrap.sh; do bash -n "$script"; done
.venv/bin/python -m pip check
.venv/bin/python -m pytest -q service/tests
for source in service/control_plane/web/*.js clients/browser/*.js clients/browser/*.cjs scripts/browser-build.cjs; do node --check "$source"; done
node --test service/tests/test_probe.cjs clients/browser/*.test.cjs
(
  cd macos/RegionalVPNClient
  stage="$(mktemp -d)"
  trap 'rm -rf "$stage"' EXIT
  compile_mac() {
    swiftc "$@" -parse-as-library -swift-version 6 -target "$(uname -m)-apple-macos14.0" \
      Sources/RegionalVPNClientCore/{Console,MacSession,MacService,DeviceIdentity,CredentialStore}.swift \
      Sources/RegionalVPNClientApp/*.swift -o "$stage/client"
  }
  compile_mac -DDEBUG -DREGIONAL_PRIVATE_TEST
  compile_mac
  if strings "$stage/client" | grep -E 'myip\.ipip\.net|--session-stdin|\.mobileconfig' >/dev/null; then
    echo "正式版包含内测功能" >&2
    exit 1
  fi
  swift test
  swift build -c release
)
./scripts/build-windows.sh
if [[ -n "${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}" ]]; then
  ./scripts/build-android.sh
else
  echo '未设置 ANDROID_HOME，跳过 Android 检查。'
fi
