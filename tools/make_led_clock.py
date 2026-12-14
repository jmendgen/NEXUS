#!/usr/bin/env python3
"""Draw the screensaver's LED clock pieces (roku/images/led/): seven-segment digits 0-9, the colon,
AM and PM, and the black rounded panel in two widths. Everything is drawn at 2x and shown at 1x,
so it stays sharp on 1080p and 4K TVs. Original artwork; the layout matches
docs/mockups/screensaver/led-clock.html and ScreensaverView.brs (keep the numbers in step)."""
import os
from PIL import Image, ImageDraw, ImageFilter

OUT = os.path.join(os.path.dirname(__file__), "..", "roku", "images", "led")
S = 2                                   # drawn at 2x
ON = (0x62, 0xF5, 0x8C)                 # LED green
HALO1 = (0x40, 0xFF, 0x80)              # tight halo
HALO2 = (0x26, 0xE6, 0x66)              # wide bloom
W, H, T, G = 22, 40, 5.5, 1.1           # digit width, height, segment thickness, gap (1x)
PAD = 12.25                             # room for the glow round each piece (1x)
SEG = {0: "abcdef", 1: "bc", 2: "abged", 3: "abgcd", 4: "fgbc", 5: "afgcd", 6: "afgedc", 7: "abc", 8: "abcdefg", 9: "abcdfg"}


def glow(mask):
    """mask (L, 2x) -> RGBA: wide bloom + tight halo + the lit shape"""
    out = Image.new("RGBA", mask.size, (0, 0, 0, 0))
    for color, radius, k in ((HALO2, 8, 0.9), (HALO1, 2.8, 1.0)):
        a = mask.filter(ImageFilter.GaussianBlur(radius)).point(lambda v: min(255, int(v * k * 1.6)))
        layer = Image.new("RGBA", mask.size, color + (0,))
        layer.putalpha(a)
        out = Image.alpha_composite(out, layer)
    lit = Image.new("RGBA", mask.size, ON + (0,))
    lit.putalpha(mask)
    return Image.alpha_composite(out, lit)


def digit_mask(n):
    w, h = int((W + T + 2 * PAD) * S), int((H + T + 2 * PAD) * S)
    m = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(m)
    o = PAD + T / 2                     # digit origin inside the image (1x)
    p = lambda pts: [((x + o) * S, (y + o) * S) for x, y in pts]
    hz = lambda x1, y: [(x1 + G, y), (x1 + T / 2 + G, y - T / 2), (x1 + W - T / 2 - G, y - T / 2), (x1 + W - G, y), (x1 + W - T / 2 - G, y + T / 2), (x1 + T / 2 + G, y + T / 2)]
    vt = lambda xx, y1, y2: [(xx, y1 + G), (xx + T / 2, y1 + T / 2 + G), (xx + T / 2, y2 - T / 2 - G), (xx, y2 - G), (xx - T / 2, y2 - T / 2 - G), (xx - T / 2, y1 + T / 2 + G)]
    segs = {"a": hz(0, 0), "g": hz(0, H / 2), "d": hz(0, H), "f": vt(0, 0, H / 2), "b": vt(W, 0, H / 2), "e": vt(0, H / 2, H), "c": vt(W, H / 2, H)}
    for k in SEG[n]:
        d.polygon(p(segs[k]), fill=255)
    return m


def colon_mask():
    # same height and top as a digit; dots at 30% and 70% of the digit height, centred
    w, h = int((2 * PAD + 6) * S), int((H + T + 2 * PAD) * S)
    m = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(m)
    cx = w / 2
    for fy in (0.3, 0.7):
        cy = (PAD + T / 2 + H * fy) * S
        r = 2.8 * S
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    return m


def word_mask(word):
    # small LED-style capitals (no font file needed): 5 x 7 px letters, 1.6 px strokes, 1.6 px apart
    glyphs = {
        "A": [[(0, 7), (2.5, 0), (5, 7)], [(1.1, 4.6), (3.9, 4.6)]],
        "M": [[(0, 7), (0, 0), (2.5, 4), (5, 0), (5, 7)]],
        "P": [[(0, 7), (0, 0), (3.4, 0), (4.8, 1.1), (4.8, 2.9), (3.4, 4), (0, 4)]],
    }
    lw, gap = 5, 1.6
    w = int((2 * PAD + len(word) * lw + (len(word) - 1) * gap) * S)
    h = int((2 * PAD + 7) * S)
    m = Image.new("L", (w * 2, h * 2), 0)  # extra 2x for smooth strokes, scaled down below
    d = ImageDraw.Draw(m)
    for i, ch in enumerate(word):
        ox = PAD + i * (lw + gap)
        for line in glyphs[ch]:
            d.line([((ox + x) * S * 2, (PAD + y) * S * 2) for x, y in line], fill=255, width=int(1.6 * S * 2), joint="curve")
    return m.resize((w, h), Image.LANCZOS)


def panel(width, height=64, r=10):
    big = Image.new("RGBA", (width * S * 2, height * S * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    k = S * 2
    d.rounded_rectangle([0, 0, width * k - 1, height * k - 1], radius=r * k, fill=(0x24, 0x26, 0x24, 255))     # rim
    d.rounded_rectangle([k, k, width * k - 1 - k, height * k - 1 - k], radius=(r - 1) * k, fill=(0x04, 0x05, 0x04, 250))
    # faint glass sheen over the top half
    sheen = Image.new("L", big.size, 0)
    sd = ImageDraw.Draw(sheen)
    top = int(height * 0.45 * k)
    for y in range(top):
        sd.line([(0, y), (big.size[0], y)], fill=int(13 * (1 - y / top)))
    clip = Image.new("L", big.size, 0)
    ImageDraw.Draw(clip).rounded_rectangle([2.5 * k, 2.5 * k, width * k - 2.5 * k, height * k - 2.5 * k], radius=8 * k, fill=255)
    sheen = Image.composite(sheen, Image.new("L", big.size, 0), clip)
    white = Image.new("RGBA", big.size, (255, 255, 255, 0))
    white.putalpha(sheen)
    big = Image.alpha_composite(big, white)
    return big.resize((width * S, height * S), Image.LANCZOS)


def main():
    os.makedirs(OUT, exist_ok=True)
    for n in range(10):
        glow(digit_mask(n)).save(os.path.join(OUT, f"d{n}.png"), optimize=True)
    glow(colon_mask()).save(os.path.join(OUT, "colon.png"), optimize=True)
    for w in ("AM", "PM"):
        glow(word_mask(w)).save(os.path.join(OUT, w.lower() + ".png"), optimize=True)
    panel(178).save(os.path.join(OUT, "panel-wide.png"), optimize=True)     # 10, 11 and 12 o'clock
    panel(147).save(os.path.join(OUT, "panel.png"), optimize=True)          # 1 to 9 o'clock
    for f in sorted(os.listdir(OUT)):
        im = Image.open(os.path.join(OUT, f))
        print(f, im.size, "shown at", (im.size[0] / S, im.size[1] / S))


if __name__ == "__main__":
    main()
