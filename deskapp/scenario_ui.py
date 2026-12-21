"""Scenario editor and non-destructive launch confirmation."""
from __future__ import annotations

from dataclasses import asdict
import tkinter as tk
from tkinter import messagebox, ttk

from .scenarios import Scene, MAX_SCENES, MAX_STEPS, new_scene_id
from .search import norm
from .workspace_ui import WorkspaceEditor
from .theme import BG, SURFACE, RAISED, BORDER, FG, MUTED, DIM, RED, DEEP


def make_list(d, parent, width=30, height=8):
    return tk.Listbox(parent, bg=SURFACE, fg=FG, bd=0, highlightthickness=1,
                      highlightbackground=BORDER, selectbackground=DEEP, selectforeground=FG,
                      activestyle="none", exportselection=False, font=d.ft(11), width=width, height=height)


def confirm_plan(d, name, preview, *, single=False):
    result = False
    w = tk.Toplevel(d.root)
    w.title("DESK. · Запуск команды" if single else "DESK. · Запуск сценария")
    w.configure(bg=BG, padx=d.px(18), pady=d.px(14))
    w.geometry(f"{d.px(620)}x{d.px(460)}")
    w.transient(d.root)
    d.label(w, name, size=17, weight="bold", wraplength=d.px(580), justify="left").pack(anchor="w")
    d.label(w, "Будет запрошено следующее действие:" if single else "Будут последовательно запрошены следующие действия:", MUTED, 10).pack(anchor="w", pady=(0,d.px(8)))
    frame = tk.Frame(w, bg=SURFACE)
    frame.pack(fill="both", expand=True)
    text = tk.Text(frame, bg=SURFACE, fg=FG, relief="flat", font=d.ft(10), wrap="word", padx=d.px(8), pady=d.px(8))
    scroll = tk.Scrollbar(frame, command=text.yview)
    text.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    text.pack(side="left", fill="both", expand=True)
    text.insert("1.0", preview)
    text.configure(state="disabled")
    def approve():
        nonlocal result
        result = True
        w.destroy()
    row = tk.Frame(w, bg=BG)
    row.pack(fill="x", pady=(d.px(10),0))
    d.button(row, "Отмена", w.destroy).pack(side="left")
    approve_button = d.button(row, "Запустить", approve, primary=True)
    approve_button.pack(side="right")
    w.bind("<Escape>", lambda _e: w.destroy())
    w.grab_set()
    w.wait_window()
    return result


class ScenarioSettings:
    def __init__(self, d, parent):
        self.d = d
        self.window = w = tk.Toplevel(parent)
        w.title("DESK. · Сценарии")
        w.configure(bg=BG, padx=d.px(18), pady=d.px(14))
        w.transient(parent)
        w.geometry(f"{d.px(510)}x{d.px(400)}")
        d.label(w, "Сценарии", size=18, weight="bold").pack(anchor="w")
        d.label(w, "Наборы сохранённых действий. Запуск вручную через run:", MUTED, 10,
                wraplength=d.px(470), justify="left").pack(anchor="w", pady=(0,d.px(10)))
        self.listbox = make_list(d, w, height=9)
        self.listbox.pack(fill="both", expand=True)
        self.listbox.bind("<Double-Button-1>", lambda _e: self.edit())
        row = tk.Frame(w, bg=BG)
        row.pack(fill="x", pady=d.px(8))
        d.button(row, "+ Сценарий", self.add).pack(side="left")
        d.button(row, "Изменить", self.edit).pack(side="left", padx=d.px(5))
        d.button(row, "Копия", self.duplicate).pack(side="left", padx=(0,d.px(5)))
        d.button(row, "Удалить", self.remove).pack(side="left")
        d.button(row, "Готово", w.destroy, primary=True).pack(side="right")
        self.refresh()
        w.bind("<Escape>", lambda _e: w.destroy())
        w.grab_set()

    def refresh(self):
        self.listbox.delete(0, "end")
        for scene in self.d.config.scenes:
            self.listbox.insert("end", ("● " if scene.pinned else "   ") + scene.name + (f" · {len(scene.layout)} окна" if scene.layout else f" · {len(scene.steps)}"))
        self.d.render()

    def chosen(self):
        s = self.listbox.curselection()
        return self.d.config.scenes[s[0]] if s else None

    def add(self):
        if len(self.d.config.scenes) >= MAX_SCENES:
            messagebox.showwarning("DESK.", f"Лимит: {MAX_SCENES} сценариев.", parent=self.window)
            return
        SceneEditor(self, None)

    def edit(self):
        scene = self.chosen()
        if scene:
            SceneEditor(self, scene)

    def duplicate(self):
        scene = self.chosen()
        if not scene:
            return
        if len(self.d.config.scenes) >= MAX_SCENES:
            messagebox.showwarning("DESK.", f"Лимит: {MAX_SCENES} сценариев.", parent=self.window)
            return
        SceneEditor(self, None, template=scene)

    def remove(self):
        scene = self.chosen()
        if not scene or not messagebox.askyesno("Удалить сценарий?", scene.name + "\nПриложения и команды останутся.", parent=self.window):
            return
        config = self.d.config
        old = config.scenes[:], config.recent[:]
        config.scenes = [s for s in config.scenes if s.id != scene.id]
        config.recent = [i for i in config.recent if i != scene.id]
        if not self.d.save():
            config.scenes, config.recent = old
        self.refresh()


