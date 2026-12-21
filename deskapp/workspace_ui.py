"""Explicit workspace bindings: pick a launch step and a visible example window."""
from __future__ import annotations

from dataclasses import asdict
import ntpath
import tkinter as tk
from tkinter import messagebox

from .theme import BG,SURFACE,RAISED,BORDER,FG,MUTED,DIM,RED,DEEP
from .windowing import list_windows
from .window_ui import window_label
from .workspaces import WindowRule, validate_rules


class WorkspaceEditor:
    def __init__(self,editor):
        self.editor=editor
        self.d=d=editor.d
        self.steps=tuple(editor.steps)
        self.rules={r.step_id:r for r in editor.layout if r.step_id in self.steps}
        self.windows=[]
        self.window=w=tk.Toplevel(editor.window)
        w.title("DESK. · Рабочее пространство")
        w.configure(bg=BG,padx=d.px(18),pady=d.px(14))
        w.transient(editor.window)
        w.geometry(f"{d.px(760)}x{d.px(560)}")
        d.label(w,"Привязки окон",size=17,weight="bold").pack(anchor="w")
        d.label(w,"Выбери действие слева и соответствующее открытое окно справа. Порядок задаётся в сценарии.",
                MUTED,10,wraplength=d.px(710),justify="left").pack(anchor="w",pady=(0,d.px(8)))
        lists=tk.Frame(w,bg=BG)
        lists.pack(fill="both",expand=True)
        for i in range(2):
            lists.grid_columnconfigure(i,weight=1,uniform="bindings")
        lists.grid_rowconfigure(1,weight=1)
        d.label(lists,"Действия сценария",MUTED,10).grid(row=0,column=0,sticky="w")
        d.label(lists,"Открытые изменяемые окна",MUTED,10).grid(row=0,column=1,sticky="w",padx=(d.px(8),0))
        def listbox(column):
            frame=tk.Frame(lists,bg=BG)
            frame.grid(row=1,column=column,sticky="nsew",padx=(d.px(8) if column else 0,0),pady=d.px(5))
            box=tk.Listbox(frame,bg=SURFACE,fg=FG,bd=0,highlightthickness=1,highlightbackground=BORDER,
                           selectbackground=DEEP,selectforeground=FG,activestyle="none",exportselection=False,font=d.ft(10),width=24)
            scroll=tk.Scrollbar(frame,command=box.yview)
            scroll.pack(side="right",fill="y");box.configure(yscrollcommand=scroll.set)
            box.pack(side="left",fill="both",expand=True)
            return box
        self.source=listbox(0);self.target=listbox(1)
        self.source.bind("<<ListboxSelect>>",lambda _e:self.show_rule())
        self.target.bind("<<ListboxSelect>>",lambda _e:self.show_window())
        row=tk.Frame(w,bg=BG);row.pack(fill="x",pady=d.px(5))
        d.button(row,"Привязать →",self.bind_window).pack(side="left")
        d.button(row,"Убрать привязку",self.remove).pack(side="left",padx=d.px(5))
        d.button(row,"Обновить окна",self.refresh_windows).pack(side="right")
        self.info=d.label(w,"",MUTED,9,wraplength=d.px(710),justify="left",anchor="w")
        self.info.pack(fill="x",pady=(0,d.px(4)))
        self.hint=tk.StringVar(master=w)
        self.reuse=tk.BooleanVar(master=w)
        options=tk.Frame(w,bg=BG);options.pack(fill="x")
        d.label(options,"Фрагмент заголовка (необязательно)",MUTED,10).pack(side="left",padx=(0,d.px(8)))
        entry=tk.Entry(options,bg=RAISED,fg=FG,insertbackground=RED,bd=0,highlightthickness=1,
                       highlightbackground=BORDER,highlightcolor=RED,textvariable=self.hint,font=d.ft(10))
        entry.pack(side="left",fill="x",expand=True,ipady=d.px(4))
        tk.Checkbutton(w,text="Не выполнять действие повторно, если подходящее окно уже открыто",
                       variable=self.reuse,bg=BG,fg=FG,activebackground=BG,activeforeground=FG,
                       selectcolor=RAISED,font=d.ft(10),highlightthickness=0).pack(anchor="w")
        d.label(w,"Изменения фрагмента и повтора применяются кнопкой «Привязать» (новое окно выбирать не обязательно).",
                DIM,9,wraplength=d.px(710),justify="left").pack(anchor="w")
        footer=tk.Frame(w,bg=BG);footer.pack(fill="x",pady=(d.px(8),0))
        d.button(footer,"Отмена",self.close).pack(side="left")
        self.count=d.label(footer,"",MUTED,10)
        self.count.pack(side="left",padx=d.px(8))
        d.button(footer,"Сохранить",self.save,primary=True).pack(side="right")
        w.protocol("WM_DELETE_WINDOW",self.close)
        w.bind("<Escape>",lambda _e:self.close())
        self.refresh_steps(0)
        self.refresh_windows()
        w.grab_set()

    def selected_step(self):
        choice=self.source.curselection()
        return self.steps[choice[0]] if choice else None

    def refresh_steps(self,index=0):
        self.source.delete(0,"end")
        for step in self.steps:
            item=self.editor.by_id.get(step)
            rule=self.rules.get(step)
            self.source.insert("end",("● " if rule else "○ ")+(item.name if item else step)+
                               (" · "+ntpath.basename(rule.exe) if rule else ""))
        self.count.configure(text=f"{len(self.rules)}/4 окон")
        if self.steps:
            self.source.selection_set(min(index,len(self.steps)-1))
            self.show_rule()

    def refresh_windows(self):
        self.windows=[w for w in list_windows(include_exe=True) if w.resizable and w.exe]
        self.target.delete(0,"end")
        for item in self.windows:
            self.target.insert("end",window_label(item)+" · "+ntpath.basename(item.exe))
        self.show_rule()

    def show_rule(self):
        rule=self.rules.get(self.selected_step())
        self.target.selection_clear(0,"end")
        self.hint.set(rule.title_hint if rule else "")
        self.reuse.set(rule.reuse if rule else False)
        self.info.configure(text=(f"Сохранено: {rule.exe} · {rule.class_name}" if rule else
                                  "Выбери открытое окно. Если его нет — открой приложение вручную."))

    def show_window(self):
        s=self.target.curselection()
        if s:
            window=self.windows[s[0]]
            self.info.configure(text=f"{window.exe} · {window.class_name}")

    def bind_window(self):
        step=self.selected_step()
        if step is None:
            return
        selected=self.target.curselection()
        old=self.rules.get(step)
        if selected:
            window=self.windows[selected[0]]
            exe,klass=window.exe,window.class_name
        elif old:
            exe,klass=old.exe,old.class_name
        else:
            messagebox.showinfo("DESK.","Выбери окно справа.",parent=self.window)
            return
        if not old and len(self.rules)>=4:
            messagebox.showwarning("DESK.","Не больше 4 привязок.",parent=self.window)
            return
        try:
            self.rules[step]=WindowRule.from_dict({"step_id":step,"exe":exe,"class_name":klass,
                                                   "title_hint":self.hint.get(),"reuse":self.reuse.get()})
        except ValueError as exc:
            messagebox.showerror("Проверь привязку",str(exc),parent=self.window)
            return
        self.refresh_steps(self.steps.index(step))

    def remove(self):
        step=self.selected_step()
        if step:
            self.rules.pop(step,None)
            self.refresh_steps(self.steps.index(step))

    def save(self):
        try:
            layout=validate_rules([asdict(r) for r in self.rules.values()],self.steps)
        except ValueError as exc:
            messagebox.showerror("Проверь пространство",str(exc),parent=self.window)
            return
        self.editor.layout=layout
        self.editor.refresh_layout_label()
        self.close()

    def close(self):
        self.window.destroy()
        if self.editor.window.winfo_exists():
            self.editor.window.grab_set()
