"""World Clock Notch - your local time plus the cities your clients live in, side by side.

Docked at the bottom-right, just above the taskbar. Click the header to fold/unfold. The first card is
always your own Windows time zone; add or remove the others with the ＋ card / ✕. Every card shows
the live time, the date (Today / Tomorrow / Yesterday relative to you), the gap to your time, and
whether it is currently business hours there (Mon-Fri, 9:00-18:00).

Pinned = above every app. Unpinned = behind apps. Both survive Win+D. Esc folds it while the pointer
is over it (or closes the city picker first).
"""
import ctypes
import datetime as dt
import json
import os
import socket
import sys
import time
import tkinter as tk
from ctypes import wintypes
from zoneinfo import ZoneInfo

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
DATA = os.path.join(os.environ["NOTCHJ_DATA"], "clock") if os.environ.get("NOTCHJ_DATA") else HERE
os.makedirs(DATA, exist_ok=True)
CFG = os.path.join(DATA, "config.json")

BG = "#14161c"
BAR = "#1c1f27"
CARD = "#1f232d"
CARD_HOVER = "#262b38"
TRACK = "#262b36"
FG = "#e6e9f0"
DIM = "#7d869a"
GOLD = "#ffc857"
GREEN = "#5fcf8a"
RED = "#e5606b"

W_COLLAPSED = 150
HEADER_H = 30
CARD_W = 148
MAX_CLOCKS = 7            # one row, never more than this many cards (your own time counts as one)
MAX_COLS = MAX_CLOCKS

DEFAULT_ZONES = [
    {"name": "Los Angeles", "sub": "California, USA", "tz": "America/Los_Angeles"},
    {"name": "Miami", "sub": "Florida, USA", "tz": "America/New_York"},
]

# name, sub-label, IANA zone  (type to search; add more here any time)
CITIES = [
    ("Los Angeles", "California, USA", "America/Los_Angeles"),
    ("San Francisco", "California, USA", "America/Los_Angeles"),
    ("Seattle", "Washington, USA", "America/Los_Angeles"),
    ("Las Vegas", "Nevada, USA", "America/Los_Angeles"),
    ("Phoenix", "Arizona, USA", "America/Phoenix"),
    ("Denver", "Colorado, USA", "America/Denver"),
    ("Chicago", "Illinois, USA", "America/Chicago"),
    ("Dallas", "Texas, USA", "America/Chicago"),
    ("Houston", "Texas, USA", "America/Chicago"),
    ("Miami", "Florida, USA", "America/New_York"),
    ("Orlando", "Florida, USA", "America/New_York"),
    ("New York", "New York, USA", "America/New_York"),
    ("Atlanta", "Georgia, USA", "America/New_York"),
    ("Boston", "Massachusetts, USA", "America/New_York"),
    ("Washington DC", "USA", "America/New_York"),
    ("Anchorage", "Alaska, USA", "America/Anchorage"),
    ("Honolulu", "Hawaii, USA", "Pacific/Honolulu"),
    ("Vancouver", "Canada", "America/Vancouver"),
    ("Toronto", "Canada", "America/Toronto"),
    ("Mexico City", "Mexico", "America/Mexico_City"),
    ("Sao Paulo", "Brazil", "America/Sao_Paulo"),
    ("Buenos Aires", "Argentina", "America/Argentina/Buenos_Aires"),
    ("London", "United Kingdom", "Europe/London"),
    ("Dublin", "Ireland", "Europe/Dublin"),
    ("Paris", "France", "Europe/Paris"),
    ("Berlin", "Germany", "Europe/Berlin"),
    ("Madrid", "Spain", "Europe/Madrid"),
    ("Rome", "Italy", "Europe/Rome"),
    ("Amsterdam", "Netherlands", "Europe/Amsterdam"),
    ("Istanbul", "Turkey", "Europe/Istanbul"),
    ("Moscow", "Russia", "Europe/Moscow"),
    ("Cairo", "Egypt", "Africa/Cairo"),
    ("Lagos", "Nigeria", "Africa/Lagos"),
    ("Nairobi", "Kenya", "Africa/Nairobi"),
    ("Johannesburg", "South Africa", "Africa/Johannesburg"),
    ("Dubai", "UAE", "Asia/Dubai"),
    ("Riyadh", "Saudi Arabia", "Asia/Riyadh"),
    ("Karachi", "Pakistan", "Asia/Karachi"),
    ("India", "Mumbai / Delhi", "Asia/Kolkata"),
    ("Dhaka", "Bangladesh", "Asia/Dhaka"),
    ("Bangkok", "Thailand", "Asia/Bangkok"),
    ("Singapore", "Singapore", "Asia/Singapore"),
    ("Hong Kong", "China", "Asia/Hong_Kong"),
    ("Shanghai", "China", "Asia/Shanghai"),
    ("Manila", "Philippines", "Asia/Manila"),
    ("Tokyo", "Japan", "Asia/Tokyo"),
    ("Seoul", "South Korea", "Asia/Seoul"),
    ("Perth", "Australia", "Australia/Perth"),
    ("Sydney", "Australia", "Australia/Sydney"),
    ("Melbourne", "Australia", "Australia/Melbourne"),
    ("Auckland", "New Zealand", "Pacific/Auckland"),
]


