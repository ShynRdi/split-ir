# macOS backend (experimental)

Native L2TP IPv4 split routing for macOS, with no persistent agent, Homebrew, PF changes, DNS changes, or extra Python packages. Python 3.10+ and the native macOS networking commands are required. The Linux backend is unchanged.

**Status:** experimental; mocked tests and syntax checks are not a live macOS VPN test. Initial target is macOS 26 on Apple Silicon with native L2TP/IPsec, a single physical IPv4 gateway and a full-tunnel PPP default route. Intel, other macOS versions and VPN protocols are not certified.

## Limitations and safety

- Unlike Linux, this backend does not dynamically classify all `.ir` domains using DNS. Iran mode fetches RIPE Iran and ArvanCloud IPv4 ranges and resolves a small explicit domain list at activation. DNS answers may change; new domains/subdomains, shared CDN addresses, existing routes and interface-scoped sockets may not follow the intended path.
- Existing exact routes are preserved, even if scoped or not direct. Existing more-specific routes can take precedence. Force-VPN entries subtract addresses from this tool's direct prefixes; they cannot override preexisting routes. VPN endpoint, DNS server addresses and gateway are excluded from the generated direct prefixes.
- No IPv6 protection, kill switch, per-application filtering, automatic DNS learning, background updater, or automatic reconnect handling. Direct routes can remain after disconnect; stop before switching networks or VPNs. Re-run after reconnect to refresh topology and data. Routes are not installed persistently across reboot.
- Do not use this candidate for privacy-sensitive traffic or a remote-only machine. Inspect all code before running it as root. A failed or interrupted change is journaled; never flush the system routing table.
- On a VPN or network change, the original routes may be gone or replaced. Rollback removes only matching recorded unscoped static routes; identical independently recreated routes cannot be distinguished. Ambiguous ownership retains the journal for manual recovery.
- Country registration and CDN ranges do not prove geographic location. RIPE/Arvan data fetch failure aborts before network changes. No bundled stale fallback is used on macOS.

## Clone and first run

From a local macOS terminal, connect a native L2TP VPN, enable **Send all traffic over VPN connection**, and ensure you have a recovery path. Clone into a new directory (not an existing thesis or other project).

```bash
mkdir -p ~/Work
cd ~/Work
git clone https://github.com/ShynRdi/split-ir.git
cd split-ir
# While this feature is in review:
git switch feat/macos-l2tp
python3 --version
python3 -m unittest discover -s tests -p 'test_macos.py' -v
```

Start with a small manual smoke test before activating the full Iran list:

```bash
cat > macos-smoke.json <<'JSON'
{"direct_domains":["digikala.com","nic.ir"],"force_vpn_domains":["github.com"]}
JSON

python3 backends/macos/split_ir.py plan --profile manual --config macos-smoke.json
sudo python3 backends/macos/split_ir.py start --profile manual --config macos-smoke.json
python3 backends/macos/split_ir.py check digikala.com
python3 backends/macos/split_ir.py check github.com
curl -4 --noproxy '*' -sS -o /dev/null --connect-timeout 5 --max-time 12 -w 'HTTP %{http_code} connect=%{time_connect}s total=%{time_total}s\n' https://digikala.com
curl -4 --noproxy '*' -sS -o /dev/null --connect-timeout 5 --max-time 12 -w 'HTTP %{http_code} connect=%{time_connect}s total=%{time_total}s\n' https://github.com
sudo python3 backends/macos/split_ir.py status
sudo python3 backends/macos/split_ir.py stop
```

If the smoke test fails, stop and report sanitized error output. If route lookup and HTTP tests pass, confirm actual packet egress using the separate capture test below before relying on it.

## Full Iran profile

```bash
python3 backends/macos/split_ir.py plan --profile iran
sudo python3 backends/macos/split_ir.py start --profile iran
python3 backends/macos/split_ir.py check digikala.com
python3 backends/macos/split_ir.py check github.com
sudo python3 backends/macos/split_ir.py status
```

Plan is read-only; it downloads data and resolves DNS but does not change routes. Activation can take time because it installs a bounded set of native IPv4 routes individually. No Python process remains running after the command returns. Existing TCP sessions are not migrated. The system DNS is left untouched; app DNS caching, DoH and interface binding can affect behavior.

## Manual config

Copy `backends/macos/config.example.json` into a local ignored file. Four optional lists are supported: `direct_ips` (IPv4 or canonical CIDR), `direct_domains` (exact domain names), `force_vpn_ips` and `force_vpn_domains`. The Iran profile adds its own built-in country/CDN data and known domains. The manual profile downloads no country/CDN data. Use exact hostnames including subdomains, not wildcard or URL syntax.

```bash
cp backends/macos/config.example.json macos-local.json
# Edit macos-local.json, then:
python3 backends/macos/split_ir.py plan --profile manual --config macos-local.json
sudo python3 backends/macos/split_ir.py start --profile manual --config macos-local.json
```

Stop any existing activation first. To change lists or refresh DNS/IP data, stop then start again with the same profile and config.

## Check actual egress (optional, recommended)

Use separate terminals on the local Mac; identify the physical and tunnel interfaces from `status`. Choose two different resolved IPv4 destinations, one direct and one foreign. Use `curl --resolve HOST:443:IP` with `-4 --noproxy '*'` to pin the actual connection. On each interface use the native `tcpdump` with a narrow filter, e.g. `sudo tcpdump -ni INTERFACE 'ip and dst host IP and tcp dst port 443'`. The direct SYN should appear on the physical interface, the foreign SYN on PPP; VPN carrier traffic is a different flow. Do not publish raw capture output. `check` itself reports kernel route lookup only, not actual packets.

## Deactivate and recovery

```bash
sudo python3 backends/macos/split_ir.py stop
sudo python3 backends/macos/split_ir.py status
```

Keep the same checked-out code until stopped. The root-only journal is under `/var/db/split-ir-macos`. If the tool reports ambiguous ownership or a pending interrupted add, inspect the relevant exact route with `netstat -rn -f inet`; do not delete unrelated routes or the journal blindly. Rebooting normally clears these transient routes, and running stop on a subsequent boot discards only the stale journal. A local console is essential. Do not use the Linux rollback or installer on macOS.
