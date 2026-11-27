#!/usr/bin/env python3
"""Synthesise 10-second ad beds in the spirit of early-80s analog film synth scores
(think CS-80 style brass pads, slow filter swells, glassy bells, huge reverb).
All melodies/chords are original.

Writes tools/build/ad-music/nexus-ad-{1,2,3}.wav (stereo, 44.1 kHz).
Usage: python3 tools/make_ad_music.py
"""
import os
import wave

import numpy as np

SR = 44100
DUR = 10.0
N = int(SR * DUR)
t = np.arange(N) / SR
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "build", "ad-music")


def hz(note):
    """'D3' -> frequency."""
    names = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5, "F#": 6, "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11}
    n, o = note[:-1], int(note[-1])
    return 440.0 * 2 ** ((names[n] + 12 * (o + 1) - 69) / 12)


def lp(x, cutoff):
    """Time-varying one-pole low-pass (applied twice = gentle 12 dB slope)."""
    c = np.broadcast_to(np.asarray(cutoff, dtype=float), x.shape)
    a = np.exp(-2 * np.pi * np.clip(c, 20, SR / 2.2) / SR)
    for _ in range(2):
        y = np.empty_like(x)
        acc = 0.0
        for i in range(len(x)):
            acc = (1 - a[i]) * x[i] + a[i] * acc
            y[i] = acc
        x = y
    return x


def saw(freq, n, phase=0.0):
    ph = (np.cumsum(np.broadcast_to(freq, (n,))) / SR + phase) % 1.0
    return 2 * ph - 1


def env(n, a, r, sustain=1.0):
    e = np.full(n, sustain)
    ai, ri = int(a * SR), int(r * SR)
    e[:ai] = np.linspace(0, sustain, ai) ** 1.5
    if ri:
        e[-ri:] *= np.linspace(1, 0, ri) ** 1.3
    return e


def cs80_voice(note, start, length, bright=1.0, vib=5.0):
    """Detuned dual-saw 'brass' with slow filter swell and delayed vibrato."""
    n = int(length * SR)
    tt = np.arange(n) / SR
    f = hz(note) * (1 + 0.004 * np.clip(tt - 0.6, 0, 1) * np.sin(2 * np.pi * vib * tt))
    osc = saw(f * 1.0035, n) + saw(f * 0.9965, n, 0.37) + 0.5 * saw(f * 0.5, n, 0.11)
    swell = np.clip(tt / (length * 0.45), 0, 1) ** 0.8
    cutoff = 250 + 2600 * bright * swell * np.exp(-np.clip(tt - length * 0.55, 0, None) * 0.8)
    v = lp(osc, cutoff) * env(n, min(1.2, length * 0.3), min(1.8, length * 0.4))
    return start, v


def bell(note, start, length=3.0, amp=1.0):
    """Glassy FM bell."""
    n = int(length * SR)
    tt = np.arange(n) / SR
    f = hz(note)
    mod = np.sin(2 * np.pi * f * 3.01 * tt) * 1.6 * np.exp(-tt * 2.5)
    return start, amp * np.sin(2 * np.pi * f * tt + mod) * np.exp(-tt * 1.4)


def bass_pulse(note, start, length, rate=4.0):
    """Soft sequenced analog bass."""
    n = int(length * SR)
    tt = np.arange(n) / SR
    osc = saw(hz(note), n) + 0.6 * np.sign(np.sin(2 * np.pi * hz(note) * 0.5 * tt))
    gate = (np.exp(-((tt * rate) % 1.0) * 6))
    return start, lp(osc, 180 + 900 * gate) * gate * env(n, 0.05, 0.3)


def place(bus, item, gain=1.0):
    start, sig = item
    i = int(start * SR)
    j = min(len(bus), i + len(sig))
    if j > i:
        bus[i:j] += gain * sig[: j - i]


