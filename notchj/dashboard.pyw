"""Notch-J Dashboard - one tray icon that switches every notch on and off.

Click the tray icon -> a small panel with one smooth toggle per notch.
Turning a notch OFF ends its process, so anything it took over goes back to Windows at once
(Clip Notch gives Win+V back to the Windows clipboard). Turning it ON starts it again.
The dashboard remembers what you left on and restores that at login.

Esc or a click outside closes the panel.
"""
import ctypes
import json
import os
import queue
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
from ctypes import wintypes

APP = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, APP)
NOTCH_DIR = os.path.join(APP, "notches")
DATA_DIR = os.environ.get("NOTCHJ_DATA") or os.path.join(os.environ.get("APPDATA", APP), "Notch-J", "data")
os.makedirs(DATA_DIR, exist_ok=True)
CFG = os.path.join(DATA_DIR, "dashboard.json")
LOCK_PORT = 49730

# key, title, one-line hint, script, lock port
NOTCHES = [
    ("project", "Project Notch", "Pinned + recent Antigravity folders", "project_notch.pyw", 49731),
    ("clip", "Clip Notch", "Clipboard history · takes over Win+V", "clip_notch.pyw", 49734),
    ("chrome", "Chrome Profile Notch", "Open any Chrome profile in a click", "chrome_notch.pyw", 49732),
    ("meter", "Token Meter", "Today's Claude Code token usage", "token_meter.pyw", 49733),
    ("clock", "World Clock Notch", "Your time + client cities side by side", "clock_notch.pyw", 49735),
]
ICONS = {"project": "📁", "clip": "📋", "chrome": "🌐", "meter": "📊", "clock": "🕒"}

BG = "#14161c"
BAR = "#1c1f27"
ROW = "#1f232d"
ROW_HOVER = "#262b38"
TRACK_OFF = "#3a4152"
GREEN = "#5fcf8a"
FG = "#e6e9f0"
DIM = "#7d869a"
GOLD = "#ffc857"
W = 340

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.GetAncestor.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wintypes.UINT]
NO_WINDOW = 0x08000000


# ---------------------------------------------------------------- settings
def load_cfg():
    d = {"enabled": {k: True for k, *_ in NOTCHES}, "autostart": True}
    try:
        with open(CFG, "r", encoding="utf-8-sig") as f:
            saved = json.load(f)
        d["enabled"].update(saved.get("enabled", {}))
        d["autostart"] = saved.get("autostart", True)
    except Exception:
        pass
    return d


def save_cfg(cfg):
    try:
        with open(CFG, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except Exception:
        pass


# ---------------------------------------------------------------- start / stop / status
def runtime_exe():
    exe = sys.executable
    if os.path.basename(exe).lower() == "python.exe":           # dev run: use the windowless twin
        w = os.path.join(os.path.dirname(exe), "pythonw.exe")
        if os.path.exists(w):
            return w
    return exe


def is_running(port):
    """Every notch holds a localhost port while it runs (that is how it stays single-instance)."""
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", port))
        return False
    except OSError:
        return True
    finally:
        s.close()


def start_notch(item):
    _, _, _, script, port = item
    if is_running(port):
        return
    env = dict(os.environ, NOTCHJ_DATA=DATA_DIR)
    subprocess.Popen([runtime_exe(), os.path.join(NOTCH_DIR, script)], cwd=NOTCH_DIR, env=env,
                     creationflags=NO_WINDOW | 0x00000008 | 0x00000200, close_fds=True)


def pid_on_port(port):
    out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True,
                         creationflags=NO_WINDOW).stdout
    for line in out.splitlines():
        p = line.split()
        if len(p) >= 5 and p[3] == "LISTENING" and p[1] == "127.0.0.1:%d" % port:
            return int(p[4])
    return None


