"""Turns the raw demo captures in docs/img/raw into the README artwork in docs/img.
    python tools/make_art.py
"""
import os
import random

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
IMG = os.path.join(os.path.dirname(HERE), "docs", "img")
RAW = os.path.join(IMG, "raw")
FONTS = r"C:\Windows\Fonts"
CYAN, PINK, GOLD, GREEN, VIOLET = (94, 231, 255), (255, 94, 203), (255, 209, 102), (95, 207, 138), (179, 136, 255)


def font(size, bold=False):
    return ImageFont.truetype(os.path.join(FONTS, "segoeuib.ttf" if bold else "segoeui.ttf"), size)


def backdrop(w, h, seed=1):
    top, bot = (13, 14, 30), (32, 14, 52)
    bg = Image.new("RGB", (w, h))
    px = ImageDraw.Draw(bg)
    for y in range(h):
        t = y / h
        px.line([(0, y), (w, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bot)))
    rnd = random.Random(seed)
    glow = Image.new("RGB", (w, h), (0, 0, 0))
    g = ImageDraw.Draw(glow)
    for col, (cx, cy, r) in ((PINK, (w * 0.85, h * 0.15, h * 0.45)), (CYAN, (w * 0.1, h * 0.95, h * 0.5)), (VIOLET, (w * 0.5, h * 0.4, h * 0.3))):
        g.ellipse([cx - r, cy - r, cx + r, cy + r], fill=tuple(c // 5 for c in col))
    glow = glow.filter(ImageFilter.GaussianBlur(h * 0.18))
    from PIL import ImageChops
    bg = ImageChops.add(bg, glow)
    d = ImageDraw.Draw(bg)
    for _ in range(int(w * h / 9000)):                      # tiny star dust
        x, y = rnd.randrange(w), rnd.randrange(h)
        c = rnd.randrange(60, 150)
        d.point((x, y), fill=(c, c, c + 40))
    return bg


def rounded(im, radius=14):
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, im.width - 1, im.height - 1], radius, fill=255)
    out = im.convert("RGBA")
    out.putalpha(m)
    return out


def place_neon(bg, shot, xy, color, scale=1.0, radius=14):
    if scale != 1.0:
        shot = shot.resize((int(shot.width * scale), int(shot.height * scale)), Image.LANCZOS)
    card = rounded(shot, radius)
    x, y = xy
    halo = Image.new("RGBA", bg.size, (0, 0, 0, 0))
    ImageDraw.Draw(halo).rounded_rectangle([x - 3, y - 3, x + card.width + 3, y + card.height + 3], radius + 3, fill=color + (170,))
    halo = halo.filter(ImageFilter.GaussianBlur(14))
    bg.alpha_composite(halo)
    shadow = Image.new("RGBA", bg.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([x + 8, y + 14, x + card.width + 8, y + card.height + 14], radius, fill=(0, 0, 0, 150))
    bg.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(10)))
    ring = Image.new("RGBA", bg.size, (0, 0, 0, 0))
    ImageDraw.Draw(ring).rounded_rectangle([x - 2, y - 2, x + card.width + 1, y + card.height + 1], radius + 2, outline=color + (255,), width=2)
    bg.alpha_composite(card, (x, y))
    bg.alpha_composite(ring)
    return card.size


def text(d, xy, s, size, fill, bold=False, anchor="la"):
    d.text(xy, s, font=font(size, bold), fill=fill, anchor=anchor)


def wrap(d, s, size, width, bold=False):
    f, words, lines, cur = font(size, bold), s.split(), [], ""
    for wd in words:
        t = (cur + " " + wd).strip()
        if d.textlength(t, font=f) <= width:
            cur = t
        else:
            lines.append(cur)
            cur = wd
    return lines + [cur]


def feature_card(name, title, tagline, color, callouts, out, scale=1.4):
    shot = Image.open(os.path.join(RAW, name + ".png")).convert("RGB")
    sw, sh = int(shot.width * scale), int(shot.height * scale)
    W = max(1280, sw + 640)
    H = max(sh + 230, 560)
    bg = backdrop(W, H, seed=len(name)).convert("RGBA")
    sx, sy = 70, 150
    place_neon(bg, shot, (sx, sy), color, scale)
    d = ImageDraw.Draw(bg)
    text(d, (70, 40), title, 44, (255, 255, 255), True)
    text(d, (72, 98), tagline, 20, color)
    lx = sx + sw + 90
    callouts = sorted(callouts, key=lambda c: c[0][1])      # top to bottom so leader lines never cross
    n = len(callouts)
    gap = (H - 190) / max(n, 1)
    for i, (pt, label) in enumerate(callouts):
        py = 160 + gap * i + 10
        tx, ty = sx + pt[0] * scale, sy + pt[1] * scale
        d.line([(tx, ty), (lx - 22, py + 17)], fill=color + (200,), width=2)
        d.ellipse([tx - 6, ty - 6, tx + 6, ty + 6], outline=color, width=2, fill=(10, 10, 20))
        d.ellipse([lx - 34, py, lx, py + 34], fill=color)
        text(d, (lx - 17, py + 17), str(i + 1), 18, (12, 12, 24), True, "mm")
        yy = py - 2
        for line in wrap(d, label, 21, W - lx - 50):
            text(d, (lx + 14, yy), line, 21, (235, 235, 245))
            yy += 28
    bg.convert("RGB").save(os.path.join(IMG, out))
    print("wrote", out, bg.size)


