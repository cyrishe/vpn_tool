#!/bin/bash
# Install only the /vpn/ location on the existing HTTPS server.
set -euo pipefail
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
umask 077
cd "$(dirname "$0")"
[[ $EUID == 0 ]] || { echo 'Run with sudo.' >&2; exit 1; }
site=/etc/nginx/conf.d/ngx.conf
snippet=/etc/nginx/snippets/regional-vpn.conf
anchor='    include /etc/nginx/snippets/cec-poc.conf;'
line="    include $snippet;"
domain=ai-agent.kingdomai.com
code=$(curl --noproxy '*' -sS -o /dev/null --max-time 5 -w '%{http_code}' \
  -H "Host: $domain" http://127.0.0.1:11132/)
[[ $code == 401 ]] || { echo 'Backend did not require authentication.' >&2; exit 1; }
nginx -t
if grep -Fqx "$line" "$site" && cmp -s regional-vpn.conf "$snippet"; then
    echo 'Configuration already installed.'
    systemctl reload nginx
    exit 0
fi
[[ $(grep -Fxc "$anchor" "$site") == 1 && ! -e $snippet && ! -L $snippet ]]
if grep -Eq 'location .* /vpn(/| |$)|regional-vpn\.conf' "$site"; then
    echo 'Existing VPN location detected, refusing to overwrite.' >&2
    exit 1
fi
backup=$(mktemp -d /etc/nginx/backup-vpn.XXXXXX)
cp -p "$site" "$backup/ngx.conf"
echo "Backup in $backup"
rollback() {
    cp -p "$backup/ngx.conf" "$site"
    rm -f "$snippet"
    nginx -t && systemctl reload nginx
    echo 'Restored original nginx configuration.' >&2
}
trap rollback ERR
install -o root -g root -m 0644 regional-vpn.conf "$snippet"
sed -i '\|^    include /etc/nginx/snippets/cec-poc\.conf;$|a\    include /etc/nginx/snippets/regional-vpn.conf;' "$site"
grep -Fqx "$line" "$site"
nginx -t
systemctl reload nginx
probe() {
    curl --noproxy '*' -sS -o /dev/null --resolve "$domain:443:127.0.0.1" \
        --max-time 5 -w '%{http_code}' "https://$domain$1"
}
for i in {1..10}; do
    if [[ $(probe /vpn/) == 401 ]]; then break; fi
    sleep 0.5
done
[[ $(probe /vpn/) == 401 ]]
[[ $(probe /vpn/v2/admin/status) == 401 ]]
[[ $(probe /fin_agent/health) == 200 ]]
trap - ERR
echo "https://$domain/vpn/ OK"
