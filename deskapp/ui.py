"""DESK HX Noire launcher interface. No third-party UI toolkit."""
from __future__ import annotations

import json
import queue
import threading
import time
from datetime import datetime
import tkinter as tk
from tkinter import filedialog, font, messagebox, ttk
from dataclasses import replace
from pathlib import Path

from . import VERSION, PUBLISHER
from .core import Config, Item, SETTINGS, auto_target, defaults, dispatch, new_id, system_items, builtin_web_items, scene_items, favorite_items, toggle_pin, walk_index, windows_app_roots, command_extension
from .win import Metrics, Tray, IS_WINDOWS
from .network import RateSampler, NetworkReading, NETWORK_KEYS
from .search import parse_query, scoped_catalog, search_with_info, SCOPE_LABELS
from .widgets import Snapshot, disk_usage
from .widget_ui import WidgetBar, WidgetSettings
from .scenario_ui import ScenarioSettings, confirm_plan
from .scenarios import build_plan, run_plan, run_workspace, plan_preview, resolve_plan_parameters
from .workspaces import layout_preview
from .command_ui import prompt_command
from .quicktools import query_tool
from .panel_ui import PanelSettings
from .windowing import ACTIONS as WINDOW_ACTIONS, list_windows, perform, build_layout, monitor_workarea, apply_layout, inspect_window, inspect_with_image, place_window, LayoutResult
from .window_ui import WindowLayoutDialog, window_label

from .theme import BG, SURFACE, RAISED, HOVER, BORDER, FG, MUTED, DIM, RED, DEEP, SUCCESS
from .font_assets import ASSETS, choose_ui_family
from .shunt import make_shunt



