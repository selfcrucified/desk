from pathlib import Path
import logging
import os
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
    install_font(Path(__file__).resolve().parent / "assets" / "InterVariable.ttf")
    root = tk.Tk()
    root.withdraw()
    try:
        Desk(root)
        root.mainloop()
    except Exception as exc:
        logging.exception("Fatal DESK error")
        messagebox.showerror("DESK.", str(exc), parent=root)
        raise
    finally:
        if IS_WINDOWS:
            from deskapp.win import close_handle
            close_handle(handle)

if __name__ == "__main__":
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=SETTINGS.parent / "desk.log", level=logging.WARNING,
                        format="%(asctime)s %(levelname)s %(message)s")
    main()
