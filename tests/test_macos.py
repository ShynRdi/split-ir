import importlib.util
import ipaddress as ip
import pathlib
import tempfile
import unittest
from unittest.mock import patch

P=pathlib.Path(__file__).resolve().parents[1]/'backends/macos/split_ir.py'
spec=importlib.util.spec_from_file_location('mac_split_ir',P)
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

ROUTES="""Destination        Gateway            Flags           Netif Expire
default            link#24            UCSg            ppp3
default            192.0.2.1          UGScIg          en7
192.0.2/24         link#14            UCS             en7
203.0.113.4        192.0.2.1          UGHS            en7
185.143.232/22     192.0.2.1          UGSc            en7
"""
NC='* (Connected) 00000000 PPP --> L2TP "Synthetic" [PPP:L2TP]'
NWI='VPN server : 203.0.113.4'
DNS='nameserver[0] : 8.8.4.4'

class MacTests(unittest.TestCase):
    def test_topology(self):
        n=m.topology(m.parse_routes(ROUTES),NC,NWI,DNS,{'interface':'ppp3'})
        self.assertEqual((n['lan'],n['vpn'],n['gateway']),('en7','ppp3','192.0.2.1'))
        self.assertIn('203.0.113.4',n['protect'])
        self.assertIn('8.8.4.4',n['protect'])
    def test_reject_unsupported(self):
        for nc in ['',NC+'\n'+NC,NC.replace('L2TP','IKEv2')]:
            with self.assertRaises(ValueError):
                m.topology(m.parse_routes(ROUTES),nc,NWI,DNS,{'interface':'ppp3'})
        with self.assertRaises(ValueError):
            m.topology(m.parse_routes(ROUTES),NC,NWI,DNS,{'interface':'en7'})
    def test_parse(self):
        self.assertEqual(m.parse_destination('185.143.232/22','UGSc'),ip.IPv4Network('185.143.232.0/22'))
        self.assertEqual(m.parse_destination('192.0.2','UCS'),ip.IPv4Network('192.0.2.0/24'))
        self.assertEqual(m.parse_destination('203.0.113.4','UGHS'),ip.IPv4Network('203.0.113.4/32'))
        self.assertEqual(m.exact(m.parse_routes(ROUTES),'185.143.232.0/22')[0]['dev'],'en7')
        self.assertFalse(any(r['dev']=='en7' for r in m.exact(m.parse_routes(ROUTES),'0.0.0.0/0')))
    def test_subtract(self):
        nets=m.subtract([ip.IPv4Network('8.8.8.0/24')],[ip.IPv4Network('8.8.8.8/32')])
        self.assertEqual(sum(n.num_addresses for n in nets),255)
        self.assertFalse(any(ip.IPv4Address('8.8.8.8') in n for n in nets))
    def test_manual_no_download(self):
        with patch.object(m,'fetch',side_effect=AssertionError('download')):
            plan=m.make_plan({'protect':['8.8.8.8']},{'direct_ips':['8.8.8.0/24'],'direct_domains':[],
                  'force_vpn_ips':['8.8.8.128/25'],'force_vpn_domains':[]},'manual')
        self.assertEqual(sum(n.num_addresses for n in plan),127)
    def test_validation(self):
        for x in ['0.0.0.0/0','127.0.0.1','224.0.0.0/24','1.2.3.4/24','::1','169.254.0.0/16']:
            with self.subTest(x=x),self.assertRaises(ValueError): m.validate_net(x)
        self.assertEqual(str(m.validate_net('10.42.0.1')),'10.42.0.1/32')
    def test_ownership(self):
        rec={'net':'185.143.232.0/22','gateway':'192.0.2.1','lan':'en7'}
        row=m.exact(m.parse_routes(ROUTES),rec['net'])[0]
        self.assertTrue(m.is_owned(row,rec))
        self.assertFalse(m.is_owned(dict(row,dev='ppp3'),rec))
        self.assertFalse(m.is_owned(dict(row,flags='UGScI'),rec))
    def test_commands(self):
        record={'net':'185.143.232.0/22','gateway':'192.0.2.1','lan':'en7'}
        with patch.object(m,'run') as call:
            m.route_cmd('add',record)
            call.assert_called_once_with('route','-n','add','-inet','-net','185.143.232.0/22','192.0.2.1',check=False)
    def test_config(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td)/'config.json'
            p.write_text('{"direct_ips":["8.8.4.4"]}')
            self.assertEqual(m.config(p,'manual')['direct_domains'],[])
            self.assertIn('digikala.com',m.config(p,'iran')['direct_domains'])
            p.write_text('{"bogus":[]}')
            with self.assertRaises(ValueError): m.config(p,'manual')

    def test_stop_preserves_conflicting_route(self):
        record={'net':'185.143.232.0/22','gateway':'192.0.2.1','lan':'en7'}
        row=dict(record,dev='ppp3',flags='UGSc')
        state={'boot':'1','pending':None,'owned':[record]}
        with patch.object(m,'boot',return_value='1'),patch.object(m,'routes',return_value=[row]),patch.object(m,'route_cmd') as command:
            with self.assertRaises(RuntimeError): m.stop(state)
            command.assert_not_called()
            self.assertEqual(state['owned'],[record])
    def test_stop_owned_route(self):
        import subprocess
        record={'net':'185.143.232.0/22','gateway':'192.0.2.1','lan':'en7'}
        row=dict(record,dev='en7',flags='UGSc')
        with tempfile.TemporaryDirectory() as td,patch.object(m,'STATE',pathlib.Path(td)),patch.object(m,'boot',return_value='1'),patch.object(m,'routes',return_value=[row]),patch.object(m,'route_cmd',return_value=subprocess.CompletedProcess([],0)) as command:
            state={'boot':'1','pending':None,'owned':[record]}
            m.save(state); m.stop(state)
            command.assert_called_once_with('delete',record)
            self.assertIsNone(m.load())
    def test_old_boot_never_deletes(self):
        with tempfile.TemporaryDirectory() as td,patch.object(m,'STATE',pathlib.Path(td)),patch.object(m,'boot',return_value='2'),patch.object(m,'route_cmd') as command:
            state={'boot':'1','pending':None,'owned':[]}
            m.save(state); m.stop(state)
            command.assert_not_called()
            self.assertIsNone(m.load())

if __name__=='__main__': unittest.main()
