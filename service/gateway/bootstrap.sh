#!/bin/bash
# Dedicated Debian/Ubuntu exit or a control host with no pre-existing IPsec.
set -euo pipefail
endpoint=$1
email=$2
dir=/opt/regional-vpn
export DEBIAN_FRONTEND=noninteractive
umask 077
test "$(id -u)" = 0
command -v apt-get
command -v systemctl
if [[ ! -f "$dir/managed" ]] && { command -v swanctl || command -v ipsec; }; then
  echo 'Refusing to modify an existing IPsec installation' >&2
  exit 1
fi
install -d -m 0700 "$dir"
touch "$dir/managed"
if [[ "$3" == shared ]]; then touch "$dir/shared"; fi
apt-get update -qq </dev/null
apt-get install -y -qq charon-systemd strongswan-swanctl libcharon-extra-plugins \
  libstrongswan-extra-plugins python3-venv iptables openssl ca-certificates </dev/null
python3 -m venv "$dir/venv"
"$dir/venv/bin/pip" install -q 'vici==5.9.11.post1' 'certbot>=5.4,<7' </dev/null
cat > "$dir/agent.py" <<'PYTHON_NODE'
__AGENT_SOURCE__
PYTHON_NODE

# A preinstalled lego v5 binary opts IP nodes into TLS-ALPN on a free TCP 443.
# Keep existing web servers and their Docker port 80 mappings untouched.
if [[ "$endpoint" =~ ^[0-9.]+$ && -x "$dir/lego" ]]; then
  printf '%s\n' "$endpoint" > "$dir/endpoint"
  printf '%s\n' "$email" > "$dir/contact"
  cat > "$dir/renew-ip" <<'RENEW'
#!/bin/bash
set -euo pipefail
umask 077
cd /opt/regional-vpn
ip=$(cat endpoint)
file="acme/certificates/$ip"
if ! openssl x509 -in "$file.crt" -checkend 172800 -noout >/dev/null 2>&1; then
  ./lego run --accept-tos --email "$(cat contact)" --path "$PWD/acme" --tls \
    --domains "$ip" --profile shortlived --key-type RSA2048 --renew-days 2 --no-bundle
fi
openssl x509 -in "$file.crt" -checkend 300 -noout
openssl verify -verify_ip "$ip" -untrusted "$file.issuer.crt" "$file.crt"
if [[ "$#" == 0 ]] && cmp -s "$file.crt" /etc/swanctl/x509/regional.pem &&
   [[ -f /opt/regional-vpn/loaded ]] && cmp -s "$file.crt" /opt/regional-vpn/loaded; then
  exit 0
fi
install -m 0600 "$file.key" /etc/swanctl/private/regional.pem
# swanctl loads one CA certificate per file, including cross-signed issuers.
awk '/-----BEGIN CERTIFICATE-----/{n++} n{print > ("/etc/swanctl/x509ca/regional-chain-" n ".pem")}' "$file.issuer.crt"
install -m 0644 "$file.crt" /etc/swanctl/x509/regional.pem
if [[ "$#" == 0 ]]; then
  swanctl --load-creds
  swanctl --load-conns
  install -m 0600 "$file.crt" /opt/regional-vpn/loaded
fi
RENEW
  chmod 700 "$dir/renew-ip"
  "$dir/renew-ip" initial
  renew_command="$dir/renew-ip"
else
# This node owns the private key. Existing web servers can share an ACME webroot.
set -- --standalone
if test -d /var/www/regional-acme; then
  set -- --webroot -w /var/www/regional-acme
fi
if [[ "$endpoint" =~ ^[0-9.]+$ ]]; then
  set -- "$@" --ip-address "$endpoint" --preferred-profile shortlived
else
  set -- "$@" -d "$endpoint"
fi
"$dir/venv/bin/certbot" certonly -n --agree-tos -m "$email" --cert-name regional-ike \
  --keep-until-expiring --key-type rsa --rsa-key-size 2048 "$@" </dev/null
cat > "$dir/certificates" <<'CERTS'
#!/bin/bash
set -eu
live=/etc/letsencrypt/live/regional-ike
openssl x509 -checkend 300 -noout -in "$live/cert.pem"
install -m 0600 "$live/privkey.pem" /etc/swanctl/private/regional.pem
install -m 0644 "$live/cert.pem" /etc/swanctl/x509/regional.pem
install -m 0644 "$live/chain.pem" /etc/swanctl/x509ca/regional.pem
if [[ "$#" == 0 ]]; then
  swanctl --load-creds
  swanctl --load-conns