class SceneEditor:
    def __init__(self, manager, scene, template=None):
        self.manager, self.scene, self.d = manager, scene, manager.d
        d = self.d
        self.available = d.configured_catalog()
        self.by_id = {i.id:i for i in self.available}
        original = scene or template
        self.steps = list(original.steps) if original else []
        self.layout = original.layout if original else ()
        self.window = w = tk.Toplevel(manager.window)
        w.title("DESK. · Сценарий")
        w.configure(bg=BG, padx=d.px(18), pady=d.px(14))
        w.transient(manager.window)
        w.geometry(f"{d.px(720)}x{d.px(595)}")
        self.name = tk.StringVar(value=scene.name if scene else (template.name[:70]+" · копия" if template else ""))
        self.aliases = tk.StringVar(value=original.aliases if original else "")
        self.delay = tk.StringVar(value=str(original.delay_ms/1000) if original else "0.5")
        self.pinned = tk.BooleanVar(value=scene.pinned if scene else False)
        top = tk.Frame(w, bg=BG)
        top.pack(fill="x")
        top.columnconfigure(1, weight=1)
        for row, label, var in ((0,"Название",self.name),(1,"Ключевые слова",self.aliases)):
            d.label(top,label,MUTED,10).grid(row=row,column=0,sticky="w",pady=d.px(5),padx=(0,d.px(10)))
            field = tk.Entry(top, textvariable=var, bg=RAISED, fg=FG, insertbackground=RED, bd=0, font=d.ft(11),
                             highlightthickness=1, highlightbackground=BORDER, highlightcolor=RED)
            field.grid(row=row,column=1,sticky="ew",ipady=d.px(5))
            if row == 0:
                field.focus_set()
        lists = tk.Frame(w, bg=BG)
        lists.pack(fill="both", expand=True, pady=d.px(12))
        lists.columnconfigure(0,weight=1); lists.columnconfigure(1,weight=1); lists.rowconfigure(2,weight=1)
        d.label(lists,"Доступные действия",MUTED,10).grid(row=0,column=0,sticky="w")
        d.label(lists,"Порядок запуска",MUTED,10).grid(row=0,column=1,sticky="w",padx=(d.px(10),0))
        self.filter = tk.StringVar(master=w)
        source_search = tk.Entry(lists,textvariable=self.filter,bg=RAISED,fg=FG,insertbackground=RED,bd=0,
                                 font=d.ft(10),highlightthickness=1,highlightbackground=BORDER,highlightcolor=RED)
        source_search.grid(row=1,column=0,sticky="ew",pady=(d.px(4),0),ipady=d.px(3))
        d.label(lists,"Фильтр по названию / ключевым словам",DIM,9).grid(row=1,column=1,sticky="w",padx=(d.px(10),0))
        self.source = make_list(d, lists, width=26)
        self.source.grid(row=2,column=0,sticky="nsew",pady=d.px(6))
        self.filtered = []
        self.filter.trace_add("write",lambda *_:self.refresh_source())
        self.refresh_source()
        self.target = make_list(d, lists, width=26)
        self.target.grid(row=2,column=1,sticky="nsew",padx=(d.px(10),0),pady=d.px(6))
        self.source.bind("<Double-Button-1>",lambda _e:self.add_step())
        r1 = tk.Frame(lists,bg=BG); r1.grid(row=3,column=0,sticky="ew")
        d.button(r1,"Добавить →",self.add_step).pack(side="left")
        r2 = tk.Frame(lists,bg=BG); r2.grid(row=3,column=1,sticky="ew",padx=(d.px(10),0))
        d.button(r2,"Убрать",self.remove_step).pack(side="left")
        d.button(r2,"↑",lambda:self.move(-1)).pack(side="left",padx=d.px(4))
        d.button(r2,"↓",lambda:self.move(1)).pack(side="left")
        settings = tk.Frame(w,bg=BG); settings.pack(fill="x")
        d.label(settings,"Пауза между запусками, с",MUTED,10).pack(side="left")
        entry = tk.Entry(settings,textvariable=self.delay,width=5,bg=RAISED,fg=FG,insertbackground=RED,bd=0,font=d.ft(11))
        entry.pack(side="left",padx=d.px(8),ipady=d.px(4))
        tk.Checkbutton(settings,text="Закрепить на главной",variable=self.pinned,bg=BG,fg=FG,activebackground=BG,
                       activeforeground=FG,selectcolor=RAISED,font=d.ft(10),highlightthickness=0).pack(side="right")
        workspace_row=tk.Frame(w,bg=BG)
        workspace_row.pack(fill="x",pady=(d.px(9),0))
        d.button(workspace_row,"Рабочее пространство…",self.edit_workspace).pack(side="left")
        self.layout_label=d.label(workspace_row,"",MUTED,10)
        self.layout_label.pack(side="left",padx=d.px(8))
        self.refresh_layout_label()
        d.label(w,"Пауза не означает ожидание загрузки программы. Для пространства DESK ждёт окна после запуска.",DIM,9,
                wraplength=d.px(680),justify="left").pack(anchor="w",pady=d.px(9))
        bottom = tk.Frame(w,bg=BG); bottom.pack(fill="x")
        d.button(bottom,"Отмена",self.close).pack(side="left")
        d.button(bottom,"Сохранить",self.save,primary=True).pack(side="right")
        w.protocol("WM_DELETE_WINDOW",self.close)
        w.bind("<Escape>",lambda _e:self.close())
        w.grab_set()
        self.refresh()

    def refresh(self, selected=None):
        self.target.delete(0,"end")
        for pos, ident in enumerate(self.steps,1):
            item = self.by_id.get(ident)
            self.target.insert("end",f"{pos}. " + (item.name if item else "Недоступно: " + ident))
        if selected is not None and 0 <= selected < len(self.steps):
            self.target.selection_set(selected)
            self.target.see(selected)

    def refresh_layout_label(self):
        self.layout_label.configure(text=f"Привязок: {len(self.layout)}" if self.layout else "Без раскладки")

    def edit_workspace(self):
        if len(self.steps)<2:
            messagebox.showinfo("DESK.","Добавь хотя бы два действия в сценарий.",parent=self.window)
            return
        WorkspaceEditor(self)

    def refresh_source(self):
        query = norm(self.filter.get())
        self.filtered = [i for i in self.available if query in norm(i.name+" "+i.aliases+" "+i.detail)]
        self.source.delete(0, "end")
        for item in self.filtered:
            suffix = " · параметры" if item.prompt_args else ""
            self.source.insert("end", item.name + " · " + (item.detail or item.kind) + suffix)

    def add_step(self):
        selection = self.source.curselection()
        if not selection:
            return
        item = self.filtered[selection[0]]
        if item.id in self.steps:
            messagebox.showinfo("DESK.", "Действие уже в сценарии.", parent=self.window)
            return
        if len(self.steps) >= MAX_STEPS:
            messagebox.showwarning("DESK.", f"Лимит: {MAX_STEPS} действий.", parent=self.window)
            return
        self.steps.append(item.id)
        self.refresh(len(self.steps)-1)

    def remove_step(self):
        s = self.target.curselection()
        if s:
            removed=self.steps.pop(s[0])
            self.layout=tuple(r for r in self.layout if r.step_id!=removed)
            self.refresh_layout_label()
            self.refresh(min(s[0],len(self.steps)-1))

    def move(self, delta):
        s = self.target.curselection()
        if s and 0 <= s[0]+delta < len(self.steps):
            i,j = s[0],s[0]+delta
            self.steps[i],self.steps[j] = self.steps[j],self.steps[i]
            self.refresh(j)

    def close(self):
        self.window.destroy()
        if self.manager.window.winfo_exists():
            self.manager.window.grab_set()

    def save(self):
        try:
            if any(step not in self.by_id for step in self.steps):
                raise ValueError("Уберите недоступные действия.")
            seconds = float(self.delay.get().strip().replace(",","."))
            if not 0 <= seconds <= 5:
                raise ValueError("Пауза: от 0 до 5 секунд.")
            scene = Scene.from_dict({"id":self.scene.id if self.scene else new_scene_id(),"name":self.name.get(),
                                     "aliases":self.aliases.get(),"steps":self.steps,"delay_ms":round(seconds*1000),"pinned":self.pinned.get(),
                                     "layout":[asdict(r) for r in self.layout]})
        except (ValueError,TypeError,OverflowError) as exc:
            messagebox.showerror("Проверь сценарий",str(exc),parent=self.window)
            return
        cfg = self.d.config
        old = cfg.scenes[:]
        if self.scene:
            cfg.scenes = [scene if s.id == scene.id else s for s in old]
        else:
            cfg.scenes = [scene] + old
        if not self.d.save():
            cfg.scenes = old
            return
        self.manager.refresh()
        self.close()
