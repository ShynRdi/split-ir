#!/usr/bin/env bash
# Run only after a fresh candidate installation in a disposable VM/local console.
# Requires tcpdump, curl, dig. No packet payload is saved or displayed.
set -Eeuo pipefail
[[ $EUID -eq 0 && $# -eq 4 ]] || { echo "Usage: sudo bash tests/live-acceptance.sh LAN VPN DIRECT_DOMAIN VPN_DOMAIN"; exit 2; }
LAN=$1 VPN=$2 DIRECT=$3 FOREIGN=$4
for dev in "$LAN" "$VPN"; do
  [[ $dev =~ ^[A-Za-z0-9_][A-Za-z0-9_-]{0,14}$ ]] || exit 2
  ip link show dev "$dev" >/dev/null
done
[[ $LAN != "$VPN" ]] || exit 2
for cmd in tcpdump timeout curl dig; do command -v "$cmd" >/dev/null; done
TMP=$(mktemp -d)
PIDS=()
cleanup() {
  for pid in "${PIDS[@]}"; do kill "$pid" 2>/dev/null || true; done
  rm -rf "$TMP"
}
trap cleanup EXIT
probe() {
  local domain=$1 expected=$2 other=$3 ip code
  [[ $domain =~ ^[A-Za-z0-9][A-Za-z0-9.-]*[A-Za-z0-9]$ ]] || return 2
  ip=$(dig @127.0.0.1 +short +time=3 +tries=1 "$domain" A | awk '/^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$/ {print; exit}')
  [[ -n $ip ]] || { echo "FAIL: no DNS answer for $domain"; return 1; }
  for dev in "$expected" "$other"; do
    : > "$TMP/$dev.out"; : > "$TMP/$dev.err"
    timeout 12 tcpdump -i "$dev" -nn -l -s 96 -c 1 "ip and dst host $ip and tcp dst port 443 and tcp[tcpflags] & (tcp-syn|tcp-ack) == tcp-syn" >"$TMP/$dev.out" 2>"$TMP/$dev.err" &
    PIDS+=("$!")
  done
  for dev in "$expected" "$other"; do
    for _ in {1..30}; do grep -q 'listening on' "$TMP/$dev.err" && break; sleep .1; done
    grep -q 'listening on' "$TMP/$dev.err" || { echo "FAIL: capture unavailable on $dev"; return 1; }
  done
  code=$(curl -4 --noproxy '*' --resolve "$domain:443:$ip" -sS -o /dev/null --connect-timeout 4 --max-time 6 -w '%{http_code}' "https://$domain")
  for pid in "${PIDS[@]}"; do wait "$pid" || true; done
  PIDS=()
  [[ $code =~ ^[1-5][0-9][0-9]$ && -s $TMP/$expected.out && ! -s $TMP/$other.out ]] || { echo "FAIL: $domain HTTP=$code expected egress=$expected"; return 1; }
  echo "PASS: $domain HTTP=$code actual SYN egress=$expected; no matching SYN on $other"
}
probe "$DIRECT" "$LAN" "$VPN"
probe "$FOREIGN" "$VPN" "$LAN"
echo 'PASS: fresh host connections used expected physical and tunnel interfaces.'
