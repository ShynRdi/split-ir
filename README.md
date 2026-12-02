# Split-IR

**Experimental macOS L2TP backend:** [macOS installation, smoke test, manual configuration and recovery](backends/macos/README.md). The Linux installer and its support matrix below are unchanged. macOS currently uses native IPv4 routes, not dynamic DNS classification; no live macOS support claim yet.

Lightweight, host-only IPv4 split tunneling for Linux using NetworkManager, dnsmasq, nftables and policy routing. Keep a full-tunnel VPN as the default path while sending selected destinations through the ordinary internet gateway. No extra long-running Python process, application proxy, or container.

**Status: v0.2.0-beta (compatibility candidate).** The predecessor, v2.0.1, was exercised on Debian 13 with a NetworkManager PPTP connection: domestic and international HTTPS responses, DNS classification, routing rules and reconnect were observed. This candidate adds multi-distribution dependency discovery and four NetworkManager VPN classifiers. See CI and VALIDATION.md for evidence; fresh installation, actual VPN handshakes, reconnect and reboot still require live acceptance. Do not treat this as a security product.

[فارسی](README.fa.md) · [Security](SECURITY.md) · [Validation checklist](VALIDATION.md)

## Compatibility

| Distribution / family | Dependency mapping | Live candidate acceptance |
|---|---|---|
| Debian 13 | APT; CI package target | Pending; predecessor exercised |
| Ubuntu 24.04 | APT; CI package target | Pending |
| Fedora 43 | DNF; CI package target | Pending |
| Arch Linux | pacman; CI package target | Pending |
| Mint, Kali, Pop!_OS; RHEL-family; Manjaro | Family mapping only | Pending; not certified |
| Other distributions, non-systemd, unmanaged networking | Not targeted | Unsupported |

| NetworkManager VPN | Implemented layout | Live candidate acceptance |
|---|---|---|
| PPTP | PPP, main-table IPv4 default | Pending; predecessor exercised |
| L2TP (including IPsec-protected PPP) | PPP, main-table IPv4 default | Pending |
| OpenVPN | Routed TUN, main-table IPv4 default | Pending |
| WireGuard | Native NM profile, main-table or separate IPv4 default routing table | Pending |
| OpenVPN TAP/DCO, standalone wg-quick, IKEv2 policy-only, multiple active VPNs | Not supported | — |

