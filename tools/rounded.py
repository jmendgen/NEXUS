#!/usr/bin/env python3
"""Rounded-corner pieces for the Roku UI (SceneGraph has no corner radius or clipping masks).

Each image is drawn at the exact size it is shown, with 4x4 anti-aliasing, so nothing is stretched:
  * white shapes are tinted in the app with blendColor (buttons, dropdown, chips, card panel)
  * masks paint the screen background (0x1E1B17) outside the curve, over a picture's square corners

    python3 tools/rounded.py        # writes the PNGs into roku/images
"""
import os
import struct
import zlib

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "roku", "images")
BG = (0x1E, 0x1B, 0x17)          # screen background
PANEL = (0x2A, 0x26, 0x20)       # preview card
GOLD = (0xC8, 0xA4, 0x5C)        # focus colour
WHITE = (0xFF, 0xFF, 0xFF)
SS = 4                           # anti-aliasing samples per axis


def write_png(name, w, h, pixel):
    """pixel(x, y) -> (r, g, b, a) with a in 0..1"""
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        for x in range(w):
            r, g, b, a = pixel(x, y)
            raw += bytes((r, g, b, max(0, min(255, round(255 * a)))))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")
    with open(os.path.join(OUT, name), "wb") as f:
        f.write(png)
    print(f"wrote roku/images/{name} ({w}x{h})")


def inside(px, py, w, h, r, top=True, bottom=True):
    """Is the point inside a w x h rectangle whose corners are rounded with radius r?"""
    if px < 0 or py < 0 or px > w or py > h:
        return False
    cx = r if px < r else (w - r if px > w - r else None)
    if cx is None:
        return True
    if py < r and top:
        cy = r
    elif py > h - r and bottom:
        cy = h - r
    else:
        return True
    return (px - cx) ** 2 + (py - cy) ** 2 <= r * r


def coverage(x, y, test):
    n = 0
    for i in range(SS):
        for j in range(SS):
            if test(x + (i + 0.5) / SS, y + (j + 0.5) / SS):
                n += 1
    return n / (SS * SS)


def shape(name, w, h, r, top=True, bottom=True, colour=WHITE):
    write_png(name, w, h, lambda x, y: colour + (coverage(x, y, lambda px, py: inside(px, py, w, h, r, top, bottom)),))


def corner_mask(name, w, h, r, colour=BG):
    """Opaque background outside the rounded rectangle, clear inside: lays round corners over a picture."""
    write_png(name, w, h, lambda x, y: colour + (1 - coverage(x, y, lambda px, py: inside(px, py, w, h, r)),))


def ring(name, w, h, r, t, colour=GOLD):
    """A rounded outline t pixels thick (the focus frame)."""
    def test(px, py):
        return inside(px, py, w, h, r) and not inside(px - t, py - t, w - 2 * t, h - 2 * t, max(1, r - t))
    write_png(name, w, h, lambda x, y: colour + (coverage(x, y, test),))


def nine_patch(name, size, r, t=None):
    """Rounded 9-patch (Roku stretches only the middle, so the corners stay round at any button size):
    a size x size white shape (or a ring t pixels thick) inside the 1px marker border; the 2px middle
    row and column are the stretch area."""
    def test(px, py):
        if not inside(px, py, size, size, r):
            return False
        return t is None or not inside(px - t, py - t, size - 2 * t, size - 2 * t, max(1, r - t))
    lo, hi = size // 2 - 1, size // 2 + 1                     # stretchable middle (in shape pixels)
    def pix(x, y):
        edge_x, edge_y = x in (0, size + 1), y in (0, size + 1)
        if edge_x or edge_y:
            mark = (y == 0 and lo + 1 <= x < hi + 1) or (x == 0 and lo + 1 <= y < hi + 1)
            return (0, 0, 0, 1) if mark and not (edge_x and edge_y) else (0, 0, 0, 0)
        return WHITE + (coverage(x - 1, y - 1, test),)
    write_png(name, size + 2, size + 2, pix)


def card_top(name, w, h, r, fade):
    """Over the card's backdrop: background-coloured round top corners, and the picture fading into the
    card panel over its lowest `fade` pixels (smoothstep, so there is no visible line)."""
    def pix(x, y):
        outside = 1 - coverage(x, y, lambda px, py: inside(px, py, w, h + r, r, True, False))
        if outside > 0:
            return BG + (outside,)
        t = (y - (h - fade)) / fade
        t = min(1.0, max(0.0, t))
        return PANEL + (t * t * (3 - 2 * t),)
    write_png(name, w, h, pix)


