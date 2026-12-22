<div align="center">

<img src="docs/img/hero.png" alt="Notch-J: five little widgets docked to the edges of a Windows screen" width="100%">

# Notch-J

**Some of my personally handmade notches, built to make working on Windows a little easier.**
I made these for my own desk, they saved me clicks every single day, so now they're yours too.

![Windows 10/11](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?logo=windows&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![No account](https://img.shields.io/badge/account-none-5fcf8a)
![No network](https://img.shields.io/badge/network-never-5ee7ff)
![License](https://img.shields.io/badge/license-MIT-ffd166)

</div>

---

## What is a "notch"?

A notch is a tiny panel that sits **flush against the edge of your screen**, like the notch on a phone.
Click its header and it unfolds. Click again (or press `Esc`) and it folds back into a small pill.
They stay out of your way until you need them, they can't be dragged around by accident, and they
remember how you left them.

There are **five notches** and **one tray dashboard** to switch them on and off:

| | Notch | Lives at | What it does |
|---|---|---|---|
| 📁 | **Project Notch** | top, middle | Your Antigravity project folders: pin favourites, open recents in one click |
| 📋 | **Clip Notch** | top | Unlimited clipboard history that takes over `Win+V`, with VIP tab, lists and `1`-`9` quick paste |
| 🌐 | **Chrome Profile Notch** | top, right | Open any Chrome profile in one click |
| ⚡ | **Token Meter** | right wall, middle | How many Claude Code tokens you used today, per account |
| 🕒 | **World Clock Notch** | bottom, right (above the taskbar) | Your time plus up to 6 other cities in one row, with open/closed business hours |
| 🎛️ | **Dashboard** | system tray | Smooth on/off switch for every notch, plus RAM use |

Don't use Chrome, Antigravity or Claude Code? No problem: switch those notches off in the dashboard
and use the rest. Every notch is independent.

---

## ⚡ Setup in 3 steps (about 2 minutes)

> You need **Windows 10 or 11** and **Python 3.10 or newer**.
> No Python yet? Get it from [python.org/downloads](https://www.python.org/downloads/) and on the first
> installer screen **tick "Add python.exe to PATH"** (and leave "tcl/tk" ticked, it is by default).

**1. Download**
Click the green **Code** button at the top of this page, then **Download ZIP**, and unzip it anywhere.
(Or, if you use git: `git clone https://github.com/Jay-Prajapati-IT/Project-J-notch.git`)

**2. Install**
Open the unzipped folder and **double-click `install.bat`**.
A black window appears, installs a few small packages and says **Done**. No admin rights needed.

**3. Look at your system tray**
Find the Notch-J icon next to your clock (click the little `^` if it is hidden) and click it.
Flip the switches. That's it, your notches are alive. 🎉

They also start by themselves every time you log in to Windows (you can turn that off in the dashboard).

---

## 🤖 Let your AI agent set it all up

Use Claude Code, Codex, Cursor or any AI agent that can run commands on your PC? Copy this prompt, paste it
to your agent, and it does the whole setup for you:

````text
Set up Notch-J on my Windows PC from https://github.com/Jay-Prajapati-IT/Project-J-notch

1. Clone the repo (or download the ZIP) into a normal folder such as Documents\Project-J-notch.
2. Read README.md, install.py and uninstall.py first, and tell me in two lines what the installer will do.
3. Check that Python 3.10+ with tkinter is installed (python --version, python -c "import tkinter").
   If it is missing, tell me how to install it from python.org (tick "Add python.exe to PATH") and wait.
4. Run: python install.py   (no admin rights are needed, do not use admin).
5. When it finishes, run: python "%LOCALAPPDATA%\Notch-J\app\verify.py"   and show me the result (it should end with CLEAN).
6. Tell me to click the Notch-J tray icon (near the clock, under the ^ arrow) and switch on the notches I want.
   If I do not use Chrome, Antigravity IDE or Claude Code, remind me I can switch those notches off.
Do not change any other settings on my PC and do not send my data anywhere.
````

The agent only runs the same installer you would run yourself, and `verify.py` proves afterwards that
everything on your PC is exactly what is in this repo.

<details>
<summary><b>What exactly does the installer do?</b></summary>

Everything stays inside your own user profile:

1. installs three Python packages: `Pillow`, `pystray`, `tzdata`
2. copies the app to `%LOCALAPPDATA%\Notch-J\app`
3. makes `Notch-J.exe`: an untouched, still-signed copy of Python's own `pythonw.exe`, so every notch shows
   up in Task Manager under **one clear name**
4. creates a *Notch-J* shortcut on your Desktop and Start menu
5. turns on "start with Windows" and launches the dashboard

Your settings and clipboard history live in `%APPDATA%\Notch-J\data`, never in the install folder.
</details>

<details>
<summary><b>Prefer the command line?</b></summary>

```bat
git clone https://github.com/Jay-Prajapati-IT/Project-J-notch.git
cd Project-J-notch
python install.py
```
Options: `--no-start` (install without launching), `--no-shortcuts`, `--install-dir <folder>`.
</details>

---

## 🎛️ The Dashboard

<img src="docs/img/feature-dashboard.png" alt="The Notch-J dashboard with one smooth switch per notch" width="100%">

Click the tray icon to open it. Flip a switch to start or stop a notch. Switching a notch **off really
stops it**, and anything it took over is handed back (turn Clip Notch off and the normal Windows `Win+V`
returns). Right-click the tray icon for *Turn all off* and *Quit*.

---

## 📋 Clip Notch

<img src="docs/img/feature-clip.png" alt="Clip Notch with numbered callouts" width="100%">

Press **`Win+V`** and your whole clipboard history opens, whatever app you are in.

- **Never forgets** until you delete things yourself. Scroll or press `↓` through thousands of copies.
  The list loads more as you go, so it stays light.
- **Paste with the keyboard:** `↑` `↓` then `Enter`, or just press **`1`-`9`** to paste the 1st-9th item right away.
- **Keep open** switch: turn it on to paste many things in a row. The panel stays until you press `Esc`.
- **VIP tab:** right-click any copy → **Add to VIP**. VIP copies are separate copies that survive deleting
  or clearing your history.
- **Your own lists:** press **＋** next to the tabs to make a list (rename or delete it with right-click on its tab),
  then right-click a copy → **Add to list**.
- **Colour tiers** show how full your history is: normal under 200, then 🟡 200+, 🟢 400+, 🔴 600+, 🟣 800+.
- **Safety nets:** *clear all* keeps a copy for 24 hours, and a daily backup is made automatically.
- Copies flagged "private" by password managers are skipped. The ⏸ button pauses recording.

All of it is stored only on your PC.

---

## 📁 Project Notch

<img src="docs/img/feature-project.png" alt="Project Notch with numbered callouts" width="100%">

Reads the recent folders straight from **Antigravity IDE** and lists them. **Star** a folder to pin it to the
top, drag the handle to reorder, press **＋** to pin any folder from your PC. One click opens it in Antigravity.

---

## 🌐 Chrome Profile Notch

<img src="docs/img/feature-chrome.png" alt="Chrome Profile Notch with numbered callouts" width="100%">

A coloured avatar for each Chrome profile on the PC. One click opens Chrome already signed in as that profile.

---

## ⚡ Token Meter

<img src="docs/img/feature-tokens.png" alt="Token Meter with numbered callouts" width="100%">

Counts the tokens you used **today** in [Claude Code](https://claude.com/claude-code) on this PC, split by
account and by 5-hour window. It resets at midnight. It only reads Claude Code's own local transcript files
(`~/.claude/projects`), it never talks to anyone. Folded, it is a slim vertical tab lying along the right wall.

---

## 🕒 World Clock Notch

<img src="docs/img/feature-clock.png" alt="World Clock Notch with numbered callouts" width="100%">

Your own time first, then the cities you add, side by side in **one row (up to 7 clocks)**. Each card shows
whether it is **business hours** (Mon-Fri, 9-18) there, day or night, and the gap to your time.
Press **＋ Add clock** and pick from ~50 cities, or type any time-zone name such as `Asia/Tokyo`.

---

## ⌨️ Shortcuts and little tricks

| You do | What happens |
|---|---|
| **Click a notch's header** | Fold / unfold it |
| **`Esc`** (once) | Folds **every** open notch, wherever your pointer is |
| **`Esc`** (again) | Unpinned notches sink behind your windows |
| **Hold `Left Alt` for 2 seconds** | Lifts all *unpinned* notches above every window so you can reach them |
| **Hold `Right Alt` for 2 seconds** | Sends them back behind your windows |
| **`Win+V`** | Opens Clip Notch (instead of Windows' own clipboard panel) |
| **`1`-`9`** (panel open) | Pastes that item |
| **`Ctrl` + `1`-`9` + `V`** | Pastes the first N copies at once (`Ctrl+3+V` = the first 3), texts one per line |
| **📌 / 📍 button** | 📌 pinned = always above everything, 📍 unpinned = sits behind your apps |
| **`Win+D`** (show desktop) | Notches stay visible, they are not minimised |

Notches have no close button and can't be dragged. That is on purpose: they just stay where they belong.

---

## 🔒 Privacy and safety

- **No account, no cloud, no network.** Nothing is ever sent anywhere.
- It has no hidden helper: every process is called `Notch-J.exe` and runs one of the scripts in this repo.
- Want proof? Run the built-in checker any time:

  ```bat
  python "%LOCALAPPDATA%\Notch-J\app\verify.py"
  ```

  It checks that every file still matches its recorded fingerprint, that `Notch-J.exe` still carries Python's
  valid signature, that only the known scripts are running, and that **none of them has a connection to the
  outside world**. It ends with `CLEAN` when all is well.
- It only watches the shortcut keys it needs (`Esc`, `Alt`, `Win+V` and, while the clip panel is open, `1`-`9`).
  Nothing you type is recorded.

---

## 🧰 Troubleshooting

| Problem | Fix |
|---|---|
| *"Python 3.10+ is required"* | Install Python from python.org and tick **Add python.exe to PATH**, then run `install.bat` again |
| *Tkinter / tcl missing* | Re-run the Python installer → **Modify** → make sure **tcl/tk and IDLE** is ticked |
| I don't see the tray icon | Click the small `^` next to the clock; drag the icon out to keep it visible |
| `Win+V` still shows the Windows panel | Check Clip Notch is **on** in the dashboard. Turn it off and on again |
| A notch is hidden behind my windows | It is unpinned (📍). Hold **Left Alt** for 2 s, or click 📍 to pin it (📌) |
| Chrome / Antigravity notch is empty | Those notches read the apps' own files; install and open the app once. Don't need it? Switch it off |
| Windows SmartScreen warning | Notch-J is plain, readable Python scripts. If Windows asks about `install.bat`, choose *More info → Run anyway* (read it first, it is short) |

---

## 🗑️ Uninstall

Double-click **`uninstall.bat`**. It removes the app and gives `Win+V` back to Windows. Your clipboard
history and settings are kept; to wipe those too, run `python uninstall.py --purge`.

---

## 🛠️ For tinkerers

```
install.py / uninstall.py     installer and uninstaller
notchj/
  dashboard.pyw               tray icon and switches
  core.py                     shared behaviour (Alt raise, Esc, RAM badge)
  verify.py                   the CLEAN check
  notches/                    one script per notch
tools/                        demo-data + screenshot tools used to make the pictures above
```

Every notch is one small, readable Python/tkinter file. Fork it, change the colours, make your own notch.
The screenshots here are generated from fake demo data with `tools/demo_env.py`, `tools/capture.py` and
`tools/make_art.py`.

---

## ❤️ Why this exists

I kept wishing Windows had small, quiet helpers on the edges of the screen, so I built them one by one, each
exactly how I wanted it. If one of them makes your day a bit easier too, that makes me really happy.
Found a bug or have an idea for another notch? Open an issue.

Made by hand by **Jay**. Released under the [MIT license](LICENSE), use it, change it, share it.
