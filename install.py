#!/usr/bin/env python3
"""Render host-specific scripts and install; preflight never modifies networking."""
import argparse
import ipaddress
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def interface(value):
    if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_-]{0,14}', value):
        raise ValueError(f'Unsupported interface name: {value!r}')
    return value


def detect(dns_override=None):
    route = json.loads(run('ip', '-j', '-4', 'route', 'get', '1.1.1.1'))[0]
    ppp = interface(route['dev'])
    if not re.fullmatch(r'ppp[0-9]+', ppp):
        raise ValueError('Connect a NetworkManager PPTP full-tunnel VPN first')
    profiles = run('nmcli', '-t', '-f', 'UUID,TYPE', 'connection', 'show', '--active').splitlines()
    vpn = [p.split(':')[0] for p in profiles if p.endswith(':vpn')]
    if len(vpn) != 1 or run('nmcli', '-g', 'vpn.service-type', 'connection', 'show', 'uuid', vpn[0]) != 'org.freedesktop.NetworkManager.pptp':
        raise ValueError('Exactly one active NetworkManager PPTP VPN is required')
    defaults = json.loads(run('ip', '-j', '-4', 'route', 'show', 'table', 'main', 'default'))
    if not any(r.get('dev') == ppp for r in defaults):
        raise ValueError('VPN default route must be in the main routing table')
    routes = [r for r in defaults if r.get('dev') != ppp and r.get('gateway')]
    if len(routes) != 1:
        raise ValueError('Exactly one ordinary IPv4 gateway is required')
    lan = interface(routes[0]['dev'])
    gw = ipaddress.IPv4Address(routes[0]['gateway'])
    if run('nmcli','-g','GENERAL.TYPE','device','show',lan) not in ('ethernet','wifi'):
        raise ValueError('Direct interface must be NetworkManager Ethernet or Wi-Fi')
    addresses = json.loads(run('ip','-j','-4','addr','show','dev',lan))[0]['addr_info']
    networks = [ipaddress.IPv4Interface(f"{a['local']}/{a['prefixlen']}").network for a in addresses if a['family']=='inet']
    subnets = [n for n in networks if gw in n]
    if len(subnets) != 1:
        raise ValueError('Cannot identify a unique LAN subnet')
    subnet = subnets[0]
    candidates = [dns_override] if dns_override else run('nmcli','-g','IP4.DNS','device','show',lan).splitlines()
    for value in candidates:
        try: dns = ipaddress.IPv4Address(value)
        except ValueError: continue
        if dns in subnet and dns not in (subnet.network_address,subnet.broadcast_address):
            return {'LAN':lan,'PPP':ppp,'DNS':str(dns),'SUBNET':str(subnet)}
    raise ValueError('No on-link DNS found; supply --dns with an on-link resolver')


def render(template, network, profile):
    if profile not in ('iran','manual'): raise ValueError('Invalid profile')
    values = dict(network, PROFILE=profile)
    interface(values['LAN']); interface(values['PPP'])
    ipaddress.IPv4Address(values['DNS']); ipaddress.IPv4Network(values['SUBNET'])
    values['IR_DNS_LINES'] = ('nftset=/ir/4#ip#split_ir#iran_ipv4\nserver=/ir/'+values['DNS']) if profile=='iran' else '# Manual profile: no country suffix rules'
    result = re.sub(r'@([A-Z_]+)@', lambda m: values[m[1]], template)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command', choices=['preflight','install'])
    p.add_argument('--profile',choices=['iran','manual'],default='iran')
    p.add_argument('--dns',help='Override detected on-link IPv4 DNS')
    a=p.parse_args()
    if os.geteuid()!=0: p.error('Run with sudo')
    if Path('/var/lib/split-ir').exists() or Path('/var/lib/split-ir-v2').exists():
        p.error('Existing installation detected. Back up lists and uninstall first; no in-place migration supported.')
    net=detect(a.dns)
    print(f'Profile: {a.profile}; LAN: {net["LAN"]}; VPN: {net["PPP"]}; DNS: {net["DNS"]}',flush=True)
    with tempfile.TemporaryDirectory(prefix='split-ir-') as td:
        v1=Path(td)/'split-ir.sh'; v2=Path(td)/'split-ir-v2.py'
        for path, template in [(v1,'split-ir.sh.in'),(v2,'split-ir-v2.py.in')]:
            path.write_text(render((ROOT/'src'/template).read_text(),net,a.profile))
        subprocess.run(['bash','-n',str(v1)],check=True)
        compile(v2.read_text(),str(v2),'exec')
        if a.command=='preflight':
            print('PASS: topology and template syntax; no changes made. Live install checks still required.')
            return
        subprocess.run(['bash',str(v1),'install'],check=True)
        try:
            subprocess.run(['python3',str(v2),'install'],check=True)
        except BaseException:
            if Path('/var/lib/split-ir-v2').exists():
                print('Partial v2 installation detected; inspect before rollback.')
            else:
                subprocess.run(['/usr/local/sbin/split-ir','rollback'],check=False)
            raise


if __name__=='__main__':
    try: main()
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as e:
        raise SystemExit(f'ERROR: {e}')
