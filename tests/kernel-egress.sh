#!/usr/bin/env bash
# Isolated real kernel egress; veth is a stand-in, other modes use real peers.
# Not a full NetworkManager or host lifecycle acceptance test.
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo 'Run as root in a disposable Linux test runner'; exit 1; }
MODE="${1:-main}"
[[ $MODE = main || $MODE = policy ]] || exit 2
PROTOCOL="${2:-veth}"
case "$PROTOCOL" in veth|wireguard|openvpn|pptp|l2tp) ;; *) exit 2;; esac
[[ $PROTOCOL = veth || $PROTOCOL = wireguard || $MODE = main ]] || exit 2
cd "$(dirname "$0")/.."
H="sir-h-$$"; L="sir-l-$$"; V="sir-v-$$"
TMP=$(mktemp -d)
PIDS=()
cleanup() {
  local rc=$?
  if (( rc != 0 )); then for log in "$TMP"/*.log; do [[ ! -f $log ]] || { echo "=== $(basename "$log") ==="; tail -40 "$log"; }; done; fi
  for ns in "$H" "$L" "$V"; do ip netns pids "$ns" 2>/dev/null | xargs -r kill 2>/dev/null || true; done
  for pid in "${PIDS[@]}"; do kill "$pid" 2>/dev/null || true; done
  for ns in "$H" "$L" "$V"; do ip netns del "$ns" 2>/dev/null || true; done
  rm -rf "$TMP"
}
trap cleanup EXIT
for ns in "$H" "$L" "$V"; do ip netns add "$ns"; ip -n "$ns" link set lo up; done
ip -n "$H" link add lan0 type veth peer name edge0 netns "$L"
ip -n "$H" addr add 10.77.0.2/24 dev lan0
ip -n "$H" link set lan0 up
ip -n "$L" addr add 10.77.0.1/24 dev edge0
ip -n "$L" link set edge0 up
if [[ $PROTOCOL = veth ]]; then
  ip -n "$H" link add vpn0 type veth peer name edge0 netns "$V"
  ip -n "$H" addr add 10.77.1.2/24 dev vpn0
  ip -n "$V" addr add 10.77.1.1/24 dev edge0
  ip -n "$H" link set vpn0 up
  ip -n "$V" link set edge0 up
else
  source tests/tunnel-peers.sh
  start_peer "$PROTOCOL"
fi
for ns in "$L" "$V"; do
  ip -n "$ns" addr add 198.18.0.10/32 dev lo
  ip -n "$ns" addr add 198.18.0.20/32 dev lo
  mkdir "$TMP/$ns"
  echo "$ns" > "$TMP/$ns/index.html"
  ip netns exec "$ns" python3 -m http.server 8080 --bind 0.0.0.0 --directory "$TMP/$ns" >"$TMP/$ns.log" 2>&1 &
  PIDS+=("$!")
done
ip -n "$H" route add default via 10.77.0.1 dev lan0 metric 100
if [[ $MODE = main ]]; then
  ip -n "$H" route add default via 10.77.1.1 dev vpn0 metric 50
else
  ip -n "$H" route add default via 10.77.1.1 dev vpn0 table 51820
  ip -n "$H" rule add pref 32764 table main suppress_prefixlength 0
  ip -n "$H" rule add pref 32765 not fwmark 0xca6c table 51820
fi
ip netns exec "$H" sysctl -qw net.ipv4.conf.lan0.rp_filter=2
ip -n "$H" route add table 51821 default via 10.77.0.1 dev lan0 onlink
ip -n "$H" rule add priority 110 fwmark 0x40000000/0x40000000 table 51821
python3 - "$TMP/rules.nft" <<'PY'
import pathlib, sys, types, install
net={'LAN':'lan0','PPP':'vpn0','DNS':'10.77.0.1','SUBNET':'10.77.0.0/24'}
base=install.render(pathlib.Path('src/split-ir.sh.in').read_text(), net, 'manual')
base=base.split("cat > \"$RULES\" <<'NFT'\n",1)[1].split('\nNFT\n',1)[0]+'\n'
mod=types.ModuleType('core')
exec(compile(install.render(pathlib.Path('src/split-ir-v2.py.in').read_text(),net,'manual'),'core','exec'),mod.__dict__)
pathlib.Path(sys.argv[1]).write_text(mod.persistent(base,['198.18.0.10/32']))
PY
ip netns exec "$H" nft -c -f "$TMP/rules.nft"
ip netns exec "$H" nft -f "$TMP/rules.nft"
probe() { ip netns exec "$H" curl --noproxy '*' -4fsS --connect-timeout 2 --max-time 4 --retry 4 --retry-connrefused "http://$1:8080/"; }
[[ $(probe 198.18.0.10) = "$L" ]]
[[ $(probe 198.18.0.20) = "$V" ]]
ip netns exec "$H" nft add element ip split_ir v2_force_ipv4 '{ 198.18.0.10 }'
[[ $(probe 198.18.0.10) = "$V" ]]
ip netns exec "$H" nft delete element ip split_ir v2_force_ipv4 '{ 198.18.0.10 }'
ip netns exec "$H" nft add element ip split_ir iran_ipv4 '{ 198.18.0.20 }'
[[ $(probe 198.18.0.20) = "$L" ]]
if [[ $PROTOCOL != veth ]]; then assert_peer "$PROTOCOL"; fi
ip netns exec "$H" nft list chain ip split_ir route_out
echo "PASS: $MODE default, actual direct/VPN egress, force-VPN precedence and learned-set path ($PROTOCOL lab)"