def ram_by_port():
    """{port: bytes} for every running notch, from one netstat call."""
    try:
        from core import ram_bytes
    except ImportError:
        return {}
    out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True,
                         creationflags=NO_WINDOW).stdout
    ports = {it[4]: it[0] for it in NOTCHES}
    res = {}
    for line in out.splitlines():
        p = line.split()
        if len(p) >= 5 and p[3] == "LISTENING" and p[1].startswith("127.0.0.1:"):
            try:
                port = int(p[1].split(":")[1])
            except ValueError:
                continue
            if port in ports:
                res[ports[port]] = ram_bytes(int(p[4]))
    return res


def stop_notch(item):
    port = item[4]
    for _ in range(3):
        pid = pid_on_port(port)
        if pid:
            h = kernel32.OpenProcess(0x0001 | 0x00100000, False, pid)   # TERMINATE | SYNCHRONIZE
            if h:
                kernel32.TerminateProcess(h, 0)
                kernel32.WaitForSingleObject(h, 3000)
                kernel32.CloseHandle(h)
        if not is_running(port):
            return
        time.sleep(0.2)


# ---------------------------------------------------------------- start with Windows
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def autostart_get():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, "Notch-J")
            return True
    except OSError:
        return False


def autostart_set(on):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            cmd = '"%s" "%s"' % (runtime_exe(), os.path.join(APP, "dashboard.pyw"))
            winreg.SetValueEx(k, "Notch-J", 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(k, "Notch-J")
            except OSError:
                pass


# ---------------------------------------------------------------- smooth toggle
def mix(a, b, t):
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(pa, pb))


class Toggle(tk.Canvas):
    WD, HT = 46, 24

    def __init__(self, parent, bg, command):
        super().__init__(parent, width=self.WD, height=self.HT, bg=bg, highlightthickness=0,
                         cursor="hand2")
        self.command = command
        self.pos = 0.0            # 0 = off, 1 = on (animated)
        self.goal = 0.0
        self._job = None
        self.bind("<Button-1>", lambda e: self.command(self.goal < 0.5))
        self.draw()

    def set(self, on, animate=True):
        self.goal = 1.0 if on else 0.0
        if not animate:
            self.pos = self.goal
            self.draw()
        elif self._job is None:
            self.step()

    def step(self):
        d = self.goal - self.pos
        if abs(d) < 0.02:
            self.pos = self.goal
            self._job = None
        else:
            self.pos += d * 0.28                      # ease-out
            self._job = self.after(14, self.step)
        self.draw()

    def draw(self):
        self.delete("all")
        w, h, r = self.WD, self.HT, self.HT / 2
        col = mix(TRACK_OFF, GREEN, self.pos)
        self.create_oval(0, 0, h, h, fill=col, outline=col)
        self.create_oval(w - h, 0, w, h, fill=col, outline=col)
        self.create_rectangle(r, 0, w - r, h, fill=col, outline=col)
        x = 3 + (w - h) * self.pos
        self.create_oval(x, 3, x + h - 6, h - 3, fill="#ffffff", outline="#ffffff")


