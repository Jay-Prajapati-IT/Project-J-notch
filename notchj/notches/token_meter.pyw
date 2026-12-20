"""Token Meter - today's Claude tokens that YOU used on this PC, per account.

Source: Claude Code transcripts (~/.claude/projects/**/*.jsonl). They only contain what
was run from this machine, so usage by anyone else on the same account never shows up.
Each message is attributed to the account that was LOGGED IN when it ran (not the account
an old chat was created under), so switching accounts keeps adding up instead of resetting. Resets at local midnight.

"Tokens" = input + output + cache-writes (new work). Cache READS are excluded: they are
re-reads of the same context and would swamp the number.

Lean by design: reads only newly appended bytes, polls every 30s, no PIL.
"""
import colorsys
import ctypes
import datetime as dt
import glob
import json
import os
import re
import socket
import sys
import tkinter as tk
from ctypes import wintypes

HOME = os.environ.get("NOTCHJ_CLAUDE_HOME") or os.path.expanduser("~")
PROJECTS = os.path.join(HOME, ".claude", "projects")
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
DATA = os.path.join(os.environ["NOTCHJ_DATA"], "meter") if os.environ.get("NOTCHJ_DATA") else HERE
os.makedirs(DATA, exist_ok=True)
CFG = os.path.join(DATA, "config.json")
POLL_MS = 30000

BG = "#14161c"
BAR = "#1c1f27"
TRACK = "#262b36"
FG = "#e6e9f0"
DIM = "#7d869a"
GOLD = "#ffc857"

W_COLLAPSED = 190
TAB_W, TAB_H = 34, 190       # collapsed: a vertical tab lying along the right wall
W_EXPANDED = 430


# ---------------------------------------------------------------- config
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


# ---------------------------------------------------------------- accounts
def account_emails():
    """accountUuid -> email, from ~/.claude.json and its backups (they record each login)."""
    m = {}
    for f in glob.glob(os.path.join(HOME, ".claude.json*")):
        try:
            with open(f, "r", encoding="utf-8") as fh:
                a = json.load(fh).get("oauthAccount") or {}
        except Exception:
            continue
        if a.get("accountUuid") and a.get("emailAddress"):
            m[a["accountUuid"]] = a["emailAddress"]
    return m


def acct_color(key):
    h = (sum(ord(c) * (i + 3) for i, c in enumerate(key or "?")) % 360) / 360.0
    r, g, b = colorsys.hsv_to_rgb(h, 0.55, 0.88)
    return "#%02x%02x%02x" % (int(r * 255), int(g * 255), int(b * 255))


def compact(n):
    if n >= 1_000_000:
        return "%.2fM" % (n / 1_000_000)
    if n >= 1_000:
        return "%.1fK" % (n / 1_000)
    return str(n)


# ---------------------------------------------------------------- login timeline
LOGINS = os.path.join(DATA, "logins.json")
CLAUDE_JSON = os.path.join(HOME, ".claude.json")
BACKUPS = os.path.join(HOME, ".claude", "backups")
_UUID = re.compile(rb'"accountUuid"\s*:\s*"([0-9a-fA-F-]{36})"')


def _account_in(data):
    i = data.find(b'"oauthAccount"')
    m = _UUID.search(data, i) if i >= 0 else None
    return m.group(1).decode() if m else None


def live_account():
    """Account logged in right now (cheap: reads the file, no JSON parse)."""
    try:
        with open(CLAUDE_JSON, "rb") as f:
            return _account_in(f.read())
    except OSError:
        return None


def seed_from_backups():
    """Past (time, account) points from Claude's own config backups (time is in the name)."""
    out = []
    for p in glob.glob(os.path.join(BACKUPS, ".claude.json.backup.*")):
        try:
            ts = int(p.rsplit(".", 1)[1]) / 1000.0
            with open(p, "rb") as f:
                a = _account_in(f.read())
            if a:
                out.append((ts, a))
        except (OSError, ValueError):
            continue
    return out