fi
CERTS
chmod 700 "$dir/certificates"
"$dir/certificates" initial
renew_command="$dir/venv/bin/certbot renew -q --cert-name regional-ike --deploy-hook $dir/certificates"
fi
mkdir -p /etc/swanctl/conf.d
grep -Eq '^[[:space:]]*include[[:space:]]+conf.d/\*\.conf' /etc/swanctl/swanctl.conf ||
  echo 'include conf.d/*.conf' >>/etc/swanctl/swanctl.conf
cat >/etc/swanctl/conf.d/regional.conf <<CONF
connections {
  regional {
    version = 2
    pools = regional-v4
    unique = replace
    fragmentation = yes
    encap = yes
    dpd_delay = 30s
    send_cert = always
    proposals = aes256-sha256-modp2048,aes128-sha256-modp2048,aes256-sha256-ecp256,aes128gcm16-prfsha256-ecp256
    local {
      auth = pubkey
      certs = regional.pem
      id = $endpoint
    }
    remote {
      auth = eap-mschapv2
      eap_id = %any
    }
    children {
      internet {
        local_ts = 0.0.0.0/0
        esp_proposals = aes256-sha256,aes128-sha256,aes128gcm16,aes256gcm16
        dpd_action = clear
      }
    }
  }
}
pools {
  regional-v4 {
    addrs = 10.89.0.0/20
    dns = 223.5.5.5,119.29.29.29
  }
}
CONF
cat > "$dir/network" <<'NETWORK'
#!/bin/bash
set -eu
subnet=10.89.0.0/20
rule() {
  local table=$1 chain=$2
  shift 2
  iptables -w -t "$table" -C "$chain" "$@" 2>/dev/null ||
    iptables -w -t "$table" -I "$chain" 1 "$@"
}
if ! iptables -w -S RV_EGRESS >/dev/null 2>&1; then
  iptables -w -N RV_EGRESS
fi
rule filter RV_EGRESS -m policy --dir in --pol ipsec -j ACCEPT
for range in 0.0.0.0/8 10.0.0.0/8 100.64.0.0/10 127.0.0.0/8 169.254.0.0/16 172.16.0.0/12 192.168.0.0/16 224.0.0.0/4; do
  rule filter RV_EGRESS -d "$range" -j DROP
done
if ! iptables -w -S RV_LOCAL >/dev/null 2>&1; then
  iptables -w -N RV_LOCAL
fi
rule filter RV_LOCAL -j DROP
# Leave HTTPS on the shared backend subject to the host's existing firewall.
if test -e /opt/regional-vpn/shared; then
  rule filter RV_LOCAL -p tcp --dport 443 -j RETURN
fi
rule filter INPUT -s "$subnet" -m policy --dir in --pol ipsec -j RV_LOCAL
rule filter FORWARD -s "$subnet" -j RV_EGRESS
rule filter FORWARD -d "$subnet" -m policy --dir out --pol ipsec -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
rule nat POSTROUTING -s "$subnet" -m policy --dir out --pol none -j MASQUERADE
sysctl -w net.ipv4.ip_forward=1
NETWORK
chmod 700 "$dir/network"
cat >/etc/systemd/system/regional-network.service <<'UNIT'
[Unit]
After=network-online.target
Before=strongswan.service
[Service]
Type=oneshot
ExecStart=/opt/regional-vpn/network
RemainAfterExit=yes
[Install]
WantedBy=multi-user.target
UNIT
for task in sync renew; do
  if [[ "$task" == sync ]]; then
    cmd="$dir/venv/bin/python $dir/agent.py --tick"
    every=5s
  else
    cmd="$renew_command"
    every=8h
  fi
  cat >"/etc/systemd/system/regional-$task.service" <<UNIT
[Unit]
After=strongswan.service
[Service]
Type=oneshot
ExecStart=$cmd
UNIT
  cat >"/etc/systemd/system/regional-$task.timer" <<UNIT
[Timer]
OnBootSec=10s
OnUnitActiveSec=$every
AccuracySec=1s
[Install]
WantedBy=timers.target
UNIT
done
systemctl daemon-reload
systemctl enable --now regional-network.service strongswan.service
swanctl --load-all </dev/null
systemctl enable --now regional-sync.timer regional-renew.timer
swanctl --stats | grep 'eap-mschapv2'
swanctl --stats | grep 'eap-identity'
"$dir/venv/bin/python" "$dir/agent.py" --tick
