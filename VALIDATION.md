# Release validation

This is a candidate, not an accepted production release. The earlier v2.0.1 installation on Debian 13/PPTP showed successful HTTP responses for domestic and foreign destinations, predicted routes, active packet counters and reconnect. Those observations do not constitute testing of this generalized installer.

## Before stable release (disposable VM or local recovery console)

- [ ] Fresh install, Iran profile, actual on-link DNS and PPTP.
- [ ] Verify `nft -c` checks, no unexpected modifications to Docker or other tables.
- [ ] Test two domestic and two international destinations using `curl -4` and actual packet capture on LAN and PPP. Remember encrypted VPN carrier traffic also appears on LAN.
- [ ] Verify manual IP and CIDR add/remove (new connections, inspect and capture).
- [ ] Verify manual profile with no RIPE or Arvan fetch.
- [ ] Switch PPTP server IP and reconnect while preserving interface; repeat route and DNS checks.
- [ ] Test reconnect, DHCP gateway change, reboot, timer refresh, failure rollback and uninstall.
- [ ] Verify DNS guard behavior, IPv6 scope, disconnected-VPN behavior and shared-IP collision limits.
- [ ] Compare CPU, DNS cold/warm latency, RSS and kernel memory before/after.
- [ ] Confirm ordinary host and container access, especially local SSH; no claim about container split routing.

Record OS/package versions, sanitized results, capture summary and pass/fail. Never publish raw network logs, host addresses or credentials. The four implemented NetworkManager classifiers must each pass live tests. The generic kernel test is not a VPN handshake.

## Compatibility release gates

- CI: Python 3.10/3.12/3.13 unit tests, Debian 13/Ubuntu 24.04/Fedora 43/Arch package + nftset smoke, isolated actual TCP egress for main and policy default routes.
- Live matrix: Debian, Ubuntu, Fedora and Arch × PPTP, L2TP, OpenVPN TUN, native WireGuard; separately test WireGuard main and policy defaults. Every cell starts UNTESTED. Record unsupported OS/plugin/package combinations explicitly rather than assuming success.
- For every cell: preflight, fresh install, `sudo bash tests/live-acceptance.sh LAN VPN DIRECT_DOMAIN VPN_DOMAIN`, manual IP/CIDR, reconnect, new server/tunnel IP, reboot, rollback, DNS/IPv6 behavior. Requires real VPN test peers and local console; never use production credentials or publish captures.
- Default Ubuntu/Fedora DNS layouts, SELinux/firewalld, and package capabilities must be validated in VMs. CI containers are not full OS acceptance.
- Never mark a protocol or OS supported merely because a mocked classifier or package smoke passed.

## Real tunnel and full-host release gates

See [VM acceptance guide](tests/VM_ACCEPTANCE.md). The real-vpn CI matrix adds locally established WireGuard (main and policy routes), OpenVPN TLS TUN, PPTP/PPP and bare L2TP/PPP transport tests. The legacy transport fixtures are deliberately isolated and do not test PPTP MPPE or L2TP/IPsec. CI does not establish NetworkManager plugin or full-system compatibility. Full-host evidence must be recorded per distribution and protocol; all such candidate cells remain pending until measured. Do not treat package/transport CI as a stable release certification.