The CI matrix verifies packages, nftset build capability, mocked detection and a real isolated Linux kernel egress lab using veth links as tunnel stand-ins. It does not establish a real VPN or run NetworkManager on a full host. See [CI runs](https://github.com/ShynRdi/split-ir/actions) for actual results.

PPTP is a legacy VPN protocol and not recommended for security-sensitive workloads. Split-IR does not implement, authenticate or secure a VPN. It only changes local routing. NetworkManager owns VPN endpoint routing and handles changing VPN server addresses and negotiated tunnel addresses. No server IP, VPN hostname, login or password is stored by this project. The installed LAN/VPN interface names, local DNS and subnet are detected **once at installation**, not continuously. A different interface name or LAN subnet requires a fresh configuration. The ordinary gateway is looked up again on NetworkManager connection events.

## How it works

```mermaid
flowchart TD
  A[Host IPv4 connection] --> B{Existing route uses selected VPN interface?}
  B -->|No| C[Existing route unchanged]
  B -->|Yes| D{Learned force-VPN address?}
  D -->|Yes| E[VPN]
  D -->|No| F{Direct IP range or DNS-learned direct address?}
  F -->|Yes| G[Marked packet: direct gateway]
  F -->|No| E
```

Rules act on original-direction host connections, not forwarded containers. An interval set stores merged IPv4 prefixes, and dnsmasq populates address sets when configured domain suffixes resolve. The host route-output hook marks eligible connections; the marked routing table and scoped masquerade provide the direct path. Existing connections retain their previous connection marks. This is IP-based classification, not a per-request domain proxy.

## Profiles

| Profile | Default direct selection |
|---|---|
| `iran` (default) | `.ir`, RIPE country-registered Iran IPv4 prefixes, ArvanCloud published IPv4 ranges, selected Iranian domains, manual IPv4/CIDR entries |
| `manual` | Only user-entered direct domains and IPv4/CIDR entries; no Iran/Arvan/Geosite fetch |

Both use the same local DNS and routing machinery. Iran mode does not require the user's physical presence in Iran, but assumes that direct routing is appropriate for Iranian destinations. Country registration and CDN membership are imperfect indicators of physical location, ownership, or reachability. Arvan's published whitelist is not necessarily a complete client-facing edge IP inventory.

## Installation

Use a local console or an accessible recovery path. DNS is briefly reloaded. Do not use this on a production server or a remote-only host without a recovery plan.

Prerequisites: Linux with systemd, NetworkManager-managed Ethernet or Wi-Fi, one supported active full-tunnel VPN, one ordinary IPv4 gateway, an on-link IPv4 DNS resolver and public DNS reachable through the VPN. The system must permit NetworkManager's dnsmasq backend with nftset support. Ubuntu/Fedora systems using systemd-resolved or another listener on port 53 require a separate, deliberate DNS migration before installation; this tool does not disable resolved, SELinux, firewalld, or another DNS service. Do not bypass these preflight checks. The installer refuses an occupied DNS port, a conflicting global NetworkManager DNS configuration, or an occupied routing priority/table. It does not import old installations.

```bash
python3 install.py deps
# Review the printed distro-specific command and execute it yourself.
# On APT systems refresh package metadata first; on Arch use the full upgrade shown.
```

Connect one of the candidate VPN types using NetworkManager. Do not modify the VPN profile to force compatibility without understanding its endpoint routes. WireGuard policy routing is accepted only when the effective default uses the detected native WireGuard link and there is no earlier conflicting routing rule; custom policies, provider kill switches and arbitrary wg-quick deployments are not certified. From the repository directory:

```bash
sudo python3 install.py preflight --profile iran
sudo python3 install.py install --profile iran
sudo split-ir-v2 status
```

For independent manual routing, use `--profile manual` in both commands. If DNS auto-detection fails, append `--dns YOUR_ON_LINK_DNS` to both commands, substituting your actual LAN resolver. Preflight checks topology and generated script syntax; it is not a full kernel or DNS integration test. Live installation additionally runs DNS, nftables and route checks. It attempts rollback on errors; inspect any rollback error before retrying.

**Existing v1/v2 users:** no in-place migration in this candidate. Keep a working installation until a separate live test is possible. To migrate later, back up your custom lists and scripts, run `sudo split-ir-v2 rollback` followed by `sudo split-ir rollback`, and install this candidate. Never install on top of existing state.

## Add direct destinations manually

Edit `/etc/split-ir-direct-ips.txt` with one IPv4 address or canonical CIDR per line. Comments and blank lines are allowed. Example (illustrative private network; use your own destinations):

```text
# Single host
10.42.0.10
# Network
10.42.10.0/24
```

```bash
sudoedit /etc/split-ir-direct-ips.txt
sudo split-ir-v2 apply
sudo split-ir-v2 check 10.42.0.10
```

IPv4 host addresses become `/32`; overlapping entries are merged. Public unicast and RFC1918 ranges are accepted; IPv6, malformed/noncanonical CIDRs, prefixes broader than /8, loopback and multicast are rejected. Only destinations originally routed through the selected VPN are eligible for rerouting; existing LAN routes are not overridden. Changes apply to new connections, not existing sessions. This is **direct** destination configuration, not a VPN server address list. Avoid adding broad ranges or DNS server IPs unless that is intentional.

For direct domain suffixes use `/etc/split-ir-direct.txt`. For approximate force-VPN exceptions use `/etc/split-ir-force-vpn.txt`. Enter plain domains (one per line, without schemes or wildcards); then `sudo split-ir-v2 apply`. Force-VPN learned IPs take precedence for new connections in the VPN route path; shared IPs can affect other domains too. Cached address memberships can persist up to six hours. DNS-over-HTTPS and app-specific resolvers can bypass learning.

## Operations

```bash
sudo split-ir-v2 status
sudo split-ir-v2 check example.com
sudo split-ir-v2 update     # refresh automatic sources (Iran mode)
sudo split-ir-v2 apply      # apply local lists without downloading
sudo split-ir-v2 light      # recommended default
sudo split-ir-v2 full       # optional Iran-only third-party domain list; not live-tested
```

A systemd timer schedules weekly refreshes. If the selected VPN is inactive at execution, the refresh is skipped; retry manually after reconnecting. Invalid RIPE data or large automatic coverage changes are rejected. If Arvan fetch fails, the last list or bundled fallback is retained. The manual profile has no automatic country or CDN download. Refresh uses a short-lived Python process, with no persistent polling. The previous real-world installation used roughly 12 MiB RSS for dnsmasq and 0.0–0.2% observed CPU after warm-up; this is not a benchmark of the candidate and excludes kernel memory. Full mode can consume more memory and increase DNS cost.

## Uninstall / recovery

```bash
sudo split-ir-v2 rollback
sudo split-ir rollback
```

The first command restores base rules, removes the update timer and backs up local destination lists under `/var/backups/split-ir-lists-*`. The second removes the base-owned files, policy table/rule and nftables tables, reloads NetworkManager DNS and leaves installed packages alone. Do not run these commands against unrelated rules or a partial installation without inspecting the state. If networking is lost, use a local console. Never flush the entire nftables ruleset (Docker and other software may own tables).

## Limitations

- IPv4 host traffic only. During the selected VPN connection, the predecessor's IPv6 guard rejects external IPv6 output through the selected physical interface; this is not a universal IPv6 leak prevention guarantee.
- No kill switch: when VPN disconnects, non-excluded traffic may follow the normal internet route.
- Shared CDN IPs and DNS caching can cause unintended bypass or over-routing. Direct destinations expose the ordinary public IP. No guaranteed per-domain separation; application-level proxies would be needed for stricter domain routing.
- `check` predicts the path for new connections using routing/set state, not actual packet capture.
- Policy routing conflicts, VPN plugin/OS combinations, network transitions, reboot, forwarding and security-sensitive use require separate live testing. The policy rule uses priority 110 and mark bit 0x40000000; conflicts are rejected where detectable, not universally proven absent.
- Root privileges are required; inspect code before execution. Public DNS is currently 8.8.8.8 and 9.9.9.9; an on-link resolver is used for local names and `.ir` in Iran mode. No DNS privacy guarantee.

## Development

```bash
python3 -m unittest discover -s tests -v
```

Source templates are under `src/`. `install.py` validates detected network values and renders host-specific copies; never commit rendered copies or live configuration. CI runs unit and syntax checks, distro package/nftset smoke checks and isolated kernel egress tests. On an installed disposable VM, run `sudo bash tests/live-acceptance.sh LAN VPN DIRECT_DOMAIN VPN_DOMAIN` with actual interface names and distinct reachable domains (requires tcpdump). This checks actual new TCP SYN egress, not only predicted routes. See `VALIDATION.md` for release gates.

## Data sources

- [RIPEstat Country Resource List](https://stat.ripe.net/docs/data-api/api-endpoints/country-resource-list/)
- [ArvanCloud published IPs](https://www.arvancloud.ir/en/ips.txt)
- Optional [iran-hosted-domains](https://github.com/bootmortis/iran-hosted-domains) (downloaded at runtime; third-party terms apply).
- [NetworkManager reference](https://networkmanager.pages.freedesktop.org/NetworkManager/NetworkManager/nmcli.html)

Source code: MIT (see LICENSE). Third-party network data is subject to its own terms; the code license does not relicense it.

## Real tunnel and full-host release gates

See [VM acceptance guide](tests/VM_ACCEPTANCE.md). The real-vpn CI matrix adds locally established WireGuard (main and policy routes), OpenVPN TLS TUN, PPTP/PPP and bare L2TP/PPP transport tests. The legacy transport fixtures are deliberately isolated and do not test PPTP MPPE or L2TP/IPsec. CI does not establish NetworkManager plugin or full-system compatibility. Full-host evidence must be recorded per distribution and protocol; all such candidate cells remain pending until measured. Do not treat package/transport CI as a stable release certification.
