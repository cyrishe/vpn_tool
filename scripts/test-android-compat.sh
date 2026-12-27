#!/usr/bin/env bash
# Host JVM only. Does not connect to a phone, log in or provision a VPN.
set -euo pipefail
cd "$(dirname "$0")/.."
sdks="${1:-30,31,32,33,34,35,36,37}"
if [[ $# -gt 1 || ! "$sdks" =~ ^3[0-7](,3[0-7])*$ ]]; then
  echo "请指定 API 30 至 37，用逗号分隔。例如 ./scripts/test-android-compat.sh 30,33,35" >&2
  exit 2
fi
project="$PWD/clients/android"
"${GRADLE_BIN:-$project/gradlew}" -p "$project" --max-workers=2 --console=plain \
  -PcompatTests -Pandroid.useAndroidX=true "-PcompatSdks=$sdks" \
  :app:testDebugUnitTest --tests '*.ClientCompatibilityTest'

# Check for excluded or skipped SDKs as well as failures.
python3 - "$sdks" "$project/app/build/test-results/testDebugUnitTest" <<'PY'
import sys
from pathlib import Path
from xml.etree import ElementTree

sdks = sorted(set(sys.argv[1].split(",")))
xml = Path(sys.argv[2]) / "TEST-com.regionalvpn.client.ClientCompatibilityTest.xml"
suite = ElementTree.parse(xml).getroot()
tests = suite.findall("testcase")
if len(tests) != 2 * len(sdks) or any(
    t.find(tag) is not None for t in tests for tag in ("failure", "error", "skipped")
):
    raise SystemExit(f"未完整覆盖所选系统，请检查 JDK 版本及测试结果 {xml}")
print(f"Android API {', '.join(sdks)} 共 {len(tests)} 项软件模拟测试通过。未建立系统 VPN。")
PY