# ---------------------------------------------------------------- config
def load_cfg():
    d = {"expanded": False, "pin_top": True, "h24": False, "zones": DEFAULT_ZONES}
    try:
        with open(CFG, "r", encoding="utf-8-sig") as f:
            d.update(json.load(f))
    except Exception:
        pass
    d["zones"] = list(d["zones"])[:MAX_CLOCKS - 1]
    return d


def save_cfg(cfg):
    try:
        with open(CFG, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except Exception:
        pass


def zone(tz):
    try:
        return ZoneInfo(tz)
    except Exception:
        return None


# ---------------------------------------------------------------- win32
user32 = ctypes.windll.user32
user32.GetAncestor.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.IsWindow.argtypes = [wintypes.HWND]
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]


user32.FindWindowW.restype = wintypes.HWND
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]


def taskbar_top(sw, sh):
    """Top edge of the taskbar (the notch sits right above it)."""
    try:
        tb = user32.FindWindowW("Shell_TrayWnd", None)
        r = wintypes.RECT()
        user32.GetWindowRect(tb, ctypes.byref(r))
        if r.bottom - r.top > 0 and r.top > sh // 2:
            return r.top
    except Exception:
        pass
    return sh - 48


def make_persistent(root):
    """Tool window: no taskbar button, never steals focus."""
    hwnd = user32.GetAncestor(root.winfo_id(), 2)
    ex = user32.GetWindowLongW(hwnd, -20)
    ex = (ex | 0x80 | 0x08000000) & ~0x40000          # TOOLWINDOW | NOACTIVATE, not APPWINDOW
    user32.SetWindowLongW(hwnd, -20, ex)
    user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020)
    return hwnd


def set_noactivate(hwnd, on):
    ex = user32.GetWindowLongW(hwnd, -20)
    ex = (ex | 0x08000000) if on else (ex & ~0x08000000)
    user32.SetWindowLongW(hwnd, -20, ex)


def set_topmost(hwnd, on):
    user32.SetWindowPos(hwnd, wintypes.HWND(-1 if on else -2), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)


def desktop_in_front():
    fg = user32.GetForegroundWindow()
    if not fg:
        return False
    buf = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(fg, buf, 64)
    return buf.value in ("Progman", "WorkerW")


# ---------------------------------------------------------------- time helpers
def fmt_gap(minutes):
    if minutes == 0:
        return "same time as you"
    h, m = divmod(abs(minutes), 60)
    span = ("%dh" % h if h else "") + (" %dm" % m if m else "")
    return span.strip() + (" ahead" if minutes > 0 else " behind")


