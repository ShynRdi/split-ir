"""Pure helpers for supported NetworkManager tunnel and distro layouts."""
import ipaddress
import re
import shlex
import shutil
from pathlib import Path

PACKAGES = {
    'debian': ('apt', 'install', 'python3', 'iproute2', 'nftables', 'network-manager', 'dnsmasq-base', 'dnsutils', 'util-linux', 'procps'),
    'fedora': ('dnf', 'install', 'python3', 'iproute', 'nftables', 'NetworkManager', 'dnsmasq', 'bind-utils', 'util-linux', 'procps-ng'),
    'arch': ('pacman', '-Syu', 'python', 'iproute2', 'nftables', 'networkmanager', 'dnsmasq', 'bind', 'util-linux', 'procps-ng'),
}
FAMILIES = {
    'debian': {'debian','ubuntu','linuxmint','kali','pop','raspbian'},
    'fedora': {'fedora','rhel','centos','rocky','almalinux'},
    'arch': {'arch','manjaro','endeavouros'},
}
PLUGINS = {
    'org.freedesktop.NetworkManager.pptp': 'pptp',
    'org.freedesktop.NetworkManager.l2tp': 'l2tp',
    'org.freedesktop.NetworkManager.openvpn': 'openvpn',
}
REQUIRED = ('bash','ip','nft','nmcli','NetworkManager','systemctl','dnsmasq','dig','ss','flock','ps')

def distro_family(os_release):
    values = {}
    for line in os_release.splitlines():
        key, sep, value = line.partition('=')
        if sep and key in ('ID','ID_LIKE'):
            values[key] = shlex.split(value)
    for name in values.get('ID', []) + ' '.join(values.get('ID_LIKE', [])).split():
        for family, ids in FAMILIES.items():
            if name in ids:
                return family
    raise ValueError('Unknown package family; install dependencies manually (see README)')

def dependency_command(os_release=None):
    if os_release is None:
        os_release = Path('/etc/os-release').read_text()
    return ' '.join(('sudo', *PACKAGES[distro_family(os_release)]))

def require_dependencies():
    missing = [binary for binary in REQUIRED if shutil.which(binary) is None]
    if missing:
        raise ValueError('Missing commands: ' + ', '.join(missing) + '; run python3 install.py deps')

def classify_tunnel(profiles, dev, link, service_type):
    """Profiles are (uuid, type, device). Never infer protocol from interface name."""
    candidates = [p for p in profiles if p[1] in ('vpn','wireguard','tun','ip-tunnel')]
    if len(candidates) != 1:
        raise ValueError('Exactly one active supported NetworkManager tunnel is required')
    uuid, kind, device = candidates[0]
    info = link.get('linkinfo', {})
    link_kind = info.get('info_kind', '')
    if kind == 'wireguard':
        if device != dev or link_kind != 'wireguard':
            raise ValueError('WireGuard profile does not match the selected route')
        return 'wireguard'
    if kind != 'vpn':
        raise ValueError('Standalone TUN/IP tunnels are not supported')
    protocol = PLUGINS.get(service_type(uuid))
    if protocol in ('pptp','l2tp'):
        if link.get('link_type') != 'ppp' and link_kind != 'ppp':
            raise ValueError('Selected route is not a PPP link')
    elif protocol == 'openvpn':
        if link_kind != 'tun' or info.get('info_data', {}).get('type') != 'tun':
            raise ValueError('OpenVPN must use a routed TUN interface, not TAP or DCO')
    else:
        raise ValueError('Unsupported NetworkManager VPN plugin')
    return protocol

def validate_routes(protocol, dev, defaults, all_defaults, rules):
    if not any(r.get('dev') == dev for r in defaults):
        if protocol != 'wireguard' or not any(r.get('dev') == dev for r in all_defaults):
            raise ValueError('A main-table VPN default route is required, except NetworkManager WireGuard policy routing')
    for rule in rules:
        priority = rule.get('priority', 32768)
        if priority != 0 and priority < 110:
            raise ValueError('Existing routing rule precedes Split-IR priority 110; manual review required')
        mark = rule.get('fwmark', 0)
        if isinstance(mark, str):
            mark = int(mark.split('/')[0], 0)
        if mark & 0x40000000:
            raise ValueError('Existing policy rule uses the Split-IR mark bit')
    routes = [r for r in defaults if r.get('dev') != dev and r.get('gateway')]
    if len(routes) != 1:
        raise ValueError('Exactly one ordinary IPv4 gateway is required')
    return routes[0]
