"""Notch-J core: behaviour shared by every notch.

CtrlRaise (name kept for history; the keys are now Alt) -
  hold LEFT Alt for 2+ seconds  -> every notch that is NOT pinned rises above all your apps, so you
                                   can reach it without minimising everything
  hold RIGHT Alt for 2+ seconds -> they go back behind your apps
They also drop back by themselves when you click anywhere that is not a notch, or after 30 seconds.
Pinned notches are already on top. Only the state of the Alt keys and mouse buttons is read;
nothing is recorded.
"""
import ctypes
import time
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]

class _PMC(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]


# ---- Esc across notches: first Esc folds every open notch, the next Esc sends them behind your apps.
# Notches are separate programs, so they share a few tiny marker files in the temp folder.
_ESC_DIR = None


def _esc_dir():
    global _ESC_DIR
    if _ESC_DIR is None:
        import os
        import tempfile
        _ESC_DIR = os.path.join(tempfile.gettempdir(), "notchj-esc")
        os.makedirs(_ESC_DIR, exist_ok=True)
    return _ESC_DIR


_marked = {}


def esc_mark(name, is_open):
    """Tell the other notches whether this one is open (writes only when it changes)."""
    import os
    if _marked.get(name) == bool(is_open):
        return
    _marked[name] = bool(is_open)
    path = os.path.join(_esc_dir(), name + ".open")
    try:
        if is_open:
            open(path, "w").close()
        elif os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


def esc_press(name, is_open):
    """One Esc press. Returns "fold" (this notch is open: close it), "drop" (nothing is open any more:
    sink the unpinned notches behind your apps) or None. The 0.35 s window stops notches that poll a
    moment later from mistaking the first Esc for a second one."""
    import os
    d = _esc_dir()
    stamp = os.path.join(d, "last-fold")
    now = time.time()
    if is_open:
        try:
            open(stamp, "w").close()
        except OSError:
            pass
        return "fold"
    try:
        others_open = any(f.endswith(".open") and f != name + ".open" for f in os.listdir(d))
        recent = now - os.path.getmtime(stamp) < 0.35
    except OSError:
        others_open, recent = False, False
    return None if (others_open or recent) else "drop"


def ram_bytes(pid=None):
    """Working-set memory of this notch's process (or of another Notch-J process by pid)."""
    try:
        psapi = ctypes.WinDLL("psapi")
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PMC), wintypes.DWORD]
        h = k32.GetCurrentProcess() if pid is None else k32.OpenProcess(0x1000 | 0x0010, False, pid)
        if not h:
            return 0
        try:
            pmc = _PMC()
            pmc.cb = ctypes.sizeof(_PMC)
            return pmc.WorkingSetSize if psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb) else 0
        finally:
            if pid is not None:
                k32.CloseHandle(h)
    except Exception:
        return 0


def fmt_ram(n):
    return "%.0f MB" % (n / 1048576.0) if n >= 10 * 1048576 else "%.1f MB" % (n / 1048576.0)


def add_ram_badge(bar, bg, fg="#6b7280"):
    """Small 'RAM 38 MB' label for a notch header (shows how much memory this notch uses).
    Pack it before the title so the title keeps the remaining space; refreshes itself every 5 s."""
    import tkinter as tk
    lbl = tk.Label(bar, text="RAM " + fmt_ram(ram_bytes()), bg=bg, fg=fg, padx=6, font=("Segoe UI", 8))
    lbl.pack(side="right", fill="y")

    def tick():
        try:
            lbl.configure(text="RAM " + fmt_ram(ram_bytes()))
            lbl.after(5000, tick)
        except Exception:
            pass
    lbl.after(5000, tick)
    return lbl


VK_LMENU, VK_RMENU, VK_LBUTTON, VK_RBUTTON = 0xA4, 0xA5, 0x01, 0x02
HOLD_SECONDS = 2.0
MAX_SECONDS = 30.0
NOTCH_CLASSES = ("TkTopLevel", "#32768")          # Tk windows (every notch) and their right-click menus


def _clicked_on_notch():
    pt = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    hwnd = user32.WindowFromPoint(pt)
    if not hwnd:
        return False
    root = user32.GetAncestor(hwnd, 2) or hwnd
    buf = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(root, buf, 64)
    return buf.value in NOTCH_CLASSES


class CtrlRaise:
    def __init__(self, is_pinned, on_change):
        self.is_pinned = is_pinned            # () -> bool: pinned notches are always on top already
        self.on_change = on_change            # (active: bool) -> None
        self.active = False
        self._since = {VK_LMENU: None, VK_RMENU: None}      # when each Alt key started being held
        self._fired = {VK_LMENU: False, VK_RMENU: False}
        self._t0 = 0.0
        self._btn_down = False

    def _held_long(self, vk, now):
        """True once, when `vk` has been held for HOLD_SECONDS."""
        if user32.GetAsyncKeyState(vk) & 0x8000:
            if self._since[vk] is None:
                self._since[vk] = now
            elif not self._fired[vk] and now - self._since[vk] >= HOLD_SECONDS:
                self._fired[vk] = True
                return True
        else:
            self._since[vk] = None
            self._fired[vk] = False
        return False

    def poll(self):
        """Call every ~40 ms."""
        now = time.monotonic()
        if self._held_long(VK_LMENU, now):
            self._activate(now)
        if self._held_long(VK_RMENU, now):
            self._deactivate()

        btn = bool(user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000 or user32.GetAsyncKeyState(VK_RBUTTON) & 0x8000)
        if self.active:
            if now - self._t0 > MAX_SECONDS:
                self._deactivate()
            elif btn and not self._btn_down and not _clicked_on_notch():
                self._deactivate()                # you clicked into another app: go back behind it
        self._btn_down = btn

    def _activate(self, now):
        if self.is_pinned():
            return
        self._t0 = now
        if not self.active:
            self.active = True
            self.on_change(True)

    def _deactivate(self):
        if self.active:
            self.active = False
            self.on_change(False)
