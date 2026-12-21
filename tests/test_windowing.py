import os
import subprocess
import sys
import time
import unittest
import uuid
from dataclasses import replace
from unittest.mock import Mock, patch

from deskapp.core import Item, dispatch
from deskapp.search import parse_query, scoped_catalog, search
from deskapp.windowing import (Rect, WindowInfo, zones, snap_rect, build_layout, verified, apply_layout,
                               list_windows, inspect_window, monitor_workarea, place_window, window_bounds, perform)


def ref(n, **kwargs):
    return replace(WindowInfo(n,42,11,f"Window {n}","TestClass"),**kwargs)


class WindowingTests(unittest.TestCase):
    def test_exact_geometry_negative_origin_odd_sizes(self):
        area=Rect(-1921,-101,0,980)
        two=zones(area,2)
        self.assertEqual(two,(Rect(-1921,-101,-961,980),Rect(-961,-101,0,980)))
        for n in (2,3,4):
            result=zones(area,n)
            self.assertEqual(len(result),n)
            self.assertEqual(sum(r.width*r.height for r in result),area.width*area.height)
            for i,a in enumerate(result):
                self.assertGreater(a.width,0)
                self.assertGreater(a.height,0)
                for b in result[i+1:]:
                    self.assertFalse(max(a.left,b.left)<min(a.right,b.right) and max(a.top,b.top)<min(a.bottom,b.bottom))
        self.assertEqual(snap_rect(Rect(0,0,1000,800),"center"),Rect(125,100,875,700))

    def test_invalid_layouts_and_nonresizable(self):
        area=Rect(0,0,1024,728)
        for windows in ([],[ref(1)],[ref(1),ref(1)],[ref(1),ref(2,resizable=False)],[ref(i) for i in range(5)]):
            with self.subTest(windows=windows),self.assertRaises(ValueError):
                build_layout(windows,area)
        with self.assertRaises(ValueError): zones(Rect(1,2,1,3),2)
        with self.assertRaises(ValueError): snap_rect(area,"close")

    def test_identity_revalidation(self):
        w=ref(1)
        for other in (None,replace(w,pid=44),replace(w,tid=99),replace(w,title="New document"),replace(w,class_name="Other")):
            with self.assertRaises(RuntimeError):
                verified(w,lambda _:other)
        self.assertEqual(verified(w,lambda _:replace(w,minimized=True)).minimized,True)

    def test_preflight_invalid_window_moves_nothing(self):
        a,b=ref(1),ref(2)
        plan=build_layout([a,b],Rect(0,0,1000,800))
        move=Mock()
        result=apply_layout(plan,lambda hwnd:a if hwnd==1 else None,move)
        self.assertFalse(result.success)
        self.assertEqual(result.requested,0)
        move.assert_not_called()

    def test_partial_and_ordered_placement(self):
        a,b=ref(1),ref(2)
        plan=build_layout([a,b],Rect(0,0,1000,800))
        inspect={1:a,2:b}.get
        move=Mock()
        result=apply_layout(plan,inspect,move)
        self.assertTrue(result.success)
        self.assertEqual([x.args for x in move.call_args_list],[(a,Rect(0,0,500,800)),(b,Rect(500,0,1000,800))])
        bad=Mock(side_effect=[None,RuntimeError("App refused")])
        result=apply_layout(plan,inspect,bad)
        self.assertEqual(result.requested,1)
        self.assertIn("App refused",result.error)
        self.assertFalse(result.success)

    def test_window_scope_isolation_no_persisted_command(self):
        w=Item(ref(1).id,"Editor","window","",detail="Открыто")
        a=Item("a","Editor","open","editor.exe")
        self.assertEqual(parse_query("окна:editor"),("win","editor"))
        self.assertEqual(scoped_catalog([a],[],[],"win",[w]),[w])
        self.assertEqual(scoped_catalog([a],[],[],None,[w]),[a])
        self.assertEqual(search([w],"editor"),[w])
        with self.assertRaises(ValueError): dispatch(w)
        with self.assertRaises(ValueError): Item.from_dict({"id":w.id,"name":w.name,"kind":"window","target":"1"})

    @unittest.skipUnless(os.name=="nt","Real Win32 window fixture")
    def test_native_window_fixture(self):
        title="DESK test fixture "+uuid.uuid4().hex
        script=("import tkinter as tk,sys; "
                "r=tk.Tk(); r.title(sys.argv[1]); r.geometry('500x350+40+40'); "
                "r.after(20000,r.destroy); r.mainloop()")
        proc=subprocess.Popen([sys.executable,"-c",script,title],creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        def wait_until(callback,timeout=6):
            until=time.monotonic()+timeout
            while time.monotonic()<until:
                found=callback()
                if found:
                    return found
                time.sleep(.05)
            self.fail("Win32 fixture did not reach expected state")
        try:
            w=wait_until(lambda:next((x for x in list_windows() if x.title==title and x.pid==proc.pid),None))
            self.assertTrue(w.resizable)
            self.assertEqual(inspect_window(w.hwnd).identity,w.identity)
            target=snap_rect(monitor_workarea(w),"center")
            place_window(w,target)
            wait_until(lambda:window_bounds(w)==target,3)
            perform(w,"minimize")
            wait_until(lambda: getattr(inspect_window(w.hwnd),"minimized",False),3)
            perform(w,"restore")
            wait_until(lambda: (x:=inspect_window(w.hwnd)) is not None and not x.minimized,3)
        finally:
            proc.terminate()
            proc.wait(timeout=5)