class Card:
    """One clock. Widgets are built once; tick() only rewrites their text."""

    def __init__(self, app, parent, name, sub, tz, removable, index):
        self.app, self.tz, self.removable = app, tz, removable
        self.zone = None if tz is None else zone(tz)
        f = self.frame = tk.Frame(parent, bg=CARD, width=CARD_W, height=150)
        f.grid_propagate(False)
        f.pack_propagate(False)

        top = tk.Frame(f, bg=CARD)
        top.pack(fill="x", padx=8, pady=(7, 0))
        self.icon = tk.Label(top, text="", bg=CARD, fg=GOLD, font=("Segoe UI Emoji", 9))
        self.icon.pack(side="left")
        tk.Label(top, text=name[:13], bg=CARD, fg=FG, anchor="w",
                 font=("Segoe UI Semibold", 9)).pack(side="left", padx=(3, 0))
        if removable:
            x = tk.Label(top, text="✕", bg=CARD, fg=DIM, cursor="hand2", font=("Segoe UI", 8))
            x.pack(side="right")
            x.bind("<Button-1>", lambda e: app.remove_zone(index))
            x.bind("<Enter>", lambda e: x.configure(fg=RED))
            x.bind("<Leave>", lambda e: x.configure(fg=DIM))
        tk.Label(f, text=sub[:22], bg=CARD, fg=DIM, anchor="w",
                 font=("Segoe UI", 7)).pack(fill="x", padx=10)

        row = tk.Frame(f, bg=CARD)
        row.pack(fill="x", padx=8, pady=(2, 0))
        self.big = tk.Label(row, text="--:--", bg=CARD, fg=FG, font=("Segoe UI Semibold", 20))
        self.big.pack(side="left")
        side = tk.Frame(row, bg=CARD)
        side.pack(side="left", padx=(3, 0))
        self.sec = tk.Label(side, text="", bg=CARD, fg=DIM, font=("Segoe UI", 8))
        self.sec.pack(anchor="w")
        self.ampm = tk.Label(side, text="", bg=CARD, fg=DIM, font=("Segoe UI", 8))
        self.ampm.pack(anchor="w")

        self.date = tk.Label(f, text="", bg=CARD, fg=FG, anchor="w", font=("Segoe UI", 8))
        self.date.pack(fill="x", padx=10)
        self.gap = tk.Label(f, text="", bg=CARD, fg=DIM, anchor="w", font=("Segoe UI", 8))
        self.gap.pack(fill="x", padx=10)
        self.biz = tk.Label(f, text="", bg=CARD, fg=DIM, anchor="w", font=("Segoe UI", 8))
        self.biz.pack(fill="x", padx=10)

    def now(self):
        return dt.datetime.now(self.zone) if self.zone else dt.datetime.now().astimezone()

    def tick(self, local_now, h24):
        n = self.now()
        self.big.configure(text=n.strftime("%H:%M") if h24 else n.strftime("%I:%M").lstrip("0"))
        self.sec.configure(text=n.strftime(":%S"))
        self.ampm.configure(text="" if h24 else n.strftime("%p"))
        night = n.hour < 6 or n.hour >= 19
        self.icon.configure(text="🌙" if night else "☀", fg=DIM if night else GOLD)

        day = (n.date() - local_now.date()).days
        rel = {0: "Today", 1: "Tomorrow", -1: "Yesterday"}.get(day, "")
        self.date.configure(text=n.strftime("%a, %d %b") + ("  ·  " + rel if rel else ""))
        gap = round((n.utcoffset() - local_now.utcoffset()).total_seconds() / 60)
        self.gap.configure(text="your time" if self.tz is None else fmt_gap(gap))
        if self.tz is None:
            self.biz.configure(text="")
        else:
            open_now = n.weekday() < 5 and 9 <= n.hour < 18
            self.biz.configure(text="● Business hours" if open_now else "● Closed",
                               fg=GREEN if open_now else DIM)


