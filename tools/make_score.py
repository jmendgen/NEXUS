#!/usr/bin/env python3
"""Compose full-length background scores for the NEXUS sample videos.

Style: early-80s analog film synth (CS-80-like detuned brass pads with slow filter
swells, glassy FM bells, sequenced bass for the tense titles, very long hall reverb).
All harmony and melody is generated from original progressions; nothing is copied.

Reads cdn/data/seed.json for each local video's length and genres and writes
tools/build/score/<video-file-name>.wav  (stereo, 44.1 kHz).  NumPy only.

Usage: python3 tools/make_score.py [only-this-video-name-substring]
"""
import json
import os
import sys
import wave

import numpy as np

SR = 44100
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "tools", "build", "score")

NOTE = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5, "F#": 6, "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11}


def midi(name):
    return NOTE[name[:-1]] + 12 * (int(name[-1]) + 1)


def hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


# ------------------------------------------------------------------ voices (vectorised)
def brass(m, length, bright=1.0, vib=5.0, rng=None):
    """Detuned saw pair, additive + per-sample low-pass response = filter swell."""
    n = int(length * SR)
    tt = np.arange(n) / SR
    f0 = hz(m)
    vib_amt = 0.004 * np.clip((tt - 0.8) / 1.0, 0, 1)
    swell = np.clip(tt / (length * 0.45), 0, 1) ** 0.8
    fc = 300 + 2400 * bright * swell * np.exp(-np.clip(tt - length * 0.6, 0, None) * 0.6)
    out = np.zeros(n)
    for det, ph0 in ((1.0035, 0.0), (0.9965, 0.37)):
        f = f0 * det * (1 + vib_amt * np.sin(2 * np.pi * vib * tt + ph0 * 6))
        ph = 2 * np.pi * np.cumsum(f) / SR + ph0
        kmax = int(min(40, 11000 / f0))
        for k in range(1, kmax + 1):
            h = 1.0 / (1.0 + (k * f0 / fc) ** 2)          # 12 dB/oct low-pass magnitude
            out += (h / k) * np.sin(k * ph)
    a, r = min(1.6, length * 0.3), min(2.5, length * 0.4)
    e = np.ones(n)
    e[: int(a * SR)] = np.linspace(0, 1, int(a * SR)) ** 1.5
    e[n - int(r * SR):] *= np.linspace(1, 0, int(r * SR)) ** 1.3
    return out * e


def bell(m, length=3.5):
    n = int(length * SR)
    tt = np.arange(n) / SR
    f = hz(m)
    mod = np.sin(2 * np.pi * f * 3.01 * tt) * 1.6 * np.exp(-tt * 2.2)
    return np.sin(2 * np.pi * f * tt + mod) * np.exp(-tt * 1.2)


def bass_pulse(m, length, rate=4.0):
    n = int(length * SR)
    tt = np.arange(n) / SR
    f0 = hz(m)
    gate = np.exp(-((tt * rate) % 1.0) * 6)
    fc = 160 + 900 * gate
    ph = 2 * np.pi * f0 * tt
    out = np.zeros(n)
    for k in range(1, int(min(25, 4000 / f0)) + 1):
        out += (1.0 / (1.0 + (k * f0 / fc) ** 2)) / k * np.sin(k * ph)
    e = np.ones(n)
    e[: int(0.3 * SR)] = np.linspace(0, 1, int(0.3 * SR))
    e[n - int(0.6 * SR):] *= np.linspace(1, 0, int(0.6 * SR))
    return out * gate * e


def place(bus, sig, start, gain):
    i = int(start * SR)
    j = min(len(bus), i + len(sig))
    if j > i:
        bus[i:j] += gain * sig[: j - i]


# ------------------------------------------------------------------ fx
def smooth(x, width):
    c = np.cumsum(np.concatenate([[0.0], x]))
    return (c[width:] - c[:-width]) / width


def reverb(x, seconds=3.6, seed=1):
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    tt = np.arange(n) / SR
    ir = rng.standard_normal(n + 8)
    ir = smooth(ir, 9)[:n] * np.exp(-tt * 6.9 / seconds)   # darker tail
    ir[:int(0.02 * SR)] *= np.linspace(0, 1, int(0.02 * SR))  # small pre-delay feel
    size = 1 << int(np.ceil(np.log2(len(x) + n)))
    y = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[: len(x)]
    return y / (np.max(np.abs(y)) + 1e-9)


def chorus(x, phase):
    n = len(x)
    t = np.arange(n) / SR
    d = (0.006 * SR) * (1 + np.sin(2 * np.pi * 0.3 * t + phase)) / 2 + 40
    idx = np.clip(np.arange(n) - d, 0, n - 1)
    i0 = idx.astype(int)
    fr = idx - i0
    return x[i0] * (1 - fr) + x[np.minimum(i0 + 1, n - 1)] * fr


def master(dry, dur, mix=0.45, seed=1):
    n = len(dry)
    t = np.arange(n) / SR
    wet = reverb(dry, seed=seed)
    dry = dry / (np.max(np.abs(dry)) + 1e-9)
    wet2 = 0.6 * wet + 0.4 * np.roll(wet, int(0.013 * SR))   # mostly shared tail = mono-safe
    L = (1 - mix) * (0.65 * dry + 0.35 * chorus(dry, 0)) + mix * wet
    R = (1 - mix) * (0.65 * dry + 0.35 * chorus(dry, np.pi)) + mix * wet2
    st = np.stack([L, R], axis=1)
    fade = (np.clip((dur - t) / 4.0, 0, 1) * np.clip(t / 0.5, 0, 1))[:, None]
    st = np.tanh(st * fade * 1.25)
    return st / (np.max(np.abs(st)) + 1e-9) * 0.85


