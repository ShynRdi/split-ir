#!/usr/bin/env python3
"""Evidence-oriented lifecycle checks. Does not install, disconnect, reboot or uninstall."""
import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import install

STATE = Path('/var/lib/split-ir-acceptance')
OWNED = (
    '/var/lib/split-ir', '/var/lib/split-ir-v2', '/etc/split-ir.nft',
    '/etc/NetworkManager/conf.d/95-split-ir.conf',
    '/etc/NetworkManager/dnsmasq.d/95-split-ir.conf',
    '/etc/NetworkManager/dnsmasq.d/96-split-ir-v2.conf',
    '/run/NetworkManager/conf.d/95-split-ir-upstream.conf',
    '/etc/NetworkManager/dispatcher.d/95-split-ir',
    '/etc/systemd/system/split-ir.service',
    '/etc/systemd/system/split-ir-v2-update.service',
    '/etc/systemd/system/split-ir-v2-update.timer',
    '/usr/local/sbin/split-ir', '/usr/local/sbin/split-ir-v2',
    '/etc/split-ir-direct.txt', '/etc/split-ir-force-vpn.txt',
    '/etc/split-ir-direct-ips.txt',
)
STAGES = ('baseline', 'installed', 'manual', 'disconnected', 'reconnected', 'rebooted', 'rolled-back')

def run(*args, check=True):
    p = subprocess.run(args, text=True, capture_output=True, timeout=60)
    if check and p.returncode:
        # Avoid dumping system-private addresses or credentials.
        raise RuntimeError(f'{args[0]} returned {p.returncode}')
    return p

def ok(condition, message):
    if not condition:
        raise RuntimeError(message)

def route(target='1.1.1.1', marked=False):
    args = ['ip','-j','-4','route','get',target]
    if marked: args += ['mark','0x40000000']
    return json.loads(run(*args).stdout)[0]

def boot_id():
    return Path('/proc/sys/kernel/random/boot_id').read_text().strip()

def tables():
    raw=json.loads(run('nft','-j','list','tables').stdout)
    return sorted(f'{x["table"]["family"]}:{x["table"]["name"]}'
        for x in raw['nftables'] if 'table' in x and x['table']['name']!='split_ir')

def owned_absent():
    for name in OWNED:
        p = Path(name)
        ok(not p.exists() and not p.is_symlink(), 'Owned path still present: '+name)
    for family in ('ip','ip6'):
        ok(run('nft','list','table',family,'split_ir',check=False).returncode != 0,
            'Owned nftables table remains')
    rules=json.loads(run('ip','-j','-4','rule','show').stdout)
    ok(not any(r.get('priority')==110 or str(r.get('table'))=='51821' for r in rules), 'Owned policy rule or a conflict remains')
    p=run('ip','-j','-4','route','show','table','51821',check=False)
    ok(not p.stdout.strip() or json.loads(p.stdout)==[], 'Routing table 51821 is populated')

def dns_ok(domain, local=False):
    args=['dig','+short','+time=3','+tries=1',domain,'A']
    if local: args.insert(1,'@127.0.0.1')
    lines=run(*args).stdout.splitlines()
    def is_ip(line):
        try: return isinstance(ipaddress.ip_address(line.strip()), ipaddress.IPv4Address)
        except ValueError: return False
    ok(any(map(is_ip,lines)), 'No IPv4 DNS answer')

def service_active(unit):
    return run('systemctl','is-active','--quiet',unit,check=False).returncode==0

def check_installed(state, direct, foreign):
    lan,vpn=state['lan'],state['vpn']
    ok(service_active('split-ir.service'),'Base service inactive')
    ok(service_active('split-ir-v2-update.timer'),'Update timer inactive')
    for s in ('split-ir.service','split-ir-v2-update.timer'):
        ok(run('systemctl','is-enabled','--quiet',s,check=False).returncode==0,'Service/timer not enabled')
    ok(route()['dev']==vpn,'Effective VPN route changed')
    ok(route(marked=True)['dev']==lan,'Marked direct route missing')
    ok(set(state['other_tables']).issubset(tables()),'Unrelated firewall table disappeared')
    dns_ok(direct, True); dns_ok(foreign,True)
    p=run('nft','list','chain','ip6','split_ir','guard')
    ok('reject' in p.stdout and f'oifname "{lan}"' in p.stdout,'IPv6 output guard missing')
    ok(Path('/run/NetworkManager/conf.d/95-split-ir-upstream.conf').is_file(),'VPN DNS upstream config missing')
    print('PASS: service, timer, DNS, policy routes and IPv6 guard')
    test=Path(__file__).with_name('live-acceptance.sh')
    p=run('bash',str(test),lan,vpn,direct,foreign)
    # The acceptance helper prints only chosen domains and interface names.
    print(p.stdout.strip())
    print('PASS: observed fresh TCP egress')

def revision():
    root=str(Path(__file__).resolve().parents[1])
    return run('git','-c','safe.directory='+root,'-C',root,'rev-parse','HEAD').stdout.strip()

