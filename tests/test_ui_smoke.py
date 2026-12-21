"""Windows-only non-interactive Tk integration tests (no user settings changed)."""
import os
import unittest
from contextlib import ExitStack
from unittest.mock import MagicMock, patch

from deskapp.core import Config
from deskapp.widgets import DiskValue, disk_usage, fixed_drives


@unittest.skipUnless(os.name == "nt", "Windows Tk smoke test")
class WindowsUiTests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from deskapp.ui import Desk
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        stack = ExitStack()
        self.addCleanup(stack.close)
        for name, value in (("Config.load", Config()), ("Tray", MagicMock())):
            stack.enter_context(patch("deskapp.ui." + name, return_value=value))
        for method in ("show", "reindex", "poll", "update_status"):
            stack.enter_context(patch.object(Desk, method))
        stack.enter_context(patch.object(Desk, "save", return_value=True))
        self.desk = Desk(self.root)
        self.root.update_idletasks()

    def assert_widget_layout(self):
        self.root.update_idletasks()
        bar = self.desk.widget_bar.frame
        heights = [card.winfo_reqheight() for card in bar.winfo_children()]
        if heights:
            self.assertLessEqual(max(heights), bar.winfo_reqheight())

    def test_widget_layout_actual_and_125_percent_tk_scaling(self):
        d = self.desk
        d.config.widgets = ["disk", "cpu", "ram", "vpn", "clock"]
        d.rebuild_widgets()
        self.assert_widget_layout()
        initial = float(self.root.tk.call("tk", "scaling"))
        try:
            self.root.tk.call("tk", "scaling", initial * 1.25)
            d.scale *= 1.25
            d.rebuild_widgets()
            self.assert_widget_layout()
        finally:
            self.root.tk.call("tk", "scaling", initial)

    def test_system_search_pin_and_unpin(self):
        d = self.desk
        d.query.set("sys:звук")
        self.assertEqual(d.results[0].id, "system-sound")
        d.pin_selected()
        self.assertEqual(d.config.items[0].id, "system-sound")
        self.assertTrue(d.config.items[0].pinned)
        d.query.set("")
        self.assertEqual(len(d.cards.winfo_children()), 6)
        d.query.set("sys:звук")
        d.pin_selected()
        self.assertFalse(next(x for x in d.config.items if x.id == "system-sound").pinned)

    def test_scene_search_and_pin_without_launch(self):
        from deskapp.scenarios import Scene
        d = self.desk
        d.config.scenes = [Scene("scene-work", "Work", ("hmpg", "files"))]
        d.query.set("run:work")
        self.assertEqual(d.results[0].id, "scene-work")
        d.pin_selected()
        self.assertTrue(d.config.scenes[0].pinned)
        d.query.set("")
        self.assertEqual(len(d.cards.winfo_children()), 6)
        d.query.set("run:work")
        with patch("deskapp.ui.confirm_plan", return_value=False) as confirm, patch("deskapp.ui.dispatch") as dispatch:
            d.activate_selected()
            confirm.assert_called_once()
            dispatch.assert_not_called()
        self.assertFalse(d.scene_running)

    def test_quicktools_render_and_copy_without_user_clipboard(self):
        d = self.desk
        d.query.set("=2+2")
        self.root.update_idletasks()
        self.assertEqual(d.tool_result.value, "4")
        self.assertEqual(d.tool_value.cget("text"), "4")
        self.assertEqual(d.results, [])
        self.assertEqual(d.tool_panel.winfo_manager(), "pack")
        with patch.object(self.root,"clipboard_clear") as clear, patch.object(self.root,"clipboard_append") as append:
            d.activate_selected()
            clear.assert_called_once()
            append.assert_called_once_with("4")
        d.query.set("conv: 25 psi to bar")
        self.assertEqual(d.tool_result.copy_text,"1.72368932329 bar")
        d.query.set("=1/0")
        self.assertTrue(d.tool_result.error)
        self.assertEqual(d.tool_copy_button.winfo_manager(), "")
        with patch.object(self.root,"clipboard_append") as append:
            d.activate_selected()
            append.assert_not_called()
        d.query.set("sys:звук")
        self.assertIsNone(d.tool_result)
        self.assertEqual(d.results[0].id,"system-sound")
        self.assertEqual(d.tool_panel.winfo_manager(), "")

    def test_widget_settings_order_and_hide(self):
        from deskapp.widget_ui import WidgetSettings
        d = self.desk
        drives = fixed_drives()
        self.assertTrue(drives)
        target = "K:" if "K:" in drives else drives[0]
        usage = disk_usage(target)
        self.assertIsInstance(usage, DiskValue)
        dlg = WidgetSettings(d, self.root)
        dlg.window.withdraw()
        dlg.listbox.selection_clear(0, "end")
        dlg.listbox.selection_set(dlg.order.index("disk"))
        dlg.toggle()
        for _ in range(4):
            dlg.move(-1)
        dlg.drive.set(target)
        dlg.save()
        self.assertEqual(list(d.widget_bar.labels), ["disk","cpu","ram","vpn","clock"])
        self.assertEqual(d.config.disk_drive, target)
        d.snapshot.disk = usage
        d.widget_bar.refresh()
        self.assert_widget_layout()
        d.config.widgets = []
        d.rebuild_widgets()
        self.assertFalse(d.widget_bar.frame.grid_info())

if __name__ == "__main__":
    unittest.main()
