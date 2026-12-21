from pathlib import Path
import logging
import sys
import tkinter as tk
from tkinter import messagebox

from deskapp.core import SETTINGS
from deskapp.win import configure_dpi, install_font, single_instance, IS_WINDOWS
from deskapp.ui import Desk


def main():
    configure_dpi()
    handle = single_instance()
    if not handle:
        return
    root = desk = None
    try:
        if not install_font(Path(__file__).resolve().parent / "assets" / "InterVariable.ttf") and IS_WINDOWS:
            logging.warning("Private Inter font unavailable; using font fallback.")
        root = tk.Tk()
        root.withdraw()
        # A windowed executable has no console; Tk callback exceptions need a file log.
        def callback_error(exc, value, tb):
            logging.error("Tk callback failed", exc_info=(exc, value, tb))
        root.report_callback_exception = callback_error
        desk = Desk(root)
        root.mainloop()
    except Exception as exc:
        logging.exception("Fatal DESK error")
        try:
            messagebox.showerror("DESK.", str(exc), parent=root)
        except tk.TclError:
            pass
        raise
    finally:
        if desk is not None and not desk.closing:
            desk.exit()
        if IS_WINDOWS:
            from deskapp.win import close_handle
            close_handle(handle)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--self-test":
        from deskapp.smoke import run_self_test
        raise SystemExit(run_self_test(sys.argv[2]))
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=SETTINGS.parent / "desk.log", level=logging.WARNING,
                        format="%(asctime)s %(levelname)s %(message)s")
    main()
