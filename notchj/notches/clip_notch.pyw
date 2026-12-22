"""Clip Notch - a clipboard history that never forgets.

Keeps every text and image you copy in a local SQLite file (nothing is ever auto-deleted),
dedupes repeats, and lets you click any entry to copy it back + paste it, like Win+V.
Delete one entry with its X, or everything with the trash button (asks twice).

Docked at the top, between the Antigravity notch and the Chrome-profiles notch.
Pinned = above every app. Unpinned = behind apps. Both survive Win+D.

Lean: polls only the clipboard sequence number (twice a second), keeps images on disk,
loads thumbnails only for the rows on screen.
"""
import base64
import ctypes
import datetime as dt
import hashlib
import io
import json
import os
import socket
import sqlite3
import sys
import threading
import time
import tkinter as tk
from ctypes import wintypes

# Where this notch keeps its settings/data. The dashboard sets NOTCHJ_DATA; run standalone and
# it falls back to the script's own folder.
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))      # the shared core lives next to notches/
try:
    from core import CtrlRaise, add_ram_badge, ram_bytes, esc_mark, esc_press
except ImportError:                                 # standalone copy without the core module
    CtrlRaise = None
    def esc_mark(*a):
        pass

    def esc_press(*a):
        return "fold"

    def add_ram_badge(*a, **k):
        return None

    def ram_bytes():
        return 0
DATA = os.path.join(os.environ["NOTCHJ_DATA"], "clip") if os.environ.get("NOTCHJ_DATA") else HERE
os.makedirs(DATA, exist_ok=True)
DB_PATH = os.path.join(DATA, "history.db")
CFG = os.path.join(DATA, "config.json")

BG = "#14161c"
BAR = "#1c1f27"
ROW = "#1f232d"
ROW_HOVER = "#2a3040"
ROW_SEL = "#33415c"
TRACK = "#262b36"
FG = "#e6e9f0"
DIM = "#7d869a"
GOLD = "#ffc857"
RED = "#e5606b"
GREEN = "#5fcf8a"

W_COLLAPSED = 150
W_EXPANDED = 300
HEADER_H = 30
BODY_H = 460
PAGE = 40
MAX_TEXT = 5_000_000        # characters; anything bigger is skipped
THUMB = (104, 60)


# ---------------------------------------------------------------- config
def load_cfg():
    d = {"expanded": False, "pin_top": True, "paused": False, "stay_open": False}
    try:
        with open(CFG, "r", encoding="utf-8-sig") as f:
            d.update(json.load(f))
    except Exception:
        pass
    return d


