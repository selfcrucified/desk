"""Explicit selection of windows for a 2–4 window layout."""
from __future__ import annotations

import tkinter as tk

from .windowing import list_windows
from .theme import BG, SURFACE, BORDER, FG, MUTED, DIM, DEEP


def window_label(window):
    return window.title.replace("\t"," ").replace("\r"," ").replace("\n"," ")


class WindowLayoutDialog:
    def __init__(self,d):
        self.d=d
        self.window=w=tk.Toplevel(d.root)
        w.title("DESK. · Раскладка окон")
        w.configure(bg=BG,padx=d.px(18),pady=d.px(14))
        w.transient(d.root)
        w.geometry(f"{d.px(640)}x{d.px(440)}")
        d.label(w,"Раскладка окон",size=17,weight="bold").pack(anchor="w")
        d.label(w,"Выбери 2–4 окна (Ctrl + клик). Порядок сверху вниз; монитор первого окна.",MUTED,10,
                wraplength=d.px(600),justify="left").pack(anchor="w",pady=(0,d.px(8)))
        self.options=[item for item in list_windows() if item.resizable]
        frame=tk.Frame(w,bg=BG);frame.pack(fill="both",expand=True)
        self.listbox=tk.Listbox(frame,bg=SURFACE,fg=FG,bd=0,highlightthickness=1,
                               highlightbackground=BORDER,selectbackground=DEEP,selectforeground=FG,
                               exportselection=False,selectmode="extended",activestyle="none",font=d.ft(11))
        scroll=tk.Scrollbar(frame,command=self.listbox.yview)
        scroll.pack(side="right",fill="y");self.listbox.configure(yscrollcommand=scroll.set)
        self.listbox.pack(side="left",fill="both",expand=True)
        for item in self.options:
            self.listbox.insert("end",window_label(item))
        self.preview=d.label(w,"",DIM,10,wraplength=d.px(590),justify="left",anchor="w")
        self.preview.pack(fill="x",pady=d.px(8))
        footer=tk.Frame(w,bg=BG);footer.pack(fill="x")
        d.button(footer,"Отмена",w.destroy).pack(side="left")
        self.apply_button=d.button(footer,"Разместить",self.apply,primary=True)
        self.apply_button.pack(side="right")
        self.listbox.bind("<<ListboxSelect>>",lambda _e:self.refresh())
        w.bind("<Escape>",lambda _e:w.destroy())
        w.grab_set()
        self.refresh()

    def chosen(self):
        return [self.options[i] for i in self.listbox.curselection()]

    def refresh(self):
        items=self.chosen()
        labels={2:("Слева","Справа"),3:("Слева","Справа сверху","Справа снизу"),
                4:("Слева сверху","Справа сверху","Слева снизу","Справа снизу")}
        valid=len(items) in labels
        self.apply_button.configure(state="normal" if valid else "disabled")
        if valid:
            self.preview.configure(text="\n".join(f"{zone}: {window_label(item)[:70]}" for zone,item in zip(labels[len(items)],items)),fg=MUTED)
        else:
            self.preview.configure(text="Выбери от 2 до 4 изменяемых окон." if self.options else "Нет доступных окон с изменяемым размером.",fg=DIM)

    def apply(self):
        items=self.chosen()
        if not 2<=len(items)<=4:
            return
        self.window.destroy()
        self.d.apply_window_layout(items)
