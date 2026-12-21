"""Tk widget strip and configuration dialog."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .widgets import WIDGET_LABELS, fixed_drives, normalize_drive, readings
from .theme import BG, SURFACE, RAISED, BORDER, FG, MUTED, DIM, RED, DEEP, SUCCESS


class WidgetBar:
    def __init__(self, desk, parent):
        self.d = desk
        self.frame = tk.Frame(parent, bg=BG, height=desk.px(58))
        self.frame.grid_propagate(False)
        self.labels = {}

    def rebuild(self):
        d = self.d
        for child in self.frame.winfo_children():
            child.destroy()
        for column in range(len(WIDGET_LABELS)):
            self.frame.grid_columnconfigure(column, weight=0, uniform="")
        for row in range(2):
            self.frame.grid_rowconfigure(row, weight=0, uniform="")
        self.labels.clear()
        count = len(d.config.widgets)
        columns = min(5, count) if count <= 5 else (count+1)//2
        row_heights = {}
        for index, key in enumerate(d.config.widgets):
            row, column = divmod(index, columns)
            self.frame.grid_columnconfigure(column, weight=1, uniform="widgets")
            self.frame.grid_rowconfigure(row, weight=1, uniform="widgetRows")
            card = tk.Frame(self.frame, bg=SURFACE, highlightthickness=1, highlightbackground=BORDER)
            card.grid(row=row, column=column, padx=(0, d.px(5)) if column < columns-1 else 0,
                      pady=(0,d.px(5)) if row == 0 and count > columns else 0, sticky="nsew")
            name = d.label(card, "", MUTED, 9, SURFACE, anchor="w")
            name.pack(fill="x", padx=d.px(9), pady=(d.px(4), 0))
            value = d.label(card, "—", FG, 11, SURFACE, "bold", anchor="w")
            value.pack(fill="x", padx=d.px(9), pady=(0, d.px(4)))
            self.labels[key] = (name, value)
            row_heights.setdefault(row, []).append(card)
        self.refresh()
        self.frame.update_idletasks()
        # Equal-height rows, each sized for the installed font and monitor DPI.
        requested = max((card.winfo_reqheight() for cards in row_heights.values() for card in cards), default=0)
        rows = len(row_heights)
        self.frame.configure(height=max(d.px(58), requested)*rows + max(0,rows-1)*d.px(5))

    def refresh(self):
        colors = {"normal": FG, "alert": RED, "success": SUCCESS, "muted": DIM}
        for key, value in readings(self.d.snapshot, self.d.config.widgets, self.d.config.disk_drive).items():
            if key in self.labels:
                name, label = self.labels[key]
                name.configure(text=value.label)
                label.configure(text=value.text, fg=colors[value.tone])


class WidgetSettings:
    def __init__(self, desk, parent):
        self.d = d = desk
        self.window = w = tk.Toplevel(parent)
        w.title("DESK. · Виджеты")
        w.configure(bg=BG, padx=d.px(18), pady=d.px(15))
        w.transient(parent)
        w.resizable(False, False)
        d.label(w, "Виджеты", size=17, weight="bold").pack(anchor="w")
        d.label(w, "Включай и переставляй элементы нижней панели.", MUTED, 10).pack(anchor="w", pady=(0, d.px(10)))
        self.enabled = set(d.config.widgets)
        self.order = list(d.config.widgets) + [key for key in WIDGET_LABELS if key not in self.enabled]
        self.listbox = tk.Listbox(w, bg=SURFACE, fg=FG, bd=0, highlightthickness=1,
                                  highlightbackground=BORDER, selectbackground=DEEP, selectforeground=FG,
                                  activestyle="none", exportselection=False, font=d.ft(11), width=40, height=len(WIDGET_LABELS))
        self.listbox.pack(fill="x")
        self.listbox.bind("<Double-Button-1>", lambda _e: self.toggle())
        buttons = tk.Frame(w, bg=BG)
        buttons.pack(fill="x", pady=d.px(6))
        d.button(buttons, "Вкл / выкл", self.toggle).pack(side="left")
        d.button(buttons, "↑", lambda: self.move(-1)).pack(side="left", padx=d.px(4))
        d.button(buttons, "↓", lambda: self.move(1)).pack(side="left")
        drives = fixed_drives()
        if d.config.disk_drive not in drives:
            drives.append(d.config.disk_drive)
        self.drive = tk.StringVar(value=d.config.disk_drive)
        line = tk.Frame(w, bg=BG)
        line.pack(fill="x", pady=d.px(8))
        d.label(line, "Диск для мониторинга", MUTED, 10).pack(side="left")
        style = ttk.Style(w)
        style.theme_use("clam")
        style.configure("Desk.TCombobox", fieldbackground=RAISED, background=RAISED, foreground=FG,
                        selectbackground=DEEP, selectforeground=FG, arrowcolor=FG)
        ttk.Combobox(line, values=drives, textvariable=self.drive, state="readonly", width=6,
                     style="Desk.TCombobox", font=d.ft(11)).pack(side="right")
        footer = tk.Frame(w, bg=BG)
        footer.pack(fill="x", pady=(d.px(12),0))
        d.button(footer, "Отмена", w.destroy).pack(side="left")
        d.button(footer, "Сохранить", self.save, primary=True).pack(side="right")
        self.refresh(0)
        w.bind("<Escape>", lambda _e: w.destroy())
        w.grab_set()

    def refresh(self, selected=0):
        self.listbox.delete(0, "end")
        for key in self.order:
            self.listbox.insert("end", ("● " if key in self.enabled else "○ ") + WIDGET_LABELS[key])
        self.listbox.selection_set(selected)
        self.listbox.activate(selected)

    def toggle(self):
        selected = self.listbox.curselection()
        if selected:
            i = selected[0]
            key = self.order[i]
            if key in self.enabled:
                self.enabled.remove(key)
            else:
                self.enabled.add(key)
            self.refresh(i)

    def move(self, delta):
        selected = self.listbox.curselection()
        if selected:
            i = selected[0]
            j = i + delta
            if 0 <= j < len(self.order):
                self.order[i], self.order[j] = self.order[j], self.order[i]
                self.refresh(j)

    def save(self):
        d = self.d
        previous = d.config.widgets, d.config.disk_drive
        d.config.widgets = [key for key in self.order if key in self.enabled]
        d.config.disk_drive = normalize_drive(self.drive.get())
        if not d.save():
            d.config.widgets, d.config.disk_drive = previous
            return
        d.rebuild_widgets()
        self.window.destroy()