def manual_test(state):
    """Test owned lists only, restore them even if an assertion fails."""
    path=Path('/etc/split-ir-direct-ips.txt')
    rules=Path('/etc/split-ir.nft')
    metadata=Path('/var/lib/split-ir-v2/state.json')
    original=path.read_bytes()
    old_rules=rules.read_bytes()
    old_state=metadata.read_bytes()
    old_set=run('nft','-s','list','set','ip','split_ir','v2_direct_ipv4').stdout
    targets=('10.250.253.7','10.250.254.0/30')
    # No probes sent to these private addresses. Refuse an overlapping real LAN.
    for address in ('10.250.253.7','10.250.254.1'):
        ok(route(address)['dev']==state['vpn'],'Test address already has a non-VPN route')
        result=run('split-ir-v2','check',address).stdout
        ok('Default VPN' in result,'Test address already classified; choose a fresh lab network')
    try:
        path.write_bytes(original+b'\n0.0.0.0/0\n')
        p=run('split-ir-v2','apply',check=False)
        ok(p.returncode!=0,'Unsafe default prefix was accepted')
        ok(rules.read_bytes()==old_rules and metadata.read_bytes()==old_state,'Rejected input changed persistent state')
        ok(run('nft','-s','list','set','ip','split_ir','v2_direct_ipv4').stdout==old_set,'Rejected input changed kernel set')
        path.write_bytes(original+b'\n'+('\n'.join(targets)+'\n').encode())
        run('split-ir-v2','apply')
        for address in ('10.250.253.7','10.250.254.1'):
            result=run('split-ir-v2','check',address).stdout
            ok('Static direct range' in result and f'dev {state["lan"]}' in result,'Manual destination not selected for direct path')
        print('PASS: invalid prefix rejected without state change; IPv4 and CIDR accepted')
    finally:
        path.write_bytes(original)
        run('split-ir-v2','apply')
    ok(rules.read_bytes()==old_rules,'Persistent rule state not restored')
    ok(run('nft','-s','list','set','ip','split_ir','v2_direct_ipv4').stdout==old_set,'Kernel set not restored')
    print('PASS: original manual list and direct set restored')

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=STAGES)
    parser.add_argument('--disposable-vm', action='store_true', required=True,
                        help='Confirm this is a dedicated test host with local recovery access')
    parser.add_argument('--direct', default='nic.ir')
    parser.add_argument('--foreign', default='github.com')
    parser.add_argument('--dns', help='Optional on-link DNS override for baseline')
    a=parser.parse_args()
    ok(os.geteuid()==0,'Run with sudo on the disposable VM')
    for value in (a.direct,a.foreign):
        ok(bool(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]*[A-Za-z0-9]',value)), 'Invalid test domain')
    ok(a.direct != a.foreign,'Use different test domains')
    if a.stage=='baseline':
        ok(not STATE.exists(),'Existing acceptance state; archive it before a new test')
        owned_absent()
        net=install.detect(a.dns)
        dns_ok(a.foreign)
        state={'lan':net['LAN'],'vpn':net['PPP'],'boot':boot_id(),
               'rp_filter':Path('/proc/sys/net/ipv4/conf/'+net['LAN']+'/rp_filter').read_text().strip(),
               'other_tables':tables(),'direct':a.direct,'foreign':a.foreign,
               'commit':revision(),'stages':[]}
        STATE.mkdir(mode=0o700)
    else:
        state=json.loads((STATE/'evidence.json').read_text())
        ok(state['commit']==revision(), 'Source commit changed; start a fresh test')
        ok(state['direct']==a.direct and state['foreign']==a.foreign, 'Use the same test domains throughout')
        ok(len(state['stages'])<len(STAGES),'Acceptance already complete')
        ok(STAGES[len(state['stages'])]==a.stage,'Stages must be completed in order')
        if a.stage in ('installed','reconnected','rebooted'):
            if a.stage=='rebooted': ok(boot_id()!=state['boot'],'No reboot observed')
            # Give asynchronous dispatcher/DNS reload time to settle.
            for attempt in range(5):
                try:
                    check_installed(state,a.direct,a.foreign)
                    break
                except RuntimeError:
                    if attempt==4: raise
                    time.sleep(2)
        elif a.stage=='manual':
            manual_test(state)
        elif a.stage=='disconnected':
            ok(route()['dev']==state['lan'],'VPN is not disconnected or direct default is missing')
            ok(not Path('/run/NetworkManager/conf.d/95-split-ir-upstream.conf').exists(),'VPN-only DNS upstream remains')
            ok('reject' not in run('nft','list','chain','ip6','split_ir','guard').stdout,'IPv6 guard remains after disconnect')
            ok(Path('/proc/sys/net/ipv4/conf/'+state['lan']+'/rp_filter').read_text().strip()==state['rp_filter'],'Reverse path filter not restored')
            dns_ok(a.foreign,True)
        elif a.stage=='rolled-back':
            owned_absent()
            ok(set(state['other_tables']).issubset(tables()),'Unrelated firewall table disappeared')
            ok(Path('/proc/sys/net/ipv4/conf/'+state['lan']+'/rp_filter').read_text().strip()==state['rp_filter'],'Reverse path filter not restored')
            ok(not service_active('split-ir.service') and not service_active('split-ir-v2-update.timer'),'Owned services still active')
            dns_ok(a.foreign)
    state['stages'].append(a.stage)
    path=STATE/'evidence.json'
    tmp=STATE/'evidence.tmp'
    fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w') as f: json.dump(state,f,indent=2); f.write('\n')
    os.replace(tmp,path)
    print(f'PASS: {a.stage} ({len(state["stages"])}/{len(STAGES)})')
    print('Evidence is local and root-only; do not publish raw evidence.json.')

if __name__=='__main__':
    try: main()
    except Exception as e:
        print(f'FAIL: {e}',file=sys.stderr)
        sys.exit(1)
