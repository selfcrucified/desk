"""Private Inter instances for legacy Windows Tk; no global font installation."""
from pathlib import Path
from tkinter import font

from .win import IS_WINDOWS, install_font

ASSETS = Path(__file__).resolve().parents[1] / "assets"
UI_FAMILY = "HX Inter UI"
STATIC_FACES = ("HXInterUI-Regular.ttf", "HXInterUI-Bold.ttf")


def install_ui_fonts():
    if not IS_WINDOWS:
        return False
    # Tk/GDI doesn't reliably select variable fonts from private font files.
    # These are 400 and 700 instances of the same original, optical size 14.
    static = [install_font(ASSETS / file) for file in STATIC_FACES]
    install_font(ASSETS / "InterVariable.ttf")  # retain source face as a fallback
    return all(static)


def choose_ui_family(root):
    # A private font can be missing from font.families(), so check the resolved face.
    for family in (UI_FAMILY, "Inter Variable", "Inter", "Segoe UI"):
        actual = font.Font(root=root, family=family, size=11).actual("family")
        if actual.casefold() == family.casefold():
            return family
    return "TkDefaultFont"