def save_cfg(cfg):
    try:
        with open(CFG, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except Exception:
        pass


# ---------------------------------------------------------------- storage
class Store:
    def __init__(self):
        self.db = sqlite3.connect(DB_PATH, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA journal_size_limit=1048576")
        try:                                        # give back space left by deleted copies
            free = self.db.execute("PRAGMA freelist_count").fetchone()[0]
            if free > 64:
                self.db.execute("VACUUM")
        except Exception:
            pass
        self.checkpoint()
        self.db.execute("""CREATE TABLE IF NOT EXISTS items(
            id INTEGER PRIMARY KEY, kind TEXT NOT NULL, text TEXT, image BLOB, thumb BLOB,
            w INTEGER, h INTEGER, hash TEXT UNIQUE NOT NULL, ts REAL NOT NULL)""")
        self.db.execute("CREATE INDEX IF NOT EXISTS ix_ts ON items(ts DESC)")
        # Lists (VIP + your own). Saved entries are full COPIES, so deleting from the normal
        # history or clearing it never touches them.
        self.db.execute("""CREATE TABLE IF NOT EXISTS lists(
            id INTEGER PRIMARY KEY, name TEXT NOT NULL, pos INTEGER NOT NULL)""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS saved(
            id INTEGER PRIMARY KEY, list_id INTEGER NOT NULL, kind TEXT NOT NULL, text TEXT,
            image BLOB, thumb BLOB, w INTEGER, h INTEGER, hash TEXT NOT NULL, ts REAL NOT NULL,
            UNIQUE(list_id, hash))""")
        self.db.execute("INSERT OR IGNORE INTO lists(id,name,pos) VALUES(1,'VIP',0)")
        self.db.commit()

    # ---- lists
    def lists(self):
        return self.db.execute("SELECT id,name FROM lists ORDER BY pos,id").fetchall()

    def new_list(self, name):
        pos = self.db.execute("SELECT COALESCE(MAX(pos),0)+1 FROM lists").fetchone()[0]
        cur = self.db.execute("INSERT INTO lists(name,pos) VALUES(?,?)", (name, pos))
        self.db.commit()
        return cur.lastrowid

    def rename_list(self, lid, name):
        self.db.execute("UPDATE lists SET name=? WHERE id=?", (name, lid))
        self.db.commit()

    def delete_list(self, lid):
        if lid == 1:
            return
        self.db.execute("DELETE FROM saved WHERE list_id=?", (lid,))
        self.db.execute("DELETE FROM lists WHERE id=?", (lid,))
        self.db.commit()

    def list_count(self, lid):
        return self.db.execute("SELECT COUNT(*) FROM saved WHERE list_id=?", (lid,)).fetchone()[0]

    def save_to(self, item_id, lid):
        """Copy a normal-history entry into a list (no-op if it is already there)."""
        self.db.execute("""INSERT OR IGNORE INTO saved(list_id,kind,text,image,thumb,w,h,hash,ts)
                           SELECT ?,kind,text,image,thumb,w,h,hash,? FROM items WHERE id=?""",
                        (lid, time.time(), item_id))
        self.db.commit()

    def copy_saved(self, saved_id, lid):
        self.db.execute("""INSERT OR IGNORE INTO saved(list_id,kind,text,image,thumb,w,h,hash,ts)
                           SELECT ?,kind,text,image,thumb,w,h,hash,ts FROM saved WHERE id=?""",
                        (lid, saved_id))
        self.db.commit()

    def unsave(self, saved_id):
        self.db.execute("DELETE FROM saved WHERE id=?", (saved_id,))
        self.db.commit()

    def in_lists(self, item_id, src=None):
        """Ids of the lists that already hold this entry (src: None = history row, else a saved row)."""
        table = "items" if src is None else "saved"
        return {r[0] for r in self.db.execute(
            "SELECT s.list_id FROM saved s JOIN %s i ON i.hash=s.hash WHERE i.id=?" % table,
            (item_id,))}

    def add_text(self, text):
        h = hashlib.sha1(text.encode("utf-8", "surrogatepass")).hexdigest()
        self.db.execute("""INSERT INTO items(kind,text,hash,ts) VALUES('text',?,?,?)
                           ON CONFLICT(hash) DO UPDATE SET ts=excluded.ts""", (text, h, time.time()))
        self.db.commit()

    def add_image(self, digest, png, thumb, w, h):
        self.db.execute("""INSERT INTO items(kind,image,thumb,w,h,hash,ts) VALUES('image',?,?,?,?,?,?)
                           ON CONFLICT(hash) DO UPDATE SET ts=excluded.ts""",
                        (png, thumb, w, h, digest, time.time()))
        self.db.commit()

    def list(self, query, limit, lid=None, offset=0):
        table = "items" if lid is None else "saved"
        sql = "SELECT id,kind,substr(text,1,400),thumb,w,h,ts FROM " + table
        conds, args = [], []
        if lid is not None:
            conds.append("list_id=?")
            args.append(lid)
        if query:
            conds.append("kind='text' AND text LIKE ? ESCAPE '\\'")
            q = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            args.append("%" + q + "%")
        if conds:
            sql += " WHERE " + " AND ".join(conds)
        sql += " ORDER BY ts DESC LIMIT ? OFFSET ?"
        args.append(limit + 1)                      # +1 tells us whether there is more
        args.append(offset)
        return self.db.execute(sql, args).fetchall()

    def get(self, item_id, lid=None):
        table = "items" if lid is None else "saved"
        return self.db.execute("SELECT kind,text,image FROM %s WHERE id=?" % table,
                               (item_id,)).fetchone()

    def checkpoint(self):
        """Fold the write-ahead log back into the main file and shrink it (otherwise it stays big)."""
        try:
            self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except Exception:
            pass

    def delete(self, item_id):
        self.db.execute("DELETE FROM items WHERE id=?", (item_id,))
        self.db.commit()
        self.checkpoint()
        if self.db.execute("PRAGMA freelist_count").fetchone()[0] > 256:
            self.db.execute("VACUUM")
            self.checkpoint()

    def snapshot(self, name):
        """Copy the whole database to a side file (SQLite backup API, streams page by page)."""
        try:
            dst = sqlite3.connect(os.path.join(DATA, name))
            with dst:
                self.db.backup(dst)
            dst.close()
        except Exception:
            pass

    def daily_backup(self):
        snap = os.path.join(DATA, "history.before-clear.db")      # clear-all safety copy: keep 24 h only
        try:
            if os.path.exists(snap) and time.time() - os.path.getmtime(snap) > 86400:
                os.remove(snap)
        except OSError:
            pass
        path = os.path.join(DATA, "history.backup.db")
        if not os.path.exists(path) or time.time() - os.path.getmtime(path) > 86400:
            if self.count() > 0:
                self.snapshot("history.backup.db")

    def clear(self):
        self.snapshot("history.before-clear.db")      # safety net for an accidental clear-all
        self.db.execute("DELETE FROM items")
        self.db.commit()
        self.db.execute("VACUUM")
        self.checkpoint()

    def count(self):
        return self.db.execute("SELECT COUNT(*) FROM items").fetchone()[0]


# ---------------------------------------------------------------- win32 clipboard
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
CF_UNICODETEXT, CF_DIB, GMEM_MOVEABLE = 13, 8, 0x0002

user32.OpenClipboard.argtypes = [wintypes.HWND]
user32.OpenClipboard.restype = wintypes.BOOL
user32.CloseClipboard.restype = wintypes.BOOL
user32.EmptyClipboard.restype = wintypes.BOOL
user32.GetClipboardData.argtypes = [wintypes.UINT]
user32.GetClipboardData.restype = ctypes.c_void_p
user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
user32.SetClipboardData.restype = ctypes.c_void_p
user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
user32.IsClipboardFormatAvailable.restype = wintypes.BOOL
user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
user32.RegisterClipboardFormatW.restype = wintypes.UINT
user32.GetClipboardSequenceNumber.restype = wintypes.DWORD
kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = ctypes.c_void_p
kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
kernel32.GlobalSize.argtypes = [ctypes.c_void_p]
kernel32.GlobalSize.restype = ctypes.c_size_t
kernel32.GlobalFree.argtypes = [ctypes.c_void_p]

user32.GetAncestor.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.IsWindow.argtypes = [wintypes.HWND]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
kernel32.GetCurrentThreadId.restype = wintypes.DWORD

_FMT = {}


def _fmt(name):
    if name not in _FMT:
        _FMT[name] = user32.RegisterClipboardFormatW(name)
    return _FMT[name]


def _read_global(fmt, as_text):
    h = user32.GetClipboardData(fmt)
    if not h:
        return None
    p = kernel32.GlobalLock(h)
    if not p:
        return None
    try:
        if as_text:
            return ctypes.wstring_at(p)
        return ctypes.string_at(p, kernel32.GlobalSize(h))
    finally:
        kernel32.GlobalUnlock(h)


def clipboard_excluded():
    """Password managers flag their copies so history tools skip them. We honour that."""
    if user32.IsClipboardFormatAvailable(_fmt("ExcludeClipboardContentFromMonitorProcessing")):
        return True
    f = _fmt("CanIncludeInClipboardHistory")
    if user32.IsClipboardFormatAvailable(f):
        raw = _read_global(f, False)
        if raw is not None and raw[:4] == b"\x00\x00\x00\x00":
            return True
    return False


def read_clipboard(hwnd):
    """-> ('text', str) | ('image', dib bytes) | ('skip', None) | ('busy', None)"""
    for _ in range(6):
        if user32.OpenClipboard(hwnd):
            break
        time.sleep(0.03)
    else:
        return "busy", None
    try:
        if clipboard_excluded():
            return "skip", None
        if user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
            t = _read_global(CF_UNICODETEXT, True)
            return ("text", t) if t and t.strip() else ("skip", None)
        if user32.IsClipboardFormatAvailable(CF_DIB):
            d = _read_global(CF_DIB, False)
            return ("image", d) if d else ("skip", None)
        return "skip", None
    finally:
        user32.CloseClipboard()


def _put(fmt, payload):
    h = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(payload))
    p = kernel32.GlobalLock(h)
    ctypes.memmove(p, payload, len(payload))
    kernel32.GlobalUnlock(h)
    if not user32.SetClipboardData(fmt, h):
        kernel32.GlobalFree(h)


def write_clipboard(hwnd, kind, text=None, png=None):
    for _ in range(6):
        if user32.OpenClipboard(hwnd):
            break
        time.sleep(0.03)
    else:
        return False
    try:
        user32.EmptyClipboard()
        if kind == "text":
            _put(CF_UNICODETEXT, (text + "\0").encode("utf-16-le"))
        else:
            from PIL import Image
            im = Image.open(io.BytesIO(png)).convert("RGB")
            buf = io.BytesIO()
            im.save(buf, "BMP")
            _put(CF_DIB, buf.getvalue()[14:])                 # DIB = BMP without file header
            _put(_fmt("PNG"), png)                            # lossless copy for apps that prefer PNG
        return True
    finally:
        user32.CloseClipboard()


def dib_to_png(dib):
    """-> (digest, png bytes, thumb png bytes, w, h)"""
    from PIL import Image
    digest = hashlib.sha1(dib).hexdigest()
    im = Image.open(io.BytesIO(dib))
    im.load()
    if im.mode == "RGBA" and im.getchannel("A").getextrema()[1] == 0:
        im = im.convert("RGB")                                # DIBs often carry an empty alpha
    w, h = im.size
    buf = io.BytesIO()
    im.save(buf, "PNG")
    th = im.copy()
    th.thumbnail(THUMB)
    tb = io.BytesIO()
    th.save(tb, "PNG")
    return digest, buf.getvalue(), tb.getvalue(), w, h


def send_paste():
    user32.keybd_event(0x11, 0, 0, 0)
    user32.keybd_event(0x56, 0, 0, 0)
    user32.keybd_event(0x56, 0, 2, 0)
    user32.keybd_event(0x11, 0, 2, 0)


# ---------------------------------------------------------------- win32 window
def make_persistent(root):
    hwnd = user32.GetAncestor(root.winfo_id(), 2)
    ex = user32.GetWindowLongW(hwnd, -20)
    ex = (ex | 0x80 | 0x08000000) & ~0x40000          # TOOLWINDOW | NOACTIVATE, no taskbar button
    user32.SetWindowLongW(hwnd, -20, ex)
    user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020)
    return hwnd


