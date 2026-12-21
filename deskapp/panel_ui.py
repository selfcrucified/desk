"""Panel, favorite ordering and hotkey preferences."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk,messagebox

from .core import favorite_items
from .personalization import HOTKEYS,CARD_LIMITS,PanelPrefs
from .theme import BG,SURFACE,RAISED,BORDER,FG,MUTED,DIM,DEEP


class PanelSettings:
    def __init__(self,d,parent):
        self.d=d
        self.window=w=tk.Toplevel(parent)
        w.title("DESK. · Панель и клавиши")
        w.configure(bg=BG,padx=d.px(18),pady=d.px(14))
        w.transient(parent)
        w.geometry(f"{d.px(560)}x{d.px(475)}")
        self.waiting=False
        self.hotkey_touched=False
        self.items=favorite_items(d.config)
        self.order=[item.id for item in self.items]
        self.by_id={item.id:item for item in self.items}
        self.cards=tk.IntVar(master=w,value=d.config.panel.cards)
        self.recent=tk.BooleanVar(master=w,value=d.config.panel.recent)
        self.hotkey=tk.StringVar(master=w,value=HOTKEYS[d.config.panel.hotkey][0])
        d.label(w,"Панель и клавиши",size=17,weight="bold").pack(anchor="w")
        row=tk.Frame(w,bg=BG);row.pack(fill="x",pady=d.px(8))
        d.label(row,"Карточек на главной",MUTED,10).pack(side="left")
        style=ttk.Style(w)
        style.theme_use("clam")
        style.configure("Desk.TCombobox",fieldbackground=RAISED,background=RAISED,foreground=FG,
                        selectbackground=DEEP,selectforeground=FG,arrowcolor=FG)
        self.card_combo=ttk.Combobox(row,textvariable=self.cards,values=CARD_LIMITS,state="readonly",width=5,
                     style="Desk.TCombobox",font=d.ft(10))
        self.card_combo.pack(side="left",padx=d.px(8))
        self.recent_check=tk.Checkbutton(row,text="Недавние",variable=self.recent,bg=BG,fg=FG,activebackground=BG,
                       activeforeground=FG,selectcolor=RAISED,font=d.ft(10),highlightthickness=0)
        self.recent_check.pack(side="right")
        frame=tk.Frame(w,bg=BG);frame.pack(fill="both",expand=True)
        self.listbox=tk.Listbox(frame,bg=SURFACE,fg=FG,bd=0,highlightthickness=1,
                                highlightbackground=BORDER,selectbackground=DEEP,selectforeground=FG,
                                exportselection=False,font=d.ft(11),activestyle="none",height=7)
        scroll=tk.Scrollbar(frame,command=self.listbox.yview)
        scroll.pack(side="right",fill="y");self.listbox.configure(yscrollcommand=scroll.set)
        self.listbox.pack(side="left",fill="both",expand=True)
        reorder=tk.Frame(w,bg=BG);reorder.pack(fill="x",pady=d.px(5))
        d.button(reorder,"↑ Выше",lambda:self.move(-1)).pack(side="left")
        d.button(reorder,"↓ Ниже",lambda:self.move(1)).pack(side="left",padx=d.px(4))
        d.label(reorder,"Ctrl+P в поиске — закрепить",DIM,9).pack(side="right")
        hot=tk.Frame(w,bg=BG);hot.pack(fill="x",pady=(d.px(8),0))
        d.label(hot,"Глобальный вызов",MUTED,10).pack(side="left")
        self.key_combo=ttk.Combobox(hot,textvariable=self.hotkey,values=[v[0] for v in HOTKEYS.values()],state="readonly",width=23,
                     style="Desk.TCombobox",font=d.ft(10))
        self.key_combo.pack(side="right")
        self.key_combo.bind("<<ComboboxSelected>>",lambda _e:setattr(self,"hotkey_touched",True))
        self.actual=d.label(w,"Активно: "+(d.tray.hotkey or "трей"),DIM,9,justify="left")
        self.actual.pack(anchor="w",pady=(d.px(5),0))
        self.notice=d.label(w,"",MUTED,9,wraplength=d.px(515),justify="left",anchor="w")
        self.notice.pack(fill="x",pady=d.px(4))
        footer=tk.Frame(w,bg=BG);footer.pack(fill="x",pady=(d.px(5),0))
        self.cancel_button=d.button(footer,"Отмена",self.close)
        self.cancel_button.pack(side="left")
        self.save_button=d.button(footer,"Сохранить",self.save,primary=True)
        self.save_button.pack(side="right")
        self.cards.trace_add("write",lambda *_:self.refresh(self.selected()))
        w.protocol("WM_DELETE_WINDOW",self.close)
        w.bind("<Escape>",lambda _e:self.close())
        self.refresh()
        w.grab_set()

    def selected(self):
        value=self.listbox.curselection()
        return value[0] if value else 0

    def refresh(self,index=0):
        self.listbox.delete(0,"end")
        for i,ident in enumerate(self.order):
            prefix=f"Alt+{i+1}  " if i<self.cards.get() else "—  "
            self.listbox.insert("end",prefix+self.by_id[ident].name)
        if self.order:
            self.listbox.selection_set(min(index,len(self.order)-1))
            self.listbox.see(min(index,len(self.order)-1))

    def move(self,delta):
        if not self.order or self.waiting:
            return
        i=self.selected();j=i+delta
        if 0<=j<len(self.order):
            self.order[i],self.order[j]=self.order[j],self.order[i]
            self.refresh(j)

    def set_waiting(self,value):
        self.waiting=value
        state="disabled" if value else "normal"
        self.save_button.configure(state=state)
        self.cancel_button.configure(state=state)
        self.listbox.configure(state=state)
        self.recent_check.configure(state=state)
        self.card_combo.configure(state="disabled" if value else "readonly")
        self.key_combo.configure(state="disabled" if value else "readonly")

    def close(self):
        if not self.waiting:
            self.window.destroy()

    def save(self):
        if self.waiting:
            return
        d=self.d
        if d.loading_error:
            self.notice.configure(text="Сохранение заблокировано: повреждён config.json.")
            return
        key=next((k for k,v in HOTKEYS.items() if v[0]==self.hotkey.get()),None)
        try:
            prefs=PanelPrefs.from_dict({"order":self.order,"cards":self.cards.get(),"recent":self.recent.get(),"hotkey":key})
        except (ValueError,tk.TclError) as exc:
            self.notice.configure(text=str(exc))
            return
        old_key=d.tray.hotkey_key
        if key==old_key or (key==d.config.panel.hotkey and not self.hotkey_touched):
            self.commit(prefs,old_key,False)
            return
        self.set_waiting(True)
        self.notice.configure(text="Проверяю сочетание…")
        def done(ok):
            self.set_waiting(False)
            self.actual.configure(text="Активно: "+(d.tray.hotkey or "трей"))
            if not ok:
                self.notice.configure(text="Комбинация занята или недоступна. Старая клавиша сохранена.")
                return
            self.commit(prefs,old_key,True)
        if not d.request_hotkey(key,done):
            self.set_waiting(False)
            self.notice.configure(text="Трей пока недоступен. Повтори попытку.")

    def commit(self,prefs,old_key,changed):
        d=self.d
        old=d.config.panel
        d.config.panel=prefs
        if not d.save():
            d.config.panel=old
            self.notice.configure(text="Настройки не сохранены.")
            if changed and old_key:
                def rollback(ok):
                    self.set_waiting(False)
                    self.actual.configure(text="Активно: "+(d.tray.hotkey or "трей"))
                    if not ok:
                        self.notice.configure(text="Не сохранено; новая клавиша активна только до перезапуска.")
                self.set_waiting(True)
                if not d.request_hotkey(old_key,rollback):
                    self.set_waiting(False)
                    self.notice.configure(text="Не сохранено; новая клавиша активна только до перезапуска.")
            elif changed:
                self.notice.configure(text="Не сохранено; новая клавиша активна только до перезапуска.")
            return
        d.render()
        d.resize_to_content()
        self.window.destroy()