def hero():
    names = [("project_notch", CYAN), ("clip_notch", PINK), ("chrome_notch", GOLD), ("token_meter", GREEN), ("clock_notch", VIOLET)]
    shots = {n: Image.open(os.path.join(RAW, n + ".png")).convert("RGB") for n, _ in names}
    W, H = 1600, 900
    bg = backdrop(W, H, seed=7).convert("RGBA")
    d = ImageDraw.Draw(bg)
    # title
    f = font(110, True)
    text(d, (W // 2 + 3, 98), "NOTCH-J", 110, PINK, True, "mm")
    text(d, (W // 2 - 3, 94), "NOTCH-J", 110, CYAN, True, "mm")
    text(d, (W // 2, 96), "NOTCH-J", 110, (255, 255, 255), True, "mm")
    text(d, (W // 2, 178), "tiny handmade widgets that live on the edges of your Windows screen", 26, (215, 215, 235), False, "mm")
    # fake desktop strip with notches docked to the edges
    s = 0.92
    y0 = 250
    p = shots["project_notch"]
    pos = [("project_notch", (70, y0), CYAN, 0.9), ("clip_notch", (445, y0), PINK, 0.9),
           ("chrome_notch", (740, y0), GOLD, 1.0), ("token_meter", (1030, y0 + 30), GREEN, 1.0),
           ("clock_notch", (880, y0 + 330), VIOLET, 1.0)]
    for n, xy, col, sc in pos:
        place_neon(bg, shots[n], xy, col, sc)
    d = ImageDraw.Draw(bg)
    labels = [("Project", 70 + 140, CYAN), ("Clip", 445 + 135, PINK), ("Chrome", 740 + 130, GOLD)]
    for s_, x, col in labels:
        text(d, (x, y0 - 22), s_.upper(), 15, col, True, "mm")
    text(d, (1245, y0 + 8), "TOKENS", 15, GREEN, True, "mm")
    text(d, (1198, y0 + 308), "WORLD CLOCK", 15, VIOLET, True, "mm")
    text(d, (W // 2, H - 40), "Fold  *  Unfold  *  Always there  *  No account  *  No network  *  Free and open source", 20, (170, 170, 200), False, "mm")
    bg.convert("RGB").save(os.path.join(IMG, "hero.png"))
    print("wrote hero.png")


if __name__ == "__main__":
    hero()
    feature_card("project_notch", "Project Notch", "Your Antigravity folders, one click away", CYAN, [
        ((303, 105), "Star a folder to pin it to the top - drag the handle to reorder"),
        ((290, 27), "Use the plus to pin any folder from your PC"),
        ((160, 300), "Recent folders appear on their own - click one to open it in Antigravity"),
        ((315, 27), "Pin: stay above every window, or sit quietly behind them")], "feature-project.png")
    feature_card("clip_notch", "Clip Notch", "A clipboard history that takes over Win+V", PINK, [
        ((60, 60), "Tabs: Recent, VIP (never auto-deleted) and any lists you create with plus"),
        ((270, 96), "Keep open: paste many things in a row, close with Esc"),
        ((150, 180), "Press 1 to 9 to paste that item instantly - right-click to save to VIP"),
        ((140, 15), "The header changes colour as your history grows (200 / 400 / 600 / 800)"),
        ((150, 487), "Live count, disk size and RAM at the bottom")], "feature-clip.png", 1.25)
    feature_card("chrome_notch", "Chrome Profile Notch", "Every Chrome profile, one click", GOLD, [
        ((30, 70), "Coloured avatar for each profile you have"),
        ((120, 85), "Name and the Google account it belongs to"),
        ((220, 20), "Click a profile to open Chrome signed in as that profile")], "feature-chrome.png", 1.6)
    feature_card("token_meter", "Token Meter", "How much Claude Code did you really use today?", GREEN, [
        ((100, 100), "Today's total tokens, resets at midnight"),
        ((70, 180), "Split per account - a switch of login keeps counting"),
        ((250, 200), "5-hour windows, just like the usage limits")], "feature-tokens.png", 1.5)
    feature_card("clock_notch", "World Clock Notch", "See your clients' time at a glance", VIOLET, [
        ((45, 95), "Your own time first, then up to 6 more cities in one row"),
        ((190, 28), "Day or night icon for each city"),
        ((190, 112), "How far ahead or behind they are"),
        ((190, 150), "Business-hours light: open or closed for them right now"),
        ((450, 185), "Add clock: ~50 cities or any time-zone name. 12h / 24h switch next to it")], "feature-clock.png", 1.2)
    feature_card("dashboard", "The Dashboard", "One tray icon controls everything", CYAN, [
        ((310, 80), "Smooth switch per notch - off really stops it and gives back its shortcut"),
        ((220, 20), "How many notches are on and their total RAM - each row shows its own"),
        ((310, 385), "Start with Windows")], "feature-dashboard.png", 1.7)
