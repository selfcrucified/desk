"""Saved, explicit workspace window rules. No live handles or title history on disk."""
from __future__ import annotations

from dataclasses import dataclass
import ntpath
import time

MAX_WINDOW_RULES=4
WAIT_SECONDS=20


def exe_key(path):
    return ntpath.normcase(ntpath.normpath(path)) if path else ""


def validate_text(text, limit, required=True):
    return (isinstance(text,str) and (bool(text.strip()) or not required) and len(text)<=limit
            and not any(ord(c)<32 or ord(c)==127 for c in text))


@dataclass(frozen=True)
class WindowRule:
    step_id: str
    exe: str
    class_name: str
    title_hint: str = ""
    reuse: bool = False

    @classmethod
    def from_dict(cls,raw):
        if not isinstance(raw,dict):
            raise ValueError("Некорректная привязка окна.")
        step,exe,klass=raw.get("step_id"),raw.get("exe"),raw.get("class_name")
        hint=raw.get("title_hint","")
        reuse=raw.get("reuse",False)
        if not validate_text(step,256):
            raise ValueError("Некорректное действие привязки.")
        if not validate_text(exe,32767) or not ntpath.isabs(exe) or not ntpath.splitdrive(exe)[0] or not exe.lower().endswith(".exe"):
            raise ValueError("Нужен полный путь к исполняемому файлу окна.")
        if not validate_text(klass,255) or not validate_text(hint,200,False) or type(reuse) is not bool:
            raise ValueError("Некорректный класс, фрагмент заголовка или режим повторного запуска.")
        return cls(step,exe,klass,hint.strip(),reuse)

    @property
    def key(self):
        return exe_key(self.exe),self.class_name.casefold(),self.title_hint.casefold()

    def matches(self,window):
        return (window.resizable and bool(window.exe) and exe_key(window.exe)==exe_key(self.exe)
                and window.class_name.casefold()==self.class_name.casefold()
                and self.title_hint.casefold() in window.title.casefold())


def validate_rules(raw,steps):
    if not isinstance(raw,(list,tuple)) or len(raw) not in (0,2,3,4):
        raise ValueError("Рабочее пространство должно содержать 2–4 привязки окон либо ни одной.")
    rules=[WindowRule.from_dict(r) for r in raw]
    ids=[r.step_id for r in rules]
    if len(set(ids))!=len(ids) or not set(ids).issubset(steps):
        raise ValueError("Каждая привязка должна ссылаться на отдельное действие сценария.")
    if len({r.key for r in rules})!=len(rules):
        raise ValueError("Одинаковые привязки: укажи разные фрагменты заголовков.")
    order={step:i for i,step in enumerate(steps)}
    return tuple(sorted(rules,key=lambda r:order[r.step_id]))


def select_reused(rules,windows):
    """Reuse is opt-in. Ambiguity prevents all launches rather than guessing."""
    reused={}
    for rule in rules:
        if not rule.reuse:
            continue
        candidates=[w for w in windows if rule.matches(w)]
        if len(candidates)>1:
            raise ValueError(f"Несколько окон для {ntpath.basename(rule.exe)}. Уточни фрагмент заголовка.")
        if candidates:
            reused[rule.step_id]=candidates[0]
    if len({w.hwnd for w in reused.values()})!=len(reused):
        raise ValueError("Один и тот же экземпляр окна подходит нескольким действиям.")
    return reused


def match_layout(rules,windows,reused=None):
    """Return unique, distinct refs in layout order; no positional guessing."""
    chosen=[]
    problems=[]
    reused=reused or {}
    for rule in rules:
        candidates=[w for w in windows if rule.matches(w)]
        if rule.step_id in reused:
            # Reuse the exact window identified before launch, not another matching instance.
            previous=reused[rule.step_id]
            candidates=[w for w in candidates if (w.hwnd,w.pid,w.tid)==(previous.hwnd,previous.pid,previous.tid)]
        if len(candidates)==1:
            chosen.append(candidates[0])
        else:
            description=ntpath.basename(rule.exe)+(f" · {rule.title_hint}" if rule.title_hint else "")
            problems.append(f"{description}: "+("окно не найдено" if not candidates else f"неоднозначно ({len(candidates)} окон)"))
    if problems:
        return None,"\n".join(problems)
    if len({w.hwnd for w in chosen})!=len(chosen):
        return None,"Одно окно подходит нескольким привязкам. Уточни фрагменты заголовков."
    return tuple(chosen),""


def wait_for_windows(rules,scan,cancel,*,reused=None,timeout=WAIT_SECONDS,interval=.35,settle=1.5,clock=time.monotonic):
    """Wait for an unambiguous layout, with minimum settle time and two matching snapshots."""
    start=clock()
    last=None
    problem="Окна не найдены."
    while not cancel.is_set():
        windows,error=match_layout(rules,scan(),reused)
        now=clock()
        if windows:
            signature=tuple((w.hwnd,w.pid,w.tid,exe_key(w.exe),w.class_name) for w in windows)
            if signature==last and now-start>=settle:
                return windows,""
            last=signature
            problem="Окна не успели стабилизироваться."
        else:
            last=None
            problem=error
        if now-start>=timeout:
            return None,problem
        if cancel.wait(min(interval,max(0,timeout-(now-start)))):
            break
    return None,""


def layout_preview(rules, names=None):
    if not rules:
        return ""
    positions={2:("Слева","Справа"),3:("Слева","Справа сверху","Справа снизу"),
               4:("Слева сверху","Справа сверху","Слева снизу","Справа снизу")}
    names=names or {}
    lines=["Рабочее пространство · монитор первого найденного окна"]
    for zone,rule in zip(positions[len(rules)],rules):
        line=f"{zone}: {names.get(rule.step_id, rule.step_id)}\n  {rule.exe}\n  Класс: {rule.class_name}"
        if rule.title_hint:
            line+=f" · Заголовок содержит: {rule.title_hint}"
        line+="\n  "+("Переиспользовать уникальное открытое окно; действие и его аргументы не выполняются повторно" if rule.reuse else "Выполнить действие, затем найти уникальное окно")
        lines.append(line)
    lines.append(f"Ожидание до {WAIT_SECONDS} с после запуска; без однозначного сопоставления окна не перемещаются.")
    return "\n\n".join(lines)
