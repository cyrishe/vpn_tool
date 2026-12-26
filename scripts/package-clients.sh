#!/usr/bin/env bash
# Subscriber-only internal package. No admin files, profiles or signing keys.
set -euo pipefail
cd "$(dirname "$0")/.."
./scripts/build-windows.sh
./scripts/build-android.sh
stage="$(mktemp -d "$PWD/output/clients.XXXXXX")"
trap 'rm -rf "$stage"' EXIT
cp output/RegionalVPN{.exe,-arm64.exe,-Android.apk} "$stage/"
sed '/^## 开发联调/,$d' docs/clients.md > "$stage/README.md"
(
  cd "$stage"
  shasum -a 256 RegionalVPN.exe RegionalVPN-arm64.exe RegionalVPN-Android.apk > SHA256SUMS
  COPYFILE_DISABLE=1 zip -q RegionalVPN-Clients.zip RegionalVPN.exe RegionalVPN-arm64.exe RegionalVPN-Android.apk README.md SHA256SUMS
  unzip -tq RegionalVPN-Clients.zip
)
mv "$stage/RegionalVPN-Clients.zip" output/
(cd output && shasum -a 256 RegionalVPN-Clients.zip > RegionalVPN-Clients.zip.sha256)
echo output/RegionalVPN-Clients.zip
