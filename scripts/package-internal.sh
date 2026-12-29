#!/usr/bin/env bash
# Local test kit only. Always copy from an allowlist, never archive the working directory.
set -euo pipefail
cd "$(dirname "$0")/.."
./scripts/verify.sh
./scripts/build-browser.sh
mkdir -p output
stage="$(mktemp -d "$PWD/output/stage.XXXXXX")"
trap 'rm -rf "$stage"' EXIT
kit="$stage/RegionalVPN-0.3"
backend="$kit/backend"
app="$kit/clients/RegionalVPN-Preview.app"
mkdir -p "$kit/clients" "$backend/service/control_plane/web" "$backend/service/gateway" "$backend/scripts"
./scripts/build-macos.sh
ditto -x -k "output/RegionalVPN-Native-$(uname -m).zip" "$stage/mac"
mv "$stage/mac/RegionalVPN-Native.app" "$app"
cp scripts/start-local.sh "$backend/scripts/"
cp service/requirements-runtime.txt "$backend/service/"
cp service/control_plane/{__init__,accounts,auth,config,connections,database,errors,factory,local,locations,models,operator_api,provision,query_service,schemas,security,time_utils}.py "$backend/service/control_plane/"
cp service/gateway/{__init__.py,bootstrap.sh,agent.py} "$backend/service/gateway/"
cp service/control_plane/web/{*.html,*.js,*.svg,*.css} "$backend/service/control_plane/web/"
cp output/RegionalVPN{,-arm64}.exe "$kit/clients/"
cp output/RegionalVPN-{chromium,firefox}.zip{,.sha256} "$kit/clients/"
if [[ -n "${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}" ]]; then
  cp output/RegionalVPN-Android.apk "$kit/clients/"
fi
cp docs/internal-test.md "$kit/README.md"
cp docs/domains-and-ikev2.{md,html} "$kit/"
cp docs/{windows-cloud-test,browser,android-compatibility}.md "$kit/"
# Keep relative documentation links valid in the flat, offline test kit.
for guide in release clients; do
  sed 's|\.\./macos/RegionalVPNClient/README\.md|macos.md|g' "docs/$guide.md" > "$kit/$guide.md"
done
sed 's|\.\./\.\./docs/release\.md|release.md|g' macos/RegionalVPNClient/README.md > "$kit/macos.md"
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
