"""Generate GDI-compatible Regular/Bold instances of the checked-in Inter Variable.

Optional font maintenance tool: python -m pip install fonttools==4.61.1
Windows Tk uses legacy GDI font selection; static faces retain the source outlines.
The derived faces use their own family name and retain the original OFL notices.
"""
from pathlib import Path
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
FAMILY = "HX Inter UI"


def generate(style, weight):
    original = TTFont(ASSETS / "InterVariable.ttf", recalcTimestamp=False)
    font = instantiateVariableFont(original, {"opsz": 14, "wght": weight}, inplace=False)
    names = font["name"]
    # Replace style/family IDs for Windows, while preserving copyright/license/version.
    for ident in (1, 2, 3, 4, 6, 16, 17, 18, 21, 22, 25):
        names.removeNames(nameID=ident)
    full_name = f"{FAMILY} {style}"
    postscript = "HXInterUI-" + style
    values = {1: FAMILY, 2: style, 3: f"{postscript};{original['name'].getDebugName(5)}",
              4: full_name, 6: postscript, 16: FAMILY, 17: style}
    for ident, value in values.items():
        names.setName(value, ident, 3, 1, 0x409)
        names.setName(value, ident, 1, 0, 0)
    bold = weight == 700
    font["OS/2"].usWeightClass = weight
    font["OS/2"].fsSelection &= ~((1 << 5) | (1 << 6) | 1)
    font["OS/2"].fsSelection |= 1 << (5 if bold else 6)
    font["head"].macStyle = (font["head"].macStyle & ~3) | int(bold)
    font.save(ASSETS / f"HXInterUI-{style}.ttf")


if __name__ == "__main__":
    generate("Regular", 400)
    generate("Bold", 700)
