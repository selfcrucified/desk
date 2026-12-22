"""Small Windows integrations; native message loop stays off the Tk thread."""
from __future__ import annotations
import ctypes as C
from ctypes import wintypes as W
import os
import threading
import time
from .personalization import HOTKEYS, DEFAULT_HOTKEY, HotkeyBinding

IS_WINDOWS = os.name == "nt"
# Stable Win32 identifiers keep single-instance protection across old and new builds.
CLASS_NAME = "Desk" + "Black" + "IceLauncher_01"
WM_OPEN_DESK = 0x8002
WM_TRAY = 0x8001
WM_CHANGE_HOTKEY = 0x8003

if IS_WINDOWS:
    user = C.WinDLL("user32", use_last_error=True)
    kernel = C.WinDLL("kernel32", use_last_error=True)
    shell = C.WinDLL("shell32", use_last_error=True)
    gdi = C.WinDLL("gdi32", use_last_error=True)
    PTR = C.c_ssize_t
    PROC = C.WINFUNCTYPE(PTR, W.HWND, W.UINT, W.WPARAM, W.LPARAM)

    class WndClass(C.Structure):
        _fields_ = [("style", W.UINT), ("lpfnWndProc", PROC), ("cbClsExtra", C.c_int),
                    ("cbWndExtra", C.c_int), ("hInstance", W.HINSTANCE), ("hIcon", W.HICON),
                    ("hCursor", W.HANDLE), ("hbrBackground", W.HBRUSH),
                    ("lpszMenuName", W.LPCWSTR), ("lpszClassName", W.LPCWSTR)]

    class Guid(C.Structure):
        _fields_ = [("data1", W.DWORD), ("data2", W.WORD), ("data3", W.WORD), ("data4", C.c_ubyte * 8)]

    class NotifyIcon(C.Structure):
        _fields_ = [("cbSize", W.DWORD), ("hWnd", W.HWND), ("uID", W.UINT),
                    ("uFlags", W.UINT), ("uCallbackMessage", W.UINT), ("hIcon", W.HICON),
                    ("szTip", C.c_wchar * 128), ("dwState", W.DWORD), ("dwStateMask", W.DWORD),
                    ("szInfo", C.c_wchar * 256), ("uVersion", W.UINT),
                    ("szInfoTitle", C.c_wchar * 64), ("dwInfoFlags", W.DWORD),
                    ("guidItem", Guid), ("hBalloonIcon", W.HICON)]

    class Memory(C.Structure):
        _fields_ = [("dwLength", W.DWORD), ("dwMemoryLoad", W.DWORD)] + [
            ("ull" + s, C.c_ulonglong) for s in ("TotalPhys", "AvailPhys", "TotalPageFile",
                "AvailPageFile", "TotalVirtual", "AvailVirtual", "AvailExtendedVirtual")]

    def sig(dll, name, restype, *args):
        f = getattr(dll, name)
        f.restype, f.argtypes = restype, args
        return f

    module = sig(kernel, "GetModuleHandleW", W.HMODULE, W.LPCWSTR)
    register = sig(user, "RegisterClassW", W.ATOM, C.POINTER(WndClass))
    create = sig(user, "CreateWindowExW", W.HWND, W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD,
                 C.c_int, C.c_int, C.c_int, C.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID)
    defproc = sig(user, "DefWindowProcW", PTR, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
    getmsg = sig(user, "GetMessageW", W.BOOL, C.POINTER(W.MSG), W.HWND, W.UINT, W.UINT)
    dispatchmsg = sig(user, "DispatchMessageW", PTR, C.POINTER(W.MSG))
    translate = sig(user, "TranslateMessage", W.BOOL, C.POINTER(W.MSG))
    post = sig(user, "PostMessageW", W.BOOL, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
    find = sig(user, "FindWindowW", W.HWND, W.LPCWSTR, W.LPCWSTR)
    icon_notify = sig(shell, "Shell_NotifyIconW", W.BOOL, W.DWORD, C.POINTER(NotifyIcon))
    loadimage = sig(user, "LoadImageW", W.HANDLE, W.HINSTANCE, W.LPCWSTR, W.UINT, C.c_int, C.c_int, W.UINT)
    register_hotkey = sig(user, "RegisterHotKey", W.BOOL, W.HWND, C.c_int, W.UINT, W.UINT)
    unregister_hotkey = sig(user, "UnregisterHotKey", W.BOOL, W.HWND, C.c_int)
    popup = sig(user, "CreatePopupMenu", W.HMENU)
    append = sig(user, "AppendMenuW", W.BOOL, W.HMENU, W.UINT, C.c_size_t, W.LPCWSTR)
    track = sig(user, "TrackPopupMenu", W.UINT, W.HMENU, W.UINT, C.c_int, C.c_int, C.c_int, W.HWND, W.LPVOID)
    destroy_menu = sig(user, "DestroyMenu", W.BOOL, W.HMENU)
    get_cursor = sig(user, "GetCursorPos", W.BOOL, C.POINTER(W.POINT))
    foreground = sig(user, "SetForegroundWindow", W.BOOL, W.HWND)
    destroy = sig(user, "DestroyWindow", W.BOOL, W.HWND)
    quit_message = sig(user, "PostQuitMessage", None, C.c_int)
    destroy_icon = sig(user, "DestroyIcon", W.BOOL, W.HICON)
    unregister = sig(user, "UnregisterClassW", W.BOOL, W.LPCWSTR, W.HINSTANCE)
    reg_msg = sig(user, "RegisterWindowMessageW", W.UINT, W.LPCWSTR)
    create_mutex = sig(kernel, "CreateMutexW", W.HANDLE, W.LPVOID, W.BOOL, W.LPCWSTR)
    close_handle = sig(kernel, "CloseHandle", W.BOOL, W.HANDLE)
    get_times = sig(kernel, "GetSystemTimes", W.BOOL, C.POINTER(W.FILETIME), C.POINTER(W.FILETIME), C.POINTER(W.FILETIME))
    memory_status = sig(kernel, "GlobalMemoryStatusEx", W.BOOL, C.POINTER(Memory))

def configure_dpi():
    if IS_WINDOWS:
        try:
            user.SetProcessDpiAwarenessContext(C.c_void_p(-4))
        except (AttributeError, OSError):
            pass

def install_font(path):
    if IS_WINDOWS:
        gdi.AddFontResourceExW.argtypes = (W.LPCWSTR, W.DWORD, W.LPVOID)
        gdi.AddFontResourceExW.restype = C.c_int
        return bool(gdi.AddFontResourceExW(str(path), 0x10, None))
    return False

def single_instance(activate_existing=True):
    """Return a live mutex handle in the first process; activate existing instance otherwise."""
    if not IS_WINDOWS:
        return True
    mutex = create_mutex(None, False, "Local\\DESK_" + "Black" + "Ice_0_1")
    if not mutex:
        raise OSError("Не удалось создать мьютекс DESK.")
    if C.get_last_error() == 183:
        if activate_existing:
            for _ in range(20):
                hwnd = find(CLASS_NAME, None)
                if hwnd:
                    post(hwnd, WM_OPEN_DESK, 0, 0)
                    break
                time.sleep(.1)
        close_handle(mutex)
        return None
    return mutex

class Tray:
    def __init__(self, events, icon, hotkey_preference=DEFAULT_HOTKEY):
        self.events = events
        self.icon = str(icon)
        self.hwnd = None
        self.ready = threading.Event()
        self.thread = None
        self.has_icon = False
        self.hotkey = None
        self.hotkey_key = None
        self.hotkey_preference = hotkey_preference

    def start(self):
        if not IS_WINDOWS:
            self.ready.set()
            return
        self.thread = threading.Thread(target=self._loop, name="desk-win32", daemon=True)
        self.thread.start()

    def request_hotkey(self, key, token):
        if not IS_WINDOWS or key not in HOTKEYS or not self.ready.is_set() or not self.hwnd:
            return False
        return bool(post(self.hwnd, WM_CHANGE_HOTKEY, list(HOTKEYS).index(key), token))

    def stop(self):
        if IS_WINDOWS and self.hwnd:
            post(self.hwnd, 0x0010, 0, 0)
        if self.thread and self.thread.is_alive():
            self.thread.join(1)

    def _loop(self):
        instance = module(None)
        icon = None
        registered = False
        created_msg = reg_msg("TaskbarCreated")
        binding = HotkeyBinding()
        def register_key(ident,mod,vk):
            return bool(register_hotkey(self.hwnd,ident,mod,vk))
        def unregister_key(ident):
            return bool(unregister_hotkey(self.hwnd,ident))
        def sync_hotkey():
            self.hotkey_key,self.hotkey=binding.key,binding.label

        def menu():
            m = popup()
            if not m:
                return
            try:
                append(m, 0, 1, "Открыть DESK.")
                append(m, 0, 2, "Настройки")
                append(m, 0x800, 0, None)
                append(m, 0, 3, "Выход")
                pt = W.POINT()
                get_cursor(C.byref(pt))
                foreground(self.hwnd)
                choice = track(m, 0x0102, pt.x, pt.y, 0, self.hwnd, None)
                if choice in (1, 2, 3):
                    self.events.put({1: "show", 2: "settings", 3: "exit"}[choice])
                post(self.hwnd, 0, 0, 0)
            finally:
                destroy_menu(m)

        def add_icon():
            if icon and self.hwnd:
                self.has_icon = bool(icon_notify(0, C.byref(nid)))
        
        @PROC
        def wndproc(hwnd, msg, wp, lp):
            if msg == WM_TRAY:
                if lp in (0x0202, 0x0203):  # left click / double-click
                    self.events.put("show")
                elif lp == 0x0205:
                    menu()
                return 0
            if msg == 0x0312:
                if binding.accepts(wp,lp):
                    self.events.put("toggle")
                return 0
            if msg == WM_CHANGE_HOTKEY:
                keys=list(HOTKEYS)
                if 0<=wp<len(keys):
                    key=keys[wp]
                    ok=binding.change(key,register_key,unregister_key)
                    sync_hotkey()
                    self.events.put(("hotkey-result",lp,ok,key))
                return 0
            if msg == WM_OPEN_DESK:
                self.events.put("show")
                return 0
            if msg == created_msg and msg:
                add_icon()
                return 0
            if msg == 0x0010:
                if self.has_icon:
                    icon_notify(2, C.byref(nid))
                    self.has_icon = False
                binding.close(unregister_key)
                destroy(hwnd)
                return 0
            if msg == 0x0002:
                quit_message(0)
                return 0
            return defproc(hwnd, msg, wp, lp)

        nid = NotifyIcon()
        try:
            wc = WndClass()
            wc.lpfnWndProc, wc.hInstance, wc.lpszClassName = wndproc, instance, CLASS_NAME
            registered = bool(register(C.byref(wc)))
            if not registered:
                raise C.WinError(C.get_last_error())
            self.hwnd = create(0, CLASS_NAME, "DESK.", 0, 0, 0, 0, 0, None, None, instance, None)
            if not self.hwnd:
                raise C.WinError(C.get_last_error())
            icon = loadimage(None, self.icon, 1, 32, 32, 0x0010)
            nid.cbSize, nid.hWnd, nid.uID = C.sizeof(nid), self.hwnd, 1
            nid.uFlags, nid.uCallbackMessage, nid.hIcon = 7, WM_TRAY, icon
            nid.szTip = "DESK. — открыть панель"
            add_icon()
            binding.startup(self.hotkey_preference,register_key,unregister_key)
            sync_hotkey()
            self.ready.set()
            self.events.put("tray-ready")
            msg = W.MSG()
            while getmsg(C.byref(msg), None, 0, 0) > 0:
                translate(C.byref(msg))
                dispatchmsg(C.byref(msg))
        except Exception as exc:
            self.events.put(("tray-error", str(exc)))
        finally:
            self.ready.set()
            if self.hwnd:
                if self.has_icon:
                    icon_notify(2, C.byref(nid))
                binding.close(unregister_key)
                # If the message loop failed without WM_DESTROY.
                destroy(self.hwnd)
            if icon:
                destroy_icon(icon)
            if registered:
                unregister(CLASS_NAME, instance)
            self.hwnd = None
            self.has_icon = False
            self.hotkey_key=self.hotkey=None

class Metrics:
    def __init__(self):
        self.last = None

    def read(self):
        if not IS_WINDOWS:
            return None, None
        idle, kernel_time, user_time = W.FILETIME(), W.FILETIME(), W.FILETIME()
        cpu = None
        if get_times(C.byref(idle), C.byref(kernel_time), C.byref(user_time)):
            def number(ft):
                return (ft.dwHighDateTime << 32) + ft.dwLowDateTime
            now = (number(idle), number(kernel_time) + number(user_time))
            if self.last:
                total, unused = now[1] - self.last[1], now[0] - self.last[0]
                if total > 0:
                    cpu = round(max(0, min(100, 100 * (1 - unused / total))))
            self.last = now
        mem = Memory()
        mem.dwLength = C.sizeof(mem)
        return cpu, mem.dwMemoryLoad if memory_status(C.byref(mem)) else None

