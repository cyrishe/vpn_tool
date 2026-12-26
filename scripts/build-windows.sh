#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p output
tmp="$(mktemp -d "$PWD/output/win.XXXXXX")"
trap 'rm -rf "$tmp"' EXIT
cp clients/windows/{*.go,go.mod,vpn.ps1} "$tmp/"
cp -R clients/windows/resources "$tmp/"
base="${VPN_PUBLIC_URL:-http://127.0.0.1:8765}"
if [[ "$base" != "http://127.0.0.1:8765" && ! "$base" =~ ^https://[a-zA-Z0-9.-]+(:[0-9]+)?(/vpn/client)?$ ]]; then
  echo "VPN_PUBLIC_URL 需要 HTTPS 服务地址，可包含 /vpn/client 前缀。" >&2
  exit 1
fi
export GO111MODULE=on GOWORK=off
cd "$tmp"
go test .
# LLVM resource utilities are optional on headless cross-builders.
if ! command -v llvm-rc >/dev/null 2>&1; then
  for bin in /opt/homebrew/opt/llvm*/bin /usr/local/opt/llvm*/bin /usr/lib/llvm-*/bin; do
    if [[ -x "$bin/llvm-rc" ]]; then export PATH="$bin:$PATH"; break; fi
  done
fi
if command -v llvm-rc >/dev/null && command -v llvm-cvtres >/dev/null; then
  (cd resources && go run icon.go && llvm-rc /no-preprocess /FO client.res client.rc)
  llvm-cvtres /timestamp:0 /machine:X64 /out:app_windows_amd64.syso resources/client.res
  llvm-cvtres /timestamp:0 /machine:ARM64 /out:app_windows_arm64.syso resources/client.res
else
  echo "未找到 LLVM 资源工具，使用系统默认图标。" >&2
fi
for arch in amd64 arm64; do
  name="RegionalVPN.exe"
  if [[ "$arch" == arm64 ]]; then name="RegionalVPN-arm64.exe"; fi
  GOOS=windows GOARCH="$arch" CGO_ENABLED=0 go build -buildvcs=false -trimpath -ldflags="-H windowsgui -s -w -X main.origin=$base" -o "../$name" .
done