def force_foreground(hwnd):
    """SetForegroundWindow is refused when another app is busy grabbing focus; borrowing the
    foreground thread's input queue for a moment makes Windows accept it."""
    fg = user32.GetForegroundWindow()
    if not fg or fg == hwnd:
        user32.SetForegroundWindow(hwnd)
        return
    cur = kernel32.GetCurrentThreadId()
    tgt = user32.GetWindowThreadProcessId(fg, None)
    user32.AttachThreadInput(cur, tgt, True)
    try:
        user32.SetForegroundWindow(hwnd)
    finally:
        user32.AttachThreadInput(cur, tgt, False)


def set_noactivate(hwnd, on):
    ex = user32.GetWindowLongW(hwnd, -20)
    ex = (ex | 0x08000000) if on else (ex & ~0x08000000)
    user32.SetWindowLongW(hwnd, -20, ex)
    user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020)


user32.FindWindowExW.restype = wintypes.HWND
user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]


def set_topmost(hwnd, on):
    user32.SetWindowPos(hwnd, wintypes.HWND(-1 if on else -2), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)


def desktop_in_front():
    fg = user32.GetForegroundWindow()
    if not fg:
        return False
    buf = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(fg, buf, 64)
    return buf.value in ("Progman", "WorkerW")


# ---------------------------------------------------------------- Win+V takeover
# Windows reserves Win+V, so RegisterHotKey can't have it. A low-level keyboard hook can:
# it sees the key, swallows ONLY "Win+V" (nothing else, nothing is recorded or logged),
# and asks the widget to open. It runs in its own thread so a busy UI can't make Windows
# time the hook out. If this widget is not running, Windows' own Win+V works as usual.
MASK = 0xC11B                      # marks our own dummy key so the hook ignores it
COMBO_WAIT = 0.6                   # how long a Ctrl+digit is held back to see whether V follows
LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, ctypes.c_void_p, wintypes.DWORD]
user32.SetWindowsHookExW.restype = ctypes.c_void_p
user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.keybd_event.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, wintypes.DWORD, ctypes.c_size_t]
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = ctypes.c_void_p


class WinVHook:
    def __init__(self):
        self.pending = 0
        self.armed = False               # set by the app while the panel is open (digits 1-9 act as paste keys)
        self.max_n = 0                   # only digits up to the number of items on screen are taken
        self.digits = []                 # digits pressed while armed, handed to the app
        self.multi = []                  # Ctrl+N+V presses (N = how many copies to paste)
        self.has_items = False           # set by the app: nothing to paste -> Ctrl+digit is left alone
        self.combo = None                # (N, vk, time) of a Ctrl+digit we are holding back
        self._combo_v = False            # we took the V of a Ctrl+N+V, so take its key-up too
        self._held = set()
        self.installed = threading.Event()
        self.ok = False
        self._swallowed = False
        self._proc = HOOKPROC(self._callback)          # keep a reference alive
        threading.Thread(target=self._run, daemon=True).start()
        self.installed.wait(2)

    @staticmethod
    def _down(vk):
        return bool(user32.GetAsyncKeyState(vk) & 0x8000)

    @staticmethod
    def _tap(vk, up=False):
        user32.keybd_event(vk, 0, 2 if up else 0, MASK)

    def flush_combo(self):
        """No V followed: hand the Ctrl+digit back to the app (e.g. switching browser tabs)."""
        c, self.combo = self.combo, None
        if c:
            self._tap(c[1])
            self._tap(c[1], up=True)

    def expire_combo(self):
        c = self.combo
        if c and time.time() - c[2] > COMBO_WAIT:
            self.flush_combo()               # Ctrl is still held, so this arrives as Ctrl+digit

    def _combo_key(self, vk, num, down):
        """Ctrl+N+V handling. True = swallow this event."""
        if vk == 0x56:
            if down:
                if self._combo_v:                        # auto-repeat
                    return True
                if self.combo and self._down(0x11):
                    self.multi.append(self.combo[0])
                    self.combo = None
                    self._combo_v = True
                    return True
            elif self._combo_v:
                self._combo_v = False
                return True
        if num and down and vk not in self._held and self.has_items:
            if self._down(0x11) and not (self._down(0x12) or self._down(0x10)
                                         or self._down(0x5B) or self._down(0x5C)):
                self.flush_combo()                       # an earlier Ctrl+digit goes out first
                self.combo = (num, vk, time.time())
                self._held.add(vk)
                return True
        if not self.combo:
            return False
        if vk in (0x11, 0xA2, 0xA3):
            if down:                                     # Ctrl auto-repeat while waiting
                return False
            self.flush_combo()                           # Ctrl let go: digit first, then Ctrl up
            self._tap(vk, up=True)
            return True
        if down and vk != self.combo[1]:                 # some other key: keep the typing order
            self.flush_combo()
            self._tap(vk)
            return True
        return False

    def _callback(self, n_code, w_param, l_param):
        try:
            if n_code == 0:
                k = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                vk = k.vkCode
                num = vk - 0x30 if 0x31 <= vk <= 0x39 else (vk - 0x60 if 0x61 <= vk <= 0x69 else 0)
                if k.dwExtraInfo != MASK and self._combo_key(vk, num, w_param in (0x100, 0x104)):
                    return 1
                if num and k.dwExtraInfo != MASK:
                    if w_param in (0x100, 0x104):                       # key down
                        if vk in self._held:                            # auto-repeat of a taken key
                            return 1
                        plain = not (self._down(0x11) or self._down(0x12) or self._down(0x10)
                                     or self._down(0x5B) or self._down(0x5C))
                        if self.armed and plain and num <= self.max_n:
                            self._held.add(vk)
                            self.digits.append(num)
                            return 1
                    elif vk in self._held:                              # its key-up
                        self._held.discard(vk)
                        return 1
                if k.vkCode == 0x56 and k.dwExtraInfo != MASK:
                    is_down = w_param in (0x100, 0x104)
                    if is_down:
                        if self._swallowed:                 # key auto-repeat while held
                            return 1
                        win = self._down(0x5B) or self._down(0x5C)
                        other = self._down(0x10) or self._down(0x11) or self._down(0x12)
                        if win and not other:
                            self._swallowed = True
                            self.pending += 1
                            # stop the Start menu opening when Win is released
                            user32.keybd_event(0xE8, 0, 0, MASK)
                            user32.keybd_event(0xE8, 0, 2, MASK)
                            return 1
                    elif self._swallowed:
                        self._swallowed = False
                        return 1
        except Exception:
            pass
        return user32.CallNextHookEx(None, n_code, w_param, l_param)

    def _run(self):
        hook = user32.SetWindowsHookExW(13, self._proc, kernel32.GetModuleHandleW(None), 0)
        self.ok = bool(hook)
        self.installed.set()
        if not hook:
            return
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))


