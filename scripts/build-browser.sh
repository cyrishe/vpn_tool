#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p output
work="$(mktemp -d "$PWD/output/browser.XXXXXX")"
trap 'rm -rf "$work"' EXIT
cp clients/windows/resources/icon.go "$work/"
(cd "$work" && go run icon.go)
node scripts/browser-build.cjs "$work/client.ico" "${1:-}"
for browser in chromium firefox; do
  dir="RegionalVPN-$browser"
  (cd "output/$dir" && COPYFILE_DISABLE=1 zip -q -X "$work/$dir.zip" \
    manifest.json icon{16,32,48,128}.png popup.{html,css,js} core.js defaults.js worker.js)
  mv "$work/$dir.zip" "output/$dir.zip"
  (cd output && shasum -a 256 "$dir.zip" > "$dir.zip.sha256")
done
