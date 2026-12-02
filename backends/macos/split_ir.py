#!/usr/bin/env python3
"""Experimental macOS native L2TP IPv4 route backend. No PF/DNS changes."""
import argparse
import fcntl
import ipaddress as ip
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
from urllib.request import build_opener, ProxyHandler, Request

STATE = Path('/var/db/split-ir-macos')
RIPE = 'https://stat.ripe.net/data/country-resource-list/data.json?resource=ir&v4_format=prefix'
ARVAN = 'https://www.arvancloud.ir/en/ips.txt'
DEFAULT_DOMAINS = ['digikala.com','www.digikala.com','aparat.com','www.aparat.com',
                   'filimo.com','torob.com','varzesh3.ir','www.varzesh3.ir',
                   'arvancloud.ir','snapp.ir','divar.ir','nic.ir']
BIN = {'route':'/sbin/route','netstat':'/usr/sbin/netstat','scutil':'/usr/sbin/scutil',
       'sysctl':'/usr/sbin/sysctl','ifconfig':'/sbin/ifconfig'}
MAX_ROUTES = 8192

def run(name,*args,check=True):
    p=subprocess.run([BIN[name],*args],text=True,capture_output=True,timeout=20)
    if check and p.returncode: raise RuntimeError(f'{name}: {p.stderr.strip() or p.stdout.strip()}')
    return p

def fields(text):
    return dict(re.findall(r'^\s*([a-zA-Z][a-zA-Z ]*):\s*(.*?)\s*$',text,re.M))

def lookup(target):
    return fields(run('route','-n','get','-inet',target).stdout)

def parse_destination(value,flags):
    if value=='default': return ip.IPv4Network('0.0.0.0/0')
    if not re.fullmatch(r'\d+(?:\.\d+){0,3}(?:/\d{1,2})?',value): return None
    host,sep,mask=value.partition('/')
    parts=host.split('.')
    length=int(mask) if sep else (32 if 'H' in flags or len(parts)==4 else len(parts)*8)
    try: return ip.IPv4Network('.'.join(parts+['0']*(4-len(parts)))+'/'+str(length),strict=False)
    except ValueError: return None

def parse_routes(text):
    result=[]
    for line in text.splitlines():
        cols=line.split()
        if len(cols)<4: continue
        dest,gateway,flags,dev=cols[:4]
        network=parse_destination(dest,flags)
        if network is not None:
            result.append({'net':str(network),'gateway':gateway,'flags':flags,'dev':dev})
    return result

def routes():
    return parse_routes(run('netstat','-rn','-f','inet').stdout)

def topology(rows,nc,nwi,dns,default):
    connected=[line for line in nc.splitlines() if '(Connected)' in line]
    if len(connected)!=1 or '[PPP:L2TP]' not in connected[0]:
        raise ValueError('Exactly one active native macOS L2TP VPN is required')
    tunnel=default.get('interface','')
    if not re.fullmatch(r'ppp\d+',tunnel): raise ValueError('Enable Send all traffic over VPN; effective default must be PPP')
    if not any(r['net']=='0.0.0.0/0' and r['dev']==tunnel for r in rows):
        raise ValueError('Missing PPP default route')
    uplinks=[]
    for r in rows:
        if r['net']=='0.0.0.0/0' and re.fullmatch(r'en\d+',r['dev']) and 'G' in r['flags']:
            try: gateway=str(ip.IPv4Address(r['gateway']))
            except ValueError: continue
            if (r['dev'],gateway) not in uplinks: uplinks.append((r['dev'],gateway))
    if len(uplinks)!=1: raise ValueError('Need exactly one physical enN IPv4 gateway; multiple uplinks not supported')
    lan,gateway=uplinks[0]
    endpoints=re.findall(r'VPN server\s*:\s*(\S+)',nwi)
    if len(endpoints)!=1: raise ValueError('Cannot identify unique VPN carrier endpoint')
    endpoint=str(ip.IPv4Address(endpoints[0]))
    protect={'1.1.1.1','8.8.8.8','9.9.9.9',gateway,endpoint}
    for item in re.findall(r'nameserver\[\d+\]\s*:\s*(\S+)',dns):
        try: protect.add(str(ip.IPv4Address(item)))
        except ValueError: pass
    return {'lan':lan,'vpn':tunnel,'gateway':gateway,'endpoint':endpoint,'protect':sorted(protect)}

