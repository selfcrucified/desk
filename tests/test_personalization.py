import os
import json
import queue
import tempfile
import time
import unittest
from dataclasses import asdict,replace
from pathlib import Path
from unittest.mock import Mock

from deskapp.core import Config,Item,favorite_items,toggle_pin,scene_items
from deskapp.personalization import PanelPrefs,HotkeyBinding,HOTKEYS,DEFAULT_HOTKEY,FALLBACK_HOTKEY
from deskapp.scenarios import Scene


class PanelTests(unittest.TestCase):
    def test_roundtrip_old_config_and_order(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"config.json"
            c=Config()
            c.save(p)
            raw=json.loads(p.read_text(encoding="utf-8"))
            raw.pop("panel");p.write_text(json.dumps(raw))
            c=Config.load(p)
            self.assertEqual(c.panel,PanelPrefs())
            c.panel=PanelPrefs(("files","flow"),9,False,"ctrl-alt-d")
            c.save(p)
            self.assertEqual(Config.load(p),c)
            self.assertEqual([x.id for x in favorite_items(c)][:2],["files","flow"])

    def test_invalid_preferences(self):
        for overrides in ({"cards":4},{"cards":True},{"recent":1},{"order":["a","a"]},
                          {"order":"flow"},{"order":[3]},{"hotkey":"win-space"},{"hotkey":[]},):
            with self.subTest(overrides=overrides),self.assertRaises(ValueError):
                PanelPrefs.from_dict({**asdict(PanelPrefs()),**overrides})

    def test_pin_indexed_path_and_unpin_preserves_command(self):
        c=Config()
        item=Item("path:test","File","open","C:/Sample.txt","Файл")
        self.assertTrue(toggle_pin(c,item))
        self.assertEqual(favorite_items(c)[0].id,item.id)
        self.assertTrue(next(x for x in c.items if x.id==item.id).pinned)
        self.assertFalse(toggle_pin(c,item))
        self.assertNotIn(item.id,[i.id for i in favorite_items(c)])
        self.assertTrue(any(x.id==item.id and not x.pinned for x in c.items))

    def test_cross_kind_order_and_repin(self):
        c=Config(scenes=[Scene("scene-work","Work",("hmpg",))])
        scene=scene_items(c.scenes)[0]
        self.assertTrue(toggle_pin(c,scene))
        custom=next(x for x in c.items if x.id=="hmpg")
        self.assertTrue(toggle_pin(c,custom))
        self.assertEqual([x.id for x in favorite_items(c)][:2],["hmpg","scene-work"])
        self.assertFalse(toggle_pin(c,scene))
        self.assertTrue(toggle_pin(c,scene))
        self.assertEqual([x.id for x in favorite_items(c)][:2],["scene-work","hmpg"])
        self.assertIsNone(toggle_pin(c,Item("win:test","Window","window","")))

    def test_hotkey_swap_and_stale_messages(self):
        binding=HotkeyBinding()
        register=Mock(return_value=True)
        unregister=Mock(return_value=True)
        self.assertEqual(binding.startup(DEFAULT_HOTKEY,register,unregister),DEFAULT_HOTKEY)
        old_id=binding.ident
        old_param=(HOTKEYS[DEFAULT_HOTKEY][2]<<16)|HOTKEYS[DEFAULT_HOTKEY][1]
        self.assertTrue(binding.accepts(old_id,old_param))
        self.assertTrue(binding.change("ctrl-alt-d",register,unregister))
        self.assertNotEqual(binding.ident,old_id)
        unregister.assert_called_once_with(old_id)
        self.assertFalse(binding.accepts(old_id,old_param))
        self.assertFalse(binding.accepts(binding.ident,old_param))
        key="ctrl-alt-d";param=(HOTKEYS[key][2]<<16)|HOTKEYS[key][1]
        self.assertTrue(binding.accepts(binding.ident,param))
        binding.close(unregister)
        self.assertFalse(binding.accepts(2,param))

    def test_conflict_keeps_previous_registration(self):
        binding=HotkeyBinding()
        register=Mock(side_effect=[True,False])
        unregister=Mock(return_value=True)
        self.assertTrue(binding.change(DEFAULT_HOTKEY,register,unregister))
        self.assertFalse(binding.change("ctrl-alt-d",register,unregister))
        self.assertEqual(binding.key,DEFAULT_HOTKEY)
        unregister.assert_not_called()

    def test_release_failure_rolls_back_new_registration(self):
        binding=HotkeyBinding()
        register=Mock(return_value=True)
        unregister=Mock(side_effect=[False,True])
        self.assertTrue(binding.change(DEFAULT_HOTKEY,register,unregister))
        self.assertFalse(binding.change("ctrl-alt-d",register,unregister))
        self.assertEqual(binding.key,DEFAULT_HOTKEY)
        self.assertEqual([x.args[0] for x in unregister.call_args_list],[1,2])

    def test_startup_fallback_and_no_hotkey(self):
        binding=HotkeyBinding()
        self.assertEqual(binding.startup("ctrl-alt-d",Mock(side_effect=[False,False,True]),Mock()),FALLBACK_HOTKEY)
        binding=HotkeyBinding()
        self.assertIsNone(binding.startup(DEFAULT_HOTKEY,Mock(return_value=False),Mock()))
        self.assertIsNone(binding.label)

    @unittest.skipUnless(os.name=="nt","Real Win32 hotkey registration")
    def test_native_hotkey_conflict_and_rebind(self):
        from deskapp.win import Tray,register_hotkey,unregister_hotkey
        events=queue.Queue()
        tray=Tray(events,Path(__file__).resolve().parents[1]/"assets"/"desk.ico")
        reserved=None
        test_id=415
        tray.start()
        try:
            self.assertTrue(tray.ready.wait(6))
            old=tray.hotkey_key
            self.assertIn(old,HOTKEYS)
            for key,(_,mod,vk) in HOTKEYS.items():
                if key!=old and register_hotkey(None,test_id,mod|0x4000,vk):
                    reserved=key
                    break
            self.assertIsNotNone(reserved,"Need an available test combination")
            def result(token):
                until=time.monotonic()+6
                while time.monotonic()<until:
                    evt=events.get(timeout=max(.1,until-time.monotonic()))
                    if isinstance(evt,tuple) and evt[:2]==("hotkey-result",token):
                        return evt[2]
                self.fail("No hotkey result")
            self.assertTrue(tray.request_hotkey(reserved,101))
            self.assertFalse(result(101))
            self.assertEqual(tray.hotkey_key,old)
            self.assertTrue(unregister_hotkey(None,test_id))
            chosen,reserved=reserved,None
            self.assertTrue(tray.request_hotkey(chosen,102))
            self.assertTrue(result(102))
            self.assertEqual(tray.hotkey_key,chosen)
        finally:
            if reserved:
                unregister_hotkey(None,test_id)
            tray.stop()
