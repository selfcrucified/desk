import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from deskapp.core import Config, Item, dispatch, system_items
from deskapp.search import parse_query, scoped_catalog, search
from deskapp.system_actions import ACTIONS, open_action
from deskapp.widgets import (DEFAULT_WIDGETS, DiskValue, Snapshot, disk_usage,
                             normalize_drive, readings, validate_widgets)


class DashboardTests(unittest.TestCase):
    def test_old_settings_migrate_without_changing_user_items(self):
        with tempfile.TemporaryDirectory() as t:
            path = Path(t)/"config.json"
            record = {"id":"custom", "name":"Notes", "kind":"open", "target":"C:/file.txt", "pinned":True}
            old = {"schema":1,"items":[record],"roots":["D:/docs"],"recent":["custom"]}
            path.write_text(json.dumps(old))
            config = Config.load(path)
            self.assertEqual(config.widgets, list(DEFAULT_WIDGETS))
            self.assertEqual(config.items, [Item.from_dict(record)])
            self.assertEqual(config.roots, ["D:/docs"])
            self.assertEqual(config.recent, ["custom"])
            config.widgets = ["disk", "clock"]
            config.disk_drive = "K:"
            config.save(path)
            self.assertEqual(Config.load(path), config)

    def test_empty_widgets_and_invalid_settings(self):
        self.assertEqual(validate_widgets([]), [])
        for value in ("disk", ["foo"], ["cpu","cpu"], [1]):
            with self.assertRaises(ValueError):
                validate_widgets(value)
        self.assertEqual(normalize_drive("k:"), "K:")
        for value in ("K:/x", "\\\\server", "", None):
            with self.assertRaises(ValueError):
                normalize_drive(value)

    def test_widget_order_and_value_format(self):
        snapshot = Snapshot(cpu=95, ram=52, vpn="адаптер UP", disk=DiskValue(5*1024**3, 100*1024**3), clock=datetime(2026,12,21,9,7))
        out = readings(snapshot, ["clock","disk","vpn","cpu","ram"], "K:")
        self.assertEqual(list(out), ["clock","disk","vpn","cpu","ram"])
        self.assertEqual(out["clock"].text,"09:07")
        self.assertEqual(out["disk"].text,"5.0 ГиБ")
        self.assertEqual(out["disk"].tone,"alert")
        self.assertEqual(out["vpn"].text,"Адаптер UP")
        self.assertEqual(out["vpn"].tone,"success")
        self.assertEqual(out["cpu"].tone,"alert")
        self.assertEqual(out["ram"].text,"52%")

    def test_widget_unknowns(self):
        out = readings(Snapshot(), ["cpu","ram","vpn","disk"])
        self.assertTrue(all(v.text == "—" for v in out.values()))
        self.assertEqual(readings(Snapshot(vpn="адаптер DOWN"), ["vpn"])["vpn"].text,"Адаптер DOWN")

    def test_disk_does_not_read_nonfixed_drive(self):
        with patch("deskapp.widgets.os.name","nt"), patch("deskapp.widgets.fixed_drives",return_value=["C:"]), patch("deskapp.widgets.shutil.disk_usage") as usage:
            self.assertIsNone(disk_usage("K:"))
            usage.assert_not_called()
            usage.return_value = type("U",(),{"free":12,"total":24})()
            self.assertEqual(disk_usage("C:"), DiskValue(12,24))
            usage.assert_called_once_with("C:\\")

    def test_system_catalog_and_scope(self):
        items = system_items()
        self.assertEqual(len(items), 12)
        self.assertEqual(len({i.id for i in items}),len(items))
        self.assertEqual(parse_query("sys:звук"),("sys","звук"))
        self.assertEqual(parse_query("сист:звук"),("sys","звук"))
        self.assertEqual(scoped_catalog([*items,Item("x","X","command","cmd.exe")],[],[],"sys"),items)
        self.assertEqual(search(items,"микрофон")[0].target,"sound")
        self.assertEqual(search(items,"масштаб")[0].target,"display")

    def test_system_dispatch_allowlist(self):
        raw = {"id":"system-sound","name":"Sound","kind":"system","target":"sound"}
        record = Item.from_dict(raw)
        with patch("deskapp.core.open_action") as run:
            dispatch(record)
            run.assert_called_once_with("sound")
        for target in ("ms-settings:sound", "cmd.exe", "https://bad.test", "missing"):
            with self.subTest(target=target), self.assertRaises(ValueError):
                Item.from_dict({**raw,"target":target})
            with self.assertRaises(ValueError):
                open_action(target)
        with self.assertRaises(ValueError):
            Item.from_dict({**raw,"args":["unexpected"]})
        with self.assertRaises(ValueError):
            dispatch(Item("a","Bad","system","sound",args=("unexpected",)))
        with patch("deskapp.system_actions.os.name","nt"), patch("deskapp.system_actions.os.startfile", create=True) as launch:
            for key, action in ACTIONS.items():
                open_action(key)
                launch.assert_called_with(action.uri)
                self.assertTrue(action.uri.startswith("ms-settings:"))

if __name__ == "__main__":
    unittest.main()
