"""Persistent panel preferences and ordering, independent of Tk and Win32."""
from __future__ import annotations

from dataclasses import dataclass

# Avoid Windows-key and bare-key hooks. Presets use RegisterHotKey only.
HOTKEYS = {
    "ctrl-space": ("Ctrl + Space",0x0002,0x20),
    "ctrl-alt-space": ("Ctrl + Alt + Space",0x0003,0x20),
    "ctrl-shift-space": ("Ctrl + Shift + Space",0x0006,0x20),
    "ctrl-alt-d": ("Ctrl + Alt + D",0x0003,ord("D")),
    "ctrl-shift-d": ("Ctrl + Shift + D",0x0006,ord("D")),
    "ctrl-alt-f9": ("Ctrl + Alt + F9",0x0003,0x78),
}
DEFAULT_HOTKEY = "ctrl-space"
FALLBACK_HOTKEY = "ctrl-alt-space"
CARD_LIMITS = (3,6,9)


@dataclass(frozen=True)
class PanelPrefs:
    order: tuple[str,...] = ()
    cards: int = 6
    recent: bool = True
    hotkey: str = DEFAULT_HOTKEY

    @classmethod
    def from_dict(cls,raw):
        if not isinstance(raw,dict):
            raise ValueError("Некорректные настройки панели.")
        order=raw.get("order",[])
        cards=raw.get("cards",6)
        recent=raw.get("recent",True)
        hotkey=raw.get("hotkey",DEFAULT_HOTKEY)
        if (not isinstance(order,(list,tuple)) or not all(isinstance(x,str) and x.strip() for x in order)
                or len(set(order))!=len(order)):
            raise ValueError("Некорректный порядок карточек.")
        if type(cards) is not int or cards not in CARD_LIMITS or type(recent) is not bool:
            raise ValueError("Некорректный размер панели или история.")
        if not isinstance(hotkey,str) or hotkey not in HOTKEYS:
            raise ValueError("Неизвестное сочетание клавиш.")
        return cls(tuple(order),cards,recent,hotkey)


def ordered_pins(items,prefs):
    pinned={i.id:i for i in items if i.pinned}
    order=list(dict.fromkeys((*prefs.order,*pinned)))
    return [pinned[i] for i in order if i in pinned]


class HotkeyBinding:
    """Acquire a new registration before releasing the old one; preserve on conflict."""
    def __init__(self):
        self.key = None
        self.ident = None

    @property
    def label(self):
        return HOTKEYS[self.key][0] if self.key else None

    def change(self,key,register,unregister):
        if key not in HOTKEYS:
            return False
        if key==self.key:
            return True
        ident=2 if self.ident==1 else 1
        _,mod,vk=HOTKEYS[key]
        if not register(ident,mod|0x4000,vk):  # MOD_NOREPEAT
            return False
        if self.ident is not None and not unregister(self.ident):
            unregister(ident)
            return False
        self.key,self.ident=key,ident
        return True

    def startup(self,preferred,register,unregister):
        for key in dict.fromkeys((preferred,DEFAULT_HOTKEY,FALLBACK_HOTKEY)):
            if self.change(key,register,unregister):
                break
        return self.key

    def accepts(self,ident,param):
        if self.key is None or self.ident!=ident:
            return False
        _,mod,vk=HOTKEYS[self.key]
        return (param&0xF)==mod and ((param>>16)&0xFFFF)==vk

    def close(self,unregister):
        if self.ident is not None:
            unregister(self.ident)
        self.ident=self.key=None
