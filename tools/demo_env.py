"""Builds a throw-away demo environment (fake profiles, folders, tokens and clips) so screenshots
never show real data, and starts every notch from a patched copy on spare ports.

    python tools/demo_env.py build    # create the demo data + start the demo notches
    python tools/demo_env.py stop     # stop them and delete everything
"""
import datetime as dt
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO = os.path.join(os.environ.get("TEMP", "."), "notchj-demo")
FOLDERS = r"C:\NJdemo\Projects"
RUNTIME = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Notch-J", "runtime", "Notch-J.exe")
SCRIPTS = ["project_notch", "clip_notch", "chrome_notch", "token_meter", "clock_notch"]


def w(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def build():
    shutil.rmtree(DEMO, ignore_errors=True)
    app = os.path.join(DEMO, "app")
    shutil.copytree(os.path.join(ROOT, "notchj"), app, ignore=shutil.ignore_patterns("__pycache__", "dashboard.pyw"))
    for n in SCRIPTS:                                            # spare ports: never clash with a real install
        p = os.path.join(app, "notches", n + ".pyw")
        s = open(p, encoding="utf-8").read()
        open(p, "w", encoding="utf-8").write(re.sub(r"4973([1-5])", r"4983\1", s))
    data = os.path.join(DEMO, "data")

    # ---- Project notch: fake folders + fake Antigravity history
    names = ["landing-page", "mobile-app", "client-portal", "ai-notes", "invoice-tool", "blog-engine",
             "game-jam", "dotfiles", "shop-backend"]
    for n in names:
        os.makedirs(os.path.join(FOLDERS, n), exist_ok=True)
    pinned = [os.path.join(FOLDERS, n) for n in names[:3]]
    entries = [{"folderUri": "file:///c%3A/NJdemo/Projects/" + n} for n in names[3:]]
    db = os.path.join(DEMO, "state.vscdb")
    con = sqlite3.connect(db)
    con.execute("create table ItemTable (key text unique, value blob)")
    con.execute("insert into ItemTable values (?,?)", ("history.recentlyOpenedPathsList", json.dumps({"entries": entries})))
    con.commit()
    con.close()
    w(os.path.join(data, "project", "config.json"), json.dumps(
        {"pinned": pinned, "collapsed": False, "pin_top": True, "w": 320, "h": 440}))

    # ---- Chrome notch: fake profiles
    people = [("Work", "alex@example.com"), ("Personal", "alex.home@example.com"), ("Clients", "studio@example.com"),
              ("Side project", "alex.dev@example.com"), ("Guest", "")]
    cache = {("Default" if i == 0 else "Profile %d" % i): {"name": n, "user_name": e}
             for i, (n, e) in enumerate(people)}
    w(os.path.join(DEMO, "chrome", "Local State"), json.dumps({"profile": {"info_cache": cache}}))
    w(os.path.join(data, "chrome", "config.json"), json.dumps({"expanded": True, "pin_top": True}))

    # ---- Token meter: fake Claude Code transcripts for two fake accounts
    home = os.path.join(DEMO, "home")
    now = time.time()
    A, B = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
    w(os.path.join(home, ".claude.json"), json.dumps({"oauthAccount": {"accountUuid": A, "emailAddress": "alex@example.com"}}))
    w(os.path.join(home, ".claude", "backups", ".claude.json.backup.%d" % int((now - 3 * 86400) * 1000)),
      json.dumps({"oauthAccount": {"accountUuid": B, "emailAddress": "studio@example.com"}}))
    switch = now - 2.2 * 3600
    w(os.path.join(data, "meter", "logins.json"), json.dumps([[now - 3 * 86400, B], [switch, A]]))
    midnight = dt.datetime.combine(dt.date.today(), dt.time.min).timestamp()
    lines, k = [], 0
    for ago, tokens in [(5.4, 180000), (5.2, 240000), (4.9, 160000), (4.6, 310000), (4.2, 120000), (3.1, 90000), (2.6, 260000),
                        (2.0, 330000), (1.7, 410000), (1.2, 280000), (0.6, 350000), (0.2, 190000)]:
        t = now - ago * 3600
        if t < midnight + 60:
            t = midnight + 60 + k * 30
        k += 1
        lines.append(json.dumps({"type": "assistant", "requestId": "r%d" % k,
                                 "timestamp": dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat().replace("+00:00", "Z"),
                                 "message": {"id": "m%d" % k, "usage": {"input_tokens": tokens // 10, "output_tokens": tokens // 5,
                                                                         "cache_creation_input_tokens": tokens - tokens // 10 - tokens // 5}}}))
    w(os.path.join(home, ".claude", "projects", "demo", "chat.jsonl"), "\n".join(lines) + "\n")
    w(os.path.join(data, "meter", "config.json"), json.dumps({"expanded": True, "pin_top": True}))

    # ---- Clock notch
    w(os.path.join(data, "clock", "config.json"), json.dumps({"expanded": True, "pin_top": True, "h24": False, "zones": [
        {"name": "Los Angeles", "sub": "California, USA", "tz": "America/Los_Angeles"},
        {"name": "Miami", "sub": "Florida, USA", "tz": "America/New_York"},
        {"name": "London", "sub": "United Kingdom", "tz": "Europe/London"}]}))

    # ---- Clip notch: fake history (paused so it never records your real clipboard)
    os.makedirs(os.path.join(data, "clip"), exist_ok=True)
    import importlib.util
    spec = importlib.util.spec_from_file_location("clipmod", os.path.join(app, "notches", "clip_notch.pyw"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.DB_PATH = os.path.join(data, "clip", "history.db")
    st = m.Store()
    items = ["https://github.com/your-name/awesome-project", "Meeting moved to Thursday 4 PM - please confirm",
             "SELECT name, email FROM customers WHERE active = 1 ORDER BY created_at DESC;",
             "Invoice #1042 - 3 x design review - $450.00", "alex@example.com",
             "npm install && npm run build", "Remember: renew the domain before the 15th",
             "Thanks for the quick reply! I'll send the files over tonight.", "192.168.1.42:8080",
             "The quick brown fox jumps over the lazy dog"]
    for i, t in enumerate(reversed(items)):
        st.add_text(t)
        time.sleep(0.02)
    ids = [r[0] for r in st.list("", 50)]
    st.save_to(ids[4], 1)       # alex@example.com -> VIP
    st.save_to(ids[1], 1)       # invoice line -> VIP
    st.db.commit()
    st.checkpoint()
    st.db.close()
    w(os.path.join(data, "clip", "config.json"), json.dumps({"expanded": True, "pin_top": True, "paused": True, "stay_open": False}))

    # ---- start
    env = dict(os.environ, NOTCHJ_DATA=data, NOTCHJ_CHROME_DIR=os.path.join(DEMO, "chrome"),
               NOTCHJ_CLAUDE_HOME=home, NOTCHJ_ANTIGRAVITY_DB=db, TEMP=os.path.join(DEMO, "tmp"), TMP=os.path.join(DEMO, "tmp"))
    os.makedirs(env["TEMP"], exist_ok=True)
    for n in SCRIPTS:
        subprocess.Popen([RUNTIME, os.path.join(app, "notches", n + ".pyw")], cwd=os.path.join(app, "notches"), env=env,
                         creationflags=0x08000000 | 0x00000008)
    print("demo notches started in", DEMO)


def stop():
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          "Get-CimInstance Win32_Process -Filter \"Name='Notch-J.exe'\" | Where-Object { $_.CommandLine -like '*notchj-demo*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"],
                         capture_output=True, text=True)
    time.sleep(1)
    shutil.rmtree(DEMO, ignore_errors=True)
    shutil.rmtree(r"C:\NJdemo", ignore_errors=True)
    print("demo stopped and removed")


if __name__ == "__main__":
    {"build": build, "stop": stop}[sys.argv[1]]()
