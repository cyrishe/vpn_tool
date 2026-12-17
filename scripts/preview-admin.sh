#!/usr/bin/env bash
# Local demo only. Both pages share a loopback-only development database.
set -Eeuo pipefail
umask 077
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
preview="$root/.runtime/admin-preview"
mkdir -p "$preview"
chmod 700 "$preview"
if [[ ! -e "$preview/token" ]]; then
  python3 - "$preview/token" <<'PY'
import secrets
import sys
with open(sys.argv[1], "x") as token:
    token.write("vpn_admin_" + secrets.token_urlsafe(32))
PY
fi
chmod 600 "$preview/token"
export VPN_ADMIN_TOKEN="$(cat "$preview/token")"
export VPN_ENVIRONMENT=development
export VPN_DATABASE_URL="sqlite:///$preview/console.db"
cd "$root/service"
printf '%s\n' '模拟客户端 http://127.0.0.1:8018/' '本地管理后台 http://127.0.0.1:8018/admin'
printf '在另一个终端复制本地密钥  pbcopy < %q\n' "$preview/token"
exec python3 -m uvicorn control_plane.app:app --host 127.0.0.1 --port 8018
