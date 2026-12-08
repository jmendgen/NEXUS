#!/usr/bin/env python3
"""Fade overlays that blend hero / details backdrops into the screen background.

Written pixel by pixel (no colour management), so the opaque end is exactly the background colour
0x1E1B17 that MainScene paints and the image's edge disappears into it. The curve is a smoothstep,
which is flat at both ends: no visible line where the fade starts or where it stops.

    python3 tools/fades.py        # writes the PNGs into roku/images
"""
import os
import struct
import zlib

BG = (0x1E, 0x1B, 0x17)
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "roku", "images")


def smooth(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def write_png(path, w, h, alpha_at):
    """alpha_at(x, y) -> 0..1; colour is always BG (straight, not premultiplied, alpha)."""
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        for x in range(w):
            raw += bytes(BG) + bytes([round(255 * alpha_at(x, y))])

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)
    print(f"wrote roku/images/{os.path.basename(path)} ({w}x{h})")


# STRENGTH > 1 makes the fades lighter: the background gives way sooner, so more of the picture shows.
# Raising a smoothstep to a power keeps both ends flat, so the blend stays seamless.
STRENGTH = 1.8


def fade_left(name, w, h):       # background on the left -> transparent on the right
    write_png(os.path.join(OUT, name + ".png"), w, h, lambda x, y: (1 - smooth(x / (w - 1))) ** STRENGTH)


def fade_bottom(name, w, h):     # transparent at the top -> background at the bottom
    write_png(os.path.join(OUT, name + ".png"), w, h, lambda x, y: smooth(y / (h - 1)) ** STRENGTH)


if __name__ == "__main__":
    fade_left("home-fade-left", 460, 330)
    fade_bottom("home-fade-bottom", 680, 160)
    fade_left("det-fade-left", 640, 506)
    fade_bottom("det-fade-bottom", 900, 210)
    fade_left("fade-left", 640, 8)
    fade_bottom("fade-bottom", 8, 240)