if __name__ == "__main__":
    # poster tiles (Home rows, Discover grid): rounded corners and a rounded focus frame
    corner_mask("round-poster-mask.png", 140, 210, 10)
    ring("round-poster-frame.png", 140, 210, 10, 4)
    # Discover filter buttons, tinted with blendColor
    shape("round-btn.png", 162, 50, 12)
    # dropdown panel: rounded top and bottom ends around a plain Rectangle, and the rounded highlight bar
    shape("round-dd-top.png", 210, 14, 14, bottom=False)
    shape("round-dd-bottom.png", 210, 14, 14, top=False)
    shape("round-dd-focus.png", 194, 36, 9)
    # Discover preview card
    shape("round-card.png", 292, 514, 16)
    card_top("round-card-top.png", 292, 164, 16, 84)
    card_top("round-card-top-short.png", 292, 100, 16, 56)  # shorter picture band for long descriptions
    # Discover > Director / Actor
    for h in (18, 22):                                       # small pills: year / NEXUS badges, role chip
        r = h / 2
        write_png(f"pill-l-{h}.png", h // 2, h, lambda x, y, r=r: WHITE + (coverage(x, y, lambda px, py: (px - r) ** 2 + (py - r) ** 2 <= r * r),))
        write_png(f"pill-r-{h}.png", h // 2, h, lambda x, y, r=r: WHITE + (coverage(x, y, lambda px, py: px ** 2 + (py - r) ** 2 <= r * r),))
    for d in (10, 12):                                       # streaming-service dots and their outline
        write_png(f"dot-{d}.png", d, d, lambda x, y, d=d: WHITE + (coverage(x, y, lambda px, py: (px - d / 2) ** 2 + (py - d / 2) ** 2 <= (d / 2) ** 2),))
    corner_mask("round-cover-mask.png", 96, 144, 8, PANEL)   # cover inside the card (corners in card colour)
    shape("round-svc.png", 252, 44, 12)                       # where-to-watch rows
    ring("round-svc-ring.png", 252, 44, 12, 3)
    shape("round-tile.png", 28, 28, 7)                        # service letter tile
    shape("round-band.png", 800, 360, 20)                     # hand-off screen panel
    # Live: Kick channel cards (tinted), their focus ring and the accent strip on the left edge
    shape("round-live-card.png", 944, 100, 16)
    ring("round-live-ring.png", 950, 106, 19, 3)
    write_png("round-live-accent.png", 10, 100,
              lambda x, y: WHITE + (coverage(x, y, lambda px, py: inside(px, py, 944, 100, 16)),))
    # the live preview window: corners (tinted the card colour) over the picture / video
    corner_mask("round-pv-mask.png", 160, 90, 9, WHITE)
    # LIVE / TEST / YOUTUBE badges
    shape("round-pill-72.png", 72, 22, 11)
    shape("round-pill-78.png", 78, 20, 10)
    shape("round-pill-54.png", 54, 16, 8)
    # YouTube Live tiles: rounded corners over the thumbnail and a rounded focus ring
    corner_mask("round-yt-mask.png", 224, 126, 12)
    ring("round-yt-ring.png", 230, 132, 15, 3)
    corner_mask("round-hand-thumb.png", 288, 162, 12, WHITE)   # hand-off card thumbnail (tinted the card red)
    # Trailer+: rounded buttons at any width, trailer cards (232 x 130), their badges
    nine_patch("btn-fill-round.9.png", 24, 10)
    nine_patch("btn-line-round.9.png", 24, 10, 2)
    corner_mask("round-trailer-mask.png", 232, 130, 12)
    ring("round-trailer-frame.png", 232, 130, 12, 4)
    shape("round-pill-46.png", 46, 20, 10)
    shape("round-pill-84.png", 84, 20, 10)
    shape("round-circle-24.png", 24, 24, 12)
    # Settings (parental controls): rating chips, PIN button, PIN pad panel and digit boxes
    shape("round-set-chip.png", 150, 50, 12)
    shape("round-set-pin.png", 220, 52, 12)
    shape("round-set-pad.png", 560, 320, 20)
    shape("round-set-digit.png", 80, 96, 14)
    # pill ends for genre and cast chips (a Rectangle sits between them)
    write_png("pill-l.png", 15, 30, lambda x, y: WHITE + (coverage(x, y, lambda px, py: (px - 15) ** 2 + (py - 15) ** 2 <= 225),))
    write_png("pill-r.png", 15, 30, lambda x, y: WHITE + (coverage(x, y, lambda px, py: px ** 2 + (py - 15) ** 2 <= 225),))
