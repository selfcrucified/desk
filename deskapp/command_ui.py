"""Black Ice dialog for ephemeral command parameters."""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox

from .parameters import parameter_names, resolve_parameters
from .theme import BG, RAISED, BORDER, FG, MUTED, RED, DIM


def prompt_command(d, item):
    names = parameter_names(item)
    if not names:
        return item
    result = None
    w = tk.Toplevel(d.root)
    w.title("DESK. · Параметры команды")
    w.configure(bg=BG, padx=d.px(18), pady=d.px(14))
    w.transient(d.root)
    w.columnconfigure(1, weight=1)
    w.minsize(d.px(460), 1)
    d.label(w, item.name, size=17, weight="bold", wraplength=d.px(450), justify="left").grid(row=0,column=0,columnspan=2,sticky="w")
    d.label(w, item.target, MUTED, 10, wraplength=d.px(450), justify="left").grid(row=1,column=0,columnspan=2,sticky="w",pady=(0,d.px(12)))
    values = {}
    first = None
    for row, name in enumerate(names, 2):
        values[name] = tk.StringVar(master=w)
        d.label(w, name, MUTED, 10).grid(row=row,column=0,sticky="w",padx=(0,d.px(12)),pady=d.px(5))
        entry = tk.Entry(w,textvariable=values[name],bg=RAISED,fg=FG,insertbackground=RED,bd=0,
                         font=d.ft(11),highlightthickness=1,highlightbackground=BORDER,highlightcolor=RED)
        entry.grid(row=row,column=1,sticky="ew",ipady=d.px(5))
        if first is None:
            first = entry
    d.label(w,"Значения не сохраняются. Не вводи пароли или токены.",DIM,9,wraplength=d.px(450),justify="left").grid(
        row=len(names)+2,column=0,columnspan=2,sticky="w",pady=d.px(12))

    def submit():
        nonlocal result
        try:
            result = resolve_parameters(item, {k:v.get() for k,v in values.items()})
        except ValueError as exc:
            messagebox.showerror("Проверь параметры", str(exc), parent=w)
            return
        w.destroy()

    buttons = tk.Frame(w,bg=BG)
    buttons.grid(row=len(names)+3,column=0,columnspan=2,sticky="ew")
    d.button(buttons,"Отмена",w.destroy).pack(side="left")
    d.button(buttons,"Продолжить",submit,primary=True).pack(side="right")
    w.bind("<Escape>",lambda _e:w.destroy())
    w.protocol("WM_DELETE_WINDOW",w.destroy)
    w.grab_set()
    first.focus_set()
    w.wait_window()
    return result