# notch colour by how many copies you are holding (it never deletes anything by itself)
TIERS = [(800, "#b388ff"), (600, "#e5606b"), (400, "#5fcf8a"), (200, "#ffc857")]


def tier_accent(count):
    for floor, color in TIERS:
        if count >= floor:
            return color
    return None                                     # under 200: normal look


def mix(a, b, t):
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(pa, pb))


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return ("%d %s" % (n, unit)) if unit == "B" else ("%.1f %s" % (n, unit))
        n /= 1024.0


def disk_bytes():
    total = 0
    for suffix in ("", "-wal"):
        try:
            total += os.path.getsize(DB_PATH + suffix)
        except OSError:
            pass
    return total


def fmt_time(ts):
    d = dt.datetime.fromtimestamp(ts)
    if d.date() == dt.date.today():
        return d.strftime("%H:%M")
    return d.strftime("%d %b %H:%M")


class Switch(tk.Canvas):
    """Small on/off switch that slides."""
    WD, HT = 34, 18

    def __init__(self, parent, bg, on, command):
        super().__init__(parent, width=self.WD, height=self.HT, bg=bg, highlightthickness=0,
                         cursor="hand2")
        self.goal = 1.0 if on else 0.0
        self.pos = self.goal
        self.command = command
        self.bind("<Button-1>", lambda e: self.command(self.goal < 0.5))
        self.draw()

    def set(self, on):
        self.goal = 1.0 if on else 0.0
        self.step()

    def step(self):
        d = self.goal - self.pos
        if abs(d) < 0.03:
            self.pos = self.goal
        else:
            self.pos += d * 0.35
            self.after(14, self.step)
        self.draw()

    def draw(self):
        self.delete("all")
        w, h = self.WD, self.HT
        t = self.pos
        col = "#%02x%02x%02x" % (round(0x3a + (0x5f - 0x3a) * t), round(0x41 + (0xcf - 0x41) * t),
                                 round(0x52 + (0x8a - 0x52) * t))
        self.create_oval(0, 0, h, h, fill=col, outline=col)
        self.create_oval(w - h, 0, w, h, fill=col, outline=col)
        self.create_rectangle(h / 2, 0, w - h / 2, h, fill=col, outline=col)
        x = 2 + (w - h) * t
        self.create_oval(x, 2, x + h - 4, h - 2, fill="#ffffff", outline="#ffffff")


