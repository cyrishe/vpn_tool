#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"
export NODE_PATH="$PWD/output/browser-tools/node_modules${NODE_PATH:+:$NODE_PATH}"
if [[ "$(uname -s)" != Darwin ]]; then echo '此自测仅供 macOS。' >&2; exit 1; fi
if ! command -v node >/dev/null || ! node -e "require('playwright')" >/dev/null 2>&1; then
  echo '请先按 docs/browser.md 准备 Node.js 和 Playwright。' >&2
  exit 1
fi
if [[ ! -f output/RegionalVPN-chromium/defaults.js ]]; then
  echo '请先执行 ./scripts/build-browser.sh 构建空节点扩展。' >&2
  exit 1
fi
if [[ -z "${DEMO_TARGET:-}" ]]; then
  read -r -s -p "请输入已授权的 SSH 用户名@IPv4，不要输入密码 " DEMO_TARGET
  echo
fi
export DEMO_TARGET
echo "仅在临时浏览器中测试 IPIP 和太平洋网络，按 Ctrl+C 可停止。"
exec node clients/browser/mac-check.cjs
