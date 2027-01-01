import ipaddress
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from meteo_sk import constants as c, portal
from meteo_sk.config import load_config, merge, DisplayConfig
from meteo_sk.services import lan
from meteo_sk.state import AppState
from meteo_sk.ui.renderer import UIController
from meteo_sk.hardware.touch import TouchEvent


def device(ip,mac,icon="device"):
    return dict(ip=ip,mac=mac,hostname="",vendor="",icon=icon,ms=2.1)

class LanTests(unittest.TestCase):
    def setUp(self):
        self.route=[dict(dev="eth0",gateway="192.168.10.1")]
        self.address=[dict(ifname="eth0",addr_info=[dict(family="inet",scope="global",local="192.168.10.2",prefixlen=29)])]
        self.scope=lan.local_scope(self.route,self.address)

    def test_scope_and_neighbor_validation(self):
        self.assertEqual(self.scope,("eth0","192.168.10.2","192.168.10.1",ipaddress.ip_network("192.168.10.0/29")))
        for route,addr in [(self.route*2,self.address),([dict(dev="tun0",gateway="192.168.10.1")],self.address),
                           ([dict(dev="eth0",gateway="8.8.8.8")],self.address),
                           (self.route,[dict(ifname="eth0",addr_info=[dict(family="inet",scope="global",local="192.168.10.2",prefixlen=16)])])]:
            with self.assertRaises(ValueError):lan.local_scope(route,addr)
        rows=[dict(dev="eth0",dst="192.168.10.3",lladdr="00:11:22:33:44:55",state=["REACHABLE"]),
              dict(dev="eth0",dst="8.8.8.8",lladdr="00:11:22:33:44:55",state=["REACHABLE"]),
              dict(dev="wlan0",dst="192.168.10.4",lladdr="00:11:22:33:44:55",state=["REACHABLE"]),
              dict(dev="eth0",dst="192.168.10.5",lladdr="00:11:22:33:44:55",state=["FAILED"])]
        self.assertEqual(lan.neighbors(rows,self.scope),{"192.168.10.3":("00:11:22:33:44:55",True)})

    def test_mock_scan_private_targets_only(self):
        rows=[dict(dev="eth0",dst="192.168.10.1",lladdr="00:11:22:33:44:55",state=["REACHABLE"]),
              dict(dev="eth0",dst="192.168.10.3",lladdr="00:11:22:33:44:56",state=["REACHABLE"])]
        with patch.object(lan,"ping",side_effect=lambda iface,ip:(ip.endswith(".1"),1.0 if ip.endswith(".1") else None)) as ping,patch.object(lan,"ip_json",return_value=rows),patch.object(lan,"get_scope",return_value=self.scope):
            key,net,gw,devices=lan.scan(self.scope,"",lambda:True,{"001122":"Example"})
            self.assertEqual(set(x["ip"] for x in devices),{"192.168.10.1","192.168.10.2","192.168.10.3"})
            self.assertEqual(set(x.args[1] for x in ping.call_args_list),{"192.168.10."+str(i) for i in [1,3,4,5,6]})
            self.assertTrue(all(x.args[0]=="eth0" for x in ping.call_args_list))
            ping.reset_mock()
            with self.assertRaises(ValueError):lan.scan(self.scope,"different",lambda:True,{})
            self.assertEqual(ping.call_count,1)
            ping.reset_mock()
            with self.assertRaises(InterruptedError):lan.scan(self.scope,"",lambda:False,{})
            ping.assert_not_called()
        self.assertEqual(lan.manufacturer("02:11:22:33:44:55",{"021122":"Wrong"}),"")

    def test_iproute2_filtered_output_omits_dev(self):
        rows=[dict(dst="192.168.10.1",lladdr="00:11:22:33:44:55",state=["STALE"]),
              dict(dst="192.168.10.3",lladdr="00:11:22:33:44:56",state=["REACHABLE"]),
              dict(dev="wlan0",dst="192.168.10.4",lladdr="00:11:22:33:44:57",state=["REACHABLE"])]
        self.assertEqual(lan.neighbors(rows,self.scope),{})
        self.assertEqual(set(lan.neighbors(rows,self.scope,filtered=True)),{"192.168.10.1","192.168.10.3"})
        with patch.object(lan,"ping",return_value=(False,None)) as ping,patch.object(lan,"ip_json",return_value=rows),patch.object(lan,"get_scope",return_value=self.scope):
            key,net,gw,devices=lan.scan(self.scope,"",lambda:True,{})
            self.assertEqual(set(x["ip"] for x in devices),{"192.168.10.1","192.168.10.2","192.168.10.3"})
            self.assertEqual(ping.call_count,5)
            router=next(r for r in devices if r["ip"]==gw)
            self.assertFalse(router["confirmed"])
            with tempfile.TemporaryDirectory() as root:
                inv=lan.Inventory();inv.attach(Path(root)/"test.json",True)
                inv.apply(key,net,gw,devices)
                router=next(r for r in inv.snapshot()["devices"] if r["ip"]==gw)
                self.assertEqual(router["state"],"unknown")
                self.assertEqual(router["last"],0)
                self.assertEqual(inv.snapshot()["online"],2)
                self.assertEqual(inv.snapshot()["unknown"],1)
                self.assertEqual(inv.snapshot()["new"],0)
                with self.assertRaises(ValueError):lan.scan(self.scope,"different",lambda:True,{})

    def test_missing_gateway_mac_retries_only_gateway_then_stops(self):
        with patch.object(lan,"ping",return_value=(True,1.0)) as ping,patch.object(lan,"ip_json",return_value=[]):
            with self.assertRaisesRegex(ValueError,"MAC adresa routera"):
                lan.scan(self.scope,"",lambda:True,{})
            self.assertEqual([x.args for x in ping.call_args_list],[("eth0","192.168.10.1")]*2)

    def test_history_new_mac_roaming_restart_and_reset(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"private.json"
            inv=lan.Inventory();inv.attach(path,True)
            now=time.time()-100
            a=device("192.168.10.1","00:11:22:33:44:55","router")
            b=device("192.168.10.3","00:11:22:33:44:56")
            inv.apply("home","192.168.10.0/29",a["ip"],[a],now)
            self.assertEqual(inv.snapshot()["new"],0)
            inv.apply("home","192.168.10.0/29",a["ip"],[a,b],now+1)
            self.assertEqual(inv.snapshot()["new"],1)
            row=next(x for x in inv.snapshot()["devices"] if x["new"])
            inv.edit(row["id"],"Tlačiareň","printer")
            b["ip"]="192.168.10.4"
            inv.apply("home","192.168.10.0/29",a["ip"],[a,b],now+2)
            self.assertEqual(next(x for x in inv.snapshot()["devices"] if x["id"]==row["id"])["name"],"Tlačiareň")
            for i in range(3,6):
                inv.apply("home","192.168.10.0/29",a["ip"],[a],now+i)
            self.assertEqual(inv.snapshot()["missing"],1)
            inv.apply("home","192.168.10.0/29",a["ip"],[a,b],now+6)
            row=next(x for x in inv.snapshot()["devices"] if x["id"]==row["id"])
            self.assertEqual([x[1] for x in row["events"]],["online","missing","online"])
            other=lan.Inventory();other.attach(path,True)
            self.assertEqual(other.snapshot()["online"],0)
            self.assertEqual(other.snapshot()["unknown"],2)
            self.assertEqual(path.stat().st_mode & 0o777,0o600)
            with self.assertRaises(ValueError):other.apply("wrong","",a["ip"],[a])
            with self.assertRaises(ValueError):other.reset_network()
            other.toggle(False);other.reset_network()
            self.assertEqual(other.snapshot()["devices"],[])

    def test_retain_old_devices_and_all_on_one_screen(self):
        from meteo_sk.ui.views.lan_view import grid_boxes,device_color,STATUS_COLORS,render_grid
        with tempfile.TemporaryDirectory() as root:
            s=AppState(start_view=c.VIEW_LAN)
            s.lan.attach(Path(root)/"lan.json",True)
            now=time.time()
            devices=[device(f"192.168.10.{i}",f"00:11:22:33:44:{i:02x}") for i in range(1,61)]
            # More than 30 days old, including an unnamed device, remains known.
            s.lan.apply("home","192.168.10.0/24","192.168.10.1",devices,now-31*86400)
            for i in range(3):
                s.lan.apply("home","192.168.10.0/24","192.168.10.1",devices[:30],now+i)
            snapshot=s.lan.snapshot()
            self.assertEqual(len(snapshot["devices"]),60)
            self.assertEqual(snapshot["missing"],30)
            ui=UIController(DisplayConfig(),s)
            ui.render()
            hits=[h for h in ui.hits if h.action=="lan_detail"]
            self.assertEqual(len(hits),60)
            self.assertEqual(set(h.payload for h in hits),{r["id"] for r in snapshot["devices"]})
            self.assertFalse(any(h.action=="lan_page" for h in ui.hits))
            for n in (1,3,18,24,40,60,100,254,512):
                boxes=grid_boxes(n)
                self.assertEqual(len(boxes),n)
                self.assertEqual(len(set(boxes)),n)
                self.assertTrue(all(0<=a<b<480 and 0<=c<d<284 for a,c,b,d in boxes))
            # New overrides availability, and the three ordinary statuses Color-map separately.
            for state in ("online","unknown","missing"):
                self.assertEqual(device_color({"new":False,"state":state}),STATUS_COLORS[state])
                self.assertEqual(device_color({"new":True,"state":state}),STATUS_COLORS["new"])
            other=lan.Inventory();other.attach(Path(root)/"lan.json",True)
            self.assertEqual(len(other.snapshot()["devices"]),60)

    def test_menu_portal_and_touch(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"config.json"
            merge(path,{"display.views":[v for v in c.DEFAULT_ORDER if v not in (c.VIEW_LAN,c.VIEW_COMICS)],"display.menu_version":9})
            self.assertIn(c.VIEW_LAN,load_config(path).display.views)
            merge(path,{"display.views":[c.VIEW_HOME],"display.menu_version":9})
            self.assertNotIn(c.VIEW_LAN,load_config(path).display.views)
            s=AppState(start_view=c.VIEW_LAN)
            s.lan.attach(Path(root)/"lan.json",True)
            s.lan.apply("home","192.168.10.0/29","192.168.10.1",[device("192.168.10.1","00:11:22:33:44:55","router")])
            s.lan.apply("home","192.168.10.0/29","192.168.10.1",[device("192.168.10.1","00:11:22:33:44:55","router"),device("192.168.10.3","00:11:22:33:44:56")])
            self.assertNotIn("lan",portal.overview(s,c.VIEW_HOME,c.DEFAULT_ORDER))
            self.assertEqual(portal.overview(s,c.VIEW_LAN,c.DEFAULT_ORDER)["lan"]["new"],1)
            ui=UIController(DisplayConfig(),s)
            self.assertEqual(ui.render().size,(480,320))
            hit=next(h for h in ui.hits if h.action=="lan_detail")
            ui.handle_event(TouchEvent("tap",(hit.x0+hit.x1)//2,(hit.y0+hit.y1)//2))
            self.assertIsNotNone(s.lan_selected)
            ui.render()
            ui.handle_event(TouchEvent("tap",40,60))
            self.assertIsNone(s.lan_selected)