def detect():
    net=topology(routes(),run('scutil','--nc','list').stdout,run('scutil','--nwi').stdout,
                 run('scutil','--dns').stdout,lookup('1.1.1.1'))
    for host in (net['gateway'],net['endpoint']):
        if lookup(host).get('interface')!=net['lan']:
            raise ValueError('Physical gateway or VPN carrier is not routed through the detected uplink')
    return net

def fetch(url):
    with build_opener(ProxyHandler({})).open(Request(url,headers={'User-Agent':'split-ir-macos/0.1'}),timeout=20) as response:
        if not response.geturl().startswith('https://'): raise ValueError('Non-HTTPS redirect')
        data=response.read(8_000_001)
    if len(data)>8_000_000: raise ValueError('Download too large')
    return data.decode('utf-8-sig')

def validate_net(value,automatic=False):
    n=ip.IPv4Network(value,strict=True)
    private=any(n.subnet_of(ip.IPv4Network(x)) for x in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))
    if n.prefixlen<8 or n.is_multicast or n.is_reserved or n.is_loopback or n.is_link_local or not (n.is_global or (private and not automatic)):
        raise ValueError(f'Unsafe IPv4 prefix: {n}')
    return n

def country_networks():
    obj=json.loads(fetch(RIPE))
    if obj.get('status')!='ok': raise ValueError('RIPE status is not ok')
    data=obj['data']
    for key in ('resource','country_code'):
        if data.get(key) is not None and str(data[key]).lower()!='ir': raise ValueError('RIPE country mismatch')
    raw=data['resources']['ipv4']
    if not isinstance(raw,list) or not 50<=len(raw)<=30000: raise ValueError('Unexpected RIPE prefix count')
    result=[]
    for value in raw:
        if '-' in value:
            a,b=map(lambda v:ip.IPv4Address(v.strip()),value.split('-',1))
            if int(b)<int(a) or int(b)-int(a)>50_000_000: raise ValueError('Unsafe RIPE range')
            result.extend(validate_net(str(n),True) for n in ip.summarize_address_range(a,b))
        else: result.append(validate_net(value,True))
    iran=list(ip.collapse_addresses(result))
    if not 50<=sum(n.num_addresses for n in iran)<=50_000_000: raise ValueError('Unsafe RIPE coverage')
    raw=fetch(ARVAN).splitlines()
    arvan=list(ip.collapse_addresses(validate_net(x.strip(),True) for x in raw if x.strip()))
    if not 1<=len(arvan)<=2000 or sum(n.num_addresses for n in arvan)>2_000_000: raise ValueError('Unsafe Arvan coverage')
    print(f'Validated country/CDN data: {len(iran)} Iran, {len(arvan)} Arvan prefixes')
    return iran+arvan

def resolve(domain):
    domain=domain.strip().lower().rstrip('.').encode('idna').decode('ascii')
    if not re.fullmatch(r'[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?',domain) or '.' not in domain:
        raise ValueError('Expected a domain name, not wildcard or URL')
    if any(not x or len(x)>63 or x.startswith('-') or x.endswith('-') for x in domain.split('.')):
        raise ValueError('Invalid domain labels')
    try: ip.IPv4Address(domain)
    except ValueError: pass
    else: raise ValueError('Use IP lists for IP addresses')
    return sorted({r[4][0] for r in socket.getaddrinfo(domain,None,socket.AF_INET,socket.SOCK_STREAM)})

