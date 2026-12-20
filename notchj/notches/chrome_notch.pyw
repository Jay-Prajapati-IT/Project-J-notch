"""Chrome Profile Notch - a docked vertical strip of all your Chrome profiles.

Collapsed: a slim column of profile avatars (hover = name, click = open).
Expanded:  names + emails.  Click the chevron at the top to toggle.
Pin button (bottom): keep above every app, or sit behind apps.
Either way it stays visible through Win+D.
"""
import ctypes
import json
import os
import socket
import subprocess
import sys
import tkinter as tk
from ctypes import wintypes

LOCALAPPDATA = os.environ.get("LOCALAPPDATA", "")
USER_DATA = os.environ.get("NOTCHJ_CHROME_DIR") or os.path.join(LOCALAPPDATA, "Google", "Chrome", "User Data")
LOCAL_STATE = os.path.join(USER_DATA, "Local State")
CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.join(LOCALAPPDATA, "Google", "Chrome", "Application", "chrome.exe"),
]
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
DATA = os.path.join(os.environ["NOTCHJ_DATA"], "chrome") if os.environ.get("NOTCHJ_DATA") else HERE
os.makedirs(DATA, exist_ok=True)
CFG = os.path.join(DATA, "config.json")

BG = "#14161c"
BAR = "#1c1f27"
ROW_HOVER = "#2a3040"
FG = "#e6e9f0"
DIM = "#7d869a"

W_COLLAPSED = 150   # notch pill
W_EXPANDED = 270
HEADER_H = 30
ROW_H = 44
AV = 32


# ---------------------------------------------------------------- data
def load_cfg():
    d = {"expanded": False, "pin_top": True}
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


def chrome_exe():
    for p in CHROME_CANDIDATES:
        if os.path.exists(p):
            return p
    return None


def short_name(name):
    """'a - AMEX' -> 'AMEX' (your sorting prefix is dropped for display)."""
    return name.split(" - ", 1)[1].strip() if " - " in name else name


def read_profiles():
    try:
        with open(LOCAL_STATE, "r", encoding="utf-8") as f:
            cache = json.load(f)["profile"]["info_cache"]
    except Exception:
        return []
    out = []
    for d, v in cache.items():
        name = v.get("name") or d
        color = v.get("profile_highlight_color", v.get("default_avatar_fill_color", -14737376))
        pic = v.get("gaia_picture_file_name")
        pic = os.path.join(USER_DATA, d, pic) if pic else None
        if pic and not os.path.exists(pic):
            pic = None
        out.append({"dir": d, "name": name, "label": short_name(name),
                    "email": v.get("user_name") or "", "color": color & 0xFFFFFF,
                    "pic": pic, "pic_mtime": os.path.getmtime(pic) if pic else 0})
    out.sort(key=lambda p: p["name"].lower())  # same order as Chrome's picker
    return out


def avatar_colors(index, total):
    """Evenly spread hues so neighbouring profiles never look alike."""
    import colorsys
    r, g, b = colorsys.hsv_to_rgb((index / max(total, 1)) % 1.0, 0.55, 0.82)
    return "#%02x%02x%02x" % (int(r * 255), int(g * 255), int(b * 255)), "#10131a"


def initials(label):
    return (label.strip()[:2] or "?").capitalize()


def open_profile(directory, mode=None):
    exe = chrome_exe()
    if not exe:
        return
    args = [exe, "--profile-directory=%s" % directory]
    if mode == "window":
        args.append("--new-window")
    elif mode == "incognito":
        args.append("--incognito")
    try:
        subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, creationflags=0x08000000)
    except Exception as e:
        try:
            with open(os.path.join(DATA, "error.log"), "a") as f:
                f.write("open failed: %r\n" % (e,))
        except Exception:
            pass


_img_cache = {}


def round_photo(path, mtime, size):
    """Circular profile picture as a Tk image (None if it can't be loaded)."""
    key = (path, mtime, size)
    if key in _img_cache:
        return _img_cache[key]
    try:
        from PIL import Image, ImageDraw, ImageTk
        im = Image.open(path).convert("RGBA")
        w, h = im.size
        m = min(w, h)
        im = im.crop(((w - m) // 2, (h - m) // 2, (w - m) // 2 + m, (h - m) // 2 + m))
        big = size * 4
        im = im.resize((big, big), Image.LANCZOS)
        mask = Image.new("L", (big, big), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, big - 1, big - 1), fill=255)
        im.putalpha(mask)
        photo = ImageTk.PhotoImage(im.resize((size, size), Image.LANCZOS))
    except Exception:
        photo = None
    _img_cache[key] = photo
    return photo


# ---------------------------------------------------------------- win32
user32 = ctypes.windll.user32
user32.GetAncestor.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.GetForegroundWindow.restype = wintypes.HWND


def make_persistent(root):
    """Tool window: no taskbar button."""
    hwnd = user32.GetAncestor(root.winfo_id(), 2)
    ex = user32.GetWindowLongW(hwnd, -20)
    ex = (ex | 0x80 | 0x08000000) & ~0x40000  # TOOLWINDOW | NOACTIVATE, not APPWINDOW
    user32.SetWindowLongW(hwnd, -20, ex)
    user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020)
    return hwnd


def set_topmost(hwnd, on):
    user32.SetWindowPos(hwnd, wintypes.HWND(-1 if on else -2), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)


