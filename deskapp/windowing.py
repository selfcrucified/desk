"""Explicit, non-destructive window switching and placement on Windows.

No process enumeration, screenshots, forced focus, window closing, or title history.
References: EnumWindows, DwmGetWindowAttribute, MonitorFromWindow, GetMonitorInfoW,
ShowWindowAsync, SetForegroundWindow and SetWindowPos in Microsoft Win32 documentation.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import ctypes as C
from ctypes import wintypes as W
import os
import time

IS_WINDOWS = os.name == "nt"
MAX_WINDOWS = 250
SHELL_CLASSES = frozenset({"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"})
ACTIONS = {"focus": "Переключиться", "left": "Левая половина", "right": "Правая половина",
           "center": "По центру", "maximize": "Развернуть", "restore": "Восстановить", "minimize": "Свернуть"}


@dataclass(frozen=True)
class Rect:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self):
        return self.right-self.left

    @property
    def height(self):
        return self.bottom-self.top

    def checked(self):
        if self.width <= 0 or self.height <= 0:
            raise ValueError("Недопустимая рабочая область.")
        return self


@dataclass(frozen=True)
class WindowInfo:
    hwnd: int
    pid: int
    tid: int
    title: str
    class_name: str
    resizable: bool = True
    minimized: bool = False
    maximized: bool = False
    exe: str = ""

    @property
    def id(self):
        return f"window:{self.hwnd:x}:{self.pid}:{self.tid}"

    @property
    def identity(self):
        # Recheck title, class, thread and process, not just a reusable HWND.
        return (self.hwnd, self.pid, self.tid, self.title, self.class_name)


@dataclass(frozen=True)
class Placement:
    window: WindowInfo
    rect: Rect


@dataclass(frozen=True)
class LayoutResult:
    requested: int
    total: int
    error: str = ""
    cancelled: bool = False

    @property
    def success(self):
        return not self.cancelled and not self.error and self.requested == self.total


def zones(area, count):
    """Split the usable monitor area exactly, including odd sizes/negative origins."""
    area.checked()
    if count not in (2, 3, 4) or area.width < 2 or area.height < 2:
        raise ValueError("Выбери от 2 до 4 окон.")
    l,t,r,b = area.left,area.top,area.right,area.bottom
    x,y = l+area.width//2, t+area.height//2
    if count == 2:
        return (Rect(l,t,x,b),Rect(x,t,r,b))
    if count == 3:
        return (Rect(l,t,x,b),Rect(x,t,r,y),Rect(x,y,r,b))
    return (Rect(l,t,x,y),Rect(x,t,r,y),Rect(l,y,x,b),Rect(x,y,r,b))


def snap_rect(area, action):
    area.checked()
    if action in ("left","right"):
        return zones(area,2)[int(action=="right")]
    if action == "center":
        w,h = max(1, area.width*3//4), max(1,area.height*3//4)
        l,t = area.left+(area.width-w)//2,area.top+(area.height-h)//2
        return Rect(l,t,l+w,t+h)
    raise ValueError("Неизвестная позиция окна.")


def build_layout(windows, area):
    if len({w.hwnd for w in windows}) != len(windows):
        raise ValueError("Окна не должны повторяться.")
    if any(not w.resizable for w in windows):
        raise ValueError("Не все выбранные окна поддерживают изменение размера.")
    return tuple(Placement(w,r) for w,r in zip(windows,zones(area,len(windows))))


def verified(window, inspect):
    current = inspect(window.hwnd)
    if current is None or current.identity != window.identity:
        raise RuntimeError("Окно изменилось или закрыто. Обнови список.")
    return current


def apply_layout(plan, inspect, move, cancel=None):
    """Preflight every reference before moving anything; report partial placement."""
    try:
        for step in plan:
            if cancel is not None and cancel.is_set():
                return LayoutResult(0,len(plan),cancelled=True)
            if not verified(step.window,inspect).resizable:
                raise RuntimeError("Окно больше не поддерживает изменение размера.")
            step.rect.checked()
    except Exception as exc:
        return LayoutResult(0,len(plan),str(exc))
    count=0
    for step in plan:
        if cancel is not None and cancel.is_set():
            return LayoutResult(count,len(plan),cancelled=True)
        try:
            current=verified(step.window,inspect)
            if not current.resizable:
                raise RuntimeError("Окно больше не поддерживает изменение размера.")
            move(current,step.rect)
        except Exception as exc:
            return LayoutResult(count,len(plan),f"{step.window.title}: {exc}")
        count+=1
    return LayoutResult(count,len(plan))


if IS_WINDOWS:
    from .win import user, kernel, sig, close_handle
    dwm=C.WinDLL("dwmapi.dll",use_last_error=True)
    ENUMPROC=C.WINFUNCTYPE(W.BOOL,W.HWND,W.LPARAM)
    enum_windows=sig(user,"EnumWindows",W.BOOL,ENUMPROC,W.LPARAM)
    visible=sig(user,"IsWindowVisible",W.BOOL,W.HWND)
    is_window=sig(user,"IsWindow",W.BOOL,W.HWND)
    pid_tid=sig(user,"GetWindowThreadProcessId",W.DWORD,W.HWND,C.POINTER(W.DWORD))
    get_title=sig(user,"GetWindowTextW",C.c_int,W.HWND,W.LPWSTR,C.c_int)
    get_class=sig(user,"GetClassNameW",C.c_int,W.HWND,W.LPWSTR,C.c_int)
    long_style=sig(user,"GetWindowLongW",W.LONG,W.HWND,C.c_int)
    get_owner=sig(user,"GetWindow",W.HWND,W.HWND,W.UINT)
    shell_window=sig(user,"GetShellWindow",W.HWND)
    is_iconic=sig(user,"IsIconic",W.BOOL,W.HWND)
    is_zoomed=sig(user,"IsZoomed",W.BOOL,W.HWND)
    get_foreground=sig(user,"GetForegroundWindow",W.HWND)
    set_foreground=sig(user,"SetForegroundWindow",W.BOOL,W.HWND)
    show_async=sig(user,"ShowWindowAsync",W.BOOL,W.HWND,C.c_int)
    monitor_from_window=sig(user,"MonitorFromWindow",W.HANDLE,W.HWND,W.DWORD)
    set_pos=sig(user,"SetWindowPos",W.BOOL,W.HWND,W.HWND,C.c_int,C.c_int,C.c_int,C.c_int,W.UINT)
    get_rect=sig(user,"GetWindowRect",W.BOOL,W.HWND,C.POINTER(W.RECT))
    get_dwm=sig(dwm,"DwmGetWindowAttribute",C.c_long,W.HWND,W.DWORD,W.LPVOID,W.DWORD)
    open_process=sig(kernel,"OpenProcess",W.HANDLE,W.DWORD,W.BOOL,W.DWORD)
    query_image=sig(kernel,"QueryFullProcessImageNameW",W.BOOL,W.HANDLE,W.DWORD,W.LPWSTR,C.POINTER(W.DWORD))

    class MonitorInfo(C.Structure):
        _fields_=[("size",W.DWORD),("monitor",W.RECT),("work",W.RECT),("flags",W.DWORD)]

    get_monitor=sig(user,"GetMonitorInfoW",W.BOOL,W.HANDLE,C.POINTER(MonitorInfo))


def inspect_window(hwnd):
    if not IS_WINDOWS or not hwnd or hwnd==shell_window() or not is_window(hwnd) or not visible(hwnd):
        return None
    pid=W.DWORD()
    tid=pid_tid(hwnd,C.byref(pid))
    if not tid or not pid.value or pid.value==os.getpid():
        return None
    exstyle=long_style(hwnd,-20)  # GWL_EXSTYLE
    if not exstyle & 0x40000 and (exstyle & 0x80 or get_owner(hwnd,4)):  # APPWINDOW / TOOLWINDOW / GW_OWNER
        return None
    cloaked=W.DWORD()
    if get_dwm(hwnd,14,C.byref(cloaked),C.sizeof(cloaked)) != 0 or cloaked.value:
        return None
    title=C.create_unicode_buffer(512); cls=C.create_unicode_buffer(256)
    if not get_title(hwnd,title,len(title)) or not get_class(hwnd,cls,len(cls)):
        return None
    clean=title.value.strip()
    if not clean or cls.value in SHELL_CLASSES:
        return None
    style=long_style(hwnd,-16)
    return WindowInfo(int(hwnd),pid.value,tid,clean,cls.value,bool(style & 0x40000),
                      bool(is_iconic(hwnd)),bool(is_zoomed(hwnd)))


def process_image(pid):
    """Read only the executable path of a visible candidate window; no elevation."""
    if not IS_WINDOWS:
        return ""
    handle=open_process(0x1000,False,pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        buffer=C.create_unicode_buffer(32768)
        size=W.DWORD(len(buffer))
        return buffer.value if query_image(handle,0,buffer,C.byref(size)) else ""
    finally:
        close_handle(handle)


def inspect_with_image(hwnd):
    window=inspect_window(hwnd)
    return replace(window,exe=process_image(window.pid)) if window else None


def list_windows(include_exe=False):
    if not IS_WINDOWS:
        return []
    found=[]
    images={}
    @ENUMPROC
    def collect(hwnd,_lp):
        try:
            item=inspect_window(hwnd)
            if item:
                if include_exe:
                    if item.pid not in images:
                        images[item.pid]=process_image(item.pid)
                    item=replace(item,exe=images[item.pid])
                found.append(item)
        except Exception:
            pass
        return len(found)<MAX_WINDOWS
    enum_windows(collect,0)
    return found


def monitor_workarea(window):
    if not IS_WINDOWS:
        raise OSError("Управление окнами доступно только на Windows.")
    verified(window,inspect_window)
    monitor=monitor_from_window(window.hwnd,2)  # nearest, uses restored area for minimized
    info=MonitorInfo()
    info.size=C.sizeof(info)
    if not monitor or not get_monitor(monitor,C.byref(info)):
        raise OSError("Не удалось определить рабочую область монитора.")
    return Rect(info.work.left,info.work.top,info.work.right,info.work.bottom).checked()


def window_bounds(window):
    if not IS_WINDOWS:
        raise OSError("Windows only.")
    verified(window,inspect_window)
    bounds=W.RECT()
    if not get_rect(window.hwnd,C.byref(bounds)):
        raise OSError("Не удалось прочитать положение окна.")
    return Rect(bounds.left,bounds.top,bounds.right,bounds.bottom)


def place_window(window,rect):
    """Send an asynchronous size/move request; respect window/app restrictions."""
    if not IS_WINDOWS:
        raise OSError("Управление окнами доступно только на Windows.")
    rect.checked()
    current=verified(window,inspect_window)
    if not current.resizable:
        raise RuntimeError("Это окно не поддерживает изменение размера.")
    if current.minimized or current.maximized:
        if not show_async(window.hwnd,9):
            raise OSError("Windows отклонила восстановление окна.")
        deadline=time.monotonic()+1.0
        while True:
            current=verified(window,inspect_window)
            if not current.minimized and not current.maximized:
                break
            if time.monotonic()>=deadline:
                raise RuntimeError("Окно не успело восстановиться.")
            time.sleep(.025)
    verified(window,inspect_window)
    flags=0x4000 | 0x0004 | 0x0010 | 0x0200  # async, no z-order, no activate, no owner z-order
    if not set_pos(window.hwnd,None,rect.left,rect.top,rect.width,rect.height,flags):
        raise OSError("Windows отклонила размещение окна.")


def perform(window,action):
    if action not in ACTIONS or not IS_WINDOWS:
        raise ValueError("Действие недоступно.")
    current=verified(window,inspect_window)
    if action in ("left","right","center"):
        place_window(current,snap_rect(monitor_workarea(current),action))
    elif action == "focus":
        if current.minimized:
            if not show_async(window.hwnd,9):
                raise OSError("Не удалось восстановить окно.")
            deadline=time.monotonic()+1.0
            while verified(window,inspect_window).minimized:
                if time.monotonic()>=deadline:
                    raise RuntimeError("Окно не успело восстановиться.")
                time.sleep(.025)
        verified(window,inspect_window)
        if not set_foreground(window.hwnd) and get_foreground()!=window.hwnd:
            raise RuntimeError("Windows не передала фокус. Выбери окно вручную или повтори попытку.")
    else:
        if not show_async(window.hwnd,{"minimize":6,"maximize":3,"restore":9}[action]):
            raise OSError("Windows отклонила действие.")
