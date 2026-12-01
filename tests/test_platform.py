import unittest
from unittest.mock import patch
import platform_support as p

class PlatformTests(unittest.TestCase):
    def test_distro_families(self):
        for name,family in [('debian','debian'),('ubuntu','debian'),('linuxmint','debian'),
                            ('kali','debian'),('fedora','fedora'),('rocky','fedora'),
                            ('arch','arch'),('manjaro','arch')]:
            with self.subTest(name=name):
                self.assertEqual(p.distro_family('ID='+name),family)
        self.assertEqual(p.distro_family('ID=custom\nID_LIKE="ubuntu debian"'),'debian')
        with self.assertRaises(ValueError): p.distro_family('ID=alpine')
    def test_dependencies(self):
        for distro,package in [('debian','dnsmasq-base'),('fedora','bind-utils'),('arch','bind')]:
            self.assertIn(package,p.dependency_command('ID='+distro).split())
        with patch.object(p.shutil,'which',return_value=None):
            with self.assertRaises(ValueError): p.require_dependencies()
    def test_protocols(self):
        for protocol,link in [
            ('pptp',{'link_type':'ppp'}),
            ('l2tp',{'link_type':'ppp'}),
            ('openvpn',{'linkinfo':{'info_kind':'tun','info_data':{'type':'tun'}}}),
        ]:
            with self.subTest(protocol=protocol):
                self.assertEqual(p.classify_tunnel([('id','vpn','eth9')],'random0',link,
                    lambda _: 'org.freedesktop.NetworkManager.'+protocol),protocol)
        self.assertEqual(p.classify_tunnel([('id','wireguard','wg17')],'wg17',
            {'linkinfo':{'info_kind':'wireguard'}},lambda _: None),'wireguard')
    def test_reject_ambiguous_tunnels(self):
        link={'link_type':'ppp'}
        for profiles in [[], [('a','vpn','eth0'),('b','wireguard','wg0')]]:
            with self.assertRaises(ValueError): p.classify_tunnel(profiles,'ppp0',link,lambda _: 'org.freedesktop.NetworkManager.pptp')
        with self.assertRaises(ValueError): p.classify_tunnel([('a','vpn','eth0')],'tun0',
            {'linkinfo':{'info_kind':'tun','info_data':{'type':'tap'}}},lambda _: 'org.freedesktop.NetworkManager.openvpn')
        with self.assertRaises(ValueError): p.classify_tunnel([('a','wireguard','wg1')],'wg0',
            {'linkinfo':{'info_kind':'wireguard'}},lambda _: None)
    def test_main_table(self):
        lan={'dev':'eth0','gateway':'10.1.1.1'}
        for protocol in ('pptp','l2tp','openvpn','wireguard'):
            routes=[lan,{'dev':'tunnel0'}]
            self.assertEqual(p.validate_routes(protocol,'tunnel0',routes,routes,[{'priority':0},{'priority':32766}]),lan)
    def test_wireguard_policy(self):
        lan={'dev':'eth0','gateway':'10.1.1.1'}
        routes=[lan,{'dev':'wg0','table':51820}]
        rules=[{'priority':0},{'priority':32764},{'priority':32765,'fwmark':'0xca6c'},{'priority':32766}]
        self.assertEqual(p.validate_routes('wireguard','wg0',[lan],routes,rules),lan)
        for protocol in ('pptp','l2tp','openvpn'):
            with self.assertRaises(ValueError): p.validate_routes(protocol,'wg0',[lan],routes,rules)
        for rule in ({'priority':100},{'priority':120,'fwmark':'0x40000000'}):
            with self.assertRaises(ValueError): p.validate_routes('wireguard','wg0',[lan],routes,rules+[rule])
    def test_no_direct_gateway(self):
        with self.assertRaises(ValueError): p.validate_routes('pptp','ppp0',[{'dev':'ppp0'}],[],[])

if __name__ == '__main__': unittest.main()