def big_reverb(x, seconds=3.2, seed=1):
    """Convolution with a synthetic decaying noise tail (lush hall)."""
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    tt = np.arange(n) / SR
    ir = rng.standard_normal(n) * np.exp(-tt * 6.9 / seconds)
    ir = lp(ir, 4500)
    ir[0] = 0
    size = 1 << int(np.ceil(np.log2(len(x) + n)))
    y = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[: len(x)]
    return y / (np.max(np.abs(y)) + 1e-9)


def chorus(x, depth_ms=6.0, rate=0.35, phase=0.0):
    d = (depth_ms / 1000 * SR) * (1 + np.sin(2 * np.pi * rate * t + phase)) / 2 + 40
    idx = np.clip(np.arange(N) - d, 0, N - 1)
    i0 = idx.astype(int)
    frac = idx - i0
    i1 = np.minimum(i0 + 1, N - 1)
    return x[i0] * (1 - frac) + x[i1] * frac


def master(dry, mix=0.45):
    wet = big_reverb(dry)
    dry = dry / (np.max(np.abs(dry)) + 1e-9)
    left = (1 - mix) * chorus(dry, phase=0) + mix * wet
    right = (1 - mix) * chorus(dry, phase=np.pi) + mix * np.roll(wet, int(0.013 * SR))
    st = np.stack([left, right], axis=1)
    fade = np.clip((DUR - t) / 0.8, 0, 1)[:, None] * np.clip(t / 0.05, 0, 1)[:, None]
    st = np.tanh(st * fade * 1.2)
    return st / (np.max(np.abs(st)) + 1e-9) * 0.89


def cue_1():
    """Orbital Coffee: warm, rain-soaked D major 9 drift."""
    bus = np.zeros(N)
    for note in ["D3", "A3", "E4", "F#4", "C#5"]:
        place(bus, cs80_voice(note, 0.0, 5.4, bright=0.8), 0.22)
    for note in ["B2", "F#3", "D4", "A4", "E5"]:
        place(bus, cs80_voice(note, 4.6, 5.4, bright=0.9), 0.22)
    for s, n in [(1.2, "F#5"), (2.4, "A5"), (3.3, "E5"), (5.6, "D5"), (6.8, "F#5"), (8.0, "C#6")]:
        place(bus, bell(n, s), 0.12)
    return master(bus)


def cue_2():
    """Kinetic Motors: night-drive pulse under a rising brass line."""
    bus = np.zeros(N)
    for s, n in [(0, "E2"), (2.5, "C2"), (5.0, "G2"), (7.5, "D2")]:
        place(bus, bass_pulse(n, s, 2.5, rate=4.0), 0.35)
    for s, chord in [(0.3, ["E3", "B3", "G4"]), (2.8, ["C3", "G3", "E4"]),
                     (5.3, ["G3", "D4", "B4"]), (7.8, ["D3", "A3", "F#4"])]:
        for note in chord:
            place(bus, cs80_voice(note, s, 2.6, bright=1.0, vib=5.5), 0.17)
    for s, n in [(0.8, "B5"), (3.3, "G5"), (5.8, "D6"), (8.3, "F#5")]:
        place(bus, bell(n, s, 2.2), 0.1)
    return master(bus, 0.4)


def cue_3():
    """Off-World Colonies: slow majestic brass swell, opening fifths."""
    bus = np.zeros(N)
    for note in ["C2", "G2", "C3"]:
        place(bus, cs80_voice(note, 0.0, 10.0, bright=0.6, vib=4.5), 0.25)
    for s, chord in [(0.6, ["G3", "D4", "G4"]), (3.6, ["A#3", "F4", "A#4"]), (6.4, ["G3", "D4", "A4", "D5"])]:
        for note in chord:
            place(bus, cs80_voice(note, s, 10.0 - s, bright=1.2, vib=5.2), 0.15)
    for s, n in [(2.0, "D6"), (4.8, "F5"), (7.4, "A5"), (8.2, "D6")]:
        place(bus, bell(n, s, 3.0), 0.09)
    return master(bus, 0.5)


def write(path, st):
    pcm = (st * 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for i, fn in enumerate([cue_1, cue_2, cue_3], 1):
        p = os.path.join(OUT, f"nexus-ad-{i}.wav")
        write(p, fn())
        print("wrote", p)
