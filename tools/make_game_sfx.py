#!/usr/bin/env python3
"""Original sound effects for the Kids Games (Stack Up, Memory Match, Bunny Hop and the Games menu).

Soft, friendly synth blips made from sine/triangle tones with short envelopes; nothing sampled.
Writes 22.05 kHz mono 16-bit WAVs to roku/sounds/game-*.wav (small enough to ship in the package).

    python3 tools/make_game_sfx.py
"""
import os
import wave
import numpy as np

SR = 22050
OUT = os.path.join(os.path.dirname(__file__), "..", "roku", "sounds")


def t(d):
    return np.arange(int(SR * d)) / SR


def env(n, a=0.004, r=0.08, d=None):
    """attack / exponential release envelope over n samples"""
    x = np.arange(n) / SR
    e = np.minimum(1, x / a) if a > 0 else np.ones(n)
    tau = r if d is None else d
    return e * np.exp(-x / tau)


def tone(freq, d, kind="sine", a=0.004, r=0.08, glide=None, vib=0):
    x = t(d)
    f = np.full(len(x), float(freq))
    if glide is not None:                                   # glide to another pitch over the note
        f = freq * (glide / freq) ** (x / d)
    if vib:
        f = f * (1 + 0.012 * np.sin(2 * np.pi * vib * x))
    ph = 2 * np.pi * np.cumsum(f) / SR
    if kind == "tri":
        w = 2 / np.pi * np.arcsin(np.sin(ph))
    elif kind == "soft":                                    # sine with a touch of 2nd / 3rd harmonic
        w = np.sin(ph) + 0.25 * np.sin(2 * ph) + 0.08 * np.sin(3 * ph)
    else:
        w = np.sin(ph)
    return w * env(len(x), a, r)


def noise(d, a=0.002, r=0.03, lp=0.15):
    n = np.random.default_rng(7).standard_normal(int(SR * d))
    y = np.zeros_like(n)                                    # one-pole low-pass for a softer hiss
    for i in range(1, len(n)):
        y[i] = y[i - 1] + lp * (n[i] - y[i - 1])
    return y * env(len(n), a, r) * 3


def seq(notes, gap):
    """notes: list of arrays played one after another, each starting gap seconds after the last"""
    total = int(SR * gap * (len(notes) - 1)) + max(len(n) for n in notes)
    out = np.zeros(total)
    for i, n in enumerate(notes):
        s = int(SR * gap * i)
        out[s:s + len(n)] += n
    return out


def mix(*parts):
    n = max(len(p) for p in parts)
    out = np.zeros(n)
    for p in parts:
        out[:len(p)] += p
    return out


def hz(name):
    names = {"C": -9, "D": -7, "E": -5, "F": -4, "G": -2, "A": 0, "B": 2}
    n = names[name[0]] + (1 if "#" in name else 0)
    octave = int(name[-1])
    return 440.0 * 2 ** ((n + (octave - 4) * 12) / 12)


def save(name, y, peak=0.7):
    y = np.asarray(y, dtype=float)
    fade = min(len(y), int(SR * 0.004))
    y[-fade:] *= np.linspace(1, 0, fade)                    # no click at the end
    y = y / (np.max(np.abs(y)) or 1) * peak
    data = (y * 32767).astype("<i2").tobytes()
    path = os.path.join(OUT, f"game-{name}.wav")
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(data)
    print(f"{path}  {len(y) / SR:.2f}s  {os.path.getsize(path) // 1024} KB")


# ---- shared / menu
save("tick", tone(1320, 0.05, "sine", r=0.012), peak=0.35)                       # move a cursor / a block
save("select", seq([tone(hz("E5"), 0.12, "soft", r=0.05), tone(hz("A5"), 0.2, "soft", r=0.08)], 0.07), peak=0.55)
save("start", seq([tone(hz(n), 0.18, "soft", r=0.07) for n in ["C5", "E5", "G5", "C6"]], 0.075), peak=0.6)
save("pause", seq([tone(hz("G5"), 0.12, "sine", r=0.05), tone(hz("D5"), 0.18, "sine", r=0.07)], 0.08), peak=0.45)
save("over", seq([tone(hz(n), 0.3, "tri", r=0.12, vib=6) for n in ["G4", "E4", "C4"]], 0.16)
     + 0, peak=0.55)                                                                 # gentle "oh well", not harsh

# ---- Stack Up
save("turn", tone(880, 0.07, "tri", r=0.025, glide=1175), peak=0.35)
save("land", mix(tone(140, 0.12, "sine", r=0.04, glide=90), 0.35 * noise(0.06, r=0.02)), peak=0.6)
save("clear", seq([tone(hz(n), 0.22, "soft", r=0.09) for n in ["C5", "E5", "G5", "C6", "E6"]], 0.045), peak=0.6)
save("clear4", mix(seq([tone(hz(n), 0.3, "soft", r=0.12) for n in ["C5", "E5", "G5", "C6", "E6", "G6", "C7"]], 0.05),
                   0.25 * seq([tone(hz("C4"), 0.6, "tri", r=0.3)], 0.1)), peak=0.65)
save("drop", mix(tone(600, 0.1, "sine", r=0.05, glide=150), 0.3 * noise(0.08, r=0.03, lp=0.3)), peak=0.55)
save("level", seq([tone(hz(n), 0.14, "soft", r=0.06) for n in ["G5", "A5", "B5", "D6", "G6"]], 0.06), peak=0.6)

# ---- Memory Match
save("flip", mix(0.6 * noise(0.07, a=0.001, r=0.02, lp=0.45), tone(1500, 0.05, "sine", r=0.015, glide=1900)), peak=0.45)
save("match", seq([tone(hz("E6"), 0.35, "sine", r=0.15), tone(hz("B6"), 0.45, "sine", r=0.2)], 0.09), peak=0.55)
save("miss", seq([tone(hz("D4"), 0.16, "tri", r=0.06), tone(hz("C4"), 0.2, "tri", r=0.08)], 0.1), peak=0.4)
save("win", seq([tone(hz(n), 0.32 if i == 5 else 0.16, "soft", r=0.15 if i == 5 else 0.06)
                 for i, n in enumerate(["C5", "E5", "G5", "E5", "G5", "C6"])], 0.1), peak=0.65)

# ---- Bunny Hop
save("hop", tone(520, 0.09, "sine", a=0.002, r=0.04, glide=980), peak=0.4)                       # a springy "boing"
save("splash", mix(noise(0.35, a=0.01, r=0.12, lp=0.35), 0.4 * tone(300, 0.2, "sine", r=0.06, glide=120)), peak=0.5)
save("bonk", mix(tone(220, 0.18, "tri", r=0.06, glide=130), 0.5 * tone(1760, 0.12, "sine", r=0.04, vib=18)), peak=0.5)
save("home", seq([tone(hz(n), 0.18, "sine", r=0.08) for n in ["G5", "C6", "E6"]], 0.07), peak=0.55)
