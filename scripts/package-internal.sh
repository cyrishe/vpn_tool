#!/usr/bin/env bash
# Local test kit only. Always copy from an allowlist, never archive the working directory.
set -euo pipefail
cd "$(dirname "$0")/.."
./scripts/verify.sh
mkdir -p output
stage="$(mktemp -d "$PWD/output/stage.XXXXXX")"
trap 'rm -rf "$stage"' EXIT
kit="$stage/RegionalVPN-0.3"
backend="$kit/backend"
app="$kit/clients/RegionalVPN-Preview.app"
dest="$app/Contents/MacOS"
mkdir -p "$dest" "$backend/service/control_plane/web" "$backend/service/gateway" "$backend/scripts"
cp macos/RegionalVPNClient/.build/release/RegionalVPNClient "$dest/"
cat > "$app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>RegionalVPNClient</string>
<key>CFBundleIdentifier</key><string>com.regionalvpn.client</string>
<key>CFBundleName</key><string>Regional VPN</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>0.3.0</string>
<key>CFBundleVersion</key><string>3</string>
<key>LSMinimumSystemVersion</key><string>14.0</string>
<key>NSHighResolutionCapable</key><true/>
<key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
</dict></plist>
PLIST
plutil -lint "$app/Contents/Info.plist"
codesign --force --sign - "$app"
codesign --verify --strict "$app"
cp scripts/start-local.sh "$backend/scripts/"
cp service/requirements-runtime.txt "$backend/service/"
cp service/control_plane/{__init__,accounts,auth,config,connections,database,errors,factory,local,locations,models,operator_api,provision,query_service,schemas,security,time_utils}.py "$backend/service/control_plane/"
cp service/gateway/{__init__.py,bootstrap.sh,agent.py} "$backend/service/gateway/"
cp service/control_plane/web/{*.html,*.js,*.svg,*.css} "$backend/service/control_plane/web/"
cp output/RegionalVPN.exe "$kit/clients/"
cp docs/internal-test.md "$kit/README.md"
cp docs/release.md "$kit/"
cat > "$backend/Start.command" <<'START'
#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"
exec ./scripts/start-local.sh
START
chmod +x "$backend/Start.command"
archive="RegionalVPN-0.3-internal-$(uname -m).zip"
(cd "$stage" && COPYFILE_DISABLE=1 /usr/bin/zip -qr "$archive" RegionalVPN-0.3)
mv "$stage/$archive" output/
(cd output && shasum -a 256 "$archive" > "$archive.sha256")
echo "output/$archive"