# ---------------------------------------------------------------- app
class App:
    def __init__(self):
        self.cfg = load_cfg()
        self.store = Store()
        self.limit = PAGE
        self.photos = []
        self.last_seq = user32.GetClipboardSequenceNumber()
        self.prev_fg = None
        self.typing = False
        self.confirm_clear = False
        self._search_job = None
        self.hot_open = False       # opened by Win+V (closes again after you pick something)
        self.force_top = False
        self.count = self.store.count()
        self.store.daily_backup()

        r = self.root = tk.Tk()
        r.overrideredirect(True)
        r.configure(bg=BG)
        self.sw, self.sh = r.winfo_screenwidth(), r.winfo_screenheight()
        # centre of the gap between the Antigravity panel and the Chrome-profiles panel
        self.cx = ((self.sw // 2 + 163) + (self.sw - 270)) // 2

        self.row_ui = []
        self.sel = None
        self.tab = None             # None = normal history, otherwise a list id (1 = VIP)
        self.renaming = None        # list id whose tab is being renamed
        self.rename_var = tk.StringVar()
        self.accent = None
        self.bar_bg = BAR
        self.title_fg = FG
        self.loaded = 0
        self.has_more = False
        self._loading = False
        self.title_lbl = None
        self._esc_down = False
        r.bind("<Up>", lambda e: self.key_nav(-1))
        r.bind("<Down>", lambda e: self.key_nav(1))
        r.bind("<Left>", lambda e: self.key_tab(-1))
        r.bind("<Right>", lambda e: self.key_tab(1))
        r.bind("<Return>", self.key_enter)
        for n in range(1, 10):                          # Win+V open: 1..9 pastes that item
            r.bind(str(n), lambda e, k=n: self.key_number(k))
            r.bind("<KP_%d>" % n, lambda e, k=n: self.key_number(k))
        r.bind("<Delete>", self.key_delete)
        r.after(40, self.watch_esc)

        self.col = tk.Frame(r, bg=BG)
        self.col.pack(fill="both", expand=True)
        self.q = tk.StringVar()
        self.q.trace_add("write", lambda *a: self.on_query())

        self.build()
        self.root.update_idletasks()
        self.hwnd = make_persistent(self.root)
        self.raiser = CtrlRaise(lambda: self.cfg.get("pin_top", True), self.raise_changed) if CtrlRaise else None
        self.apply_layer()
        self.root.after(500, self.poll_clip)
        self.root.after(300, self.watch)
        self.hook = WinVHook()
        if self.hook.ok:
            self.root.after(60, self.poll_hotkey)
        else:
            self.log("Win+V hook could not be installed; Windows' own Win+V stays active")

    # ------------------------------------------------ layout
    def place(self):
        self.root.update_idletasks()
        exp = self.cfg["expanded"]
        w = W_EXPANDED if exp else W_COLLAPSED
        h = (HEADER_H + BODY_H) if exp else HEADER_H
        self.root.geometry("%dx%d+%d+0" % (w, h, self.cx - w // 2))

    def apply_layer(self):
        self._lifted = None
        set_topmost(self.hwnd, self.cfg.get("pin_top", True))
        self.place()

    def watch(self):
        try:
            if getattr(self, "_menu_open", False):
                pass                                    # a right-click menu is open: do not re-stack over it
            elif self.cfg["expanded"]:
                # an open panel (Win+V or clicked open) stays above everything until Esc / folded
                set_topmost(self.hwnd, True)
                self._lifted = True
            elif self.cfg.get("pin_top", True):
                self._lifted = None
            else:
                want = desktop_in_front() or self.force_top or bool(self.raiser and self.raiser.active)
                if want != self._lifted:
                    self._lifted = want
                    set_topmost(self.hwnd, want)
        except Exception:
            pass
        self.root.after(300, self.watch)

    # ------------------------------------------------ header + body
    def build(self):
        for w in self.col.winfo_children():
            w.destroy()
        exp = self.cfg["expanded"]
        self.accent = tier_accent(self.count)
        self.bar_bg = mix(BAR, self.accent, 0.30) if self.accent else BAR
        self.title_fg = self.accent or FG
        bar = tk.Frame(self.col, bg=self.bar_bg, height=HEADER_H)
        bar.pack(fill="x")
        bar.pack_propagate(False)

        if exp:
            if self.tab is None:                 # clear-all only ever touches the normal history
                self.btn(bar, "🗑", self.on_trash_click, fg=RED if self.confirm_clear else DIM,
                         text2="Sure?  " if self.confirm_clear else None)
            self.btn(bar, "⏸" if not self.cfg["paused"] else "⏺", self.toggle_pause,
                     fg=GOLD if self.cfg["paused"] else DIM)
            self.btn(bar, "📌" if self.cfg.get("pin_top", True) else "📍", self.toggle_pin)
            add_ram_badge(bar, self.bar_bg)
        self.title_lbl = None
        label = self.header_text(exp)
        title = tk.Label(bar, text=label, bg=self.bar_bg, fg=self.title_fg, cursor="hand2",
                         anchor="w" if exp else "center", font=("Segoe UI Semibold", 10))
        title.pack(side="left", fill="both", expand=True)
        self.title_lbl = title
        for w in (bar, title):
            w.bind("<Button-1>", lambda e: self.toggle_expand())

        if exp:
            self.build_body()
        self.place()

    def header_text(self, exp):
        if not exp:
            return "📋  Clipboard   %s" % ("⏸" if self.cfg["paused"] else "▾")
        if self.tab is None:
            return "  📋  Clipboard · %d   ▴" % self.count
        name = dict(self.store.lists()).get(self.tab, "List")
        return "  %s  %s · %d   ▴" % ("★" if self.tab == 1 else "📂", name[:14],
                                      self.store.list_count(self.tab))

    def flash(self, msg):
        """Show a short confirmation in the header, then put the normal text back."""
        if self.title_lbl is None:
            return
        try:
            self.title_lbl.configure(text="  " + msg, fg=GREEN)
            self.root.after(1200, self._unflash)
        except tk.TclError:
            pass

    def _unflash(self):
        try:
            if self.title_lbl is not None:
                self.title_lbl.configure(text=self.header_text(self.cfg["expanded"]), fg=self.title_fg)
        except tk.TclError:
            pass

    def btn(self, bar, text, cmd, fg=DIM, text2=None):
        b = tk.Label(bar, text=(text2 or "") + text, bg=self.bar_bg, fg=fg, cursor="hand2",
                     padx=6, font=("Segoe UI", 10))
        b.pack(side="right", fill="y")
        b.bind("<Button-1>", lambda e: cmd())
        if fg == DIM:
            b.bind("<Enter>", lambda e: b.configure(fg=FG))
            b.bind("<Leave>", lambda e: b.configure(fg=DIM))

    def build_body(self):
        body = tk.Frame(self.col, bg=BG)
        body.pack(fill="both", expand=True)
        self.build_tabs(body)

        sf = tk.Frame(body, bg=TRACK)
        sf.pack(fill="x", padx=8, pady=(8, 4))
        tk.Label(sf, text="🔍", bg=TRACK, fg=DIM, font=("Segoe UI", 9)).pack(side="left", padx=(6, 0))
        self.entry = tk.Entry(sf, textvariable=self.q, bg=TRACK, fg=FG, insertbackground=FG,
                              relief="flat", font=("Segoe UI", 10), highlightthickness=0)
        self.entry.pack(side="left", fill="x", expand=True, padx=6, pady=5)
        self.entry.bind("<Button-1>", lambda e: self.begin_typing())
        self.entry.bind("<Return>", lambda e: self.end_typing())

        keep = tk.Frame(sf, bg=TRACK)
        keep.pack(side="right", padx=(0, 6), before=self.entry)
        tk.Label(keep, text="Keep open", bg=TRACK, fg=DIM, font=("Segoe UI", 8)).pack(side="left", padx=(0, 5))
        Switch(keep, TRACK, self.cfg.get("stay_open", False), self.set_stay_open).pack(side="left")

        ram, disk = ram_bytes(), disk_bytes()
        foot = tk.Frame(body, bg=BG)
        foot.pack(side="bottom", fill="x")
        tk.Label(foot, text="%d copies  ·  %s saved on disk  ·  %s RAM"
                 % (self.count, human_size(disk), human_size(ram) if ram else "?"),
                 bg=BG, fg=self.accent or DIM, font=("Segoe UI", 8), anchor="w").pack(
                     fill="x", padx=12, pady=(3, 4))

        wrap = tk.Frame(body, bg=BG)
        wrap.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(wrap, bg=BG, highlightthickness=0)
        sb = tk.Scrollbar(wrap, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=lambda a, b: self.on_yscroll(sb, a, b))
        self.inner = tk.Frame(self.canvas, bg=BG)
        win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(
            scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfig(win, width=e.width))
        self.canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.canvas.bind_all("<MouseWheel>",
                             lambda e: self.canvas.yview_scroll(int(-e.delta / 120), "units"))
        self.render_list()
        if self.renaming is not None and self.rename_entry is not None:
            self.begin_typing(focus_entry=False)
            self.rename_entry.focus_force()
            self.rename_entry.select_range(0, "end")
            self.rename_entry.icursor("end")

    # ------------------------------------------------ tabs (Recent | VIP | your lists | +)
    rename_entry = None

    def build_tabs(self, body):
        self.rename_entry = None
        strip = tk.Frame(body, bg=BG)
        strip.pack(fill="x", padx=8, pady=(6, 0))
        plus = tk.Label(strip, text="＋", bg=BG, fg=DIM, cursor="hand2", padx=6,
                        font=("Segoe UI", 11))
        plus.pack(side="right")
        plus.bind("<Button-1>", lambda e: self.add_list())
        plus.bind("<Enter>", lambda e: plus.configure(fg=FG))
        plus.bind("<Leave>", lambda e: plus.configure(fg=DIM))

        cv = tk.Canvas(strip, height=26, bg=BG, highlightthickness=0, xscrollincrement=20)
        cv.pack(side="left", fill="x", expand=True)
        row = tk.Frame(cv, bg=BG)
        cv.create_window((0, 0), window=row, anchor="nw")
        row.bind("<Configure>", lambda e: cv.configure(scrollregion=(0, 0, e.width, 26)))

        def wheel(e):
            cv.xview_scroll(int(-e.delta / 120) * 2, "units")
            return "break"
        cv.bind("<MouseWheel>", wheel)

        active = None
        tabs = [(None, "Recent")] + [(i, ("★ " if i == 1 else "") + n) for i, n in self.store.lists()]
        for lid, name in tabs:
            if lid is not None and lid == self.renaming:
                self.rename_var.set(dict(self.store.lists()).get(lid, ""))
                ent = tk.Entry(row, textvariable=self.rename_var, width=11, bg=TRACK, fg=FG,
                               insertbackground=FG, relief="flat", font=("Segoe UI", 9),
                               highlightthickness=1, highlightbackground=GOLD,
                               highlightcolor=GOLD)
                ent.pack(side="left", padx=2, pady=2, ipady=2)
                ent.bind("<Return>", lambda e: (self.commit_rename(), "break")[1])
                ent.bind("<FocusOut>", lambda e: self.commit_rename())
                self.rename_entry = ent
                active = ent
                continue
            on = lid == self.tab
            shown = name if len(name) <= 11 else name[:10] + "…"
            t = tk.Label(row, text=shown, bg=TRACK if on else BG, fg=FG if on else DIM,
                         cursor="hand2", padx=8, pady=3, font=("Segoe UI", 9))
            t.pack(side="left", padx=1, pady=1)
            t.bind("<MouseWheel>", wheel)
            t.bind("<Button-1>", lambda e, i=lid: self.switch_tab(i))
            if lid is not None and lid != 1:
                t.bind("<Double-Button-1>", lambda e, i=lid: self.start_rename(i))
                t.bind("<Button-3>", lambda e, i=lid: self.tab_menu(e, i))
            if not on:
                t.bind("<Enter>", lambda e, w=t: w.configure(fg=FG))
                t.bind("<Leave>", lambda e, w=t: w.configure(fg=DIM))
            if on:
                active = t

        def reveal():
            try:
                total = max(1, row.winfo_reqwidth())
                vw = cv.winfo_width()
                x0 = active.winfo_x()
                x1 = x0 + active.winfo_reqwidth()
                left = cv.canvasx(0)
                if x0 < left:
                    cv.xview_moveto(x0 / total)
                elif x1 > left + vw:
                    cv.xview_moveto((x1 - vw) / total)
            except (tk.TclError, AttributeError):
                pass
        if active is not None:
            cv.after(60, reveal)

    def switch_tab(self, lid):
        was_renaming = self.renaming is not None
        if was_renaming:
            self.commit_rename(rebuild=False)
        if lid == self.tab and not was_renaming:
            return
        self.tab = lid
        self.confirm_clear = False
        self.limit = PAGE
        self.q.set("")
        self.build()

    def add_list(self):
        lid = self.store.new_list("New list")
        self.tab = lid
        self.renaming = lid
        self.limit = PAGE
        self.q.set("")
        self.build()

    def start_rename(self, lid):
        self.renaming = lid
        self.tab = lid
        self.build()

    def commit_rename(self, rebuild=True):
        lid = self.renaming
        if lid is None:
            return
        self.renaming = None
        name = self.rename_var.get().strip()[:30]
        if name:
            self.store.rename_list(lid, name)
        self.end_typing()
        if rebuild:
            self.build()

    def cancel_rename(self):
        if self.renaming is None:
            return
        self.renaming = None
        self.end_typing()
        self.build()

    def tab_menu(self, e, lid):
        m = self.make_menu()
        m.add_command(label="Rename", command=lambda: self.start_rename(lid))
        n = self.store.list_count(lid)
        m.add_command(label="Delete list and its %d saved item%s" % (n, "" if n == 1 else "s"),
                      foreground=RED, command=lambda: self.remove_list(lid))
        self.popup(m, e)

    def remove_list(self, lid):
        self.store.delete_list(lid)
        if self.tab == lid:
            self.tab = None
        self.build()

    def make_menu(self):
        return tk.Menu(self.root, tearoff=0, bg=BAR, fg=FG, activebackground=ROW_HOVER,
                       activeforeground=FG, bd=0, font=("Segoe UI", 9))

    def popup(self, m, e):
        """Right-click menu. The notch is topmost, so the menu (and its sub-menu) must be lifted above it
        or it opens hidden behind the notch."""
        self._menu_open = True
        self.root.after(15, self._lift_menus)
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            self._menu_open = False
            m.grab_release()

    def _lift_menus(self):
        if not getattr(self, "_menu_open", False):
            return
        try:
            h = None
            while True:
                h = user32.FindWindowExW(None, h, "#32768", None)      # every open menu / sub-menu
                if not h:
                    break
                if not (user32.GetWindowLongW(h, -20) & 0x8):          # lift only once, never keep re-stacking
                    user32.SetWindowPos(h, wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
        except Exception:
            pass
        self.root.after(60, self._lift_menus)

    # ------------------------------------------------ row context menu
    def row_menu(self, e, item_id):
        src = self.tab
        have = self.store.in_lists(item_id, src)
        names = self.store.lists()
        m = self.make_menu()
        if 1 in have and src != 1:
            m.add_command(label="★ Already in VIP", state="disabled")
        elif src != 1:
            m.add_command(label="★ Add to VIP", command=lambda: self.add_to(item_id, 1))
        others = [(i, n) for i, n in names if i != 1 and i != src]
        sub = self.make_menu()
        for i, n in others:
            sub.add_command(label=n + ("   ✓" if i in have else ""),
                            state="disabled" if i in have else "normal",
                            command=lambda i=i: self.add_to(item_id, i))
        if others:
            m.add_cascade(label="Add to list  ▸", menu=sub)
        else:
            m.add_command(label="Add to list  (make one with ＋)", state="disabled")
        m.add_separator()
        if src is None:
            m.add_command(label="Delete from history", foreground=RED,
                          command=lambda: self.delete_item(item_id))
        else:
            m.add_command(label="Remove from this list", foreground=RED,
                          command=lambda: self.delete_item(item_id))
        self.popup(m, e)

    def add_to(self, item_id, lid):
        if self.tab is None:
            self.store.save_to(item_id, lid)
        else:
            self.store.copy_saved(item_id, lid)
        name = dict(self.store.lists()).get(lid, "list")
        self.flash("Saved to %s" % name[:14])

    # ------------------------------------------------ list
    def render_list(self):
        for w in self.inner.winfo_children():
            w.destroy()
        self.photos = []
        self.row_ui = []
        self.sel = None
        rows = self.store.list(self.q.get().strip(), PAGE, self.tab)
        self.has_more = len(rows) > PAGE
        rows = rows[:PAGE]
        self.loaded = len(rows)
        if not rows:
            if self.q.get().strip():
                msg = "No matches."
            elif self.tab is None:
                msg = "Nothing copied yet.\nEverything you copy lands here and stays."
            else:
                msg = "Nothing saved here yet.\nRight-click any copy and choose\n“Add to VIP” or “Add to list”."
            tk.Label(self.inner, text=msg, bg=BG, fg=DIM, justify="left",
                     font=("Segoe UI", 9)).pack(anchor="w", padx=14, pady=12)
        for r in rows:
            self.row(*r)
        self.canvas.yview_moveto(0)
        if self.typing and self.row_ui:        # keyboard mode: first item preselected
            self.select(0, scroll=False)

    def load_more(self):
        """Append the next page. Called when you scroll near the bottom or arrow past the last row,
        so the whole history is reachable while only what you reach is ever drawn."""
        if self._loading or not self.has_more:
            return
        self._loading = True
        try:
            rows = self.store.list(self.q.get().strip(), PAGE, self.tab, offset=self.loaded)
            self.has_more = len(rows) > PAGE
            for r in rows[:PAGE]:
                self.row(*r)
            self.loaded += min(len(rows), PAGE)
            self.root.update_idletasks()
        finally:
            self._loading = False

    def on_yscroll(self, sb, first, last):
        sb.set(first, last)
        if self.has_more and float(last) > 0.9:
            self.root.after_idle(self.load_more)

    def row(self, item_id, kind, text, thumb, w, h, ts):
        row = tk.Frame(self.inner, bg=ROW, cursor="hand2")
        row.pack(fill="x", padx=8, pady=2)
        x = tk.Label(row, text="✕", bg=ROW, fg=DIM, cursor="hand2", font=("Segoe UI", 10), padx=6)
        x.pack(side="right", anchor="n", pady=4)
        x.bind("<Button-1>", lambda e, i=item_id: self.delete_item(i))
        x.bind("<Enter>", lambda e: x.configure(fg=RED))
        x.bind("<Leave>", lambda e: x.configure(fg=DIM))

        box = tk.Frame(row, bg=ROW)
        box.pack(side="left", fill="x", expand=True, padx=(8, 0), pady=5)
        parts = [row, box]
        pos = len(self.row_ui)
        badge = self.hot_open and pos < 9              # Win+V open: keys 1-9 paste the first nine
        if badge:
            num = tk.Label(row, text=str(pos + 1), bg=ROW, fg=GOLD, width=2, anchor="center",
                           font=("Segoe UI Semibold", 9))
            num.pack(side="left", before=box, padx=(6, 0))
            parts.append(num)
        if kind == "text":
            lines = text.strip().splitlines() or [text]
            prev = "\n".join(lines[:3]) + ("…" if len(lines) > 3 or len(text) >= 400 else "")
            lab = tk.Label(box, text=prev[:260], bg=ROW, fg=FG, anchor="w", justify="left",
                           wraplength=190 if badge else 215, font=("Segoe UI", 9))
            lab.pack(fill="x")
            parts.append(lab)
        else:
            try:
                ph = tk.PhotoImage(data=base64.b64encode(thumb).decode("ascii"))
                self.photos.append(ph)
                il = tk.Label(box, image=ph, bg=ROW)
                il.pack(anchor="w")
                parts.append(il)
            except tk.TclError:
                pass
            lab = tk.Label(box, text="Image  %d × %d" % (w, h), bg=ROW, fg=FG, anchor="w",
                           font=("Segoe UI", 9))
            lab.pack(fill="x")
            parts.append(lab)
        t = tk.Label(box, text=fmt_time(ts), bg=ROW, fg=DIM, anchor="w", font=("Segoe UI", 7))
        t.pack(fill="x")
        parts.append(t)

        def tint(c):
            for p in parts + [x]:
                try:
                    p.configure(bg=c)
                except tk.TclError:
                    pass

        idx = len(self.row_ui)
        self.row_ui.append((item_id, row, tint))
        for p in parts:
            p.bind("<Button-1>", lambda e, i=item_id: self.use_item(i))
            p.bind("<Button-3>", lambda e, i=item_id: self.row_menu(e, i))
            p.bind("<Enter>", lambda e: tint(ROW_HOVER))
            p.bind("<Leave>", lambda e, k=idx: tint(ROW_SEL if k == self.sel else ROW))

    # ------------------------------------------------ keyboard selection
    def select(self, k, scroll=True):
        if not self.row_ui:
            self.sel = None
            return
        k = max(0, min(k, len(self.row_ui) - 1))
        if self.sel is not None and self.sel < len(self.row_ui):
            try:
                self.row_ui[self.sel][2](ROW)
            except tk.TclError:
                pass
        self.sel = k
        self.row_ui[k][2](ROW_SEL)
        if scroll:
            self.root.update_idletasks()
            fr = self.row_ui[k][1]
            total = max(1, self.inner.winfo_height())
            top, bot = self.canvas.yview()
            y0, y1 = fr.winfo_y() / total, (fr.winfo_y() + fr.winfo_height()) / total
            if y0 < top:
                self.canvas.yview_moveto(y0)
            elif y1 > bot:
                self.canvas.yview_moveto(max(0.0, y1 - (bot - top)))

    def _in_entry(self):
        try:
            return isinstance(self.root.focus_get(), tk.Entry)
        except (KeyError, tk.TclError):
            return False

    def key_tab(self, delta):
        if not self.cfg["expanded"] or self.renaming or self._in_entry():
            return
        ids = [None] + [l[0] for l in self.store.lists()]
        k = ids.index(self.tab) if self.tab in ids else 0
        self.switch_tab(ids[(k + delta) % len(ids)])
        return "break"

    def key_delete(self, e=None):
        if self.renaming or self._in_entry() or not self.cfg["expanded"]:
            return
        if self.sel is not None and self.sel < len(self.row_ui):
            self.delete_item(self.row_ui[self.sel][0])
            return "break"

    def raise_changed(self, on):
        """Ctrl held 2 s (core): lift this notch above all apps, or hand it back to the normal layer."""
        if on:
            set_topmost(self.hwnd, True)
            self._lifted = True
        elif self.force_top or self.cfg["expanded"]:   # an open panel stays on top until you close it
            set_topmost(self.hwnd, True)
            self._lifted = True
        else:
            set_topmost(self.hwnd, False)
            user32.SetWindowPos(self.hwnd, wintypes.HWND(1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)  # HWND_BOTTOM
            self._lifted = False                    # back behind your apps

    def watch_esc(self):
        """Esc folds the open notch (reads only the Esc key state; nothing is recorded)."""
        try:
            if self.raiser:
                self.raiser.poll()
            ks = user32.GetAsyncKeyState(0x1B)
            down = bool(ks & 0x8000)
            esc_mark("clip", self.cfg["expanded"])
            if ((down and not self._esc_down) or (ks & 1)) and getattr(self, "_menu_open", False):
                user32.EndMenu()                        # Esc closes the right-click menu first, nothing else
            elif (down and not self._esc_down) or (ks & 1):
                act = esc_press("clip", self.cfg["expanded"])
                if act == "drop":
                    if not self.cfg.get("pin_top", True):          # second Esc: fall behind your apps
                        if self.raiser:
                            self.raiser.active = False
                        self.force_top = False
                        self.raise_changed(False)
                elif act != "fold":
                    pass
                elif self.renaming is not None:
                    self.cancel_rename()
                elif self._in_entry() and self.q.get():
                    self.q.set("")                      # first Esc just clears the search
                    self.root.focus_set()
                else:                                   # open panel stays until Esc, wherever the pointer is
                    if self.hot_open:
                        self.close_panel()
                    else:
                        self.toggle_expand()
            self._esc_down = down
        except Exception:
            pass
        self.root.after(40, self.watch_esc)

    def key_nav(self, delta):
        if not self.cfg["expanded"] or not self.row_ui or self.renaming is not None:
            return
        target = (self.sel if self.sel is not None else -1) + delta
        if self.has_more and target >= len(self.row_ui) - 3:
            self.load_more()
        self.select(target)
        if self.typing:
            self.root.focus_set()          # arrows leave the search box and drive the list
        return "break"

    def key_number(self, n):
        """Right after Win+V: press 1-9 to paste the 1st-9th item of the list you are looking at."""
        if not (self.hot_open and self.cfg["expanded"]) or self.renaming is not None or self._in_entry():
            return
        if n <= len(self.row_ui):
            self.use_item(self.row_ui[n - 1][0])
        return "break"

    def key_enter(self, e=None):
        if self.renaming is not None or (e is not None and isinstance(e.widget, tk.Entry)):
            return
        if self.cfg["expanded"] and self.sel is not None and self.sel < len(self.row_ui):
            self.use_item(self.row_ui[self.sel][0])
            return "break"


    # ------------------------------------------------ actions
    def log(self, msg):
        try:
            with open(os.path.join(DATA, "error.log"), "a", encoding="utf-8") as f:
                f.write(msg + "\n")
        except OSError:
            pass

    def poll_hotkey(self):
        # While the panel is open, digits 1-9 paste the numbered item wherever your focus is.
        try:
            self.hook.armed = bool(self.hot_open and self.cfg["expanded"] and self.renaming is None
                                   and not self._in_entry())
            self.hook.max_n = min(9, len(self.row_ui))
            self.hook.has_items = self.count > 0
            self.hook.expire_combo()
            while self.hook.multi:
                self.paste_first(self.hook.multi.pop(0))
            while self.hook.digits:
                self.key_number(self.hook.digits.pop(0))
        except Exception:
            pass
        if self.hook.pending:
            self.hook.pending = 0
            self.hotkey_toggle()
        self.root.after(60, self.poll_hotkey)

    def hotkey_toggle(self):
        """Win+V: open on top and expanded; press again (or pick something) to close."""
        if self.cfg["expanded"]:
            self.close_panel()
            return
        self.end_typing()
        self.renaming = None
        self.tab = None                         # Win+V always starts on the newest copies
        self.cfg["expanded"] = True
        self.hot_open = True
        self.force_top = True
        save_cfg(self.cfg)
        self.limit = PAGE
        self.q.set("")
        self.build()
        set_topmost(self.hwnd, True)
        self._lifted = True
        self.begin_typing(focus_entry=False)    # take keyboard focus so arrows/Enter work
        self.root.focus_force()
        if self.row_ui:
            self.select(0, scroll=False)

    def close_panel(self):
        self.renaming = None
        self.end_typing()
        self.hot_open = False
        self.force_top = False
        self.cfg["expanded"] = False
        save_cfg(self.cfg)
        self.q.set("")
        self.build()

    def use_item(self, item_id):
        """Copy the entry back to the clipboard and paste it into the app you were in."""
        self.end_typing()
        got = self.store.get(item_id, self.tab)
        if not got:
            return
        kind, text, png = got
        if write_clipboard(self.hwnd, kind, text=text, png=png):
            self.last_seq = user32.GetClipboardSequenceNumber()     # our own write is not news
            self.root.after(180, send_paste)
            if self.hot_open:
                if not self.cfg.get("stay_open"):
                    self.root.after(320, self.close_panel)

    def paste_first(self, n):
        """Ctrl+N+V: paste the first N copies, in the order they are numbered in the list.
        Texts go in as one block, one per line; images are pasted one after another."""
        in_panel = bool(self.hot_open and self.cfg["expanded"])
        tab = self.tab if in_panel else None
        chunks = []                                  # [kind, text, png]
        for row in self.store.list("", n, tab)[:n]:
            got = self.store.get(row[0], tab)
            if not got:
                continue
            kind, text, png = got
            if kind == "text" and chunks and chunks[-1][0] == "text":
                chunks[-1][1] += "\r\n" + text
            else:
                chunks.append([kind, text, png])
        if not chunks:
            return
        first = self.store.list("", 1, tab)[0][0]
        newest = self.store.get(first, tab)          # goes back on the clipboard afterwards
        self.end_typing()

        def put(c):
            ok = write_clipboard(self.hwnd, c[0], text=c[1], png=c[2])
            if ok:
                self.last_seq = user32.GetClipboardSequenceNumber()
            return ok

        def step(i):
            if i < len(chunks):
                if put(chunks[i]):
                    self.root.after(120, send_paste)
                self.root.after(450, lambda: step(i + 1))
                return
            put(newest)
            if in_panel and not self.cfg.get("stay_open"):
                self.close_panel()

        def wait_release(tries=0):                   # start once you let go of Ctrl
            if user32.GetAsyncKeyState(0x11) & 0x8000 and tries < 100:
                self.root.after(30, lambda: wait_release(tries + 1))
            else:
                step(0)

        wait_release()

    def set_stay_open(self, on):
        self.cfg["stay_open"] = bool(on)
        save_cfg(self.cfg)
        self._sync_switch()

    def _sync_switch(self):
        def walk(w):
            for c in w.winfo_children():
                if isinstance(c, Switch):
                    c.set(self.cfg.get("stay_open", False))
                walk(c)
        walk(self.col)

    def delete_item(self, item_id):
        if self.tab is None:
            self.store.delete(item_id)          # saved copies in VIP / lists are untouched
            self.count = self.store.count()
        else:
            self.store.unsave(item_id)
        self.build()

    def on_trash_click(self):
        if not self.confirm_clear:
            self.confirm_clear = True
            self.build()
            self.root.after(3000, self.cancel_confirm)
            return
        self.confirm_clear = False
        self.store.clear()
        self.count = 0
        self.limit = PAGE
        self.build()

    def cancel_confirm(self):
        if self.confirm_clear:
            self.confirm_clear = False
            self.build()

    def toggle_pause(self):
        self.cfg["paused"] = not self.cfg["paused"]
        save_cfg(self.cfg)
        if not self.cfg["paused"]:
            self.last_seq = user32.GetClipboardSequenceNumber()     # don't backfill what we skipped
        self.build()

    def toggle_pin(self):
        self.cfg["pin_top"] = not self.cfg.get("pin_top", True)
        save_cfg(self.cfg)
        self.build()
        self.apply_layer()

    def toggle_expand(self):
        self.renaming = None
        self.end_typing()
        self.hot_open = False
        self.force_top = False
        self.cfg["expanded"] = not self.cfg["expanded"]
        save_cfg(self.cfg)
        self.limit = PAGE
        self.q.set("")
        self.build()

    # ------------------------------------------------ search (needs keyboard focus)
    def begin_typing(self, focus_entry=True):
        if self.typing:
            return
        self.typing = True
        fg = user32.GetForegroundWindow()
        self.prev_fg = fg if fg and fg != self.hwnd else None
        set_noactivate(self.hwnd, False)
        force_foreground(self.hwnd)
        if focus_entry:
            self.entry.focus_force()

    def end_typing(self):
        if not self.typing:
            return
        self.typing = False
        set_noactivate(self.hwnd, True)
        if self.prev_fg and user32.IsWindow(self.prev_fg):
            user32.SetForegroundWindow(self.prev_fg)
        self.prev_fg = None
        try:
            self.root.focus_set()
        except tk.TclError:
            pass

    def on_query(self):
        if self._search_job:
            self.root.after_cancel(self._search_job)
        self._search_job = self.root.after(250, self.do_search)

    def do_search(self):
        self._search_job = None
        if self.cfg["expanded"]:
            self.limit = PAGE
            self.render_list()

    # ------------------------------------------------ clipboard watcher
    def poll_clip(self):
        try:
            seq = user32.GetClipboardSequenceNumber()
            if seq != self.last_seq:
                self.last_seq = seq
                if not self.cfg["paused"]:
                    self.capture()
        except Exception:
            pass
        self.root.after(500, self.poll_clip)

    def capture(self):
        kind, data = read_clipboard(self.hwnd)
        if kind == "busy":
            self.last_seq = 0                       # try again on the next tick
            return
        if kind == "text":
            if len(data) > MAX_TEXT:
                return
            self.store.add_text(data)
        elif kind == "image":
            try:
                digest, png, thumb, w, h = dib_to_png(data)
            except Exception:
                return
            finally:
                data = None
            self.store.add_image(digest, png, thumb, w, h)
            png = thumb = None
            import gc
            gc.collect()
        else:
            return
        self.count = self.store.count()
        self.limit = PAGE
        self.build()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    _lock = socket.socket()
    try:
        _lock.bind(("127.0.0.1", 49734))
        _lock.listen(1)     # lets the dashboard see (and stop) this notch
    except OSError:
        sys.exit(0)  # already running
    App().run()