class Timeline:
    """When each account was the logged-in one. A message belongs to the account that was
    live when it ran - NOT to the account an old chat was originally created under."""

    def __init__(self):
        self.points = []
        try:
            with open(LOGINS, "r", encoding="utf-8") as f:
                self.points = [tuple(x) for x in json.load(f)]
        except Exception:
            pass
        self.merge(seed_from_backups())

    def merge(self, pts):
        seen = {(round(t), a) for t, a in self.points}
        for t, a in pts:
            if (round(t), a) not in seen:
                self.points.append((t, a))
        self.points.sort()
        slim = []                      # keep only the points where the account changes
        for t, a in self.points:
            if not slim or slim[-1][1] != a:
                slim.append((t, a))
        self.points = slim
        self.save()

    def poll_live(self):
        import time
        a = live_account()
        if a and (not self.points or self.points[-1][1] != a):
            self.points.append((time.time(), a))
            self.save()
        return a

    def save(self):
        try:
            with open(LOGINS, "w", encoding="utf-8") as f:
                json.dump(self.points, f)
        except OSError:
            pass

    def at(self, ts):
        acct = self.points[0][1] if self.points else None   # older than anything known
        for t, a in self.points:
            if t <= ts:
                acct = a
            else:
                break
        return acct


# ---------------------------------------------------------------- tracker
class Tracker:
    """Incrementally totals today's tokens per account."""

    def __init__(self):
        self.day = None
        self.timeline = Timeline()
        self.reset(dt.date.today())
        self.emails = {}
        self.emails_at = 0

    def reset(self, day):
        self.day = day
        self.files = {}      # path -> read offset
        self.msgs = {}       # (message id, request id) -> (tokens, ts)

    def refresh_emails(self):
        import time
        if time.time() - self.emails_at > 300:
            self.emails = account_emails()
            self.emails_at = time.time()

    def update(self):
        self.timeline.poll_live()
        today = dt.date.today()
        if today != self.day:
            self.reset(today)
        midnight = dt.datetime.combine(today, dt.time.min).timestamp()
        for path in glob.iglob(os.path.join(PROJECTS, "**", "*.jsonl"), recursive=True):
            try:
                st = os.stat(path)
            except OSError:
                continue
            if st.st_mtime < midnight:
                continue
            off = self.files.get(path, 0)
            if st.st_size < off:
                off = 0
            if st.st_size == off:
                self.files[path] = off
                continue
            try:
                with open(path, "rb") as f:
                    f.seek(off)
                    chunk = f.read(st.st_size - off)
            except OSError:
                continue
            end = chunk.rfind(b"\n")
            if end < 0:
                continue                      # no complete line yet
            self.files[path] = off + end + 1
            for raw in chunk[:end].split(b"\n"):
                if b'"usage"' not in raw or b'"assistant"' not in raw:
                    continue
                try:
                    d = json.loads(raw)
                except ValueError:
                    continue
                if d.get("type") != "assistant":
                    continue
                msg = d.get("message") or {}
                u = msg.get("usage")
                if not u:
                    continue
                try:
                    ts = dt.datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).astimezone()
                except Exception:
                    continue
                if ts.date() != today:
                    continue
                tokens = (u.get("input_tokens", 0) + u.get("output_tokens", 0)
                          + u.get("cache_creation_input_tokens", 0))
                self.msgs[(msg.get("id"), d.get("requestId"))] = (tokens, ts.timestamp())

    def report(self):
        """Per account: day total + its 5-hour windows (a window starts at the first message
        after the previous one ended, like Claude's usage limits)."""
        import time
        now = time.time()
        by = {}
        for tokens, ts in self.msgs.values():
            by.setdefault(self.timeline.at(ts), []).append((ts, tokens))
        accounts, total = [], 0
        for acct, items in by.items():
            items.sort()
            wins = []
            for ts, tokens in items:
                if not wins or ts >= wins[-1]["s"] + 5 * 3600:
                    wins.append({"s": ts, "tokens": 0})
                wins[-1]["tokens"] += tokens
            rows = []
            for w in wins:
                st, en = w["s"], w["s"] + 5 * 3600
                rows.append({"start": dt.datetime.fromtimestamp(st).strftime("%H:%M"),
                             "end": dt.datetime.fromtimestamp(en).strftime("%H:%M"),
                             "tokens": w["tokens"], "current": st <= now < en})
            atotal = sum(w["tokens"] for w in wins)
            total += atotal
            accounts.append((acct, atotal, rows))
        accounts.sort(key=lambda a: -a[1])
        snap = (total, tuple((a, t, tuple((w["start"], w["tokens"], w["current"]) for w in ws))
                             for a, t, ws in accounts))
        return {"accounts": accounts, "total": total, "snap": snap}


# ---------------------------------------------------------------- win32
user32 = ctypes.windll.user32
user32.FindWindowW.restype = wintypes.HWND
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowExW.restype = wintypes.HWND
user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.GetAncestor.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.GetForegroundWindow.restype = wintypes.HWND
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]


