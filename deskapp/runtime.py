"""Frozen launcher process environment: never pass bundled DLL search paths to other apps."""
from contextlib import contextmanager
import ctypes
import os
import sys
import threading

_lock = threading.Lock()


@contextmanager
def external_process_environment():
    if os.name != "nt" or not getattr(sys, "frozen", False):
        yield
        return
    bundle = getattr(sys, "_MEIPASS", None)
    if not bundle:
        yield
        return
    # PyInstaller sets this process-wide Win32 search directory on startup.
    # Reset it during the external launch and restore it even if dispatch fails.
    with _lock:
        set_dir = ctypes.WinDLL("kernel32", use_last_error=True).SetDllDirectoryW
        set_dir.argtypes = (ctypes.c_wchar_p,)
        set_dir.restype = ctypes.c_int
        if not set_dir(None):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            yield
        finally:
            if not set_dir(str(bundle)):
                raise ctypes.WinError(ctypes.get_last_error())