def desktop_in_front():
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
        self.profiles = []

        r = self.root = tk.Tk()
        r.overrideredirect(True)
        r.configure(bg=BG)

        self.col = tk.Frame(r, bg=BG)
        self.col.pack(fill="both", expand=True)

        self.render(force=True)
        self.root.update_idletasks()
        self.hwnd = make_persistent(self.root)
        self.raiser = CtrlRaise(lambda: self.cfg.get("pin_top", True), self.raise_changed) if CtrlRaise else None
        self.apply_layer()
        self.root.after(300, self.watch_desktop)
        self.root.after(10000, self.poll)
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
            esc_mark("chrome", self.cfg["expanded"])
            if (down and not self._esc_down) or (ks & 1):
                act = esc_press("chrome", self.cfg["expanded"])
                if act == "fold":
                    self.toggle_expand()
                elif act == "drop":
                    self.esc_drop()
            self._esc_down = down
        except Exception:
            pass
        self.root.after(40, self.watch_esc)

    # ------------------------------------------------ layout: docked top-right, drops down
    def place(self):
        self.root.update_idletasks()
        w = W_EXPANDED if self.cfg["expanded"] else W_COLLAPSED
        h = self.col.winfo_reqheight()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        h = min(h, sh)
        self.root.geometry("%dx%d+%d+0" % (w, h, sw - w))

    def apply_layer(self):
        self._lifted = None
        set_topmost(self.hwnd, self.cfg.get("pin_top", True))
        self.place()

    def toggle_pin(self):
        self.cfg["pin_top"] = not self.cfg.get("pin_top", True)
        save_cfg(self.cfg)
        self.render(force=True)
        self.apply_layer()

    def toggle_expand(self):
        self.cfg["expanded"] = not self.cfg["expanded"]
        save_cfg(self.cfg)
        self.render(force=True)
        self.place()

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
        self.render()
        self.root.after(10000, self.poll)

    # ------------------------------------------------ rendering
    def render(self, force=False):
        new = read_profiles()
        if not force and new == self.profiles:
            return
        self.profiles = new
        for w in self.col.winfo_children():
            w.destroy()
        exp = self.cfg["expanded"]

        bar = tk.Frame(self.col, bg=BAR, height=HEADER_H)
        bar.pack(fill="x")
        bar.pack_propagate(False)
        if exp:
            pin = tk.Label(bar, text="📌" if self.cfg.get("pin_top", True) else "📍",
                           bg=BAR, fg=DIM, cursor="hand2", width=3, font=("Segoe UI", 10))
            pin.pack(side="right", fill="y")
            pin.bind("<Button-1>", lambda e: self.toggle_pin())
            pin.bind("<Enter>", lambda e: pin.configure(fg=FG))
            pin.bind("<Leave>", lambda e: pin.configure(fg=DIM))
        if exp:
            add_ram_badge(bar, BAR)
        title = tk.Label(bar, text="  🌐  Chrome Profiles   ▴" if exp else "🌐  Chrome   ▾",
                         bg=BAR, fg=FG, cursor="hand2", anchor="w" if exp else "center",
                         font=("Segoe UI Semibold", 10))
        title.pack(side="left", fill="both", expand=True)
        for w in (bar, title):
            w.bind("<Button-1>", lambda e: self.toggle_expand())

        if exp:
            for i, p in enumerate(self.profiles):
                self.row(p, i)
            tk.Frame(self.col, bg=BG, height=4).pack()
        self.place()

    def row(self, p, i):
        row = tk.Frame(self.col, bg=BG, height=ROW_H, cursor="hand2")
        row.pack(fill="x")
        row.pack_propagate(False)

        cv = tk.Canvas(row, width=AV + 16, height=ROW_H, bg=BG, highlightthickness=0,
                       cursor="hand2")
        cv.pack(side="left")
        y = ROW_H // 2
        photo = round_photo(p["pic"], p["pic_mtime"], AV) if p["pic"] else None
        if photo:
            cv.create_image(8 + AV // 2, y, image=photo)
            cv.image = photo  # keep a reference
        else:
            fill, fg = avatar_colors(i, len(self.profiles))
            cv.create_oval(8, y - AV // 2, 8 + AV, y + AV // 2, fill=fill, outline="")
            cv.create_text(8 + AV // 2, y, text=initials(p["label"]), fill=fg,
                           font=("Segoe UI Semibold", 10))

        txt = tk.Frame(row, bg=BG)
        txt.pack(side="left", fill="both", expand=True)
        n = tk.Label(txt, text=p["label"], bg=BG, fg=FG, anchor="w",
                     font=("Segoe UI Semibold", 10))
        n.pack(fill="x", pady=(7, 0))
        e = tk.Label(txt, text=p["email"] or p["dir"], bg=BG, fg=DIM, anchor="w",
                     font=("Segoe UI", 8))
        e.pack(fill="x")
        widgets = [row, cv, txt, n, e]

        menu = tk.Menu(self.root, tearoff=0, bg=BAR, fg=FG, activebackground=ROW_HOVER,
                       activeforeground=FG, bd=0, font=("Segoe UI", 9))
        menu.add_command(label="Open profile", command=lambda: open_profile(p["dir"]))
        menu.add_command(label="New window", command=lambda: open_profile(p["dir"], "window"))
        menu.add_command(label="Incognito window",
                         command=lambda: open_profile(p["dir"], "incognito"))

        def tint(color):
            for w in widgets:
                try:
                    w.configure(bg=color)
                except tk.TclError:
                    pass

        for w in widgets:
            w.bind("<Button-1>", lambda ev, d=p["dir"]: open_profile(d))
            w.bind("<Button-3>", lambda ev, m=menu: m.tk_popup(ev.x_root, ev.y_root))
            w.bind("<Enter>", lambda ev: tint(ROW_HOVER))
            w.bind("<Leave>", lambda ev: tint(BG))

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    _lock = socket.socket()
    try:
        _lock.bind(("127.0.0.1", 49732))
        _lock.listen(1)     # lets the dashboard see (and stop) this notch
    except OSError:
        sys.exit(0)  # already running
    App().run()
