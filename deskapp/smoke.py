"""Optional packaged-app acceptance check. Never uses the user's DESK config or launches apps."""
from __future__ import annotations

import ctypes
import json
from pathlib import Path
import sys
import tempfile
import time
import traceback
import tkinter as tk
from tkinter import font

from . import VERSION
from .core import Config
from .runtime import external_process_environment
from .ui import Desk, ASSETS
from .win import IS_WINDOWS, configure_dpi, single_instance
from .font_assets import install_ui_fonts, UI_FAMILY, STATIC_FACES


def run_self_test(report_path):
    result = {"version": VERSION, "frozen": bool(getattr(sys, "frozen", False)), "ok": False}
    root = desk = handle = None
    try:
        if not IS_WINDOWS:
            raise RuntimeError("Self-test requires Windows.")
        from .win import close_handle
        configure_dpi()
        handle = single_instance(activate_existing=False)
        if not handle:
            raise RuntimeError("DESK is already running; close it before the self-test.")
        with tempfile.TemporaryDirectory(prefix="desk-smoke-") as temp:
            config_path = Path(temp) / "config.json"
            fixture = Path(temp) / "files"
            fixture.mkdir()
            (fixture / "HX-Smoke-Lecture.txt").write_text("CI fixture", encoding="utf-8")
            Config(roots=[str(fixture)]).save(config_path)

            for name in ("desk.ico", "InterVariable.ttf", "OFL.txt", *STATIC_FACES):
                if not (ASSETS / name).is_file():
                    raise RuntimeError("Missing bundled resource: " + name)
            if not (ASSETS / "shunt" / "shunt-desktop.gif").is_file():
                raise RuntimeError("Missing bundled Shunt animation.")
            if not install_ui_fonts():
                raise RuntimeError("Private font registration failed.")
            root = tk.Tk()
            root.withdraw()
            errors = []

            def callback_error(exc, value, tb):
                errors.append("".join(traceback.format_exception(exc, value, tb)))

            root.report_callback_exception = callback_error
            desk = Desk(root, config_path=config_path)
            deadline = time.monotonic() + 20

            def check():
                try:
                    if errors:
                        raise RuntimeError(errors[0])
                    if not desk.tray.ready.is_set() or desk.pending_index or desk.snapshot.ram is None:
                        if time.monotonic() >= deadline:
                            raise TimeoutError("Tray, catalog or metrics initialization timed out.")
                        root.after(100, check)
                        return
                    if desk.loading_error or not desk.tray.hwnd or not (desk.tray.hotkey or desk.tray.has_icon):
                        raise RuntimeError("The tray/hotkey or configuration failed to initialize.")
                    root.iconbitmap(str(ASSETS / "desk.ico"))
                    if desk.shunt_label is None or not desk.shunt_label.cget("image"):
                        raise RuntimeError("Shunt mascot failed to load.")
                    regular = font.Font(root=root, family=desk.family, size=11).actual()
                    bold = font.Font(root=root, family=desk.family, size=13, weight="bold").actual()
                    if (desk.family != UI_FAMILY or regular["family"] != UI_FAMILY or
                            bold["family"] != UI_FAMILY or bold["weight"] != "bold"):
                        raise RuntimeError(f"Inter face resolution failed: {regular!r}, {bold!r}")
                    if not root.winfo_viewable() or root.title() != "DESK.":
                        raise RuntimeError("The main window is unavailable.")
                    desk.query.set("file:HX-Smoke-Lecture")
                    if not any(i.name == "HX-Smoke-Lecture.txt" for i in desk.results):
                        raise RuntimeError("File-index search failed.")
                    desk.query.set("sys:звук")
                    if not desk.results or desk.results[0].id != "system-sound":
                        raise RuntimeError("System search failed.")
                    desk.query.set("=2+2")
                    if desk.tool_result is None or desk.tool_result.value != "4":
                        raise RuntimeError("Calculator failed.")
                    desk.query.set("")
                    if len(desk.widget_bar.labels) != 8 or not desk.save() or Config.load(config_path) != desk.config:
                        raise RuntimeError("Widget strip or isolated configuration round-trip failed.")
                    # Verify the actual Windows DLL search directory during and after a frozen launch.
                    if getattr(sys, "frozen", False):
                        read_dir = ctypes.WinDLL("kernel32", use_last_error=True).GetDllDirectoryW
                        read_dir.argtypes = (ctypes.c_uint32, ctypes.c_wchar_p)
                        read_dir.restype = ctypes.c_uint32
                        def dll_dir():
                            buffer = ctypes.create_unicode_buffer(32768)
                            read_dir(len(buffer), buffer)
                            return buffer.value
                        original = dll_dir()
                        if not original:
                            raise RuntimeError("The frozen DLL search directory was not set.")
                        with external_process_environment():
                            if dll_dir():
                                raise RuntimeError("The bundled DLL directory was inherited.")
                        if dll_dir() != original:
                            raise RuntimeError("The frozen DLL search directory was not restored.")
                    desk.hide()
                    if root.state() != "withdrawn":
                        raise RuntimeError("Hide failed.")
                    desk.show()
                    root.update_idletasks()
                    if root.state() == "withdrawn":
                        raise RuntimeError("Show failed.")
                    result.update(ok=True, tk=str(root.tk.call("info", "patchlevel")),
                                  family=desk.family, bold_family=bold["family"], hotkey=desk.tray.hotkey,
                                  tray_icon=desk.tray.has_icon, widgets=len(desk.widget_bar.labels),
                                  index_fixture=True, config_roundtrip=True, hide_show=True,
                                  dll_environment=True)
                except Exception:
                    result["error"] = traceback.format_exc()
                finally:
                    if "error" in result or result["ok"]:
                        desk.exit()

            root.after(100, check)
            root.mainloop()
            if errors and result["ok"]:
                result.update(ok=False, error=errors[0])
            if not result["ok"] and "error" not in result:
                result["error"] = "The event loop ended before the check completed."
    except Exception:
        result.update(ok=False, error=traceback.format_exc())
    finally:
        if desk is not None and not desk.closing:
            try:
                desk.exit()
            except Exception:
                pass
        elif root is not None:
            try:
                root.destroy()
            except tk.TclError:
                pass
        if handle and IS_WINDOWS:
            close_handle(handle)
    Path(report_path).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if result["ok"] else 1