def subtract(networks,exclusions):
    result=list(ip.collapse_addresses(networks))
    for e in ip.collapse_addresses(exclusions):
        out=[]
        for n in result:
            if not n.overlaps(e): out.append(n)
            elif n.subnet_of(e): continue
            else: out.extend(n.address_exclude(e))
        result=out
        if len(result)>MAX_ROUTES: raise ValueError('Too many route fragments')
    return list(ip.collapse_addresses(result))

def config(path,profile):
    data=json.loads(Path(path).read_text()) if path else {}
    if not isinstance(data,dict) or set(data)-{'direct_ips','direct_domains','force_vpn_ips','force_vpn_domains'}:
        raise ValueError('Unknown configuration fields')
    out={}
    for key in ('direct_ips','direct_domains','force_vpn_ips','force_vpn_domains'):
        value=data.get(key,[])
        if not isinstance(value,list) or len(value)>2048 or any(not isinstance(x,str) for x in value):
            raise ValueError('Expected bounded string list: '+key)
        out[key]=value
    if profile=='iran': out['direct_domains']=sorted(set(DEFAULT_DOMAINS+out['direct_domains']))
    return out

def make_plan(net,cfg,profile):
    direct=country_networks() if profile=='iran' else []
    direct+= [validate_net(x) for x in cfg['direct_ips']]
    for domain in cfg['direct_domains']:
        try: direct.extend(validate_net(x) for x in resolve(domain))
        except socket.gaierror:
            if domain not in DEFAULT_DOMAINS: raise
            print(f'WARNING: built-in domain not resolved: {domain}',file=sys.stderr)
    exclude=[ip.IPv4Network(x) for x in net['protect']]
    exclude.extend(validate_net(x) for x in cfg['force_vpn_ips'])
    for domain in cfg['force_vpn_domains']:
        exclude.extend(validate_net(x) for x in resolve(domain))
    result=subtract(direct,exclude)
    if len(result)>MAX_ROUTES: raise ValueError('Too many routes')
    return result

def boot():
    text=run('sysctl','-n','kern.boottime').stdout
    match=re.search(r'\bsec\s*=\s*(\d+)',text)
    if not match: raise RuntimeError('Cannot identify current boot')
    return match[1]

def exact(rows,n):
    return [r for r in rows if r['net']==str(n) and 'I' not in r['flags']]

def is_owned(row,record):
    return (row['gateway']==record['gateway'] and row['dev']==record['lan']
            and 'S' in row['flags'] and 'G' in row['flags'] and 'I' not in row['flags'])

def route_cmd(action,record):
    n=ip.IPv4Network(record['net'])
    dest=str(n.network_address) if n.prefixlen==32 else str(n)
    return run('route','-n',action,'-inet','-host' if n.prefixlen==32 else '-net',dest,record['gateway'],check=False)

def save(state):
    fd,tmp=tempfile.mkstemp(prefix='.journal-',dir=STATE)
    try:
        with os.fdopen(fd,'w') as f:
            json.dump(state,f); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,STATE/'journal.json')
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def load():
    p=STATE/'journal.json'
    return json.loads(p.read_text()) if p.exists() else None

def stop(state):
    if not state: print('No active macOS Split-IR journal'); return
    if state['boot']!=boot():
        print('Previous boot journal: no routes will be deleted on this boot.')
        (STATE/'journal.json').unlink()
        return
    failures=[]
    if state.get('pending'):
        pending=state['pending']
        if exact(routes(),pending['net']):
            failures.append(pending['net']+' (interrupted add; ownership uncertain)')
        else:
            state['pending']=None; save(state)
    for record in list(reversed(state['owned'])):
        current=exact(routes(),record['net'])
        if current:
            if len(current)!=1 or not is_owned(current[0],record):
                failures.append(record['net']); continue
            p=route_cmd('delete',record)
            if p.returncode: failures.append(record['net']); continue
        state['owned'].remove(record); save(state)
    if failures: raise RuntimeError(f'Routes not removed (ownership changed or command failed): {failures}; journal retained')
    (STATE/'journal.json').unlink()
    print('PASS: owned routes removed; VPN, PF and DNS settings unchanged')

