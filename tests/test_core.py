import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from deskapp.core import Config, Item, search, auto_target, walk_index, dispatch, rank, local_index_root, resolve_executable

class CoreTests(unittest.TestCase):
    def item(self, id, name, kind="open", target="C:/foo", **kw):
        return Item(id, name, kind, target, **kw)

    def test_exact_beats_prefix(self):
        items = [self.item("1","FLOW project"), self.item("2","FLOW"), self.item("3","Other",aliases="flow")]
        self.assertEqual([x.id for x in search(items,"flow")],["2","1","3"])

    def test_multiword_and_cyrillic(self):
        item = self.item("1","Съёмка лекции",aliases="лекчер")
        self.assertEqual(search([item],"съемка лекции"),[item])
        self.assertEqual(search([item],"лекчер"),[item])
        self.assertEqual(search([item],"nonexistent"),[])

    def test_auto_exact(self):
        x = self.item("1","Flow","auto","FLOW")
        a = self.item("a","Flow tool")
        b = self.item("b","Flow")
        self.assertEqual(auto_target(x,[a,b]),b)
        self.assertIsNone(auto_target(x,[self.item("c","unrelated")]))

    def test_recency(self):
        x,y = self.item("a","A"),self.item("b","B")
        self.assertEqual(search([x,y],"",["b","a"]),[y,x])
        c=Config()
        c.remember("b"); c.remember("a"); c.remember("b")
        self.assertEqual(c.recent,["b","a"])

    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"config.json"
            c=Config(roots=["C:/Samples"],recent=["flow"])
            c.save(p)
            a=Config.load(p)
            self.assertEqual(a,c)
            self.assertFalse(list(Path(t).glob(".desk-*.tmp")))

    def test_invalid_config(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"config.json"
            p.write_text("{}")
            with self.assertRaises(ValueError):
                Config.load(p)
            self.assertEqual(p.read_text(),"{}")

    def test_reject_unsafe_url(self):
        for target in ["javascript:alert(1)","file:///etc/passwd","https://"]:
            with self.assertRaises(ValueError):
                Item.from_dict({"id":"x","name":"x","kind":"url","target":target})

    def test_index_filters_and_cancel(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)
            for x in ["App.lnk","Page.url","Note.txt",".hidden.txt"]:
                (p/x).write_text("x")
            (p/"node_modules").mkdir()
            (p/"node_modules"/"bad.txt").write_text("x")
            self.assertEqual({x.name for x in walk_index([p],apps=True)}, {"App","Page"})
            self.assertEqual({x.name for x in walk_index([p])},{"App.lnk","Page.url","Note.txt"})
            stop=threading.Event(); stop.set()
            self.assertEqual(walk_index([p],stop=stop),[])

    def test_symlink_not_traversed(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)
            (p/"a").mkdir()
            (p/"a"/"ok.txt").write_text("x")
            try:
                (p/"link").symlink_to(p/"a",target_is_directory=True)
            except OSError:
                self.skipTest("symlink permission")
            self.assertEqual({x.name for x in walk_index([p])},{"a","ok.txt"})

    def test_command_no_shell(self):
        item=self.item("x","Test","command","notepad.exe",args=("a & b",))
        with patch("deskapp.core.subprocess.Popen") as run, patch("deskapp.core.resolve_executable", return_value="C:/Windows/System32/notepad.exe"):
            dispatch(item)
            self.assertEqual(run.call_args.args[0],["C:/Windows/System32/notepad.exe","a & b"])
            self.assertFalse(run.call_args.kwargs["shell"])

    def test_task_uses_exact_name(self):
        item=self.item("x","Test","task","\\VPN Tool")
        with patch("deskapp.core.subprocess.run") as run, patch("deskapp.core.system_executable", return_value="schtasks.exe"):
            run.return_value.returncode=0
            dispatch(item)
            self.assertEqual(run.call_args.args[0],["schtasks.exe","/Run","/TN","\\VPN Tool"])

    def test_command_rejects_undeclared_extensions_and_batch_args(self):
        for target, args in [("unsafe.com", ()), ("tool", ()), ("test.cmd", ("argument",)), ("test.txt", ())]:
            with self.subTest(target=target), patch("deskapp.core.subprocess.Popen") as popen:
                with self.assertRaises(ValueError):
                    dispatch(self.item("x","Test","command",target,args=args))
                popen.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows executable resolution")
    def test_exe_never_implicitly_resolves_cwd_and_system_tool_absolute(self):
        from deskapp.core import system_executable
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            path = root / "desk-ci-nonexistent-82ce.exe"
            path.touch()
            with patch("deskapp.core.Path.cwd",return_value=root), patch.dict(os.environ, {"PATH":str(root)}):
                with self.assertRaises(FileNotFoundError):
                    resolve_executable(path.name)
                self.assertEqual(resolve_executable(str(path)),str(path))
                self.assertEqual(Path(system_executable("schtasks.exe")).parent.name.casefold(), "system32")

    @unittest.skipUnless(os.name == "nt", "Windows root validation")
    def test_unc_and_mapped_roots_rejected_before_probe(self):
        import ctypes
        with patch("deskapp.core.is_reparse") as probe:
            self.assertFalse(local_index_root(Path(r"\\invalid-server\share\folder")))
            with patch.object(ctypes.windll.kernel32,"GetDriveTypeW",return_value=4):
                self.assertFalse(local_index_root(Path(r"Z:\folder")))
            probe.assert_not_called()

    def test_index_scan_budget_and_overlap(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)
            for i in range(20):
                (p/f"file-{i}.txt").touch()
            with patch("deskapp.core.MAX_SCAN_ENTRIES", 3):
                self.assertEqual(len(walk_index([p])),3)
            with patch("deskapp.core.MAX_FILES", 4):
                self.assertEqual(len(walk_index([p])),4)
            self.assertEqual(len(walk_index([p,p])),20)

    def test_index_root_ancestor_link_not_probed(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)
            child=p/"root"/"link"/"inside"
            visited=[]
            def probe(path):
                visited.append(path)
                return path.name=="link"
            with patch("deskapp.core.is_reparse",side_effect=probe):
                self.assertFalse(local_index_root(child))
            self.assertNotIn(child,visited)

    def test_missing_path(self):
        with self.assertRaises(FileNotFoundError):
            dispatch(self.item("x","Test",target="missing-desk-path-5d7e"))

    def test_search_deduplicates(self):
        x=self.item("x","Alpha")
        self.assertEqual(search([x,x],"alpha"),[x])

if __name__ == "__main__":
    unittest.main()
