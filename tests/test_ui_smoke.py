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
        self.real_poll = Desk.poll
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

    def test_command_parameter_cancel_and_confirmation(self):
        from deskapp.core import Item
        from deskapp.parameters import resolve_parameters
        d = self.desk
        item = Item("editor","Editor","command","notepad.exe",args=("{file}",),prompt_args=True)
        d.config.items.append(item)
        d.query.set("cmd:editor")
        self.assertEqual(d.results[0],item)
        with patch("deskapp.ui.prompt_command",return_value=None) as prompt, patch("deskapp.ui.confirm_plan") as confirm:
            d.activate_selected()
            prompt.assert_called_once_with(d,item)
            confirm.assert_not_called()
        resolved = resolve_parameters(item,{"file":"C:/a & b.txt"})
        with patch("deskapp.ui.prompt_command",return_value=resolved), patch("deskapp.ui.confirm_plan",return_value=False) as confirm, patch("deskapp.ui.dispatch") as dispatch:
            d.activate_selected()
            self.assertIn('["C:/a & b.txt"]',confirm.call_args.args[2])
            dispatch.assert_not_called()
        self.assertEqual(d.config.items[-1],item)

    def test_parameter_dialog_collects_value(self):
        import tkinter as tk
        from deskapp.command_ui import prompt_command
        from deskapp.core import Item
        item = Item("editor","Editor","command","notepad.exe",args=("{file}",),prompt_args=True)
        errors = []
        def complete():
            window = next((w for w in self.root.winfo_children() if isinstance(w,tk.Toplevel) and w.title()=="DESK. · Параметры команды"),None)
            if window is None:
                errors.append("No parameter window")
                return
            try:
                entry = next(w for w in window.winfo_children() if isinstance(w,tk.Entry))
                entry.insert(0,"C:/a b.txt")
                button = next(b for frame in window.winfo_children() if isinstance(frame,tk.Frame)
                              for b in frame.winfo_children() if isinstance(b,tk.Button) and b.cget("text")=="Продолжить")
                button.invoke()
            except Exception as exc:
                errors.append(str(exc))
                window.destroy()
        self.root.after(30,complete)
        result = prompt_command(self.desk,item)
        self.assertFalse(errors)
        self.assertIsNotNone(result)
        self.assertEqual(result.args,("C:/a b.txt",))
        self.assertFalse(result.prompt_args)

    def test_scene_editor_filter_and_clone(self):
        from deskapp.scenario_ui import ScenarioSettings, SceneEditor
        from deskapp.scenarios import Scene
        d = self.desk
        original=Scene("scene-work","Work",("hmpg",),pinned=True)
        d.config.scenes=[original]
        manager=ScenarioSettings(d,self.root)
        editor=SceneEditor(manager,None,template=original)
        editor.window.withdraw()
        editor.filter.set("флоу")
        self.assertEqual([i.id for i in editor.filtered],["flow"])
        editor.source.selection_set(0)
        editor.add_step()
        self.assertEqual(editor.steps,["hmpg","flow"])
        self.assertFalse(editor.pinned.get())
        editor.save()
        self.assertEqual(len(d.config.scenes),2)
        self.assertEqual(d.config.scenes[1],original)
        self.assertEqual(d.config.scenes[0].steps,("hmpg","flow"))
        self.assertNotEqual(d.config.scenes[0].id,original.id)
        manager.window.destroy()

    def test_pin_indexed_file_and_nine_card_preferences(self):
        from deskapp.core import Item,favorite_items
        from deskapp.panel_ui import PanelSettings
        from deskapp.personalization import HOTKEYS
        d=self.desk
        item=Item("path:test","Personal file","open","C:/sample.txt","Файл")
        d.files=[item]
        d.query.set("file:personal")
        d.pin_selected()
        self.assertEqual(favorite_items(d.config)[0].id,item.id)
        self.assertTrue(next(x for x in d.config.items if x.id==item.id).pinned)
        d.config.items.extend([Item("extra-"+str(i),"Extra "+str(i),"open","C:/test",pinned=True) for i in range(3)])
        d.query.set("")
        d.tray.hotkey_key="ctrl-space"
        d.tray.hotkey=HOTKEYS["ctrl-space"][0]
        dlg=PanelSettings(d,self.root)
        dlg.cards.set(9)
        dlg.recent.set(False)
        dlg.move(1)
        dlg.save()
        self.assertEqual(d.config.panel.cards,9)
        self.assertFalse(d.config.panel.recent)
        self.assertEqual(len(d.cards.winfo_children()),9)
        self.assertEqual(sorted(set(int(c.grid_info()["row"]) for c in d.cards.winfo_children())),[0,1,2])
        self.assertEqual(d.page_height,d.px(325))
        with patch.object(d,"activate") as activate:
            d.quick_slot(1)
            activate.assert_called_once_with(d.visible_favorites()[0])
            d.query.set("NOTES")
            d.quick_slot(1)
            self.assertEqual(activate.call_count,1)
        d.query.set("file:personal")
        d.pin_selected()
        self.assertNotIn(item.id,[i.id for i in favorite_items(d.config)])

    def test_panel_hotkey_conflict_does_not_save_other_changes(self):
        from deskapp.panel_ui import PanelSettings
        from deskapp.personalization import HOTKEYS
        d=self.desk
        prior=d.config.panel
        d.tray.hotkey_key=prior.hotkey
        d.tray.hotkey=HOTKEYS[prior.hotkey][0]
        dlg=PanelSettings(d,self.root)
        dlg.cards.set(9)
        dlg.hotkey.set(HOTKEYS["ctrl-alt-d"][0])
        def rejected(key,callback):
            self.assertEqual(key,"ctrl-alt-d")
            callback(False)
            return True
        with patch.object(d,"request_hotkey",side_effect=rejected):
            dlg.save()
        self.assertEqual(d.config.panel,prior)
        self.assertIn("занята",dlg.notice.cget("text"))
        self.assertTrue(dlg.window.winfo_exists())
        dlg.close()

    def test_workspace_editor_saves_explicit_bindings(self):
        from deskapp.scenario_ui import ScenarioSettings,SceneEditor
        from deskapp.workspace_ui import WorkspaceEditor
        from deskapp.windowing import WindowInfo
        from deskapp.scenarios import Scene
        from deskapp.workspaces import layout_preview
        d=self.desk
        manager=ScenarioSettings(d,self.root)
        editor=SceneEditor(manager,None,template=Scene("scene-work","Work",("hmpg","files")))
        records=[WindowInfo(1,42,1,"Private live title","ClassA",exe=r"C:\App\a.exe"),
                 WindowInfo(2,43,1,"Window B","ClassB",exe=r"C:\App\b.exe")]
        with patch("deskapp.workspace_ui.list_windows",return_value=records):
            workspace=WorkspaceEditor(editor)
        workspace.source.selection_clear(0,"end")
        workspace.source.selection_set(0)
        workspace.show_rule()
        workspace.target.selection_set(0)
        workspace.reuse.set(True)
        workspace.bind_window()
        workspace.source.selection_clear(0,"end")
        workspace.source.selection_set(1)
        workspace.show_rule()
        workspace.target.selection_set(1)
        workspace.hint.set("Window B")
        workspace.bind_window()
        workspace.save()
        self.assertEqual(len(editor.layout),2)
        self.assertTrue(editor.layout[0].reuse)
        self.assertEqual(editor.layout[1].title_hint,"Window B")
        self.assertNotIn("Private live title",layout_preview(editor.layout))
        editor.save()
        self.assertEqual(len(d.config.scenes[0].layout),2)
        manager.window.destroy()

    def test_window_search_and_explicit_activation(self):
        from deskapp.windowing import WindowInfo
        d=self.desk
        records=[WindowInfo(1,42,10,"Editor","Class"),WindowInfo(2,42,11,"Browser","Class")]
        before=d.config.recent[:]
        with patch("deskapp.ui.list_windows",return_value=records):
            d.query.set("win:editor")
            self.assertEqual([i.id for i in d.results],[records[0].id])
            self.assertEqual(d.window_footer.winfo_manager(),"pack")
            with patch.object(d,"window_action") as action:
                d.activate_selected()
                action.assert_called_once_with(records[0],"focus")
            d.query.set("file:")
            self.assertEqual(d.window_refs,{})
            self.assertEqual(d.window_footer.winfo_manager(),"")
        self.assertEqual(d.config.recent,before)

    def test_layout_dialog_requires_two_to_four_windows(self):
        from deskapp.windowing import WindowInfo
        from deskapp.window_ui import WindowLayoutDialog
        d=self.desk
        records=[WindowInfo(n,42,1,f"Window {n}","Class") for n in range(1,5)]
        with patch("deskapp.window_ui.list_windows",return_value=records):
            dialog=WindowLayoutDialog(d)
        dialog.window.withdraw()
        self.assertEqual(dialog.apply_button.cget("state"),"disabled")
        dialog.listbox.selection_set(0,2)
        dialog.refresh()
        self.assertEqual(dialog.apply_button.cget("state"),"normal")
        self.assertIn("Справа снизу: Window 3",dialog.preview.cget("text"))
        with patch.object(d,"apply_window_layout") as apply:
            dialog.apply()
            apply.assert_called_once_with(records[:3])

    def test_network_widgets_wrap_and_reset(self):
        from deskapp.widgets import DEFAULT_WIDGETS
        d = self.desk
        d.config.widgets = list(DEFAULT_WIDGETS)
        d.snapshot.network = "internet"
        d.snapshot.rx_mbps = 12.3
        d.snapshot.tx_mbps = 4.5
        d.rebuild_widgets()
        self.assertEqual(len(d.widget_bar.labels),8)
        cards = d.widget_bar.frame.winfo_children()
        self.assertEqual([int(c.grid_info()["row"]) for c in cards],[0,0,0,0,1,1,1,1])
        self.assertGreaterEqual(int(d.widget_bar.frame.cget("height")),2*d.px(58))
        self.assertEqual(d.widget_bar.labels["rx"][1].cget("text"),"12.3")
        self.assertEqual(d.widget_bar.labels["network"][1].cget("text"),"Онлайн")
        d.reset_network()
        d.widget_bar.refresh()
        self.assertEqual(d.widget_bar.labels["rx"][1].cget("text"),"—")
        d.query.set("speedtest")
        self.assertEqual(d.results[0].id,"web-speedtest")

    def test_widget_settings_order_and_hide(self):
        from deskapp.widget_ui import WidgetSettings
        d = self.desk
        drives = fixed_drives()
        self.assertTrue(drives)
        target = "K:" if "K:" in drives else drives[0]
        usage = disk_usage(target)
        self.assertIsInstance(usage, DiskValue)
        d.config.widgets = ["cpu","ram","vpn","clock"]
        d.rebuild_widgets()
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


    def test_repeated_activation_and_stale_completion(self):
        from deskapp.core import Item
        d=self.desk
        item=Item("test","Test","url","https://example.test")
        # Run worker inline; the queued result is intentionally not consumed yet.
        class InlineThread:
            def __init__(self,target,**kwargs): self.target=target
            def start(self): self.target()
        with patch("deskapp.ui.threading.Thread",InlineThread), patch("deskapp.ui.dispatch") as dispatch:
            d.activate(item)
            self.assertTrue(d.launch_busy)
            d.activate(item)
            dispatch.assert_called_once_with(item)
        d.query.set("new query")
        with patch.object(self.root,"after"), patch.object(d,"hide") as hide:
            self.real_poll(d)
            hide.assert_not_called()
        self.assertFalse(d.launch_busy)
        self.assertEqual(d.config.recent[0],item.id)

    def test_modal_confirmation_cannot_hide_or_reenter(self):
        from deskapp.core import Item
        d=self.desk
        item=Item("test","Test","command","notepad.exe")
        def confirmation(*args,**kwargs):
            self.assertTrue(d.preparing)
            d.hide()
            d.activate(item)
            return False
        with patch("deskapp.ui.confirm_plan",side_effect=confirmation) as confirm, patch.object(self.root,"withdraw") as withdraw, patch("deskapp.ui.dispatch") as dispatch:
            d.activate(item)
            confirm.assert_called_once()
            withdraw.assert_not_called()
            dispatch.assert_not_called()
        self.assertFalse(d.preparing)
        self.assertFalse(d.launch_busy)

if __name__ == "__main__":
    unittest.main()
