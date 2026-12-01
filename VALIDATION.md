# Release validation

This is a candidate, not an accepted production release. The earlier v2.0.1 installation on Debian 13/PPTP showed successful HTTP responses for domestic and foreign destinations, predicted routes, active packet counters and reconnect. Those observations do not constitute testing of this generalized installer.

## Before stable release (live Debian 13 VM or local recovery console)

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

Record OS/package versions, sanitized results, capture summary and pass/fail. Never publish raw network logs, host addresses or credentials. L2TP, OpenVPN, WireGuard, IKEv2 and other architectures require their own test matrix and implementation changes before a support claim.
