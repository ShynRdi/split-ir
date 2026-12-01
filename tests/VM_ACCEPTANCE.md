# Full-host acceptance (release gate)

**Use a disposable VM with a local console and a snapshot.** Never use your existing Split-IR installation for a fresh-install acceptance test. Do not copy production credentials, private keys or raw packet captures into this repository.

## Distinguish the three levels of evidence

1. **Package CI:** installation of dependencies and build features in containers.
2. **Real transport CI:** actual isolated WireGuard and OpenVPN TLS tunnels, plus legacy PPTP and bare L2TP/PPP peers. The latter two do not test MPPE or IPsec authentication/encryption. The test image has no external network while running peers. These are transport/egress tests, not NetworkManager plugin or full-OS tests.
3. **Full host:** a real booted OS using systemd, NetworkManager and a real VPN peer. Only this validates the installer, DNS integration, reconnect, reboot and rollback for that OS/protocol combination.

## Full-host matrix

Run the following on fresh VMs of Debian 13, Ubuntu 24.04, Fedora 43 and Arch Linux, for PPTP, L2TP/IPsec (if available), OpenVPN TUN, and native NetworkManager WireGuard. Test WireGuard main-table and policy-routing configurations separately.

Use a VPN peer you control or have permission to test, with reachable direct and foreign HTTPS endpoints. In Iran profile, the defaults below are nic.ir and github.com; choose other distinct reachable domains if needed. If using manual profile, after installing add a chosen direct domain to /etc/split-ir-direct.txt and apply before the installed stage. Supply identical --direct and --foreign arguments to every lifecycle invocation. Do not choose two domains that share addresses.

### 0. Prepare a clean VM

- Install the distro-specific dependencies printed by `python3 install.py deps`. Also install git, curl, tcpdump and the desired NetworkManager VPN plugin; packages vary by distro. Do not start a system-wide dnsmasq daemon.
- Use NetworkManager-managed Ethernet/Wi-Fi and an on-link IPv4 DNS resolver. Connect exactly one full-tunnel VPN.
- The current installer does **not** automatically migrate systemd-resolved, another DNS listener, or global DNS settings. Default Ubuntu/Fedora layouts may be blocked. Resolve these deliberately in the disposable VM or record BLOCKED. Do not disable SELinux/firewalld or flush nftables to manufacture a pass.
- Keep the same checkout/commit across all steps; take a VM snapshot before installation.

### 1. Baseline and install

```bash
sudo python3 install.py preflight --profile iran
sudo python3 tests/lifecycle.py baseline --disposable-vm
sudo python3 install.py install --profile iran
sudo python3 tests/lifecycle.py installed --disposable-vm
sudo python3 tests/lifecycle.py manual --disposable-vm
```

If supplying `--dns` to install.py, also supply it to the baseline stage. The manual stage briefly edits only the candidate's owned manual destination file; it tests invalid-prefix rejection, IPv4/CIDR classification and restoration. It does not send packets to arbitrary private IPs.

### 2. Disconnect and reconnect

Use NetworkManager to disconnect the test VPN (local console), then:

```bash
sudo python3 tests/lifecycle.py disconnected --disposable-vm
```

Reconnect the same selected VPN, using a changed endpoint/tunnel IP if available. Then:

```bash
sudo python3 tests/lifecycle.py reconnected --disposable-vm
```

Record whether an endpoint or negotiated tunnel IP actually changed. An unchanged tunnel IP is not evidence that changing IPs works. Changing interface names is not supported automatically.

### 3. Reboot and repeat

Reboot the disposable VM manually, log in locally, reconnect the VPN if necessary, return to the same checkout, then:

```bash
sudo python3 tests/lifecycle.py rebooted --disposable-vm
```

The helper checks the boot ID changed. It verifies DNS, service and timer state, direct/VPN routes, the IPv6 guard rule and actual new TCP SYN egress. This is not a complete IPv6 leak test.

### 4. Rollback

```bash
sudo split-ir-v2 rollback
sudo split-ir rollback
sudo python3 tests/lifecycle.py rolled-back --disposable-vm
```

The final phase checks removal of owned files and nftables tables, routing rules, service state, reverse-path-filter restoration, unrelated firewall table presence and working DNS. It does not prove that every unrelated firewall rule is unchanged. Record any failure, including rollback failure, before restoring the VM snapshot.

## Evidence and reporting

The helper records ordered stages in a root-only file under /var/lib/split-ir-acceptance, including local topology. Do not upload that file. Publish only a sanitized report: commit, OS/version, VPN protocol, routing mode, plugin/package versions, stage PASS/FAIL/BLOCKED, observed changed-IP result, IPv6 tests, measured RSS/CPU, and sanitized failures. Save the original privately if necessary.

Additional release gates: test actual IPv6 behavior, DHCP gateway changes, systemd-resolved/SELinux/firewalld integration, update timer failure handling, both country/manual profiles, failed install rollback, local access and Docker isolation. Do not mark the entire distribution or protocol supported when only a particular layout has passed. No automatic reboot, VPN disconnect, host installation or publication is performed by the helper.