def start(net,plan):
    if load(): raise RuntimeError('Existing journal: run status and stop first')
    state={'boot':boot(),'network':net,'owned':[],'pending':None}
    save(state)
    existing=routes()
    skipped=0
    try:
        for n in plan:
            # Any preexisting exact route is left untouched, including scoped entries.
            if any(r['net']==str(n) for r in existing):
                skipped+=1; continue
            record={'net':str(n),'gateway':net['gateway'],'lan':net['lan']}
            state['pending']=record; save(state)
            p=route_cmd('add',record)
            if p.returncode:
                if not exact(routes(),n): state['pending']=None; save(state)
                raise RuntimeError(f'Route add failed for {n}: {p.stderr.strip() or p.stdout.strip()}')
            state['owned'].append(record); state['pending']=None; save(state)
        final=routes()
        index={}
        for row in final:
            if 'I' not in row['flags']: index.setdefault(row['net'],[]).append(row)
        for record in state['owned']:
            found=index.get(record['net'],[])
            if len(found)!=1 or not is_owned(found[0],record):
                raise RuntimeError(f'Unexpected installed route: {record["net"]}')
        now=detect()
        if now!=net: raise RuntimeError('Network changed during activation')
        print(f'PASS: {len(state["owned"])} routes added; {skipped} existing exact routes preserved')
        print('Run check and HTTPS tests; actual egress not yet verified.')
    except BaseException:
        print('Activation failed; attempting owned-route rollback',file=sys.stderr)
        stop(state)
        raise

def show(target):
    try: addresses=[str(ip.IPv4Address(target))]
    except ValueError: addresses=resolve(target)
    for addr in addresses:
        row=lookup(addr)
        print(f'{target}: {addr} -> {row.get("interface","?")} via {row.get("gateway","on-link")}')
    print('Kernel route lookup only; not packet capture.')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['plan','start','stop','status','check'])
    p.add_argument('target',nargs='?')
    p.add_argument('--profile',choices=['iran','manual'],default='iran')
    p.add_argument('--config',help='JSON file with direct and force-VPN lists')
    a=p.parse_args()
    if sys.platform!='darwin': p.error('This backend is for macOS only')
    if a.command=='check':
        if not a.target: p.error('check needs a domain or IPv4')
        show(a.target); return
    if a.command=='plan':
        net=detect(); plan=make_plan(net,config(a.config,a.profile),a.profile)
        print(f'LAN={net["lan"]} VPN={net["vpn"]} gateway={net["gateway"]}; {len(plan)} candidate routes')
        print('First ten:',', '.join(map(str,plan[:10])))
        print('Read-only plan; no network changes.'); return
    if os.geteuid()!=0: p.error('Run start/stop/status with sudo')
    STATE.mkdir(mode=0o700,exist_ok=True)
    if STATE.is_symlink() or STATE.stat().st_uid!=0 or STATE.stat().st_mode & 0o077:
        raise RuntimeError('Unsafe journal directory')
    with (STATE/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if a.command=='stop': stop(load())
        elif a.command=='status':
            s=load()
            print('Active journal: '+('yes' if s else 'no'))
            if s:
                same_boot=s['boot']==boot()
                current=routes()
                index={}
                for row in current:
                    if 'I' not in row['flags']: index.setdefault(row['net'],[]).append(row)
                matched=sum(1 for r in s['owned'] if len(index.get(r['net'],[]))==1 and is_owned(index[r['net']][0],r)) if same_boot else 0
                print(f'Boot matches={same_boot}; routes recorded={len(s["owned"])}; matching now={matched}; pending={bool(s["pending"])}')
            try: print('Current:',detect())
            except (ValueError,RuntimeError) as e: print('Topology unavailable:',e)
        else:
            if load(): raise RuntimeError('Existing journal: stop first')
            net=detect()
            plan=make_plan(net,config(a.config,a.profile),a.profile)
            start(net,plan)

if __name__=='__main__':
    try: main()
    except (Exception,KeyboardInterrupt) as e:
        print(f'ERROR: {e}',file=sys.stderr); sys.exit(1)
