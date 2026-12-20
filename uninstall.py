"""Notch-J uninstaller.   python uninstall.py            remove the app, keep your data
                        python uninstall.py --purge    also delete settings + clipboard history

Stopping Clip Notch hands Win+V straight back to Windows.
"""
import argparse
import os
import shutil
import subprocess

ap = argparse.ArgumentParser()
ap.add_argument("--purge", action="store_true", help="also delete %APPDATA%\\Notch-J (settings, clipboard history)")
ap.add_argument("--install-dir", default=os.path.join(os.environ["LOCALAPPDATA"], "Notch-J"))
a = ap.parse_args()

subprocess.call(["taskkill", "/F", "/IM", "Notch-J.exe"], stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, creationflags=0x08000000)

import winreg  # noqa: E402
try:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                        winreg.KEY_SET_VALUE) as k:
        winreg.DeleteValue(k, "Notch-J")
except OSError:
    pass

for folder in (os.path.join(os.environ["USERPROFILE"], "Desktop"),
               os.path.join(os.environ["APPDATA"], "Microsoft", "Windows", "Start Menu", "Programs")):
    p = os.path.join(folder, "Notch-J.lnk")
    if os.path.exists(p):
        os.remove(p)

shutil.rmtree(a.install_dir, ignore_errors=True)
data = os.path.join(os.environ["APPDATA"], "Notch-J")
if a.purge:
    shutil.rmtree(data, ignore_errors=True)
    print("Removed Notch-J and all its data.")
else:
    print("Removed Notch-J. Your settings and clipboard history are kept in:\n  " + data +
          "\n(run again with --purge to delete them too)")
