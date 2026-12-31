#!/usr/bin/env bash
# Native local trial only. No signing identity, passwords or server configuration bundled.
set -euo pipefail
cd "$(dirname "$0")/.."
swift build --package-path macos/RegionalVPNClient -c release
mkdir -p output
stage="$(mktemp -d "$PWD/output/mac.XXXXXX")"
trap 'rm -rf "$stage"' EXIT
app="$stage/RegionalVPN-Native.app"
dest="$app/Contents/MacOS"
mkdir -p "$dest" "$app/Contents/Resources" "$stage/AppIcon.iconset"
swiftc scripts/mac-icon.swift -o "$stage/mac-icon"
"$stage/mac-icon" "$stage/AppIcon.iconset"
iconutil -c icns "$stage/AppIcon.iconset" -o "$app/Contents/Resources/AppIcon.icns"
cp macos/RegionalVPNClient/.build/release/RegionalVPNClient "$dest/"
cat > "$app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>RegionalVPNClient</string>
<key>CFBundleIdentifier</key><string>com.regionalvpn.nativepreview</string>
<key>CFBundleName</key><string>经纬内测</string>
<key>CFBundleDisplayName</key><string>经纬内测</string>
<key>CFBundleIconFile</key><string>AppIcon</string>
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
archive="RegionalVPN-Native-$(uname -m).zip"
ditto -c -k --keepParent --norsrc "$app" "$stage/$archive"
mv "$stage/$archive" output/
(cd output && shasum -a 256 "$archive" > "$archive.sha256")
echo "output/$archive"
