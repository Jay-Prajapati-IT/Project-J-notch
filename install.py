"""Notch-J installer.  Run:  python install.py        (or double-click install.bat)

What it does (everything stays in your user profile, no admin rights):
  1. installs the Python packages Notch-J needs (Pillow, pystray, tzdata)
  2. copies the app to  %LOCALAPPDATA%\\Notch-J\\app
  3. builds  %LOCALAPPDATA%\\Notch-J\\runtime\\Notch-J.exe  - an unmodified, still-signed copy of
     Python's own pythonw.exe, so every Notch-J process shows up under ONE recognisable name
  4. makes a "Notch-J" shortcut on the Desktop and in the Start menu
  5. turns on "start with Windows" and launches the dashboard (tray icon)

Your settings and clipboard history live in  %APPDATA%\\Notch-J\\data  (never in this folder).
"""
import argparse
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "notchj")


def say(msg):
    print(msg, flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--install-dir", default=os.path.join(os.environ["LOCALAPPDATA"], "Notch-J"))
    ap.add_argument("--no-start", action="store_true", help="install but do not launch")
    ap.add_argument("--no-shortcuts", action="store_true")
    a = ap.parse_args()

    if sys.platform != "win32":
        sys.exit("Notch-J is Windows-only.")
    if sys.version_info < (3, 10):
        sys.exit("Python 3.10 or newer is required (python.org installer, with tcl/tk).")
    try:
        import tkinter  # noqa: F401
    except ImportError:
        sys.exit("This Python has no tkinter. Re-run the python.org installer and tick 'tcl/tk and IDLE'.")

    root = a.install_dir
    app = os.path.join(root, "app")
    runtime = os.path.join(root, "runtime")

    say("1/5  Installing packages (Pillow, pystray, tzdata)...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                           "-r", os.path.join(HERE, "requirements.txt")])

    say("2/5  Stopping any running Notch-J, copying the app to " + app)
    stop_running(runtime)
    if os.path.isdir(app):
        shutil.rmtree(app)
    shutil.copytree(SRC, app, ignore=shutil.ignore_patterns("__pycache__"))

    say("3/5  Building the Notch-J.exe runtime")
    build_runtime(runtime)

    ico = os.path.join(app, "notch-j.ico")
    sys.path.insert(0, SRC)
    from icon import make_icon
    make_icon(256).save(ico, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])

    exe = os.path.join(runtime, "Notch-J.exe")
    dash = os.path.join(app, "dashboard.pyw")
    if not a.no_shortcuts:
        say("4/5  Creating shortcuts")
        for folder in (os.path.join(os.environ["USERPROFILE"], "Desktop"),
                       os.path.join(os.environ["APPDATA"], "Microsoft", "Windows", "Start Menu", "Programs")):
            make_shortcut(os.path.join(folder, "Notch-J.lnk"), exe, '"%s"' % dash, app, ico)
    else:
        say("4/5  Skipping shortcuts")

    say("5/5  Recording file hashes for verify.py, enabling start-with-Windows")
    rc = subprocess.call([exe, "-c", "import tkinter, PIL, pystray, zoneinfo; zoneinfo.ZoneInfo('America/Los_Angeles')"], creationflags=0x08000000)
    if rc != 0:
        sys.exit("The Notch-J.exe runtime could not import its packages (tkinter/Pillow/pystray).")
    subprocess.check_call([sys.executable, os.path.join(app, "verify.py"), "--update"])
    import winreg
import utils.transport
import utils.session
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
        winreg.SetValueEx(k, "Notch-J", 0, winreg.REG_SZ, '"%s" "%s"' % (exe, dash))

    if not a.no_start:
        subprocess.Popen([exe, dash], cwd=app, creationflags=0x08000000 | 0x00000008)
        say("\nDone. Look for the Notch-J icon in your system tray (click ^ if it is hidden).")
    else:
        say("\nDone (not started).")


def stop_running(runtime):
    """Ends Notch-J processes from a previous install so files can be replaced."""
    exe = os.path.join(runtime, "Notch-J.exe")
    if os.path.exists(exe):
        subprocess.call(["taskkill", "/F", "/IM", "Notch-J.exe"], stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL, creationflags=0x08000000)


def build_runtime(runtime):
    os.makedirs(runtime, exist_ok=True)
    base = sys.base_prefix
    pyw = os.path.join(base, "pythonw.exe")
    if not os.path.exists(pyw):
        sys.exit("Could not find pythonw.exe in " + base)
    shutil.copy2(pyw, os.path.join(runtime, "Notch-J.exe"))
    ver = "%d%d" % sys.version_info[:2]
    for name in ("python%s.dll" % ver, "python3.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        p = os.path.join(base, name)
        if os.path.exists(p):
            shutil.copy2(p, os.path.join(runtime, name))
    with open(os.path.join(runtime, "pyvenv.cfg"), "w", encoding="utf-8") as f:
        f.write("home = %s\ninclude-system-site-packages = true\nversion = %d.%d.%d\n"
                % ((base,) + sys.version_info[:3]))


def make_shortcut(path, target, args, workdir, icon):
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');"
          "$s.TargetPath='%s';$s.Arguments='%s';$s.WorkingDirectory='%s';$s.IconLocation='%s';"
          "$s.Description='Notch-J dashboard';$s.Save()") % tuple(
              x.replace("'", "''") for x in (path, target, args, workdir, icon))
    subprocess.check_call(["powershell", "-NoProfile", "-Command", ps], creationflags=0x08000000)


if __name__ == "__main__":
    main()