# ---------------------------------------------------------------- the app
class Dashboard:
    def __init__(self):
        self.cfg = load_cfg()
        self.events = queue.Queue()
        self.busy = set()
        self.toggles = {}
        self.ram_lbls = {}
        self._ram = {}
        self.visible = False
        self._hid_at = 0.0
        self._esc_down = False

        r = self.root = tk.Tk()
        r.withdraw()
        r.overrideredirect(True)
        r.configure(bg=BG)
        r.attributes("-topmost", True)
        self.build()
        r.update_idletasks()
        self.hwnd = user32.GetAncestor(r.winfo_id(), 2) or r.winfo_id()
        ex = user32.GetWindowLongW(self.hwnd, -20)
        user32.SetWindowLongW(self.hwnd, -20, (ex | 0x80) & ~0x40000)   # tool window: no taskbar button

        self.single_instance_listener()
        self.start_tray()
        r.after(100, self.pump)
        r.after(1500, self.sync)
        threading.Thread(target=self.restore_enabled, daemon=True).start()

    # ---------------- startup
    def restore_enabled(self):
        for item in NOTCHES:
            if self.cfg["enabled"].get(item[0], True):
                try:
                    start_notch(item)
                except Exception:
                    pass

    def single_instance_listener(self):
        def run():
            while True:
                try:
                    c, _ = self.lock.accept()
                    c.close()
                    self.events.put("show")            # a second launch asks us to open
                except OSError:
                    return
        self.lock = LOCK
        threading.Thread(target=run, daemon=True).start()

    # ---------------- tray
    def start_tray(self):
        import pystray
        from icon import make_icon
        menu = pystray.Menu(
            pystray.MenuItem("Open dashboard", lambda *_: self.events.put("toggle"), default=True),
            pystray.MenuItem("Turn all notches off", lambda *_: self.events.put("all_off")),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit dashboard (notches keep running)", lambda *_: self.events.put("quit")),
            pystray.MenuItem("Quit and turn everything off", lambda *_: self.events.put("quit_all")),
        )
        self.tray = pystray.Icon("Notch-J", make_icon(64), "Notch-J", menu)
        self.tray.run_detached()

    # ---------------- panel
    def build(self):
        for w in self.root.winfo_children():
            w.destroy()
        head = tk.Frame(self.root, bg=BAR)
        head.pack(fill="x")
        tk.Label(head, text="  Notch-J", bg=BAR, fg=FG, font=("Segoe UI Semibold", 11),
                 pady=10).pack(side="left")
        self.count_lbl = tk.Label(head, text="", bg=BAR, fg=DIM, font=("Segoe UI", 9), padx=12)
        self.count_lbl.pack(side="right")

        for item in NOTCHES:
            key, title, hint = item[0], item[1], item[2]
            row = tk.Frame(self.root, bg=ROW)
            row.pack(fill="x", padx=8, pady=(6, 0))
            tk.Label(row, text=ICONS[key], bg=ROW, fg=FG, font=("Segoe UI Emoji", 15),
                     padx=10).pack(side="left")
            box = tk.Frame(row, bg=ROW)
            box.pack(side="left", fill="x", expand=True, pady=8)
            trow = tk.Frame(box, bg=ROW)
            trow.pack(fill="x")
            tk.Label(trow, text=title, bg=ROW, fg=FG, anchor="w",
                     font=("Segoe UI Semibold", 10)).pack(side="left")
            ram = tk.Label(trow, text="", bg=ROW, fg=DIM, font=("Segoe UI", 8))
            ram.pack(side="right", padx=(0, 4))
            self.ram_lbls[key] = ram
            tk.Label(box, text=hint, bg=ROW, fg=DIM, anchor="w", font=("Segoe UI", 8)).pack(fill="x")
            t = Toggle(row, ROW, lambda on, it=item: self.flip(it, on))
            t.pack(side="right", padx=12)

            self.toggles[key] = t

        foot = tk.Frame(self.root, bg=BG)
        foot.pack(fill="x", padx=8, pady=(10, 10))
        tk.Label(foot, text="Start with Windows", bg=BG, fg=DIM, font=("Segoe UI", 9),
                 padx=8).pack(side="left")
        self.auto_toggle = Toggle(foot, BG, self.flip_autostart)
        self.auto_toggle.pack(side="right", padx=4)
        self.auto_toggle.set(autostart_get(), animate=False)
        self.root.update_idletasks()

    def place(self):
        self.root.update_idletasks()
        rect = wintypes.RECT()
        user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)      # work area (above taskbar)
        h = self.root.winfo_reqheight()
        self.root.geometry("%dx%d+%d+%d" % (W, h, rect.right - W - 12, rect.bottom - h - 12))

    def show(self):
        self.refresh_states(animate=False)
        self.update_ram()
        self.place()
        self.root.deiconify()
        self.root.attributes("-topmost", True)
        user32.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040)
        self.visible = True

    def hide(self):
        self.root.withdraw()
        self.visible = False
        self._hid_at = time.time()

    # ---------------- state
    def running(self, item):
        return is_running(item[4])

    def refresh_states(self, animate=True):
        n = 0
        for item in NOTCHES:
            if item[0] in self.busy:
                n += 1 if self.toggles[item[0]].goal > 0.5 else 0
                continue
            on = self.running(item)
            n += on
            self.toggles[item[0]].set(on, animate)
        self.count_lbl.configure(text="%d of %d on" % (n, len(NOTCHES)))

    def update_ram(self):
        """RAM per notch, measured in a worker thread (netstat is slow), shown on the next tick."""
        def work():
            try:
                self._ram = ram_by_port()
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()

    def show_ram(self):
        from core import fmt_ram
        total = 0
        for key, lbl in self.ram_lbls.items():
            n = self._ram.get(key, 0)
            total += n
            lbl.configure(text=fmt_ram(n) if n else "")
        self.count_lbl.configure(text=self.count_lbl.cget("text").split("  ·")[0]
                                 + ("  ·  %s RAM" % fmt_ram(total) if total else ""))

    def sync(self):
        try:
            if self.visible:
                self.refresh_states()
                self._tick = getattr(self, "_tick", 0) + 1
                self.show_ram()
                if self._tick % 3 == 1:
                    self.update_ram()
        except Exception:
            pass
        self.root.after(1500, self.sync)

    def flip(self, item, on):
        key = item[0]
        if key in self.busy:
            return
        self.busy.add(key)
        self.toggles[key].set(on)
        self.cfg["enabled"][key] = on
        save_cfg(self.cfg)

        def work():
            try:
                start_notch(item) if on else stop_notch(item)
            except Exception:
                pass
            time.sleep(0.4 if on else 0)
            self.events.put(("done", key))
        threading.Thread(target=work, daemon=True).start()

    def flip_autostart(self, on):
        try:
            autostart_set(on)
        except OSError:
            on = not on
        self.cfg["autostart"] = on
        save_cfg(self.cfg)
        self.auto_toggle.set(on)

    def all_off(self):
        for item in NOTCHES:
            if self.running(item) or self.cfg["enabled"].get(item[0]):
                self.flip(item, False) if item[0] not in self.busy else None

    # ---------------- event loop
    def pump(self):
        try:
            while True:
                ev = self.events.get_nowait()
                if ev == "toggle":
                    if self.visible:
                        self.hide()
                    elif time.time() - self._hid_at > 0.35:       # ignore the click that just closed it
                        self.show()
                elif ev == "show":
                    self.show()
                elif ev == "all_off":
                    self.all_off()
                elif ev == "quit":
                    self.quit()
                elif ev == "quit_all":
                    for item in NOTCHES:
                        stop_notch(item)
                    self.quit()
                elif isinstance(ev, tuple) and ev[0] == "done":
                    self.busy.discard(ev[1])
                    if self.visible:
                        self.refresh_states()
        except queue.Empty:
            pass
        self.watch_dismiss()
        self.root.after(60, self.pump)

    def watch_dismiss(self):
        """Esc, or a click anywhere outside the panel, closes it (reads key/button state only)."""
        if not self.visible:
            self._esc_down = False
            return
        ks = user32.GetAsyncKeyState(0x1B)
        down = bool(ks & 0x8000)
        esc = (down and not self._esc_down) or bool(ks & 1)
        self._esc_down = down
        click = bool(user32.GetAsyncKeyState(0x01) & 0x8000)
        if click:
            px, py = self.root.winfo_pointerxy()
            x, y = self.root.winfo_rootx(), self.root.winfo_rooty()
            inside = x <= px < x + self.root.winfo_width() and y <= py < y + self.root.winfo_height()
            if not inside:
                self.hide()
                return
        if esc:
            self.hide()

    def quit(self):
        try:
            self.tray.stop()
        except Exception:
            pass
        self.root.after(50, self.root.destroy)

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    LOCK = socket.socket()
    try:
        LOCK.bind(("127.0.0.1", LOCK_PORT))
        LOCK.listen(5)
    except OSError:
        try:                                   # already running: ask it to open its panel
            c = socket.create_connection(("127.0.0.1", LOCK_PORT), timeout=1)
            c.close()
        except OSError:
            pass
        sys.exit(0)
    Dashboard().run()
