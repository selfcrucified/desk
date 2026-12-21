import ctypes
import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from deskapp.core import Config, builtin_web_items
from deskapp.network import Adapter, RateSampler, IfRow, IfTable, ConnectivityHint, read_adapters, read_connectivity, vpn_state
from deskapp.widgets import Snapshot, readings, DEFAULT_WIDGETS


def nic(luid=1, **kw):
    return replace(Adapter(luid, "Ethernet", "Network", 6, 1, 1, 0, 0), **kw)


class NetworkTests(unittest.TestCase):
    def test_physical_traffic_and_vpn_not_double_counted(self):
        a,b = nic(),nic(2,kind=71)
        vpn = nic(3,name="AmneziaWG",flags=1)
        virtual = nic(4,flags=0)
        loop = nic(5,kind=24)
        sampler=RateSampler()
        first=sampler.update([a,b,vpn,virtual,loop],"internet",100)
        self.assertIsNone(first.rx_mbps)
        self.assertEqual(first.vpn,"адаптер UP")
        second=sampler.update([replace(a,rx=1_000_000,tx=250_000),replace(b,rx=500_000,tx=250_000),
            replace(vpn,rx=1_500_000),replace(virtual,rx=99_000_000),replace(loop,rx=99_000_000)],"internet",102)
        self.assertAlmostEqual(second.rx_mbps,6)
        self.assertAlmostEqual(second.tx_mbps,2)
        self.assertEqual(second.state,"internet")

    def test_removal_reset_gap_unknown_zero(self):
        a,b=nic(rx=1000),nic(2,rx=1000)
        sampler=RateSampler()
        self.assertIsNone(sampler.update([a,b],now=1).rx_mbps)
        self.assertIsNone(sampler.update([a],now=3).rx_mbps)
        self.assertEqual(sampler.update([a],now=5).rx_mbps,0)
        self.assertIsNone(sampler.update([replace(a,rx=0)],now=7).rx_mbps)
        self.assertIsNone(sampler.update([a],now=30).rx_mbps)
        self.assertIsNone(sampler.update(None,now=32).rx_mbps)
        self.assertIsNone(sampler.update([a],now=34).rx_mbps)
        self.assertIsNone(sampler.update([],now=36).rx_mbps)

    def test_physical_filter_and_vpn_states(self):
        for bad in [nic(flags=0),nic(flags=3),nic(flags=17),nic(flags=33),nic(flags=129),nic(oper_status=2),nic(kind=131)]:
            self.assertFalse(bad.physical_up)
        self.assertEqual(vpn_state([nic(name="WireGuard",oper_status=2)]),"адаптер DOWN")
        self.assertEqual(vpn_state([nic(description="WireGuard Tunnel")]),"адаптер UP")
        self.assertEqual(vpn_state([]),"выключен")
        self.assertEqual(vpn_state(None),"не определён")
        self.assertEqual(vpn_state([nic(name="Ethernet")]), "выключен")

    def test_widget_format_distinguishes_zero_unknown_and_os_hint(self):
        s=Snapshot(network="internet",rx_mbps=1.75,tx_mbps=0)
        out=readings(s,["network","rx","tx"])
        self.assertEqual(out["network"].text,"Онлайн")
        self.assertEqual(out["rx"].text,"1.8")
        self.assertEqual(out["tx"].text,"0.0")
        for state,text in (("local","Только LAN"),("offline","Офлайн"),("limited","Ограничен"),("unknown","—")):
            self.assertEqual(readings(Snapshot(network=state),["network"])["network"].text,text)
        self.assertEqual(readings(Snapshot(),["rx"])["rx"].text,"—")

    def test_migration_adds_metrics_once_and_respects_disabled_strip(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"config.json"
            old={"schema":1,"items":[],"widgets":["clock","ram"]}
            p.write_text(json.dumps(old))
            c=Config.load(p)
            self.assertEqual(c.widgets,["clock","ram","network","rx","tx"])
            c.widgets.remove("tx")
            c.save(p)
            self.assertEqual(Config.load(p).widgets,c.widgets)
            p.write_text(json.dumps({**old,"widgets":[]}))
            self.assertEqual(Config.load(p).widgets,[])
        self.assertEqual(len(DEFAULT_WIDGETS),8)

    def test_manual_speedtest_is_only_a_web_link(self):
        item=builtin_web_items()[0]
        self.assertEqual(item.kind,"url")
        self.assertEqual(item.target,"https://speed.cloudflare.com/")
        self.assertFalse(item.pinned)

    def test_abi_layout(self):
        self.assertEqual(ctypes.sizeof(IfRow),1352)
        self.assertEqual(IfTable.first.offset,8)
        self.assertEqual(IfRow.oper_status.offset,1156)
        self.assertEqual(IfRow.rx.offset,1208)
        self.assertEqual(IfRow.tx.offset,1280)
        self.assertEqual(ctypes.sizeof(ConnectivityHint),12)

    @unittest.skipUnless(os.name=="nt","Real Win32 network API")
    def test_windows_native_table(self):
        adapters=read_adapters()
        self.assertIsNotNone(adapters)
        self.assertTrue(adapters)
        self.assertTrue(any(a.kind==24 for a in adapters),"Expected Windows loopback interface")
        self.assertTrue(any(a.name for a in adapters))
        self.assertEqual(len({a.luid for a in adapters}),len(adapters))
        self.assertTrue(all(a.rx>=0 and a.tx>=0 for a in adapters))
        self.assertIn(read_connectivity(),{"unknown","internet","offline","local","limited"})
        sampler=RateSampler()
        self.assertIsNone(sampler.read().rx_mbps)