def make_persistent(root):
    """Tool window: no taskbar button, never activates."""
    hwnd = user32.GetAncestor(root.winfo_id(), 2)
    ex = user32.GetWindowLongW(hwnd, -20)
    ex = (ex | 0x80 | 0x08000000) & ~0x40000      # TOOLWINDOW | NOACTIVATE
    user32.SetWindowLongW(hwnd, -20, ex)
    user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020)
    return hwnd


def raise_topmost(hwnd):
    """Stay above the taskbar (it re-raises itself whenever it is clicked)."""
    user32.SetWindowPos(hwnd, wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)


def set_topmost(hwnd, on):
    user32.SetWindowPos(hwnd, wintypes.HWND(-1 if on else -2), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)


def desktop_in_front():
    """True while 'Show desktop' (Win+D) / the bare desktop is in front."""
    fg = user32.GetForegroundWindow()
    if not fg:
        return False
    buf = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(fg, buf, 64)
    return buf.value in ("Progman", "WorkerW")


def _rect(h):
    r = wintypes.RECT()
    user32.GetWindowRect(h, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def taskbar_geom(sw, sh):
    """(taskbar top, taskbar bottom, left edge of the system tray)."""
    try:
        tb = user32.FindWindowW("Shell_TrayWnd", None)
        l, t, r, b = _rect(tb)
        if b - t > 0 and t > sh // 2:                      # bottom taskbar
            tray = user32.FindWindowExW(tb, None, "TrayNotifyWnd", None)
            tl = _rect(tray)[0] if tray else 0
            if not (sw // 2 < tl < sw):
                tl = sw - 285
            return t, b, tl
    except Exception:
        pass
    return sh - 48, sh, sw - 285


# ---------------------------------------------------------------- app
class App:
    def __init__(self):
        self.cfg = load_cfg()
        self.tracker = Tracker()
        self.shown = None

        r = self.root = tk.Tk()
        r.overrideredirect(True)
        r.configure(bg=BG)
        self.sw, self.sh = r.winfo_screenwidth(), r.winfo_screenheight()
        self.bar_h = 32

        self.col = tk.Frame(r, bg=BG)
        self.col.pack(fill="both", expand=True)

        self.tick()
        self.root.update_idletasks()
        self.hwnd = make_persistent(self.root)
        self.raiser = CtrlRaise(lambda: self.cfg.get("pin_top", True), self.raise_changed) if CtrlRaise else None
        self.apply_layer()
        self.root.after(300, self.watch)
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
            esc_mark("meter", self.cfg["expanded"])
            if (down and not self._esc_down) or (ks & 1):
                act = esc_press("meter", self.cfg["expanded"])
                if act == "fold":
                    self.toggle_expand()
                elif act == "drop":
                    self.esc_drop()
            self._esc_down = down
        except Exception:
            pass
        self.root.after(40, self.watch_esc)

    # ------------------------------------------------ layout: middle of the right wall
    def place(self):
        self.root.update_idletasks()
        if self.cfg["expanded"]:
            w = W_EXPANDED
            h = min(self.col.winfo_reqheight(), self.sh - 60)
        else:
            w, h = TAB_W, TAB_H                              # slim tab lying along the wall
        self.root.geometry("%dx%d+%d+%d" % (w, h, self.sw - w, max(0, (self.sh - h) // 2)))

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

    def watch(self):
        """Pinned: above every app. Unpinned: behind apps, but rises above the desktop
        whenever Win+D shows it. Either way it survives Win+D."""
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

    # ------------------------------------------------ data tick
    def tick(self):
        try:
            self.tracker.refresh_emails()
            self.tracker.update()
        except Exception:
            pass
        self.render()
        if hasattr(self, "hwnd"):
            self.place()
        self.root.after(POLL_MS, self.tick)

    # ------------------------------------------------ rendering
    def render(self, force=False):
        rep = self.tracker.report()
        snapshot = (self.cfg["expanded"], rep["snap"])
        if not force and snapshot == self.shown:
            return
        self.shown = snapshot
        for w in self.col.winfo_children():
            w.destroy()
        exp = self.cfg["expanded"]
        total = rep["total"]

        if not exp:                                     # vertical tab, flush with the wall
            cv = tk.Canvas(self.col, width=TAB_W, height=TAB_H, bg=BAR, highlightthickness=0,
                           cursor="hand2")
            cv.pack(fill="both", expand=True)
            cv.create_text(TAB_W // 2, TAB_H // 2, text="⚡  %s tokens" % compact(total), angle=90,
                           fill=GOLD, font=("Segoe UI Semibold", 10))
            cv.bind("<Button-1>", lambda e: self.toggle_expand())
            return

        bar = tk.Frame(self.col, bg=BAR, height=self.bar_h)
        bar.pack(side="top", fill="x")
        bar.pack_propagate(False)
        pin = tk.Label(bar, text="📌" if self.cfg.get("pin_top", True) else "📍",
                       bg=BAR, fg=DIM, cursor="hand2", width=3, font=("Segoe UI", 10))
        pin.pack(side="right", fill="y")
        pin.bind("<Button-1>", lambda e: self.toggle_pin())
        pin.bind("<Enter>", lambda e: pin.configure(fg=FG))
        pin.bind("<Leave>", lambda e: pin.configure(fg=DIM))
        add_ram_badge(bar, BAR)
        title = tk.Label(bar, text="  ⚡  Tokens today   ▸", bg=BAR, fg=FG, cursor="hand2",
                         anchor="w", font=("Segoe UI Semibold", 10))
        title.pack(side="left", fill="both", expand=True)
        for w in (bar, title):
            w.bind("<Button-1>", lambda e: self.toggle_expand())
        self.table(rep)

    def table(self, rep):
        body = tk.Frame(self.col, bg=BG)
        body.pack(side="top", fill="both", expand=True, padx=16, pady=(12, 8))

        tk.Label(body, text="TOTAL TOKENS TODAY · %s" % dt.date.today().strftime("%a %d %b"),
                 bg=BG, fg=DIM, anchor="w", font=("Segoe UI Semibold", 8)).pack(fill="x")
        tk.Label(body, text="{:,}".format(rep["total"]), bg=BG, fg=GOLD, anchor="w",
                 font=("Segoe UI Semibold", 24)).pack(fill="x", pady=(0, 6))

        grid = tk.Frame(body, bg=BG)
        grid.pack(fill="x")
        grid.columnconfigure(0, weight=1)
        r = 0

        def cell(text, col, fg=FG, font=("Segoe UI", 9), anchor="w", pady=(0, 0), bg=BG):
            tk.Label(grid, text=text, bg=bg, fg=fg, font=font, anchor=anchor).grid(
                row=r, column=col, sticky="we", pady=pady, padx=(0, 10) if col < 2 else 0)

        for col, (txt, anc) in enumerate((("ACCOUNT / WINDOW", "w"), ("TIME", "w"), ("TOKENS", "e"))):
            cell(txt, col, fg=DIM, font=("Segoe UI Semibold", 8), anchor=anc)
        r += 1
        tk.Frame(grid, bg=TRACK, height=1).grid(row=r, column=0, columnspan=3, sticky="we", pady=4)
        r += 1

        if not rep["accounts"]:
            cell("Nothing used yet today.", 0, fg=DIM, pady=(8, 8))
            r += 1
        emails = self.tracker.emails
        for acct, atotal, wins in rep["accounts"]:
            name = emails.get(acct) or ("account " + (acct or "unknown")[:8])
            color = acct_color(acct)
            cell(name, 0, fg=color, font=("Segoe UI Semibold", 10), pady=(8, 0))
            cell("day total", 1, fg=DIM, font=("Segoe UI", 8), pady=(8, 0))
            cell("{:,}".format(atotal), 2, fg=color, font=("Segoe UI Semibold", 10),
                 anchor="e", pady=(8, 0))
            r += 1
            for i, w in enumerate(wins, 1):
                now = w["current"]
                cell("    Window %d%s" % (i, "  ● now" if now else ""), 0,
                     fg=FG if now else DIM)
                cell("%s – %s" % (w["start"], w["end"]), 1, fg=FG if now else DIM)
                cell("{:,}".format(w["tokens"]), 2, fg=FG if now else DIM, anchor="e")
                r += 1

        tk.Frame(grid, bg=TRACK, height=1).grid(row=r, column=0, columnspan=3, sticky="we", pady=(10, 4))
        r += 1
        cell("All accounts", 0, font=("Segoe UI Semibold", 10))
        cell("total", 1, fg=DIM, font=("Segoe UI", 8))
        cell("{:,}".format(rep["total"]), 2, fg=GOLD, font=("Segoe UI Semibold", 10), anchor="e")

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    _lock = socket.socket()
    try:
        _lock.bind(("127.0.0.1", 49733))
        _lock.listen(1)     # lets the dashboard see (and stop) this notch
    except OSError:
        sys.exit(0)  # already running
    App().run()
