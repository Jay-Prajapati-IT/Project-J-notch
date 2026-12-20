"""Notch-J verifier.   python verify.py            check
                      python verify.py --update   re-record hashes (after you edit a file on purpose)

A process called Notch-J.exe proves nothing by name alone, so "clean" means ALL of:
  1. every installed Notch-J file still has the SHA-256 recorded in manifest.json
  2. Notch-J.exe still carries Python's valid Python Software Foundation signature
  3. every RUNNING Notch-J.exe is the one from this install and runs one of the known scripts
  4. none of them has a connection to anything outside this PC
Exit code 0 = clean, 1 = something is off (details printed).
"""
import hashlib
import json
import os
import subprocess
import sys

APP = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(APP)                      # <install dir>  (app\ and runtime\ live inside)
RUNTIME = os.path.join(ROOT, "runtime")
EXE = os.path.join(RUNTIME, "Notch-J.exe")
MANIFEST = os.path.join(ROOT, "manifest.json")
SCRIPTS = {
    "Dashboard": os.path.join(APP, "dashboard.pyw"),
    "Project Notch": os.path.join(APP, "notches", "project_notch.pyw"),
    "Clip Notch": os.path.join(APP, "notches", "clip_notch.pyw"),
    "Chrome Profile Notch": os.path.join(APP, "notches", "chrome_notch.pyw"),
    "Token Meter": os.path.join(APP, "notches", "token_meter.pyw"),
    "World Clock Notch": os.path.join(APP, "notches", "clock_notch.pyw"),
}


def tracked_files():
    files = [os.path.join(RUNTIME, n) for n in os.listdir(RUNTIME)] if os.path.isdir(RUNTIME) else []
    for base, _, names in os.walk(APP):
        if "__pycache__" in base:
            continue
        files += [os.path.join(base, n) for n in names if n.endswith((".py", ".pyw"))]
    return sorted(files)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ps(cmd):
    r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True,
                       creationflags=0x08000000)
    return r.stdout.strip()


def main():
    if "--update" in sys.argv:
        data = {p: sha256(p) for p in tracked_files()}
        with open(MANIFEST, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        print("manifest updated for %d files" % len(data))
        return 0

    problems = []
    try:
        with open(MANIFEST, encoding="utf-8") as f:
            known = json.load(f)
    except Exception:
        print("no manifest.json - run:  python verify.py --update")
        return 1

    files = tracked_files()
    for p in files:
        if p not in known:
            problems.append("NEW file not in the manifest: " + p)
        elif known[p] != sha256(p):
            problems.append("CHANGED since recorded (edit or tampering): " + p)
    for p in known:
        if not os.path.exists(p):
            problems.append("MISSING file: " + p)

    sig = ps("(Get-AuthenticodeSignature '%s') | ForEach-Object { $_.Status.ToString() + '|' + $_.SignerCertificate.Subject }" % EXE)
    if not sig.startswith("Valid") or "Python Software Foundation" not in sig:
        problems.append("Notch-J.exe is not carrying the valid Python Software Foundation signature: " + sig)

    raw = ps("Get-CimInstance Win32_Process -Filter \"Name='Notch-J.exe'\" | "
             "Select ProcessId,ExecutablePath,CommandLine | ConvertTo-Json -Compress")
    procs = json.loads(raw) if raw else []
    if isinstance(procs, dict):
        procs = [procs]
    running = []
    for p in procs:
        exe = os.path.normcase(p.get("ExecutablePath") or "")
        cmd = (p.get("CommandLine") or "").replace('"', "").lower()
        if exe != os.path.normcase(EXE):
            problems.append("IMPOSTOR: a Notch-J.exe running from the wrong place: %s (pid %s)"
                            % (p.get("ExecutablePath"), p["ProcessId"]))
            continue
        match = [n for n, s in SCRIPTS.items() if s.lower() in cmd]
        if not match:
            problems.append("UNKNOWN script in a Notch-J.exe process (pid %s): %s" % (p["ProcessId"], p.get("CommandLine")))
            continue
        running.append((p["ProcessId"], match[0]))
        conns = ps("Get-NetTCPConnection -OwningProcess %s -ErrorAction SilentlyContinue | "
                   "Where-Object { $_.RemoteAddress -notin '127.0.0.1','::1','0.0.0.0','::' } | "
                   "Select -ExpandProperty RemoteAddress" % p["ProcessId"])
        if conns:
            problems.append("NETWORK: pid %s (%s) talks to: %s" % (p["ProcessId"], match[0], conns.replace("\n", ", ")))

    for pid, name in sorted(running):
        print("  running  pid %-6s %s" % (pid, name))
    if problems:
        print("\nNOT CLEAN:")
        for x in problems:
            print("  - " + x)
        return 1
    print("\nCLEAN: %d files match, signature valid, %d Notch-J process(es) verified, no outside network."
          % (len(files), len(running)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