class Desk:
    def __init__(self, root, config_path=SETTINGS):
        self.root = root
        self.config_path = config_path
        self.events = queue.Queue()
        self.stop_index = threading.Event()
        self.generation = 0
        self.apps, self.files, self.results = [], [], []
        self.pending_index = False
        self.window_scope = False
        self.window_refs = {}
        self.window_busy = False
        self.launch_busy = False
        self.preparing = False
        self.view_generation = 0
        self.window_dialog = None
        self.tool_result = None
        self.metrics = Metrics()
        self.snapshot = Snapshot()
        self.disk_busy = False
        self.last_disk = 0
        self.sampled_drive = None
        self.network_sampler = RateSampler()
        self.network_busy = False
        self.network_generation = 0
        self.settings_window = None
        self.panel_dialog = None
        self.pending_hotkey = None
        self.hotkey_token = 0
        self.closing = False
        self.scene_running = False
        self.scene_cancel = threading.Event()
        self.scene_status = ""
        self.loading_error = None
        try:
            self.config = Config.load(self.config_path)
        except (ValueError, KeyError, OSError, TypeError) as exc:
            self.config = Config()
            self.loading_error = str(exc)
        self.family = choose_ui_family(root)
        self.scale = max(.75, min(2.5, root.winfo_fpixels("1i") / 96))
        self.tray = Tray(self.events, ASSETS / "desk.ico", self.config.panel.hotkey)
        self.tray.start()
        self._build()
        self.reindex()
        self.poll()
        self.update_status()
        if self.loading_error:
            self.status("Ошибка настроек; исходный файл не изменён.", True)
            root.after(100, lambda: messagebox.showwarning("DESK.", "Не удалось прочитать настройки. Они не будут перезаписаны.\n\n" + self.loading_error, parent=root))

    def px(self, n):
        return round(n * self.scale)

    def ft(self, size=11, weight="normal"):
        return (self.family, size, weight)

    def label(self, parent, text="", color=FG, size=11, bg=BG, weight="normal", **kw):
        return tk.Label(parent, text=text, fg=color, bg=bg, font=self.ft(size, weight), **kw)

    def button(self, parent, text, callback, *, primary=False, bg=SURFACE, size=10, **kw):
        return tk.Button(parent, text=text, command=callback, fg=FG, bg=DEEP if primary else bg,
                         activebackground="#AC4953" if primary else HOVER, activeforeground=FG,
                         relief="flat", borderwidth=0, highlightthickness=0, cursor="hand2",
                         font=self.ft(size), padx=self.px(11), pady=self.px(6), **kw)

    def _build(self):
        r = self.root
        r.title("DESK.")
        r.configure(bg=BORDER)
        r.resizable(False, False)
        r.overrideredirect(True)
        r.attributes("-topmost", True)
        try:
            r.iconbitmap(str(ASSETS / "desk.ico"))
        except tk.TclError:
            pass
        r.protocol("WM_DELETE_WINDOW", self.hide)
        r.bind("<Escape>", lambda e: self.hide())
        for number in range(1,10):
            r.bind(f"<Alt-KeyPress-{number}>",lambda _e,n=number:self.quick_slot(n))
        outer = tk.Frame(r, bg=BG, padx=self.px(24), pady=self.px(18))
        outer.pack(fill="both", expand=True, padx=1, pady=1)
        outer.grid_columnconfigure(0, weight=1)
        top = tk.Frame(outer, bg=BG)
        top.grid(row=0, column=0, sticky="ew")
        brand = tk.Frame(top, bg=BG)
        brand.pack(side="left")
        self.label(brand, "DESK", size=26, weight="bold").pack(side="left")
        self.label(brand, ".", color=RED, size=26, weight="bold").pack(side="left")
        self.shunt_label = make_shunt(brand, ASSETS / "shunt" / "shunt-desktop.gif", BG)
        if self.shunt_label is not None:
            self.shunt_label.pack(side="left", padx=(self.px(8), 0))
        for w in (top, brand, *brand.winfo_children()):
            w.bind("<ButtonPress-1>", self._drag_start)
            w.bind("<B1-Motion>", self._drag_move)
        self.button(top, "×", self.hide, bg=BG, size=18).pack(side="right")
        self.button(top, "Настройки", self.open_settings, bg=BG).pack(side="right", padx=(0, self.px(6)))
        self.button(top, "Окна", lambda: self.query.set("win:"), bg=BG).pack(side="right", padx=(0, self.px(6)))
        self.button(top, "Система", lambda: self.query.set("sys:"), bg=BG).pack(side="right", padx=(0, self.px(6)))
        self.hotkey_label = self.label(top, "горячая клавиша…", DIM, 9)
        self.hotkey_label.pack(side="right", padx=self.px(8))

        self.query = tk.StringVar()
        bar = tk.Frame(outer, bg=BORDER, padx=1, pady=1)
        bar.grid(row=1, column=0, sticky="ew", pady=(self.px(14), self.px(13)))
        inner = tk.Frame(bar, bg=RAISED, padx=self.px(12), pady=self.px(10))
        inner.pack(fill="x")
        self.label(inner, "⌕", RED, 21, RAISED).pack(side="left", padx=(0, self.px(12)))
        self.entry = tk.Entry(inner, textvariable=self.query, bg=RAISED, fg=FG,
                              insertbackground=RED, font=self.ft(14), bd=0, highlightthickness=0,
                              selectbackground=DEEP, selectforeground=FG)
        self.entry.pack(side="left", fill="x", expand=True, ipady=self.px(5))
        self.label(inner, "ESC", DIM, 9, RAISED).pack(side="right")
        self.entry.bind("<FocusIn>", lambda e: bar.configure(bg=RED))
        self.entry.bind("<FocusOut>", lambda e: bar.configure(bg=BORDER))
        self.entry.bind("<Down>", lambda e: self.move(1))
        self.entry.bind("<Up>", lambda e: self.move(-1))
        self.entry.bind("<Return>", lambda e: self.activate_selected())
        self.entry.bind("<Control-p>", lambda e: self.pin_selected())
        self.query.trace_add("write", lambda *_: self.render())

        self.body = tk.Frame(outer, bg=BG)
        self.body.grid(row=2, column=0, sticky="nsew")
        self.page_height=self.px(245)
        self.pages = tk.Frame(self.body, bg=BG, height=self.page_height)
        self.pages.pack(fill="both", expand=True)
        self.pages.pack_propagate(False)

        self.quick = tk.Frame(self.pages, bg=BG)
        line = tk.Frame(self.quick, bg=BG)
        line.pack(fill="x", pady=(0, self.px(8)))
        self.label(line, "Быстрый доступ", MUTED, 10).pack(side="left")
        self.label(line, "app: · file: · cmd: · web: · sys: · run: · win: · = · conv:", DIM, 9).pack(side="right")
        self.cards = tk.Frame(self.quick, bg=BG)
        self.cards.pack(fill="x")
        for c in range(3):
            self.cards.grid_columnconfigure(c, weight=1, uniform="cards")
        self.recent_line = tk.Frame(self.quick, bg=BG)
        self.recent_line.pack(fill="x", pady=(self.px(12), 0))

        self.list_panel = tk.Frame(self.pages, bg=BG)
        self.result_caption = self.label(self.list_panel, "", MUTED, 10)
        self.result_caption.pack(anchor="w", pady=(0, self.px(7)))
        list_frame = tk.Frame(self.list_panel, bg=BORDER, padx=1, pady=1)
        list_frame.pack(fill="both", expand=True)
        self.result_box = tk.Listbox(list_frame, activestyle="none", bg=SURFACE, fg=FG, bd=0,
                                     highlightthickness=0, selectbackground=DEEP,
                                     selectforeground=FG, font=self.ft(11), exportselection=False,
                                     height=6)
        self.result_box.pack(side="left", fill="both", expand=True)
        scrollbar = tk.Scrollbar(list_frame, command=self.result_box.yview, bg=RAISED,
                                 troughcolor=BG, relief="flat", width=self.px(10))
        scrollbar.pack(side="right", fill="y")
        self.result_box.configure(yscrollcommand=scrollbar.set)
        self.result_box.bind("<<ListboxSelect>>", lambda e: self.show_detail())
        self.result_box.bind("<Double-Button-1>", lambda e: self.activate_selected())
        self.result_box.bind("<Return>", lambda e: self.activate_selected())
        self.result_box.bind("<Control-p>", lambda e: self.pin_selected())
        self.result_box.bind("<Button-3>", self.result_menu)
        self.result_detail = self.label(self.list_panel, "", DIM, 9, anchor="w", justify="left")
        self.result_detail.pack(fill="x", pady=(self.px(6), 0))
        self.window_footer = tk.Frame(self.list_panel,bg=BG)
        self.button(self.window_footer,"Обновить окна",self.refresh_window_list,size=9).pack(side="left")
        self.button(self.window_footer,"Раскладка…",self.open_window_layout,size=9).pack(side="right")

        self.tool_panel = tk.Frame(self.pages, bg=BG)
        self.tool_heading = self.label(self.tool_panel, "", MUTED, 10)
        self.tool_heading.pack(anchor="w", pady=(0,self.px(8)))
        tool_card = tk.Frame(self.tool_panel, bg=SURFACE, highlightthickness=1, highlightbackground=BORDER,
                             padx=self.px(16), pady=self.px(13))
        tool_card.pack(fill="x")
        self.tool_value = self.label(tool_card, "", FG, 25, SURFACE, "bold", anchor="w", justify="left",
                                     wraplength=self.px(550))
        self.tool_value.pack(fill="x")
        self.tool_detail = self.label(tool_card, "", MUTED, 10, SURFACE, anchor="w", justify="left",
                                      wraplength=self.px(550))
        self.tool_detail.pack(fill="x", pady=(self.px(7),0))
        self.tool_copy_button = self.button(self.tool_panel, "Копировать", self.copy_tool, primary=True)

        self.widget_divider = tk.Frame(outer, bg=BORDER, height=1)
        self.widget_divider.grid(row=3, column=0, sticky="ew", pady=(self.px(9), self.px(9)))
        self.widget_bar = WidgetBar(self, outer)
        self.widget_bar.frame.grid(row=4, column=0, sticky="ew")
        self.rebuild_widgets(resize=False)
        notice_row = tk.Frame(outer, bg=BG)
        notice_row.grid(row=5, column=0, sticky="ew", pady=(self.px(7), 0))
        self.notice = self.label(notice_row, "", DIM, 9, anchor="w", justify="left")
        self.notice.pack(side="left", fill="x", expand=True)
        self.cancel_scene_button = self.button(notice_row, "Отмена", self.cancel_scene, bg=BG, size=9)
        outer.grid_columnconfigure(0, minsize=self.px(620))
        self.render()
        r.update_idletasks()
        self._center()
        self.show()
        self.entry.focus_force()

    def _center(self):
        r = self.root
        r.update_idletasks()
        w, h = r.winfo_reqwidth(), r.winfo_reqheight()
        x = max(0, (r.winfo_screenwidth() - w) // 2)
        y = max(0, (r.winfo_screenheight() - h) // 3)
        r.geometry(f"{w}x{h}+{x}+{y}")

    def _drag_start(self, event):
        self.drag_origin = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())

    def _drag_move(self, event):
        if hasattr(self, "drag_origin"):
            x, y = event.x_root - self.drag_origin[0], event.y_root - self.drag_origin[1]
            self.root.geometry(f"+{max(0,x)}+{max(0,y)}")

    def status(self, text, error=False):
        self.notice.configure(text=text[:100], fg=RED if error else DIM)

    def save(self):
        if self.loading_error:
            self.status("Сохранение заблокировано: исправь config.json.", True)
            return False
        try:
            self.config.save(self.config_path)
            return True
        except (OSError, ValueError, TypeError) as exc:
            self.status("Ошибка сохранения: " + str(exc), True)
            return False

    def configured_catalog(self):
        ids = {i.id for i in self.config.items}
        return self.config.items + [i for i in system_items() + builtin_web_items() if i.id not in ids]

    def catalog(self):
        return scene_items(self.config.scenes) + self.configured_catalog() + self.apps + self.files

    def render(self):
        if not hasattr(self, "quick"):
            return
        query = self.query.get().strip()
        height=self.px(245 if query else {3:175,6:245,9:325}[self.config.panel.cards])
        if height!=self.page_height:
            self.page_height=height
            self.pages.configure(height=height)
            if self.root.winfo_width()>1:
                self.resize_to_content()
        self.tool_result = query_tool(query)
        scope, terms = parse_query(query)
        windows = []
        if scope == "win":
            if not self.window_scope:
                self.window_refs = {w.id:w for w in list_windows()}
                self.window_scope = True
            windows = [Item(w.id,window_label(w),"window","",
                            "Свёрнуто" if w.minimized else ("Развёрнуто" if w.maximized else "Открыто"))
                       for w in self.window_refs.values()]
            self.window_footer.pack(fill="x",pady=(self.px(6),0))
        else:
            self.window_scope = False
            self.window_refs = {}
            self.window_footer.pack_forget()
        if self.tool_result is not None:
            self.quick.pack_forget()
            self.list_panel.pack_forget()
            self.results = []
            self.result_box.delete(0, "end")
            self.tool_panel.pack(fill="both", expand=True)
            result = self.tool_result
            self.tool_heading.configure(text=result.title)
            if result.error:
                self.tool_value.configure(text=result.error, fg=RED, font=self.ft(13,"bold"))
            elif result.value:
                self.tool_value.configure(text=result.value, fg=FG, font=self.ft(25,"bold"))
            else:
                self.tool_value.configure(text="Введите запрос",fg=MUTED,font=self.ft(15))
            self.tool_detail.configure(text=result.detail)
            self.tool_copy_button.pack_forget()
            if result.copy_text:
                self.tool_copy_button.pack(anchor="w",pady=(self.px(10),0))
            return
        self.tool_panel.pack_forget()
        if query:
            self.quick.pack_forget()
            self.list_panel.pack(fill="both", expand=True)
            pool = scoped_catalog(scene_items(self.config.scenes) + self.configured_catalog(), self.apps, self.files, scope, windows)
            found = search_with_info(pool, terms, self.config.recent)
            self.results = found.items
            self.result_box.delete(0, "end")
            for item in self.results:
                self.result_box.insert("end", f"  {item.name}   ·   {item.detail or item.kind}")
            caption = (f"Результаты: {len(self.results)}" if self.results else "Ничего не найдено")
            if scope:
                caption = SCOPE_LABELS[scope] + " · " + caption
            if scope == "run" and not self.config.scenes:
                caption = "Нет сценариев · Настройки → Сценарии"
            if found.mode == "layout":
                caption += " · другая раскладка"
            elif found.mode == "fuzzy":
                caption += " · похожие совпадения"
            self.result_caption.configure(text=caption)
            if self.results:
                self.result_box.selection_set(0)
                self.result_box.activate(0)
            self.show_detail()
        else:
            self.list_panel.pack_forget()
            self.quick.pack(fill="both", expand=True)
            for child in self.cards.winfo_children():
                child.destroy()
            for i, item in enumerate(self.visible_favorites()):
                card = tk.Frame(self.cards, bg=SURFACE, highlightthickness=1,
                                highlightbackground=BORDER, cursor="hand2")
                card.grid(row=i//3, column=i%3, sticky="nsew", padx=self.px(4), pady=self.px(4))
                card.grid_columnconfigure(0, weight=1)
                title = self.label(card, self.clip_text(item.name,120,13,"bold"), FG, 13, SURFACE, "bold", anchor="w")
                title.grid(row=0, column=0, sticky="ew", padx=self.px(12), pady=(self.px(11), 0))
                resolved = item.kind != "auto" or auto_target(item, self.apps)
                subtitle = self.label(card, self.clip_text((item.detail or "Команда") if resolved else "Указать путь",125,9), MUTED if resolved else DIM, 9, SURFACE, anchor="w")
                subtitle.grid(row=1, column=0, sticky="ew", padx=self.px(12), pady=(self.px(4), self.px(10)))
                marker = self.label(card, f"Alt+{i+1}", RED, 9, SURFACE)
                marker.grid(row=0, column=1, sticky="e", padx=self.px(10))
                def hover(on, c=card, labels=(title, subtitle, marker)):
                    bg = HOVER if on else SURFACE
                    c.configure(bg=bg, highlightbackground=RED if on else BORDER)
                    for label in labels:
                        label.configure(bg=bg)
                for widget in (card, title, subtitle, marker):
                    widget.bind("<Enter>", lambda e, func=hover: func(True))
                    widget.bind("<Leave>", lambda e, func=hover: func(False))
                    widget.bind("<Button-1>", lambda e, a=item: self.activate(a))
                    widget.bind("<Button-3>", lambda e, a=item: self.card_menu(e,a))
            for child in self.recent_line.winfo_children():
                child.destroy()
            by_id = {i.id:i for i in self.catalog()}
            recent = [by_id[i] for i in self.config.recent if i in by_id][:3]
            if recent and self.config.panel.recent:
                self.label(self.recent_line, "Недавние", DIM, 9).pack(side="left", padx=(0, self.px(8)))
                for item in recent:
                    self.button(self.recent_line, item.name[:18], lambda a=item: self.activate(a), size=9).pack(side="left", padx=self.px(3))
            else:
                self.label(self.recent_line, f"Alt+1…{self.config.panel.cards} — карточки · Ctrl+P — закрепить", DIM, 9).pack(side="left")

    def copy_tool(self):
        result = self.tool_result
        if result is None or not result.copy_text:
            return "break"
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(result.copy_text)
            self.root.update_idletasks()
            self.status("Результат скопирован.")
        except tk.TclError:
            self.status("Не удалось скопировать результат.",True)
        return "break"

    def show_detail(self):
        selected = self.result_box.curselection()
        if selected and selected[0] < len(self.results):
            item = self.results[selected[0]]
            text = item.target if item.kind != "auto" else "Автопоиск по ярлыкам · можно указать путь вручную"
            if item.kind == "system":
                text = "Параметры Windows · Ctrl+P — закрепить / открепить"
            elif item.kind == "scene":
                text = "Запуск с подтверждением · Ctrl+P — закрепить / открепить"
            elif item.kind == "window":
                text = "Enter — переключить · ПКМ — расположение и состояние"
            elif item.prompt_args:
                text = "При запуске будут запрошены параметры · " + item.target
            if item.kind not in ("window","scene","system"):
                text += " · Ctrl+P — закрепить"
            self.result_detail.configure(text=text[:98])
        else:
            self.result_detail.configure(text="")

    def visible_favorites(self):
        return favorite_items(self.config)[:self.config.panel.cards]

    def clip_text(self,text,width,size,weight="normal"):
        value=" ".join(str(text).split())
        measure=font.Font(root=self.root,font=self.ft(size,weight)).measure
        limit=self.px(width)
        if measure(value)<=limit:
            return value
        lo,hi=0,len(value)
        while lo<hi:
            mid=(lo+hi+1)//2
            if measure(value[:mid]+"…")<=limit:
                lo=mid
            else:
                hi=mid-1
        return value[:lo]+"…"

    def quick_slot(self,number):
        if (self.query.get().strip() or self.root.grab_current() is not None or
                (self.settings_window and self.settings_window.winfo_exists())):
            return "break"
        cards=self.visible_favorites()
        if 1<=number<=len(cards):
            self.activate(cards[number-1])
        return "break"

    def pin_item(self,item):
        previous=(self.config.items[:],self.config.scenes[:],self.config.panel)
        try:
            pinned=toggle_pin(self.config,item)
        except ValueError as exc:
            self.status(str(exc),True)
            return
        if pinned is None:
            return
        if not self.save():
            self.config.items,self.config.scenes,self.config.panel=previous
        else:
            self.status(("Закреплено: " if pinned else "Откреплено: ")+item.name)
        self.render()

    def pin_selected(self):
        selected=self.result_box.curselection()
        if not self.query.get().strip() or not selected or selected[0]>=len(self.results):
            return "break"
        item=self.results[selected[0]]
        self.pin_item(item)
        for i,result in enumerate(self.results):
            if result.id==item.id:
                self.result_box.selection_clear(0,"end")
                self.result_box.selection_set(i)
                self.result_box.activate(i)
                self.result_box.see(i)
                self.show_detail()
                break
        return "break"

    def card_menu(self,event,item):
        menu=tk.Menu(self.root,tearoff=False,bg=SURFACE,fg=FG,activebackground=DEEP,activeforeground=FG)
        menu.add_command(label="Открепить: "+item.name[:50],command=lambda:self.pin_item(item))
        menu.add_command(label="Панель и порядок…",command=lambda:self.open_panel_settings(self.root))
        try:
            menu.tk_popup(event.x_root,event.y_root)
        finally:
            menu.grab_release()

    def result_menu(self, event):
        if not self.results:
            return
        i = self.result_box.nearest(event.y)
        bounds = self.result_box.bbox(i)
        if not bounds or not (bounds[1] <= event.y < bounds[1] + bounds[3]):
            return
        self.result_box.selection_clear(0, "end")
        self.result_box.selection_set(i)
        self.show_detail()
        menu = tk.Menu(self.root, tearoff=False, bg=SURFACE, fg=FG, activebackground=DEEP, activeforeground=FG)
        item=self.results[i]
        if item.kind == "window":
            ref=self.window_refs.get(item.id)
            if ref is None:
                return
            for action,label in WINDOW_ACTIONS.items():
                enabled=ref.resizable or action not in ("left","right","center")
                menu.add_command(label=label,command=lambda a=action,w=ref:self.window_action(w,a),
                                 state="normal" if enabled else "disabled")
        else:
            menu.add_command(label="Открепить" if item.pinned else "Закрепить в быстрый доступ", command=self.pin_selected)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def move(self, delta):
        if not self.query.get().strip():
            return "break"
        if self.results:
            selected = self.result_box.curselection()
            i = (selected[0] + delta) if selected else 0
            i = min(max(i, 0), len(self.results)-1)
            self.result_box.selection_clear(0, "end")
            self.result_box.selection_set(i)
            self.result_box.activate(i)
            self.result_box.see(i)
            self.show_detail()
        return "break"

    def activate_selected(self):
        if self.tool_result is not None:
            return self.copy_tool()
        selected = self.result_box.curselection()
        if self.query.get().strip() and selected and selected[0] < len(self.results):
            self.activate(self.results[selected[0]])
        return "break"

    def refresh_window_list(self):
        if parse_query(self.query.get())[0]=="win":
            self.window_scope=False
            self.render()

    def open_window_layout(self):
        if self.window_busy or self.scene_running or self.launch_busy:
            self.status("Сначала дождись завершения текущего действия.",True)
            return
        if self.window_dialog and self.window_dialog.winfo_exists():
            self.window_dialog.lift()
            return
        dialog=WindowLayoutDialog(self)
        self.window_dialog=dialog.window

    def begin_window_action(self, worker, label, hide=False):
        if self.window_busy or self.scene_running or self.launch_busy:
            self.status("Сначала дождись завершения текущего действия.",True)
            return
        self.window_busy=True
        view = self.action_view()
        self.status(label+"…")
        def run():
            try:
                result=worker()
            except Exception as exc:
                result=LayoutResult(0,1,str(exc))
            self.events.put(("window-action",result,label,hide,view))
        threading.Thread(target=run,daemon=True,name="desk-windows").start()

    def window_action(self,window,action):
        def work():
            perform(window,action)
            return LayoutResult(1,1)
        self.begin_window_action(work,WINDOW_ACTIONS[action],hide=action=="focus")

    def apply_window_layout(self,windows):
        selected=tuple(windows)
        def work():
            try:
                plan=build_layout(selected,monitor_workarea(selected[0]))
            except Exception as exc:
                return LayoutResult(0,len(selected),str(exc))
            return apply_layout(plan,inspect_window,place_window)
        self.begin_window_action(work,"Раскладка",hide=True)

    def activate(self, item):
        if self.preparing or self.root.grab_current() is not None:
            return
        if self.window_busy or self.scene_running or self.launch_busy:
            self.status("Дождись завершения текущего действия.", True)
            return
        self.preparing = True
        try:
            self._activate(item)
        finally:
            self.preparing = False

    def _activate(self, item):
        if item.kind == "scene":
            self.start_scene(item.id)
            return
        if item.kind == "window":
            ref=self.window_refs.get(item.id)
            if ref is not None:
                self.window_action(ref,"focus")
            else:
                self.status("Окно уже недоступно. Обнови список.",True)
            return
        target = item
        if item.kind == "auto":
            target = auto_target(item, self.apps)
            if not target:
                self.preparing = False
                self.open_settings(item)
                return
        if not IS_WINDOWS:
            self.status("Запуск системных команд доступен только на Windows.", True)
            return
        try:
            target = prompt_command(self, target)
        except ValueError as exc:
            messagebox.showerror("Команда не запущена", str(exc), parent=self.root)
            return
        if target is None:
            return
        # Show precise argument boundaries; Task Manager's default invocation needs no confirmation.
        if target.kind in ("task", "command") and not (target.id == "tasks" and target.target == "taskmgr.exe" and not target.args):
            preview = f"{target.kind}: {target.target}\n\nАргументы: " + json.dumps(list(target.args), ensure_ascii=False)
            if not confirm_plan(self, target.name, preview, single=True):
                return
        if target.kind == "open" and Path(target.target).suffix.casefold() in (".ps1", ".bat", ".cmd", ".exe", ".msi", ".vbs", ".js", ".py"):
            if not messagebox.askyesno("Запустить файл?", target.target, parent=self.root):
                return
        view = self.action_view()
        self.launch_busy = True
        self.status("Открываю: " + item.name)
        def run():
            try:
                dispatch(target)
                self.events.put(("launched", item.id, view))
            except Exception as exc:
                self.events.put(("launch-error", str(exc) or type(exc).__name__))
        threading.Thread(target=run, daemon=True, name="desk-launch").start()

    def start_scene(self, scene_id):
        if not IS_WINDOWS:
            self.status("Сценарии доступны только на Windows.", True)
            return
        scene = next((s for s in self.config.scenes if s.id == scene_id), None)
        if scene is None or self.scene_running:
            return
        try:
            plan = build_plan(scene, self.configured_catalog(), self.apps, auto_target)
            plan = resolve_plan_parameters(plan, lambda item: prompt_command(self, item))
            if plan is None:
                return
        except ValueError as exc:
            messagebox.showerror("Сценарий не запущен", str(exc), parent=self.root)
            return
        preview=plan_preview(plan,scene.delay_ms)
        if scene.layout:
            preview+="\n\n"+layout_preview(scene.layout,{s.step_id:s.name for s in plan})
        if not confirm_plan(self, scene.name, preview):
            return
        self.scene_running = True
        self.scene_cancel = threading.Event()
        self.scene_status = "Запускаю: " + scene.name
        self.status(self.scene_status)
        self.cancel_scene_button.pack(side="right", before=self.notice, padx=(self.px(4),0))
        self.resize_to_content()
        cancel = self.scene_cancel
        view = self.action_view()
        def worker():
            progress=lambda done,total,name:self.events.put(("scene-progress",done,total,name))
            if scene.layout:
                result=run_workspace(scene,plan,dispatch,lambda:list_windows(include_exe=True),
                                     monitor_workarea,inspect_with_image,place_window,cancel,progress,
                                     lambda phase:self.events.put(("scene-phase",phase)))
            else:
                result=run_plan(plan,dispatch,scene.delay_ms,cancel,progress)
            self.events.put(("scene-done", scene.id, result, view))
        threading.Thread(target=worker, daemon=True, name="desk-scene").start()

    def cancel_scene(self):
        if self.scene_running:
            self.scene_cancel.set()
            self.scene_status = "Отмена после текущего действия…"
            self.status(self.scene_status)

    def resize_to_content(self):
        self.root.update_idletasks()
        self.root.geometry(f"{max(self.root.winfo_width(), self.root.winfo_reqwidth())}x{self.root.winfo_reqheight()}")

    def action_view(self):
        return self.view_generation, self.query.get()

    def hide_after_action(self, view):
        if view == self.action_view():
            self.hide()

    def modal_active(self):
        modal = self.root.grab_current()
        if modal is not None:
            modal.winfo_toplevel().lift()
            return True
        return self.preparing

    def show(self):
        if self.closing or self.modal_active():
            return
        if self.root.state() == "withdrawn":
            self.view_generation += 1
        self.root.deiconify()
        self.root.lift()
        if self.settings_window and self.settings_window.winfo_exists():
            self.settings_window.lift()
        else:
            self.entry.focus_force()
        self.snapshot.clock = datetime.now()
        self.widget_bar.refresh()
        self.status(self.scene_status if self.scene_running else "Введи название, файловый путь или ключевое слово.")

    def hide(self):
        if self.modal_active():
            return
        if self.panel_dialog and self.panel_dialog.winfo_exists():
            self.panel_dialog.lift()
            return
        if self.window_dialog and self.window_dialog.winfo_exists():
            self.window_dialog.lift()
            return
        if self.settings_window and self.settings_window.winfo_exists():
            self.settings_window.lift()
            return
        if not self.tray.hotkey and not self.tray.has_icon:
            self.status("Нет доступной горячей клавиши или трея; окно нельзя скрыть.", True)
            return
        self.view_generation += 1
        self.root.withdraw()
        self.reset_network()
        self.query.set("")

    def reindex(self):
        self.stop_index.set()
        stop = threading.Event()
        self.stop_index = stop
        self.generation += 1
        gen = self.generation
        roots = list(self.config.roots)
        self.pending_index = True
        self.status("Обновляю индекс ярлыков и выбранных папок…")
        def worker():
            try:
                apps = walk_index(windows_app_roots(), apps=True, stop=stop)
                files = walk_index(roots, stop=stop)
                if not stop.is_set():
                    self.events.put(("indexed", gen, apps, files))
            except Exception as exc:
                if not stop.is_set():
                    self.events.put(("index-error", gen, str(exc)))
        threading.Thread(target=worker, daemon=True, name="desk-index").start()

    def reset_network(self):
        self.network_generation += 1
        self.network_busy = False
        self.network_sampler = RateSampler()
        self.snapshot.network = "unknown"
        self.snapshot.vpn = "не определён"
        self.snapshot.rx_mbps = self.snapshot.tx_mbps = None

    def rebuild_widgets(self, resize=True):
        if not NETWORK_KEYS.intersection(self.config.widgets):
            self.reset_network()
        if self.sampled_drive != self.config.disk_drive:
            self.snapshot.disk = None
            self.last_disk = 0
        self.widget_bar.rebuild()
        if self.config.widgets:
            self.widget_divider.grid()
            self.widget_bar.frame.grid()
        else:
            self.widget_divider.grid_remove()
            self.widget_bar.frame.grid_remove()
        if resize:
            self.resize_to_content()

    def update_status(self):
        if self.closing:
            return
        if self.root.state() != "withdrawn":
            keys = self.config.widgets
            if "cpu" in keys or "ram" in keys:
                self.snapshot.cpu, self.snapshot.ram = self.metrics.read()
            self.snapshot.clock = datetime.now()
            now = time.monotonic()
            if NETWORK_KEYS.intersection(keys) and not self.network_busy:
                self.network_busy = True
                sampler, generation = self.network_sampler, self.network_generation
                def sample_network():
                    try:
                        value = sampler.read()
                    except Exception:
                        value = NetworkReading()
                    self.events.put(("network", generation, value))
                threading.Thread(target=sample_network, daemon=True, name="desk-network").start()
            if "disk" in keys and not self.disk_busy and (self.sampled_drive != self.config.disk_drive or now-self.last_disk > 15):
                self.disk_busy = True
                drive = self.config.disk_drive
                self.last_disk = now
                def sample_disk():
                    try:
                        value = disk_usage(drive)
                    except Exception:
                        value = None
                    self.events.put(("disk", drive, value))
                threading.Thread(target=sample_disk, daemon=True).start()
            self.widget_bar.refresh()
        self.root.after(2000, self.update_status)

    def poll(self):
        if self.closing:
            return
        while True:
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            if event == "show":
                self.show()
            elif event == "toggle":
                self.show() if self.root.state() == "withdrawn" else self.hide()
            elif event == "settings":
                self.show()
                self.open_settings()
            elif event == "exit":
                self.exit()
                return
            elif event == "tray-ready":
                self.hotkey_label.configure(text=self.tray.hotkey or "Трей")
                if not self.tray.hotkey:
                    self.status("Горячие клавиши заняты; открывай через трей.", True)
            elif isinstance(event, tuple):
                kind = event[0]
                if kind == "indexed" and event[1] == self.generation:
                    self.apps, self.files = event[2:]
                    self.pending_index = False
                    self.render()
                    self.status(f"В индексе: {len(self.apps)} ярлыков · {len(self.files)} файлов и папок")
                elif kind == "index-error" and event[1] == self.generation:
                    self.pending_index = False
                    self.status("Ошибка индекса: " + event[2], True)
                elif kind == "hotkey-result":
                    self.hotkey_label.configure(text=self.tray.hotkey or "Трей")
                    if self.pending_hotkey and self.pending_hotkey[0]==event[1]:
                        callback=self.pending_hotkey[1]
                        self.pending_hotkey=None
                        callback(bool(event[2]))
                elif kind == "tray-error":
                    if self.pending_hotkey:
                        callback=self.pending_hotkey[1]
                        self.pending_hotkey=None
                        callback(False)
                    self.hotkey_label.configure(text="Трей недоступен")
                    self.status("Трей недоступен: " + event[1], True)
                elif kind == "network" and event[1] == self.network_generation:
                    self.network_busy = False
                    value = event[2]
                    self.snapshot.vpn = value.vpn
                    self.snapshot.network = value.state
                    self.snapshot.rx_mbps, self.snapshot.tx_mbps = value.rx_mbps, value.tx_mbps
                    self.widget_bar.refresh()
                elif kind == "disk":
                    self.disk_busy = False
                    if event[1] == self.config.disk_drive:
                        self.sampled_drive = event[1]
                        self.snapshot.disk = event[2]
                        self.widget_bar.refresh()
                elif kind == "window-action":
                    self.window_busy=False
                    result,label,hide,view=event[1:]
                    self.refresh_window_list()
                    if result.success:
                        self.status(f"{label}: запрос отправлен ({result.requested}/{result.total})")
                        if hide:
                            self.hide_after_action(view)
                    else:
                        self.status(f"{label}: {result.requested}/{result.total} · {result.error}",True)
                        messagebox.showwarning("DESK. · Окна",
                            f"Действий запрошено: {result.requested}/{result.total}\n{result.error}",
                            parent=self.root)
                elif kind == "scene-phase":
                    if not self.scene_cancel.is_set():
                        self.scene_status=event[1]
                        self.status(self.scene_status)
                elif kind == "scene-progress":
                    if not self.scene_cancel.is_set():
                        self.scene_status = f"Сценарий: {event[1]}/{event[2]} · {event[3]}"
                        self.status(self.scene_status)
                elif kind == "scene-done":
                    self.scene_running = False
                    self.cancel_scene_button.pack_forget()
                    self.resize_to_content()
                    result = event[2]
                    if result.success:
                        self.config.remember(event[1])
                        self.save()
                        self.render()
                        summary=f"Сценарий завершён: {result.completed}/{result.total}"
                        if result.layout_total:
                            summary+=f" · окон {result.placed}/{result.layout_total} · повторно использовано {result.reused}"
                        self.status(summary)
                        self.hide_after_action(event[3])
                    elif result.cancelled:
                        self.status(f"Отменено: шаги {result.completed}/{result.total} · окна {result.placed}/{result.layout_total}")
                    else:
                        self.status(f"Ошибка сценария: {result.completed}/{result.total}", True)
                        summary=f"Обработано шагов: {result.completed}/{result.total}\n"
                        if result.layout_total:
                            summary+=f"Переиспользовано: {result.reused}\nЗапрошено размещений: {result.placed}/{result.layout_total}\n"
                        messagebox.showerror("Сценарий остановлен", summary+f"{result.failed_name}: {result.error}", parent=self.root)
                elif kind == "launched":
                    self.launch_busy = False
                    self.config.remember(event[1])
                    self.save()
                    self.render()
                    self.status("Запрос на запуск отправлен.")
                    self.hide_after_action(event[2])
                elif kind == "launch-error":
                    self.launch_busy = False
                    self.status("Не удалось открыть: " + event[1], True)
                    messagebox.showerror("DESK.", event[1], parent=self.root)
        self.root.after(60 if self.root.state() != "withdrawn" else 180, self.poll)

    def request_hotkey(self,key,callback):
        if self.pending_hotkey is not None:
            return False
        self.hotkey_token+=1
        token=self.hotkey_token
        if not self.tray.request_hotkey(key,token):
            return False
        self.pending_hotkey=(token,callback)
        return True

    def open_panel_settings(self,parent):
        if self.panel_dialog and self.panel_dialog.winfo_exists():
            self.panel_dialog.lift()
            return
        dialog=PanelSettings(self,parent)
        self.panel_dialog=dialog.window

    def open_settings(self, item=None):
        if self.modal_active():
            return
        self.show()
        if self.settings_window and self.settings_window.winfo_exists():
            self.settings_window.lift()
            return
        dialog = Settings(self, item)
        self.settings_window = dialog.window

    def exit(self):
        self.closing = True
        self.scene_cancel.set()
        self.stop_index.set()
        self.tray.stop()
        self.root.destroy()


class Settings:
    def __init__(self, desk, item=None):
        self.d = d = desk
        self.w = self.window = tk.Toplevel(d.root)
        w = self.w
        w.title("DESK. · Настройки")
        w.configure(bg=BG, padx=d.px(18), pady=d.px(16))
        w.transient(d.root)
        w.resizable(True, True)
        w.geometry(f"{d.px(680)}x{d.px(570)}")
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Escape>", lambda e: self.close())
        d.label(w, "Настройки", size=18, weight="bold").pack(anchor="w")
        d.label(w, f"DESK. {VERSION} · {PUBLISHER}", MUTED, 10).pack(anchor="w", pady=(0, d.px(12)))

        lists = tk.Frame(w, bg=BG)
        lists.pack(fill="both", expand=True)
        lists.grid_columnconfigure(0, weight=1)
        lists.grid_columnconfigure(1, weight=1)
        lists.grid_rowconfigure(1, weight=1)
        d.label(lists, "Команды", size=10).grid(row=0, column=0, sticky="w")
        d.label(lists, "Папки для поиска", size=10).grid(row=0, column=1, sticky="w", padx=d.px(10))
        self.commands = self.make_list(lists)
        self.roots = self.make_list(lists)
        self.commands.grid(row=1,column=0,sticky="nsew", pady=d.px(6))
        self.roots.grid(row=1,column=1,sticky="nsew", padx=(d.px(10),0), pady=d.px(6))
        buttons = tk.Frame(lists, bg=BG)
        buttons.grid(row=2,column=0,sticky="ew")
        d.button(buttons, "+ Добавить", lambda: self.edit()).pack(side="left")
        d.button(buttons, "Изменить", self.edit_selected).pack(side="left", padx=d.px(4))
        d.button(buttons, "Удалить", self.remove).pack(side="left")
        buttons2 = tk.Frame(lists, bg=BG)
        buttons2.grid(row=2,column=1,sticky="ew",padx=(d.px(10),0))
        d.button(buttons2, "+ Папка", self.add_root).pack(side="left")
        d.button(buttons2, "Удалить", self.remove_root).pack(side="left", padx=d.px(4))
        self.commands.bind("<Double-Button-1>", lambda e: self.edit_selected())
        d.label(w, "Индекс: ярлыки меню «Пуск» и рабочего стола + выбранные папки (до 12 000 записей).", DIM, 9,
                wraplength=d.px(610), justify="left").pack(anchor="w", pady=d.px(10))
        d.label(w, "VPN / Zapret: укажи уже существующий ярлык, BAT/PS1 или имя задачи планировщика. DESK не меняет службы и сетевые настройки.", MUTED, 10,
                wraplength=d.px(610), justify="left").pack(anchor="w", pady=(0,d.px(10)))
        d.button(w,"Панель и клавиши…",lambda:d.open_panel_settings(w)).pack(anchor="w",pady=(0,d.px(8)))
        bottom = tk.Frame(w, bg=BG)
        bottom.pack(fill="x")
        d.button(bottom, "Обновить индекс", d.reindex).pack(side="left")
        d.button(bottom, "Виджеты…", lambda: WidgetSettings(d, w)).pack(side="left", padx=d.px(6))
        d.button(bottom, "Сценарии…", lambda: ScenarioSettings(d, w)).pack(side="left", padx=(0,d.px(6)))
        d.button(bottom, "Выход из DESK", d.exit).pack(side="left", padx=d.px(6))
        d.button(bottom, "Готово", self.close, primary=True).pack(side="right")
        self.refresh()
        if item is not None:
            w.after(10, lambda: self.edit(item))

    def make_list(self, p):
        return tk.Listbox(p, bg=SURFACE, fg=FG, bd=0, highlightbackground=BORDER, highlightthickness=1,
                          selectbackground=DEEP, selectforeground=FG, activestyle="none", exportselection=False,
                          font=self.d.ft(11), width=25, height=8)

    def refresh(self):
        self.commands.delete(0,"end")
        for item in self.d.config.items:
            self.commands.insert("end", ("● " if item.pinned else "   ") + item.name)
        self.roots.delete(0,"end")
        for root in self.d.config.roots:
            self.roots.insert("end",root)
        self.d.render()

    def close(self):
        self.w.destroy()
        self.d.settings_window = None
        self.d.entry.focus_force()

    def chosen(self):
        s = self.commands.curselection()
        return self.d.config.items[s[0]] if s else None

    def edit_selected(self):
        item = self.chosen()
        if item:
            self.edit(item)

    def remove(self):
        item = self.chosen()
        if item:
            used = [s.name for s in self.d.config.scenes if item.id in s.steps]
            if used:
                messagebox.showwarning("Команда используется", "Сначала убери действие из сценариев:\n" + "\n".join(used), parent=self.w)
                return
        if item and messagebox.askyesno("Удалить?", f"Удалить команду «{item.name}»? Файл не будет удалён.", parent=self.w):
            old = self.d.config.items[:]
            self.d.config.items = [a for a in old if a.id != item.id]
            if not self.d.save():
                self.d.config.items = old
            self.refresh()

    def add_root(self):
        value = filedialog.askdirectory(parent=self.w, title="Папка для поиска")
        if value and value not in self.d.config.roots:
            old = self.d.config.roots[:]
            self.d.config.roots.append(value)
            if self.d.save():
                self.d.reindex()
            else:
                self.d.config.roots = old
            self.refresh()

    def remove_root(self):
        s = self.roots.curselection()
        if s:
            old = self.d.config.roots[:]
            self.d.config.roots.pop(s[0])
            if self.d.save():
                self.d.reindex()
            else:
                self.d.config.roots = old
            self.refresh()

    def edit(self, item=None):
        d = self.d
        ed = tk.Toplevel(self.w)
        ed.title("Команда DESK.")
        ed.configure(bg=BG, padx=d.px(18), pady=d.px(14))
        ed.transient(self.w)
        ed.resizable(False,False)
        ed.grab_set()
        ed.columnconfigure(1,weight=1)
        name = tk.StringVar(value=item.name if item else "")
        kind = tk.StringVar(value=item.kind if item and item.kind != "auto" else "open")
        target = tk.StringVar(value=item.target if item and item.kind != "auto" else "")
        detail = tk.StringVar(value=item.detail if item else "")
        aliases = tk.StringVar(value=item.aliases if item else "")
        args = tk.StringVar(value=json.dumps(list(item.args), ensure_ascii=False) if item else "[]")
        pinned = tk.BooleanVar(value=item.pinned if item else False)
        prompt_args = tk.BooleanVar(value=item.prompt_args if item else False)

        def field(row, label, var, width=45):
            d.label(ed, label, MUTED, 10).grid(row=row,column=0,sticky="w",pady=d.px(6),padx=(0,d.px(14)))
            e = tk.Entry(ed, textvariable=var, width=width, bg=RAISED, fg=FG,
                         insertbackground=RED, font=d.ft(11), bd=0, highlightthickness=1,
                         highlightbackground=BORDER, highlightcolor=RED)
            e.grid(row=row,column=1,sticky="ew",ipady=d.px(5))
            return e

        title = field(0,"Название",name)
        d.label(ed, "Тип", MUTED, 10).grid(row=1,column=0,sticky="w")
        style = ttk.Style(ed)
        style.theme_use("clam")
        style.configure("Desk.TCombobox", fieldbackground=RAISED, background=RAISED, foreground=FG,
                        selectbackground=DEEP, selectforeground=FG, arrowcolor=FG)
        combo = ttk.Combobox(ed, textvariable=kind, values=("open","url","command","task","auto","system"),
                             state="readonly", style="Desk.TCombobox", font=d.ft(11))
        combo.grid(row=1,column=1,sticky="ew",pady=d.px(6))
        field(2,"Путь / URL / задача",target)
        b = tk.Frame(ed,bg=BG)
        b.grid(row=3,column=1,sticky="ew",pady=d.px(3))
        def pick_file():
            p = filedialog.askopenfilename(parent=ed)
            if p: target.set(p)
        def pick_dir():
            p = filedialog.askdirectory(parent=ed)
            if p: target.set(p)
        d.button(b,"Файл…",pick_file).pack(side="left")
        d.button(b,"Папка…",pick_dir).pack(side="left",padx=d.px(5))
        field(4,"Подпись",detail)
        field(5,"Ключевые слова",aliases)
        field(6,"Аргументы JSON",args)
        tk.Checkbutton(ed,text="Запрашивать параметры при запуске (EXE)",variable=prompt_args,bg=BG,fg=FG,
                       activebackground=BG,activeforeground=FG,selectcolor=RAISED,font=d.ft(10),
                       highlightthickness=0).grid(row=7,column=1,sticky="w",pady=(d.px(4),0))
        tk.Checkbutton(ed,text="Закрепить на главной",variable=pinned,bg=BG,fg=FG,
                       activebackground=BG,activeforeground=FG,selectcolor=RAISED,font=d.ft(10),
                       highlightthickness=0).grid(row=8,column=1,sticky="w",pady=d.px(8))
        d.label(ed, "open — файл/папка/ярлык · url — сайт\ncommand — EXE/BAT/PS1 · task — существующая задача\nsystem — встроенная страница Windows (через поиск sys:)\nauto — поиск названия ярлыка; аргументы: [\"-x\", \"значение\"]\nПараметр — отдельная строка в JSON: [\"{файл}\"]", DIM, 9,
                justify="left", wraplength=d.px(470)).grid(row=9,column=0,columnspan=2,sticky="w",pady=d.px(5))

        def save():
            try:
                record = Item.from_dict({"id":item.id if item else new_id(), "name":name.get().strip(),
                         "kind":kind.get(),"target":target.get().strip(),"detail":detail.get().strip(),
                         "aliases":aliases.get().strip(),"args":json.loads(args.get()),"pinned":pinned.get(),"prompt_args":prompt_args.get()})
                if record.kind == "command":
                    command_extension(record.target, record.args)
            except (ValueError, TypeError) as exc:
                messagebox.showerror("Проверь поля",str(exc),parent=ed)
                return
            old = d.config.items[:]
            if item:
                d.config.items = [record if a.id==item.id else a for a in old]
            else:
                d.config.items.append(record)
            if not d.save():
                d.config.items = old
                messagebox.showerror("DESK.", "Не удалось сохранить конфигурацию.", parent=ed)
                return
            self.refresh()
            ed.destroy()

        bottom = tk.Frame(ed,bg=BG)
        bottom.grid(row=10,column=0,columnspan=2,sticky="ew",pady=(d.px(10),0))
        d.button(bottom,"Отмена",ed.destroy).pack(side="left")
        d.button(bottom,"Сохранить",save,primary=True).pack(side="right")
        title.focus_set()
