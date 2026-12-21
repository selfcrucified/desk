import os
import sys
import subprocess
import threading
import time
import uuid
import json
import tempfile
import unittest
from dataclasses import asdict,replace
from pathlib import Path
from unittest.mock import Mock

from deskapp.core import Config,Item,auto_target,scene_items
from deskapp.scenarios import Scene,build_plan,resolve_plan_parameters,run_workspace
from deskapp.windowing import WindowInfo,Rect,list_windows,inspect_with_image,monitor_workarea,place_window,window_bounds,zones
from deskapp.workspaces import WindowRule,validate_rules,match_layout,select_reused,layout_preview


def rule(step="a",exe=r"C:\Apps\Editor.exe",klass="EditorClass",hint="",reuse=False):
    return WindowRule(step,exe,klass,hint,reuse)


def window(n=1,exe=r"C:\Apps\Editor.exe",klass="EditorClass",title="Editor"):
    return WindowInfo(n,42+n,1,title,klass,exe=exe)


def scenario(rules):
    return Scene("scene-work","Work",tuple(r.step_id for r in rules),delay_ms=0,layout=tuple(rules))


def actions(s):
    return [Item(i,i,"open",r"C:\Test\app.exe") for i in s.steps]


def execute(s,scan,dispatcher=None,move=None,cancel=None,inspector=None,**options):
    plan=build_plan(s,actions(s),[],auto_target)
    return run_workspace(s,plan,dispatcher or Mock(),scan,lambda _:Rect(0,0,1000,800),
                         inspector or (lambda hwnd: next((w for w in scan() if w.hwnd==hwnd),None)),
                         move or Mock(),cancel,**options)


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.a=rule()
        self.b=rule("b",r"C:\Apps\Browser.exe","BrowserClass")
        self.windows=[window(),window(2,self.b.exe,self.b.class_name,"Browser")]

    def test_roundtrip_migration_order_and_no_live_ids(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"config.json"
            old=asdict(Scene("scene-old","Old",("a","b")))
            old.pop("layout")
            path.write_text(json.dumps({"schema":1,"items":[asdict(i) for i in actions(scenario([self.a,self.b]))],"scenes":[old]}))
            self.assertEqual(Config.load(path).scenes[0].layout,())
            s=Scene.from_dict({**old,"layout":[asdict(self.b),asdict(self.a)]})
            self.assertEqual(s.layout,(self.a,self.b))
            c=Config.load(path);c.scenes=[s];c.save(path)
            self.assertEqual(Config.load(path).scenes,[s])
            raw=json.loads(path.read_text(encoding="utf-8"))["scenes"][0]["layout"]
            self.assertTrue(all(set(r)=={"step_id","exe","class_name","title_hint","reuse"} for r in raw))
            self.assertIn("Пространство",scene_items([s])[0].detail)

    def test_invalid_rules(self):
        raw=asdict(self.a)
        for overrides in ({"exe":"editor.exe"},{"exe":"C:editor.exe"},{"exe":r"C:\file.bat"},{"class_name":""},{"reuse":1},{"title_hint":"a\nb"}):
            with self.subTest(overrides=overrides),self.assertRaises(ValueError):
                WindowRule.from_dict({**raw,**overrides})
        for rules in ([self.a],[self.a,self.a],[self.a,replace(self.a,step_id="b")],[self.a,replace(self.b,step_id="c")]):
            with self.subTest(rules=rules),self.assertRaises(ValueError):
                validate_rules([asdict(r) for r in rules],("a","b"))

    def test_matching_exact_path_class_and_optional_title(self):
        other=window(3,r"D:\Apps\Editor.exe")
        other_class=window(4,klass="Other")
        wrong_title=window(5,title="Other")
        a=replace(self.a,title_hint="EDIT")
        found,error=match_layout([a,self.b],self.windows+[other,other_class,wrong_title])
        self.assertEqual(found,tuple(self.windows));self.assertFalse(error)
        ambiguous,error=match_layout([self.a,self.b],self.windows+[wrong_title])
        self.assertIsNone(ambiguous);self.assertIn("неоднозначно",error)

    def test_same_window_for_two_rules_not_accepted(self):
        rule_b=replace(self.a,step_id="b",title_hint="edit")
        found,error=match_layout([self.a,rule_b],self.windows)
        self.assertIsNone(found);self.assertIn("Одно окно",error)

    def test_ambiguity_or_missing_never_moves_windows(self):
        s=scenario([self.a,self.b])
        for records in ([self.windows[0]], self.windows+[window(3)]):
            launch,move=Mock(),Mock()
            result=execute(s,lambda:records,launch,move,timeout=0)
            self.assertFalse(result.success)
            self.assertEqual(result.completed,2)
            move.assert_not_called()
            self.assertEqual(launch.call_count,2)

    def test_reuse_explicit_and_unambiguous_prelaunch(self):
        a=replace(self.a,reuse=True)
        s=scenario([a,self.b])
        launch,move=Mock(),Mock()
        result=execute(s,lambda:self.windows,launch,move,timeout=.3,interval=0,settle=0)
        self.assertTrue(result.success)
        self.assertEqual((result.completed,result.reused,result.placed),(2,1,2))
        self.assertEqual(launch.call_count,1)
        self.assertEqual(launch.call_args.args[0].id,"b")
        self.assertEqual(move.call_count,2)
        launch.reset_mock();move.reset_mock()
        result=execute(s,lambda:self.windows+[window(3)],launch,move,timeout=0)
        self.assertFalse(result.success);self.assertEqual(result.completed,0)
        launch.assert_not_called();move.assert_not_called()

    def test_reused_window_identity_is_not_replaced(self):
        a=replace(self.a,reuse=True)
        reused=select_reused([a],self.windows)
        found,error=match_layout([a,self.b],[window(7),self.windows[1]],reused)
        self.assertIsNone(found)
        self.assertIn("не найдено",error)

    def test_failure_cancel_and_partial_layout(self):
        s=scenario([self.a,self.b])
        launch=Mock(side_effect=RuntimeError("launch failed"));move=Mock()
        err=execute(s,lambda:self.windows,launch,move,timeout=0)
        self.assertFalse(err.success);move.assert_not_called()
        cancel=threading.Event()
        launch=Mock(side_effect=lambda _:cancel.set())
        err=execute(s,lambda:self.windows,launch,move,cancel,timeout=.3,interval=0,settle=0)
        self.assertTrue(err.cancelled);move.assert_not_called()
        cancel.clear()
        move=Mock(side_effect=lambda *_:cancel.set())
        err=execute(s,lambda:self.windows,Mock(),move,cancel,timeout=.3,interval=0,settle=0)
        self.assertTrue(err.cancelled);self.assertEqual(err.placed,1)
        self.assertEqual(move.call_count,1)

    def test_preflight_image_change_blocks_all_moves(self):
        s=scenario([self.a,self.b]);move=Mock()
        changed={w.hwnd:w for w in self.windows}
        changed[2]=replace(changed[2],exe=r"D:\Other.exe")
        result=execute(s,lambda:self.windows,move=move,inspector=changed.get,timeout=.3,interval=0,settle=0)
        self.assertFalse(result.success)
        self.assertEqual(result.placed,0)
        move.assert_not_called()

    def test_preview_and_parameter_resolve_preserve_step_id(self):
        s=scenario([replace(self.a,reuse=True),self.b])
        plan=build_plan(s,actions(s),[],auto_target)
        self.assertEqual([x.step_id for x in resolve_plan_parameters(plan,lambda x:x)],["a","b"])
        preview=layout_preview(s.layout,{"a":"Editor","b":"Browser"})
        self.assertIn("Слева: Editor",preview)
        self.assertIn("аргументы не выполняются",preview)

    @unittest.skipUnless(os.name=="nt","Real Win32 workspace fixture")
    def test_native_workspace_with_reuse_and_launch(self):
        tag="DESK workspace "+uuid.uuid4().hex
        titles=(tag+" A",tag+" B")
        script=("import tkinter as tk,sys; r=tk.Tk(); r.title(sys.argv[1]); "
                "r.geometry('480x320+40+40'); r.after(25000,r.destroy); r.mainloop()")
        children=[]
        def start(title):
            child=subprocess.Popen([sys.executable,"-c",script,title],creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            children.append(child)
        def snapshot():
            return [w for w in list_windows(include_exe=True) if w.title in titles]
        def wait_until(callback,timeout=6):
            until=time.monotonic()+timeout
            while time.monotonic()<until:
                found=callback()
                if found:return found
                time.sleep(.05)
            self.fail("Workspace fixture timed out")
        try:
            start(titles[0])
            first=wait_until(lambda:next((w for w in snapshot() if w.title==titles[0]),None))
            self.assertTrue(first.exe.lower().endswith(".exe"))
            rules=(WindowRule("a",first.exe,first.class_name,titles[0],True),
                   WindowRule("b",first.exe,first.class_name,titles[1],False))
            s=scenario(rules);plan=build_plan(s,actions(s),[],auto_target)
            def launch(item):
                self.assertEqual(item.id,"b")
                start(titles[1])
            result=run_workspace(s,plan,launch,snapshot,monitor_workarea,inspect_with_image,place_window,
                                 timeout=7,interval=.1,settle=.25)
            self.assertTrue(result.success,result.error)
            self.assertEqual((result.reused,result.placed),(1,2))
            refs=sorted(snapshot(),key=lambda w:w.title)
            expected=zones(monitor_workarea(refs[0]),2)
            wait_until(lambda:tuple(window_bounds(w) for w in refs)==expected,3)
        finally:
            for child in children:
                child.terminate();child.wait(timeout=5)
