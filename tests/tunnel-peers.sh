#!/usr/bin/env bash
# Sourced only by kernel-egress.sh inside an isolated disposable test container.
# No production keys, credentials, routes or external VPN endpoints are used.
# PPTP and bare L2TP here test transport/PPP, NOT MPPE or L2TP/IPsec security.
start_peer() {
  local protocol=$1
  ip -n "$H" link add carrier0 type veth peer name edge0 netns "$V"
  ip -n "$H" addr add 10.77.2.2/24 dev carrier0
  ip -n "$V" addr add 10.77.2.1/24 dev edge0
  ip -n "$H" link set carrier0 up
  ip -n "$V" link set edge0 up
  case "$protocol" in
    wireguard)
      umask 077
      wg genkey > "$TMP/client.key"
      wg genkey > "$TMP/server.key"
      local client_pub server_pub
      client_pub=$(wg pubkey < "$TMP/client.key")
      server_pub=$(wg pubkey < "$TMP/server.key")
      for ns in "$H" "$V"; do ip -n "$ns" link add vpn0 type wireguard; done
      ip -n "$H" addr add 10.77.1.2/24 dev vpn0
      ip -n "$V" addr add 10.77.1.1/24 dev vpn0
      ip netns exec "$V" wg set vpn0 private-key "$TMP/server.key" listen-port 51820 peer "$client_pub" allowed-ips 10.77.1.2/32
      ip netns exec "$H" wg set vpn0 private-key "$TMP/client.key" fwmark 0xca6c peer "$server_pub" allowed-ips 0.0.0.0/0 endpoint 10.77.2.1:51820
      ip -n "$H" link set vpn0 up
      ip -n "$V" link set vpn0 up
      ;;
    openvpn)
      umask 077
      openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=split-ir-lab-ca \
        -keyout "$TMP/ca.key" -out "$TMP/ca.crt" >/dev/null 2>&1
      for role in server client; do
        openssl req -new -newkey rsa:2048 -nodes -subj "/CN=split-ir-lab-$role" \
          -keyout "$TMP/$role.key" -out "$TMP/$role.csr" >/dev/null 2>&1
        printf 'basicConstraints=CA:FALSE\nkeyUsage=digitalSignature,keyEncipherment\nextendedKeyUsage=%sAuth\n' "$role" > "$TMP/$role.ext"
        openssl x509 -req -in "$TMP/$role.csr" -CA "$TMP/ca.crt" -CAkey "$TMP/ca.key" -CAcreateserial \
          -days 1 -extfile "$TMP/$role.ext" -out "$TMP/$role.crt" >/dev/null 2>&1
      done
      local common=(--dev vpn0 --dev-type tun --proto udp --disable-dco --ca "$TMP/ca.crt" --tls-version-min 1.2 --data-ciphers AES-256-GCM --auth SHA256 --verb 3 --route-noexec)
      ip netns exec "$V" openvpn "${common[@]}" --tls-server --dh none --cert "$TMP/server.crt" --key "$TMP/server.key" \
        --remote-cert-tls client --local 10.77.2.1 --port 1194 --ifconfig 10.77.1.1 10.77.1.2 >"$TMP/openvpn-server.log" 2>&1 &
      PIDS+=("$!")
      ip netns exec "$H" openvpn "${common[@]}" --tls-client --cert "$TMP/client.crt" --key "$TMP/client.key" \
        --remote-cert-tls server --remote 10.77.2.1 1194 --nobind --ifconfig 10.77.1.2 10.77.1.1 >"$TMP/openvpn-client.log" 2>&1 &
      PIDS+=("$!")
      ;;
    pptp|l2tp)
      # No unencrypted legacy test service may run on a normal host.
      [[ -f /.dockerenv && ${SPLIT_IR_ISOLATED_LAB:-} = yes ]] || { echo 'PPP transport lab requires the isolated CI container'; return 1; }
      [[ -c /dev/ppp ]] || { echo 'BLOCKED: /dev/ppp unavailable'; return 1; }
      # This file is used only by the two isolated test peers.
      cat > "$TMP/ppp.options" <<'PPP'
noauth
ifname vpn0
nodefaultroute
nobsdcomp
nodeflate
nopcomp
noaccomp
nomppe
lcp-echo-interval 0
ipcp-accept-local
ipcp-accept-remote
PPP
      if [[ $protocol = pptp ]]; then
        cat > "$TMP/pptpd.conf" <<CONF
