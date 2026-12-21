#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p output
tmp="$(mktemp -d "$PWD/output/win.XXXXXX")"
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/web"
cp clients/windows/{*.go,vpn.ps1} "$tmp/"
cp service/control_plane/web/{index.html,app.js,shared.js,mark.svg,orbit.svg,ui.css,probe.js,check.js,check.html} "$tmp/web/"
base="${VPN_PUBLIC_URL:-http://127.0.0.1:8765}"
if [[ "$base" != "http://127.0.0.1:8765" && ! "$base" =~ ^https://[a-zA-Z0-9.-]+(:[0-9]+)?$ ]]; then exit 1; fi
(cd "$tmp" && go test main.go main_test.go)
(cd "$tmp" && GOOS=windows GOARCH=amd64 CGO_ENABLED=0 go build -trimpath -ldflags="-s -w -X main.origin=$base" -o ../RegionalVPN.exe main.go)
