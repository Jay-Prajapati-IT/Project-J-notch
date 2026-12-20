"""Antigravity Project Launcher - a desktop widget for pinned + recent folders.

- Pinned folders: add as many as you want, drag the grip (:::) to reorder.
- Recent folders: read live from Antigravity's own history.
- Click a folder -> opens in Antigravity IDE.
- "_" collapses to a small pill, click the pill to expand.
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import tkinter as tk
from tkinter import filedialog
from urllib.parse import unquote, urlparse

APPDATA = os.environ.get("APPDATA", "")
LOCALAPPDATA = os.environ.get("LOCALAPPDATA", "")
DB = os.environ.get("NOTCHJ_ANTIGRAVITY_DB") or os.path.join(APPDATA, "Antigravity IDE", "User", "globalStorage", "state.vscdb")
IDE_DIR = os.path.join(LOCALAPPDATA, "Programs", "Antigravity IDE")
IDE_CMD = os.path.join(IDE_DIR, "bin", "antigravity-ide.cmd")
IDE_EXE = os.path.join(IDE_DIR, "Antigravity IDE.exe")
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
DATA = os.path.join(os.environ["NOTCHJ_DATA"], "project") if os.environ.get("NOTCHJ_DATA") else HERE
os.makedirs(DATA, exist_ok=True)
CFG = os.path.join(DATA, "config.json")

# palette
BG = "#14161c"
BAR = "#1c1f27"
ROW = "#1f232d"
ROW_HOVER = "#2a3040"
ROW_DROP = "#33405e"
FG = "#e6e9f0"
DIM = "#7d869a"
ACCENT = "#6ea8fe"
PIN = "#ffc857"
MISSING = "#a0525a"

MAX_RECENT = 40


# ---------------------------------------------------------------- data
def load_cfg():
    d = {"pinned": [], "x": 60, "y": 60, "w": 320, "h": 520,
         "collapsed": False, "topmost": False}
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


def uri_to_path(uri):
    p = unquote(urlparse(uri).path)
    if len(p) > 2 and p[0] == "/" and p[2] == ":":
        p = p[1:]
    p = os.path.normpath(p)
    if len(p) > 1 and p[1] == ":":
        p = p[0].upper() + p[1:]
    return p


def read_recent():
    """Recently opened folders from Antigravity, newest first."""
    tmp = None
    try:
        try:
            con = sqlite3.connect("file:%s?mode=ro" % DB.replace("\\", "/"), uri=True, timeout=1)
            row = con.execute("select value from ItemTable where key=?",
                              ("history.recentlyOpenedPathsList",)).fetchone()
        except Exception:
            tmp = os.path.join(tempfile.gettempdir(), "agy_launcher_state.db")
            shutil.copyfile(DB, tmp)
            con = sqlite3.connect(tmp)
            row = con.execute("select value from ItemTable where key=?",
                              ("history.recentlyOpenedPathsList",)).fetchone()
        con.close()
        if not row:
            return []
        out = []
        for e in json.loads(row[0]).get("entries", []):
            u = e.get("folderUri")
            if u and u.startswith("file:"):
                p = uri_to_path(u)
                if p not in out:
                    out.append(p)
        return out[:MAX_RECENT]
    except Exception:
        return []
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except Exception:
                pass


def open_in_ide(path):
    """Launch Antigravity directly (the .cmd wrapper breaks on paths with spaces)."""
    try:
        subprocess.Popen([IDE_EXE, path], cwd=IDE_DIR,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, creationflags=0x08000000)
    except Exception as e:
        try:
            with open(os.path.join(DATA, "error.log"), "a") as f:
                f.write("open failed: %r\n" % (e,))
        except Exception:
            pass


# ---------------------------------------------------------------- win32
import ctypes
from ctypes import wintypes

user32 = ctypes.windll.user32
user32.GetAncestor.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wintypes.UINT]


def make_persistent(root):
    """Tool window: no taskbar button, not touched by Win+D / minimise-all."""
    hwnd = user32.GetAncestor(root.winfo_id(), 2)  # GA_ROOT
    ex = user32.GetWindowLongW(hwnd, -20)
    ex = (ex | 0x80 | 0x08000000) & ~0x40000  # TOOLWINDOW | NOACTIVATE, not APPWINDOW
    user32.SetWindowLongW(hwnd, -20, ex)
    # keep position/size/z-order; FRAMECHANGED applies the new style
    user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020)
    return hwnd


user32.GetForegroundWindow.restype = wintypes.HWND


def set_topmost(hwnd, on):
    # HWND_TOPMOST (-1) / HWND_NOTOPMOST (-2); no move, size or activation
    user32.SetWindowPos(hwnd, wintypes.HWND(-1 if on else -2), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)


def desktop_in_front():
    """True while 'Show desktop' (Win+D) / the bare desktop is the foreground."""
    fg = user32.GetForegroundWindow()
    if not fg:
        return False
    buf = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(fg, buf, 64)
    return buf.value in ("Progman", "WorkerW")


# ---------------------------------------------------------------- app
class App:
    def __init__(self):
        self.cfg = load_cfg()
        self.recent = []
        self.drag = None

        r = self.root = tk.Tk()
        r.overrideredirect(True)
        r.configure(bg=BG)

        # title bar
        self.bar = tk.Frame(r, bg=BAR, height=34)
        self.bar.pack(fill="x", side="top")
        self.bar.pack_propagate(False)
        self.title = tk.Label(self.bar, text="  📁  Project Notch   ▴", bg=BAR, fg=FG,
                              font=("Segoe UI Semibold", 10), anchor="w")
        self.title.pack(side="left", fill="both", expand=True)
        for w in (self.bar, self.title):
            w.configure(cursor="hand2")
            w.bind("<Button-1>", lambda e: self.collapse())
        self.btn_pin = self._bar_btn("", self.toggle_pin)
        self.btn_add = self._bar_btn("＋", self.add_folder)
        self.ram_badge = add_ram_badge(self.bar, BAR)

        # body
        self.body = tk.Frame(r, bg=BG)
        self.canvas = tk.Canvas(self.body, bg=BG, highlightthickness=0)
        self.sb = tk.Scrollbar(self.body, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.sb.set)
        self.inner = tk.Frame(self.canvas, bg=BG)
        self.win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(
            scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfig(self.win, width=e.width))
        self.canvas.pack(side="left", fill="both", expand=True)
        self.sb.pack(side="right", fill="y")
        r.bind_all("<MouseWheel>", lambda e: self.canvas.yview_scroll(int(-e.delta / 120), "units"))

        # resize grip

        # collapsed pill
        self.pill = tk.Label(r, text="📁  Project Notch   ▾", bg=BAR, fg=FG, cursor="hand2",
                             font=("Segoe UI Semibold", 10))
        self.pill.bind("<Button-1>", lambda e: self.expand())

        self.apply_state()
        self.root.update_idletasks()
        self.hwnd = make_persistent(self.root)
        self.raiser = CtrlRaise(lambda: self.cfg.get("pin_top", True), self.raise_changed) if CtrlRaise else None
        self.apply_layer()
        self.refresh(force=True)
        self.root.after(4000, self.poll)
        self.root.after(300, self.watch_desktop)
        self._esc_down = False
        self.root.after(40, self.watch_esc)

    def raise_changed(self, on):
        """Ctrl held 2 s (core): lift this notch above all apps, or hand it back to the normal layer."""
        if on:
            set_topmost(self.hwnd, True)
            self._lifted = True
        else:
            set_topmost(self.hwnd, False)
            user32.SetWindowPos(self.hwnd, wintypes.HWND(1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)  # HWND_BOTTOM
            self._lifted = False                    # back behind your apps

    def esc_drop(self):
        """Second Esc: an unpinned notch falls behind your apps (like handing it back after Alt)."""
        if not self.cfg.get("pin_top", True):
            if self.raiser:
                self.raiser.active = False
            self.raise_changed(False)

    def watch_esc(self):
        """Esc folds an open notch while the pointer is over it (reads only the Esc key state)."""
        try:
            if self.raiser:
                self.raiser.poll()
            ks = user32.GetAsyncKeyState(0x1B)
            down = bool(ks & 0x8000)
            esc_mark("project", not self.cfg["collapsed"])
            if (down and not self._esc_down) or (ks & 1):
                act = esc_press("project", not self.cfg["collapsed"])
                if act == "fold":
                    self.collapse()
                elif act == "drop":
                    self.esc_drop()
            self._esc_down = down
        except Exception:
            pass
        self.root.after(40, self.watch_esc)

    # ------------------------------------------------ chrome
    def _bar_btn(self, text, cmd):
        b = tk.Label(self.bar, text=text, bg=BAR, fg=DIM, width=3, cursor="hand2",
                     font=("Segoe UI", 10))
        b.pack(side="right", fill="y")
        b.bind("<Enter>", lambda e: b.configure(fg=FG))
        b.bind("<Leave>", lambda e: b.configure(fg=DIM))
        b.bind("<Button-1>", lambda e: cmd())
        return b

    def apply_layer(self):
        top = self.cfg.get("pin_top", True)
        self._lifted = None
        set_topmost(self.hwnd, top)
        self.btn_pin.configure(text="📌" if top else "📍")
        self.apply_state()  # re-place after reparenting

    def toggle_pin(self):
        self.cfg["pin_top"] = not self.cfg.get("pin_top", True)
        save_cfg(self.cfg)
        self.apply_layer()

    def _place(self, w, h):
        sw = self.root.winfo_screenwidth()
        self.root.geometry("%dx%d+%d+0" % (w, h, (sw - w) // 2))

    def apply_state(self):
        c = self.cfg
        if c["collapsed"]:
            self.bar.pack_forget()
            self.body.pack_forget()
            self.pill.pack(fill="both", expand=True)
            self._place(170, 30)
        else:
            self.pill.pack_forget()
            self.bar.pack(fill="x", side="top")
            self.body.pack(fill="both", expand=True, side="top")
            self._place(c["w"], c["h"])

    def collapse(self):
        self.cfg["collapsed"] = True
        self.apply_state()
        save_cfg(self.cfg)

    def expand(self):
        self.cfg["collapsed"] = False
        self.apply_state()
        save_cfg(self.cfg)

    # ------------------------------------------------ actions
    def add_folder(self):
        # The dialog needs an owner that is above every app; otherwise clicking it sends it behind
        # your windows (the notch itself can be unpinned and sit at the bottom).
        owner = tk.Toplevel(self.root)
        owner.overrideredirect(True)
        owner.geometry("1x1+%d+%d" % (self.root.winfo_screenwidth() // 2, self.root.winfo_screenheight() // 2))
        owner.attributes("-topmost", True)
        owner.attributes("-alpha", 0.01)
        owner.update_idletasks()
        try:
            d = filedialog.askdirectory(title="Pin a folder", parent=owner)
        finally:
            owner.destroy()
        if d:
            self.pin(os.path.normpath(d))

    def pin(self, p):
        if p not in self.cfg["pinned"]:
            self.cfg["pinned"].append(p)
            save_cfg(self.cfg)
            self.render()

    def unpin(self, p):
        if p in self.cfg["pinned"]:
            self.cfg["pinned"].remove(p)
            save_cfg(self.cfg)
            self.render()

    def reveal(self, p):
        if os.path.exists(p):
            subprocess.Popen(["explorer", p])

    def watch_desktop(self):
        """Unpinned: sit behind apps, but rise above the desktop when Win+D shows it."""
        try:
            if self.cfg.get("pin_top", True):
                self._lifted = None
            else:
                want = desktop_in_front() or bool(self.raiser and self.raiser.active)
                if want != self._lifted:
                    self._lifted = want
                    set_topmost(self.hwnd, want)
        except Exception:
            pass
        self.root.after(300, self.watch_desktop)

    def poll(self):
        self.refresh()
        self.root.after(4000, self.poll)

    def refresh(self, force=False):
        new = read_recent()
        if force or new != self.recent:
            self.recent = new
            self.render()

    # ------------------------------------------------ rendering
    def render(self):
        for w in self.inner.winfo_children():
            w.destroy()
        self.rows = []
        self._section("PINNED  ·  drag ⠿ to reorder")
        if not self.cfg["pinned"]:
            tk.Label(self.inner, text="Nothing pinned. Click ☆ on a recent\nfolder or ＋ above.",
                     bg=BG, fg=DIM, justify="left", font=("Segoe UI", 9)).pack(
                anchor="w", padx=14, pady=4)
        for i, p in enumerate(self.cfg["pinned"]):
            self.rows.append(self._row(p, pinned=True, idx=i))
        self._section("RECENT")
        for p in self.recent:
            if p not in self.cfg["pinned"]:
                self._row(p, pinned=False)

    def _section(self, text):
        tk.Label(self.inner, text=text, bg=BG, fg=DIM,
                 font=("Segoe UI Semibold", 8)).pack(anchor="w", padx=10, pady=(10, 3))

    def _row(self, path, pinned, idx=None):
        exists = os.path.isdir(path)
        row = tk.Frame(self.inner, bg=ROW, cursor="hand2")
        row.pack(fill="x", padx=8, pady=2)
        row.path = path

        if pinned:
            h = tk.Label(row, text="⠿", bg=ROW, fg=DIM, cursor="fleur",
                         font=("Segoe UI", 12), width=2)
            h.pack(side="left", fill="y")
            h.bind("<ButtonPress-1>", lambda e, r=row: self._drag_start(r))
            h.bind("<B1-Motion>", self._drag_move)
            h.bind("<ButtonRelease-1>", self._drag_end)

        star = tk.Label(row, text="★" if pinned else "☆", bg=ROW,
                        fg=PIN if pinned else DIM, cursor="hand2", font=("Segoe UI", 11))
        star.pack(side="right", padx=(2, 8))
        star.bind("<Button-1>", lambda e, p=path, pn=pinned: self.unpin(p) if pn else self.pin(p))

        txt = tk.Frame(row, bg=ROW)
        txt.pack(side="left", fill="x", expand=True, padx=(6, 0), pady=4)
        name = os.path.basename(path.rstrip("\\/")) or path
        n = tk.Label(txt, text=name, bg=ROW, fg=FG if exists else MISSING, anchor="w",
                     font=("Segoe UI Semibold", 10))
        n.pack(fill="x")
        parent = os.path.dirname(path)
        s = tk.Label(txt, text=parent if exists else parent + "  (missing)", bg=ROW, fg=DIM,
                     anchor="w", font=("Segoe UI", 8))
        s.pack(fill="x")

        menu = tk.Menu(self.root, tearoff=0, bg=BAR, fg=FG, activebackground=ROW_HOVER,
                       activeforeground=FG, bd=0)
        menu.add_command(label="Open in Antigravity", command=lambda: open_in_ide(path))
        menu.add_command(label="Show in Explorer", command=lambda: self.reveal(path))
        menu.add_command(label="Unpin" if pinned else "Pin",
                         command=(lambda: self.unpin(path)) if pinned else (lambda: self.pin(path)))

        targets = [row, txt, n, s]
        for w in targets:
            w.bind("<Button-1>", lambda e, p=path: open_in_ide(p))
            w.bind("<Button-3>", lambda e, m=menu: m.tk_popup(e.x_root, e.y_root))
            w.bind("<Enter>", lambda e, r=row: self._tint(r, ROW_HOVER))
            w.bind("<Leave>", lambda e, r=row: self._tint(r, ROW))
        return row

    def _tint(self, row, color):
        if self.drag:
            return
        try:
            row.configure(bg=color)
            for w in row.winfo_children():
                w.configure(bg=color)
                for c in w.winfo_children():
                    c.configure(bg=color)
        except tk.TclError:
            pass

    # ------------------------------------------------ drag to reorder
    def _drag_start(self, row):
        self.drag = row
        self._tint_force(row, ROW_DROP)

    def _tint_force(self, row, color):
        d, self.drag = self.drag, None
        self._tint(row, color)
        self.drag = d

    def _target_index(self, y_root):
        for i, r in enumerate(self.rows):
            top = r.winfo_rooty()
            if y_root < top + r.winfo_height() / 2:
                return i
        return len(self.rows) - 1

    def _drag_move(self, e):
        if not self.drag:
            return
        t = self._target_index(e.y_root)
        for i, r in enumerate(self.rows):
            self._tint_force(r, ROW_DROP if i == t else ROW)

    def _drag_end(self, e):
        if not self.drag:
            return
        src = self.drag.path
        t = self._target_index(e.y_root)
        self.drag = None
        pinned = self.cfg["pinned"]
        if src in pinned:
            pinned.remove(src)
            pinned.insert(min(t, len(pinned)), src)
            save_cfg(self.cfg)
        self.render()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    import socket
    _lock = socket.socket()
    try:
        _lock.bind(("127.0.0.1", 49731))
        _lock.listen(1)     # lets the dashboard see (and stop) this notch
    except OSError:
        sys.exit(0)  # already running
    App().run()