# ------------------------------------------------------------------ composition
PROGRESSIONS = {
    # each chord: root + intervals (semitones), original modal progressions
    "noir":    [("D", [0, 7, 12, 15, 19]), ("A#", [0, 7, 12, 16, 21]), ("G", [0, 7, 10, 15, 19]), ("A", [0, 7, 12, 13, 19])],
    "tension": [("E", [0, 7, 12, 15]), ("C", [0, 7, 11, 16]), ("F#", [0, 6, 12, 15]), ("B", [0, 7, 10, 15])],
    "warm":    [("F", [0, 7, 11, 16, 19]), ("D", [0, 7, 10, 15, 19]), ("A#", [0, 7, 11, 14, 19]), ("C", [0, 7, 10, 14, 17])],
    "bright":  [("G", [0, 7, 11, 16, 21]), ("E", [0, 7, 10, 15, 19]), ("C", [0, 7, 11, 14, 19]), ("D", [0, 7, 12, 14, 18])],
    "vast":    [("C", [0, 7, 12, 19]), ("G#", [0, 7, 12, 16]), ("A#", [0, 7, 14, 19]), ("F", [0, 7, 12, 16, 21])],
}


def mood_for(genres):
    g = {x.lower() for x in genres}
    if g & {"action", "thriller", "crime", "horror"}:
        return "tension", True
    if g & {"romance", "drama"}:
        return "warm", False
    if g & {"animation", "family", "comedy"}:
        return "bright", False
    if g & {"documentary"}:
        return "vast", False
    return "noir", "sci-fi" in g


def compose(dur, genres, seed):
    rng = np.random.default_rng(seed)
    mood, pulse = mood_for(genres)
    prog = PROGRESSIONS[mood]
    # rotate the progression per title so pieces differ
    off = int(rng.integers(0, len(prog)))
    prog = prog[off:] + prog[:off]
    transpose = int(rng.integers(-2, 3))
    n = int(dur * SR)
    bus = np.zeros(n)
    chord_len = float(rng.uniform(6.5, 8.5))
    t0, i = 0.0, 0
    lead_last = None
    while t0 < dur - 2:
        root, ivs = prog[i % len(prog)]
        base = midi(root + "3") + transpose
        length = min(chord_len + 2.0, dur - t0 + 1.0)
        bright = 0.7 + 0.5 * np.sin(np.pi * t0 / dur)          # arc: opens up mid-piece
        # pad (bass note an octave below + voicing)
        bus_gain = 0.16 / np.sqrt(len(ivs))
        place(bus, brass(base - 12, length, bright * 0.6, 4.4), t0, 0.22)
        for iv in ivs:
            place(bus, brass(base + iv, length, bright, float(rng.uniform(4.6, 5.6))), t0 + rng.uniform(0, 0.25), bus_gain * 2)
        # sequenced bass in the middle section of tense pieces
        if pulse and dur * 0.2 < t0 < dur * 0.85:
            place(bus, bass_pulse(base - 12, chord_len, rate=4.0), t0, 0.3)
        # slow lead line from chord tones, every other chord
        if i % 2 == 1 and dur * 0.15 < t0 < dur - 8:
            choices = [base + 12 + iv for iv in ivs if iv in (0, 7, 12, 14, 15, 16, 19)]
            note = int(rng.choice(choices))
            if lead_last is not None and abs(note - lead_last) > 7:
                note = lead_last + int(np.sign(note - lead_last)) * 5
            lead_last = note
            place(bus, brass(note, chord_len * 0.9, 1.3, 5.8), t0 + chord_len * 0.15, 0.16)
        # sparse bells
        for _ in range(int(rng.integers(1, 4 if mood != "bright" else 6))):
            place(bus, bell(base + 24 + int(rng.choice(ivs))), t0 + rng.uniform(0.5, chord_len), 0.07)
        t0 += chord_len
        i += 1
    return master(bus, dur, 0.5 if mood == "vast" else 0.45, seed)


def write(path, st):
    pcm = (st * 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def jobs():
    seed = json.load(open(os.path.join(ROOT, "cdn", "data", "seed.json")))
    for t in seed["titles"]:
        if t.get("video", "").startswith("media/videos/"):
            yield os.path.basename(t["video"]), int(t.get("durationSeconds") or 90), t.get("genres", [])
        for e in t.get("episodes", []):
            if e.get("video", "").startswith("media/videos/"):
                yield os.path.basename(e["video"]), 45, t.get("genres", [])


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    only = sys.argv[1] if len(sys.argv) > 1 else ""
    for name, dur, genres in jobs():
        if only and only not in name:
            continue
        seed = sum(ord(c) for c in name)
        path = os.path.join(OUT, os.path.splitext(name)[0] + ".wav")
        write(path, compose(dur + 0.2, genres, seed))
        print(f"wrote {path}  ({dur}s, {mood_for(genres)[0]})", flush=True)