# ---------------------------------------------------------------- app
class App:
    def __init__(self):
        self.cfg = load_cfg()
        self.cards = []
        self.picking = False
        self.typing = False
        self.prev_fg = None
        self._esc_down = False

        r = self.root = tk.Tk()
        r.overrideredirect(True)
        r.configure(bg=BG)
        self.sw, self.sh = r.winfo_screenwidth(), r.winfo_screenheight()
        self.q = tk.StringVar()
        self.q.trace_add("write", lambda *a: self.fill_results())
        self.col = tk.Frame(r, bg=BG)
        self.col.pack(fill="both", expand=True)

        self.build()
        r.update_idletasks()
        self.hwnd = make_persistent(r)
        self.raiser = CtrlRaise(lambda: self.cfg.get("pin_top", True), self.raise_changed) if CtrlRaise else None
        self.apply_layer()
        r.after(300, self.watch)
        r.after(40, self.watch_esc)
        r.after(1000, self.tick)

    # ------------------------------------------------ layout: bottom-right, just above the taskbar
    def place(self):
        self.root.update_idletasks()
        top = taskbar_top(self.sw, self.sh)
        if self.cfg["expanded"]:
            cols = min(max(1, len(self.cards)), MAX_COLS)
            w = max(300, 12 + cols * (CARD_W + 8))
        else:
            w = W_COLLAPSED
        h = min(self.col.winfo_reqheight(), top - 10)
        self.root.geometry("%dx%d+%d+%d" % (w, h, self.sw - w, top - h))   # flush right, just above the taskbar

    def apply_layer(self):
        self._lifted = None
        set_topmost(self.hwnd, self.cfg.get("pin_top", True))
        self.place()

    def watch(self):
        """Unpinned: behind apps, but rises above the desktop when Win+D shows it."""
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
        self.root.after(300, self.watch)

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
        try:
            if self.raiser:
                self.raiser.poll()
            ks = user32.GetAsyncKeyState(0x1B)
            down = bool(ks & 0x8000)
            esc_mark("clock", self.cfg["expanded"])
            if (down and not self._esc_down) or (ks & 1):
                act = esc_press("clock", self.cfg["expanded"])
                if act == "fold":
                    if self.picking:
                        self.close_picker()
                    else:
                        self.toggle_expand()
                elif act == "drop":
                    self.esc_drop()
            self._esc_down = down
        except Exception:
            pass
        self.root.after(40, self.watch_esc)

    # ------------------------------------------------ actions
    def toggle_expand(self):
        self.close_picker(rebuild=False)
        self.cfg["expanded"] = not self.cfg["expanded"]
        save_cfg(self.cfg)
        self.build()

    def toggle_pin(self):
        self.cfg["pin_top"] = not self.cfg.get("pin_top", True)
        save_cfg(self.cfg)
        self.build()
        self.apply_layer()

    def toggle_24h(self):
        self.cfg["h24"] = not self.cfg["h24"]
        save_cfg(self.cfg)
        self.build()

    def remove_zone(self, i):
        zones = self.cfg["zones"]
        if 0 <= i < len(zones):
            del zones[i]
            save_cfg(self.cfg)
            self.build()

    def add_zone(self, name, sub, tz):
        if len(self.cfg["zones"]) + 1 >= MAX_CLOCKS:
            self.close_picker()
            return
        if all(z["tz"] != tz or z["name"] != name for z in self.cfg["zones"]):
            self.cfg["zones"].append({"name": name, "sub": sub, "tz": tz})
            save_cfg(self.cfg)
        self.close_picker(rebuild=False)
        self.build()

    # ------------------------------------------------ city picker (needs keyboard focus)
    def toggle_picker(self):
        if self.picking:
            self.close_picker()
        else:
            self.open_picker()

    def open_picker(self):
        if len(self.cfg["zones"]) + 1 >= MAX_CLOCKS:
            return
        self.picking = True
        self.q.set("")
        self.build()
        self.begin_typing()

    def close_picker(self, rebuild=True):
        was = self.picking
        self.picking = False
        self.end_typing()
        if was and rebuild:
            self.build()

    def begin_typing(self):
        if self.typing:
            return
        self.typing = True
        fg = user32.GetForegroundWindow()
        self.prev_fg = fg if fg and fg != self.hwnd else None
        set_noactivate(self.hwnd, False)
        user32.SetForegroundWindow(self.hwnd)
        self.entry.focus_force()

    def end_typing(self):
        if not self.typing:
            return
        self.typing = False
        set_noactivate(self.hwnd, True)
        if self.prev_fg and user32.IsWindow(self.prev_fg):
            user32.SetForegroundWindow(self.prev_fg)
        self.prev_fg = None

    def matches(self):
        q = self.q.get().strip().lower()
        have = {(z["name"], z["tz"]) for z in self.cfg["zones"]}
        out = [c for c in CITIES if (c[0], c[2]) not in have
               and (not q or q in c[0].lower() or q in c[1].lower() or q in c[2].lower())]
        if q and "/" in q and zone(self.q.get().strip()):       # any IANA zone id, e.g. Europe/Oslo
            tz = self.q.get().strip()
            out.insert(0, (tz.split("/")[-1].replace("_", " "), tz, tz))
        return out[:7]

    def fill_results(self):
        if not self.picking or not hasattr(self, "results"):
            return
        for w in self.results.winfo_children():
            w.destroy()
        found = self.matches()
        if not found:
            tk.Label(self.results, text="No match. Try a city, country or an IANA id like Europe/Oslo.",
                     bg=BG, fg=DIM, font=("Segoe UI", 8), wraplength=220, justify="left").pack(
                         anchor="w", padx=8, pady=4)
        for name, sub, tz in found:
            r = tk.Frame(self.results, bg=CARD, cursor="hand2")
            r.pack(fill="x", padx=4, pady=1)
            a = tk.Label(r, text=name, bg=CARD, fg=FG, font=("Segoe UI Semibold", 9), anchor="w")
            a.pack(side="left", padx=(8, 4), pady=4)
            b = tk.Label(r, text=sub, bg=CARD, fg=DIM, font=("Segoe UI", 8), anchor="w")
            b.pack(side="left")
            for w in (r, a, b):
                w.bind("<Button-1>", lambda e, c=(name, sub, tz): self.add_zone(*c))
                w.bind("<Enter>", lambda e, rr=r, aa=a, bb=b: [x.configure(bg=CARD_HOVER) for x in (rr, aa, bb)])
                w.bind("<Leave>", lambda e, rr=r, aa=a, bb=b: [x.configure(bg=CARD) for x in (rr, aa, bb)])
        self.place()

    # ------------------------------------------------ build
    def build(self):
        for w in self.col.winfo_children():
            w.destroy()
        self.cards = []
        exp = self.cfg["expanded"]

        bar = tk.Frame(self.col, bg=BAR, height=HEADER_H)
        bar.pack(side="bottom", fill="x")                 # header sits on the taskbar; cards grow upward
        bar.pack_propagate(False)
        if exp:
            self.hbtn(bar, "📌" if self.cfg.get("pin_top", True) else "📍", self.toggle_pin)
            self.hbtn(bar, "24h" if not self.cfg["h24"] else "12h", self.toggle_24h)
            add_ram_badge(bar, BAR)
            if len(self.cfg["zones"]) + 1 < MAX_CLOCKS:
                self.hbtn(bar, "＋ Add clock", self.toggle_picker, fg=GOLD if self.picking else DIM)
            else:
                tk.Label(bar, text="%d / %d clocks" % (MAX_CLOCKS, MAX_CLOCKS), bg=BAR, fg=DIM, padx=7,
                         font=("Segoe UI", 9)).pack(side="right", fill="y")
        self.title = tk.Label(bar, text="  🕒  World Clock   ▾" if exp else "🕒  --:--   ▴", bg=BAR,
                              fg=FG, cursor="hand2", anchor="w" if exp else "center",
                              font=("Segoe UI Semibold", 10))
        self.title.pack(side="left", fill="both", expand=True)
        for w in (bar, self.title):
            w.bind("<Button-1>", lambda e: self.toggle_expand())

        if exp:
            grid = tk.Frame(self.col, bg=BG)
            grid.pack(side="top", fill="x", padx=6, pady=6)
            specs = [("Local", time.tzname[0], None, False, -1)] + [
                (z["name"], z["sub"], z["tz"], True, i) for i, z in enumerate(self.cfg["zones"])]
            for k, (name, sub, tz, rem, idx) in enumerate(specs):
                c = Card(self, grid, name, sub, tz, rem, idx)
                c.frame.grid(row=k // MAX_COLS, column=k % MAX_COLS, padx=4, pady=4)
                self.cards.append(c)

            if self.picking:
                box = tk.Frame(self.col, bg=BG)
                box.pack(side="top", fill="x", padx=10, pady=(0, 8))
                sf = tk.Frame(box, bg=TRACK)
                sf.pack(fill="x")
                tk.Label(sf, text="🔍", bg=TRACK, fg=DIM, font=("Segoe UI", 9)).pack(side="left", padx=(6, 0))
                self.entry = tk.Entry(sf, textvariable=self.q, bg=TRACK, fg=FG, insertbackground=FG,
                                      relief="flat", font=("Segoe UI", 10), highlightthickness=0)
                self.entry.pack(side="left", fill="x", expand=True, padx=6, pady=5)
                self.entry.bind("<Return>", lambda e: self.pick_first())
                self.results = tk.Frame(box, bg=BG)
                self.results.pack(fill="x", pady=(4, 0))
                self.fill_results()
        self.tick(once=True)
        self.place()

    def hbtn(self, bar, text, cmd, fg=DIM):
        b = tk.Label(bar, text=text, bg=BAR, fg=fg, cursor="hand2", padx=7, font=("Segoe UI", 9))
        b.pack(side="right", fill="y")
        b.bind("<Button-1>", lambda e: cmd())
        b.bind("<Enter>", lambda e: b.configure(fg=FG))
        b.bind("<Leave>", lambda e: b.configure(fg=fg))

    def pick_first(self):
        found = self.matches()
        if found:
            self.add_zone(*found[0])

    # ------------------------------------------------ clock tick
    def tick(self, once=False):
        try:
            local = dt.datetime.now().astimezone()
            if self.cfg["expanded"]:
                for c in self.cards:
                    c.tick(local, self.cfg["h24"])
            else:
                fmt = "%H:%M" if self.cfg["h24"] else "%I:%M %p"
                t = local.strftime(fmt)
                self.title.configure(text="🕒  %s   ▴" % (t.lstrip("0") if not self.cfg["h24"] else t))
        except Exception:
            pass
        if not once:
            self.root.after(1000 if self.cfg["expanded"] else 5000, self.tick)

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    _lock = socket.socket()
    try:
        _lock.bind(("127.0.0.1", 49735))
        _lock.listen(1)     # lets the dashboard see (and stop) this notch
    except OSError:
        sys.exit(0)  # already running
    App().run()
