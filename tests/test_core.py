import importlib.util
import ipaddress
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import install

NET={'LAN':'eth9','PPP':'ppp7','DNS':'10.9.0.1','SUBNET':'10.9.0.0/24'}


def load(profile):
    import types
    mod=types.ModuleType('core')
    src=install.render((ROOT/'src/split-ir-v2.py.in').read_text(), NET, profile)
    exec(compile(src,'core','exec'),mod.__dict__)
    return mod


class CoreTests(unittest.TestCase):
    def test_templates(self):
        for profile in ['iran','manual']:
            script=install.render((ROOT/'src/split-ir.sh.in').read_text(), NET, profile)
            subprocess.run(['bash','-n'],input=script,text=True,check=True)
            self.assertIn('PPP=ppp7',script)
            self.assertIn('LAN=eth9',script)
            self.assertEqual('nftset=/ir/' in script,profile=='iran')
            self.assertNotIn('192.168.100.',script)
            self.assertIn('oifname "ppp7"',load(profile).geo_rule())
    def test_topology_detection(self):
        import json
        responses = {
            ('ip','-j','-4','route','get','1.1.1.1'): json.dumps([{'dev':'ppp7','prefsrc':'10.8.0.4'}]),
            ('nmcli','-t','-f','UUID,TYPE,DEVICE','connection','show','--active'): 'test-vpn:vpn:eth9\ntest-lan:ethernet:eth9',
            ('ip','-j','-d','link','show','dev','ppp7'): json.dumps([{'link_type':'ppp'}]),
            ('ip','-j','-4','route','show','table','all','default'): json.dumps([{'dev':'ppp7'},{'dev':'eth9','gateway':'10.9.0.1'}]),
            ('ip','-j','-4','rule','show'): json.dumps([{'priority':0},{'priority':32766}]),
            ('nmcli','-g','vpn.service-type','connection','show','uuid','test-vpn'): 'org.freedesktop.NetworkManager.pptp',
            ('ip','-j','-4','route','show','table','main','default'): json.dumps([{'dev':'ppp7'},{'dev':'eth9','gateway':'10.9.0.1'}]),
            ('nmcli','-g','GENERAL.TYPE','device','show','eth9'): 'ethernet',
            ('ip','-j','-4','addr','show','dev','eth9'): json.dumps([{'addr_info':[{'family':'inet','local':'10.9.0.20','prefixlen':24}]}]),
            ('nmcli','-g','IP4.DNS','device','show','eth9'): '8.8.8.8\n10.9.0.1',
        }
        with patch.object(install,'run',side_effect=lambda *args:responses[args]):
            self.assertEqual(install.detect(),NET)
            responses[('ip','-j','-4','route','get','1.1.1.1')]=json.dumps([{'dev':'ppp7','prefsrc':'10.8.0.99'}])
            self.assertEqual(install.detect(),NET)
            responses[('nmcli','-g','vpn.service-type','connection','show','uuid','test-vpn')]='org.freedesktop.NetworkManager.openvpn'
            with self.assertRaises(ValueError): install.detect()

    def test_manual_profile_no_fetch(self):
        m=load('manual')
        with patch.object(m,'fetch',side_effect=AssertionError('unexpected fetch')):
            self.assertEqual(m.get_networks()['combined'],[])
    def test_manual_validation(self):
        m=load('iran')
        with tempfile.TemporaryDirectory() as td:
            f=pathlib.Path(td)/'ips'
            f.write_text('8.8.4.4\n10.2.0.0/24 # example\n8.8.4.4/32\n')
            self.assertEqual(m.manual_networks(f),['8.8.4.4/32','10.2.0.0/24'])
            for invalid in ['0.0.0.0/0','1.2.3.4/24','127.0.0.1','::1','224.0.0.1','8.8.8.8; flush ruleset']:
                f.write_text(invalid)
                with self.assertRaises(ValueError): m.manual_networks(f)
    def test_empty_sets(self):
        m=load('manual')
        self.assertNotIn('add element',m.live_install([]))
        self.assertNotIn('add element',m.live_update([]))
        base='table ip split_ir {\n    chain route_out {\n'+m.ANCHOR+'\n    }\n}\n'
        result=m.persistent(base,[])
        self.assertNotIn('elements = {  }',result)
        self.assertLess(result.index(m.TAG_VPN),result.index(m.TAG_GEO))
    def test_merge(self):
        m=load('iran')
        self.assertEqual(m.effective({'combined':['8.8.8.0/25']},['8.8.8.128/25']),['8.8.8.0/24'])
    def test_ripe_without_resource(self):
        m=load('iran')
        import json
        raw=[str(ipaddress.IPv4Network(f'23.10.{i}.0/24')) for i in range(50)]
        with patch.object(m,'fetch',side_effect=[json.dumps({'status':'ok','data':{'resources':{'ipv4':raw}}}),'185.143.232.0/22']):
            self.assertTrue(m.get_networks()['combined'])
    def test_render_rejects_bad_interface(self):
        with self.assertRaises(ValueError): install.render('@LAN@',dict(NET,LAN='eth0;bad'),'iran')

if __name__=='__main__': unittest.main()
