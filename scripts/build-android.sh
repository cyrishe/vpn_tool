#!/usr/bin/env bash
# Internal APK only. Release keys are never requested by this script.
set -euo pipefail
cd "$(dirname "$0")/.."
sdk="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}"
if [[ ! -x "$sdk/build-tools/35.0.0/apksigner" || ! -f "$sdk/platforms/android-35/android.jar" ]]; then
  echo "请设置 ANDROID_HOME 并安装 SDK Platform 35 和 Build Tools 35.0.0。" >&2
  exit 1
fi
if [[ -n "${JAVA_HOME:-}" ]]; then export PATH="$JAVA_HOME/bin:$PATH"; fi
mkdir -p output
stage="$(mktemp -d "$PWD/output/android.XXXXXX")"
trap 'rm -rf "$stage"' EXIT
project="$PWD/clients/android"
pkg="com/regionalvpn/client"
javac --release 8 -encoding UTF-8 -d "$stage" \
  "$project/app/src/main/java/$pkg/Rules.java" "$project/app/src/test/java/$pkg/RulesTest.java"
java -ea -cp "$stage" com.regionalvpn.client.RulesTest
"${GRADLE_BIN:-$project/gradlew}" -p "$project" --max-workers=2 --console=plain \
  "-PcontrolOrigin=${VPN_PUBLIC_URL:-http://127.0.0.1:8765}" :app:assembleDebug
apk="$project/app/build/outputs/apk/debug/app-debug.apk"
"$sdk/build-tools/35.0.0/apksigner" verify --verbose "$apk"
"$sdk/build-tools/35.0.0/zipalign" -c 4 "$apk"
cp "$apk" output/RegionalVPN-Android.apk
(cd output && shasum -a 256 RegionalVPN-Android.apk > RegionalVPN-Android.apk.sha256)
echo "output/RegionalVPN-Android.apk"