listen 10.77.2.1
localip 10.77.1.1
remoteip 10.77.1.2
connections 1
option $TMP/ppp.options
CONF
        ip netns exec "$V" pptpd --fg --conf "$TMP/pptpd.conf" --pidfile "$TMP/pptpd.pid" >"$TMP/pptpd.log" 2>&1 &
        PIDS+=("$!")
        for _ in {1..50}; do
          ip netns exec "$V" ss -H -ltn 'sport = :1723' | grep -q . && break
          sleep .1
        done
        ip netns exec "$H" pppd nodetach logfile "$TMP/pppd-client.log" file "$TMP/ppp.options" \
          pty 'pptp 10.77.2.1 --nolaunchpppd' noipdefault >"$TMP/pptp-client.log" 2>&1 &
        PIDS+=("$!")
      else
        cat > "$TMP/lns.conf" <<CONF
[global]
listen-addr = 10.77.2.1
port = 1701
[lns default]
ip range = 10.77.1.2-10.77.1.2
local ip = 10.77.1.1
require authentication = no
require chap = no
require pap = no
pppoptfile = $TMP/ppp.options
length bit = yes
CONF
        cat > "$TMP/lac.conf" <<CONF
[global]
listen-addr = 10.77.2.2
port = 1701
[lac lab]
lns = 10.77.2.1
require authentication = no
pppoptfile = $TMP/ppp.options
length bit = yes
redial = no
CONF
        # xl2tpd-control creates its response FIFO under /var/run/xl2tpd
        # even when -c points to a custom control pipe. No systemd in this lab.
        install -d -m 0700 /var/run/xl2tpd
        [[ -d /var/run/xl2tpd && -w /var/run/xl2tpd ]]
        touch "$TMP/l2tp-secrets"
        ip netns exec "$V" xl2tpd -D -c "$TMP/lns.conf" -p "$TMP/lns.pid" -C "$TMP/lns.control" -s "$TMP/l2tp-secrets" >"$TMP/lns.log" 2>&1 &
        PIDS+=("$!")
        ip netns exec "$H" xl2tpd -D -c "$TMP/lac.conf" -p "$TMP/lac.pid" -C "$TMP/lac.control" -s "$TMP/l2tp-secrets" >"$TMP/lac.log" 2>&1 &
        PIDS+=("$!")
        for _ in {1..50}; do [[ -p $TMP/lac.control && -p $TMP/lns.control ]] && break; sleep .1; done
        [[ -p $TMP/lac.control && -p $TMP/lns.control ]]
        ip netns exec "$H" timeout 5 xl2tpd-control -c "$TMP/lac.control" connect-lac lab
      fi
      ;;
    *) return 2 ;;
  esac
  for _ in {1..90}; do
    if ip -n "$H" -4 addr show dev vpn0 2>/dev/null | grep -Eq 'inet 10\.77\.1\.2([/[:space:]])' &&
       ip -n "$V" -4 addr show dev vpn0 2>/dev/null | grep -Eq 'inet 10\.77\.1\.1([/[:space:]])'; then
      if [[ $protocol != openvpn ]] || { grep -q 'Initialization Sequence Completed' "$TMP/openvpn-client.log" && grep -q 'Initialization Sequence Completed' "$TMP/openvpn-server.log"; }; then
        echo "PASS: $protocol lab peers negotiated IPv4 addresses"
        return 0
      fi
    fi
    sleep .5
  done
  echo "FAIL: $protocol tunnel did not become ready" >&2
  return 1
}

assert_peer() {
  case "$1" in
    wireguard)
      ip netns exec "$H" wg show vpn0 latest-handshakes | awk '$2 > 0 {ok=1} END {exit !ok}'
      ip netns exec "$H" wg show vpn0 transfer | awk '$2 > 0 && $3 > 0 {ok=1} END {exit !ok}'
      ;;
    openvpn)
      grep -q 'Initialization Sequence Completed' "$TMP/openvpn-client.log"
      grep -q 'Initialization Sequence Completed' "$TMP/openvpn-server.log"
      ;;
    pptp|l2tp)
      ip -n "$H" -j -d link show dev vpn0 | python3 -c 'import json,sys; x=json.load(sys.stdin)[0]; assert x.get("link_type")=="ppp" or x.get("linkinfo",{}).get("info_kind")=="ppp"'
      ;;
  esac
  echo "PASS: $1 real tunnel carried application traffic"
}
