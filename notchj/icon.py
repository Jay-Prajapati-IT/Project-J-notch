"""Draws the Notch-J icon (used for the tray, the shortcuts and the dashboard)."""
from PIL import Image, ImageDraw, ImageFont


def make_icon(size=256):
    s = size * 4                                   # draw big, shrink for smooth edges
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((s * 0.04, s * 0.04, s * 0.96, s * 0.96), radius=s * 0.22, fill="#14161c")
    d.rounded_rectangle((s * 0.30, s * 0.04, s * 0.70, s * 0.22), radius=s * 0.09, fill="#ffc857")
    try:
        font = ImageFont.truetype("segoeuib.ttf", int(s * 0.52))
    except OSError:
        font = ImageFont.load_default()
    d.text((s * 0.5, s * 0.6), "J", font=font, fill="#e6e9f0", anchor="mm")
    return im.resize((size, size), Image.LANCZOS)
