#!/usr/bin/env python3
"""Synthesise the 7-second orchestral NEXUS intro cue -> roku/sounds/intro.wav (stereo, 44.1 kHz).

An original cue in the style of late-70s/80s orchestral sci-fi scores (no existing melody is used):

  0.0 – 4.6 s  low strings swell on D; high violins shimmer (tremolo) and open up;
               a solo horn call (D – A – D) rises over the spin;
               each letter locks in with a harp glissando landing on a celesta note
               (ascending D-major pentatonic: D A D' F#' A');
               suspended-cymbal swell + timpani roll build the tension
  4.6 s        TUTTI: the heroic ♭VI – ♭VII – I cadence (B♭ → C → D) arrives on D major:
               trumpet fanfare, horns, trombones, full strings, timpani hit, bass drum, cymbal crash
  4.6 – 7.0 s  the chord blooms and rings out into the hall.

Timings must match roku/components/SplashIntro.brs (SPIN_START, STOPS, FINAL).
Requires numpy.  Usage: python3 tools/make_intro_sound.py
"""
import os
import wave

import numpy as np

SR = 44100
DUR = 7.0
N = int(SR * DUR)
rng = np.random.default_rng(1977)

SPIN_START = 0.40
STOPS = [2.10 + 0.60 * i for i in range(5)]       # 2.1 2.7 3.3 3.9 4.5
FINAL = STOPS[-1] + 0.10                          # 4.6 — title complete

L = np.zeros(N)
R = np.zeros(N)

NOTE = {"C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "F": 5, "F#": 6, "Gb": 6, "G": 7,
        "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11}


def hz(n):
    name, octv = n[:-1], int(n[-1])
    return 440.0 * 2 ** ((NOTE[name] + 12 * (octv + 1) - 69) / 12)


def env(n, a, r, curve=1.6):
    e = np.ones(n)
    ai, ri = max(1, int(a * SR)), max(1, int(r * SR))
    ai, ri = min(ai, n), min(ri, n)
    e[:ai] = np.linspace(0, 1, ai) ** curve
    e[n - ri:] *= np.linspace(1, 0, ri) ** 1.3
    return e


def place(sig, start, gain=1.0, pan=0.0):
    """pan -1 (left) … +1 (right), constant-power."""
    i = int(start * SR)
    j = min(N, i + len(sig))
    if j <= i:
        return
    a = (pan + 1) * np.pi / 4
    L[i:j] += gain * np.cos(a) * sig[: j - i]
    R[i:j] += gain * np.sin(a) * sig[: j - i]


def additive(freq_curve, n, weights):
    """Sum of harmonics with a per-harmonic amplitude curve: weights(k) -> array or scalar."""
    ph = 2 * np.pi * np.cumsum(freq_curve) / SR
    out = np.zeros(n)
    f0 = float(np.mean(freq_curve))
    for k in range(1, int(min(40, 14000 / f0)) + 1):
        w = weights(k)
        if np.isscalar(w) and w == 0:
            continue
        out += w * np.sin(k * ph + rng.uniform(0, 2 * np.pi))
    return out


# ------------------------------------------------------------------ instruments
def strings(note, length, bright=0.6, voices=7, attack=0.5, release=0.8, tremolo=0.0):
    """String section: several detuned bowed voices with independent vibrato + bow noise."""
    n = int(length * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    f = hz(note)
    for _ in range(voices):
        det = 2 ** (rng.uniform(-9, 9) / 1200)
        vib_rate, vib_depth = rng.uniform(4.8, 6.2), rng.uniform(0.002, 0.0045)
        onset = np.clip(t / 0.6, 0, 1)                                   # vibrato fades in
        fc = f * det * (1 + vib_depth * onset * np.sin(2 * np.pi * vib_rate * t + rng.uniform(0, 6)))
        swell = np.clip(t / max(0.2, attack * 1.5), 0, 1)
        # bowed spectrum: ~1/k with a body resonance bump around 2.5–3.5 kHz; brightness grows with the swell
        def w(k, swell=swell):
            fk = k * f
            body = 1 + 0.6 * np.exp(-((fk - 3000) / 900) ** 2)
            return (1.0 / k ** (1.35 - 0.45 * bright * swell)) * body * (fk < 12000)
        out += additive(fc, n, w)
    out /= voices
    if tremolo:
        out *= 1 - tremolo * (0.5 + 0.5 * np.sin(2 * np.pi * 13 * t + rng.uniform(0, 6)))
    noise = rng.standard_normal(n)
    noise = noise - np.concatenate([[0], noise[:-1]]) * 0.6
    out += 0.015 * noise * np.clip(t / attack, 0, 1)
    return out * env(n, attack, release)


def brass(note, length, dyn=1.0, voices=3, attack=0.06, release=0.5, scoop=True):
    """Horn/trumpet/trombone section: brightness rises with loudness, small lip scoop at the onset."""
    n = int(length * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    f = hz(note)
    loud = np.clip(t / max(attack * 3, 0.05), 0, 1) * dyn
    for _ in range(voices):
        det = 2 ** (rng.uniform(-6, 6) / 1200)
        bend = (1 - 0.018 * np.exp(-t / 0.045)) if scoop else 1.0
        vib = 1 + 0.003 * np.clip((t - 0.35) / 0.4, 0, 1) * np.sin(2 * np.pi * rng.uniform(4.8, 5.6) * t)
        fc = f * det * bend * vib
        def w(k, loud=loud):
            return (1.0 / k ** (2.2 - 1.25 * loud)) * ((k * f) < 9000)
        out += additive(fc, n, w)
    out /= voices
    breath = rng.standard_normal(n) * np.exp(-t / 0.05) * 0.04
    return (out + breath) * env(n, attack, release, 1.2)


def celesta(note, length=2.2):
    n = int(length * SR)
    t = np.arange(n) / SR
    f = hz(note)
    tone = (np.sin(2 * np.pi * f * t) + 0.35 * np.sin(2 * np.pi * f * 4.0 * t) * np.exp(-t * 9)
            + 0.18 * np.sin(2 * np.pi * f * 2.0 * t) * np.exp(-t * 4))
    return tone * np.exp(-t * 2.6) * np.clip(t / 0.002, 0, 1)


def harp(note, length=1.6):
    n = int(length * SR)
    t = np.arange(n) / SR
    f = hz(note)
    out = sum((1 / k ** 1.4) * np.sin(2 * np.pi * f * k * t) * np.exp(-t * (2.5 + 1.4 * k)) for k in range(1, 7))
    return out * np.clip(t / 0.003, 0, 1)


def harp_gliss(end_time, notes, span=0.32):
    for k, nn in enumerate(notes):
        place(harp(nn), end_time - span + span * k / max(1, len(notes) - 1), 0.16, pan=-0.55 + 0.1 * k / len(notes))


def timpani_hit(note, length=2.8, vel=1.0):
    n = int(length * SR)
    t = np.arange(n) / SR
    f = hz(note) * (1 + 0.04 * np.exp(-t / 0.08))                    # head settles after the strike
    ph = 2 * np.pi * np.cumsum(f) / SR
    body = (np.sin(ph) + 0.55 * np.sin(1.504 * ph) * np.exp(-t * 3) + 0.35 * np.sin(1.742 * ph) * np.exp(-t * 4)
            + 0.22 * np.sin(2.0 * ph) * np.exp(-t * 5))
    mallet = rng.standard_normal(n) * np.exp(-t * 90) * 0.5
    return vel * (body * np.exp(-t * 1.5) + mallet)


def bass_drum(length=2.2):
    n = int(length * SR)
    t = np.arange(n) / SR
    f = 42 + 35 * np.exp(-t / 0.06)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 2.2) + rng.standard_normal(n) * np.exp(-t * 60) * 0.3


def cymbal(length, swell=0.0):
    """swell > 0: suspended-cymbal roll crescendo of that many seconds; else a crash."""
    n = int(length * SR)
    t = np.arange(n) / SR
    x = rng.standard_normal(n)
    x = x - np.convolve(x, np.ones(6) / 6, mode="same")               # high-pass: keep the shimmer
    shimmer = 1 + 0.25 * np.sin(2 * np.pi * 7.3 * t) * np.sin(2 * np.pi * 0.9 * t)
    if swell:
        return x * shimmer * (np.clip(t / swell, 0, 1) ** 2.2)
    return x * shimmer * np.exp(-t * 0.95) * (1 - np.exp(-t * 300))


# ------------------------------------------------------------------ the cue
# 1) foundation: celli + basses on D, swelling towards the tutti
place(strings("D2", FINAL + 0.1, bright=0.3, attack=1.6, release=0.15), 0.0, 0.55, pan=0.45)
place(strings("D3", FINAL + 0.1, bright=0.4, attack=2.0, release=0.15), 0.2, 0.40, pan=0.35)
place(strings("A2", FINAL - 1.6 + 0.1, bright=0.45, attack=1.0, release=0.15), 1.6, 0.30, pan=0.4)

# 2) high violins: shimmering tremolo that opens up (D – A – D – F#)
for st, nn, ln in [(0.3, "A4", 4.4), (0.5, "D5", 4.2), (1.4, "F#5", 3.3), (2.6, "A5", 2.1)]:
    place(strings(nn, ln, bright=0.8, voices=8, attack=1.2, release=0.12, tremolo=0.35), st, 0.16, pan=-0.6)

# 3) solo horn call over the spin: D4 – A4 – D5 (rising fifth + fourth)
place(brass("D4", 0.75, dyn=0.55, voices=1, attack=0.12, release=0.25), 0.55, 0.22, pan=-0.25)
place(brass("A4", 0.75, dyn=0.65, voices=1, attack=0.10, release=0.25), 1.25, 0.22, pan=-0.25)
place(brass("D5", 1.30, dyn=0.75, voices=1, attack=0.10, release=0.5), 1.95, 0.22, pan=-0.25)

# 4) letter lock-ins: harp glissando landing on a celesta note (ascending pentatonic)
pent = ["D4", "E4", "F#4", "A4", "B4", "D5", "E5", "F#5", "A5", "B5", "D6"]
for i, (stop, target) in enumerate(zip(STOPS, ["D5", "A5", "D6", "F#5", "A5"])):
    lo = 2 + i
    harp_gliss(stop, pent[lo:lo + 5], span=0.24)
    place(celesta(target), stop, 0.30, pan=-0.15 + 0.08 * i)
    place(celesta(target.replace("5", "6").replace("4", "5")), stop + 0.01, 0.10, pan=0.2)

# 5) tension: cymbal swell + timpani roll (crescendo) into the hit
swell_len = FINAL - 3.0
place(cymbal(swell_len, swell=swell_len), 3.0, 0.20, pan=0.15)
for k, st in enumerate(np.arange(3.55, FINAL - 0.02, 1 / 16)):
    vel = 0.12 + 0.6 * ((st - 3.55) / (FINAL - 3.55)) ** 1.5
    place(timpani_hit("A2" if k % 2 else "D2", 0.6, vel), st, 0.35, pan=0.05)

# 6) the heroic cadence: Bb major -> C major -> D major (brass + strings)
cad = [(FINAL - 0.62, ["Bb3", "D4", "F4"], ["Bb2", "F3"]),
       (FINAL - 0.31, ["C4", "E4", "G4"], ["C3", "G3"])]
for st, high, low in cad:
    for nn in high:
        place(brass(nn, 0.36, dyn=0.8, voices=2, attack=0.03, release=0.08, scoop=False), st, 0.15, pan=0.25)
    for nn in low:
        place(brass(nn, 0.36, dyn=0.7, voices=2, attack=0.04, release=0.08, scoop=False), st, 0.14, pan=0.5)
    for nn in [high[0], high[-1]]:
        place(strings(nn.replace("3", "4").replace("4", "5", 1) if "3" in nn else nn, 0.36, bright=0.9, voices=6,
                      attack=0.04, release=0.08), st, 0.10, pan=-0.5)

# 7) TUTTI on D major
ring = DUR - FINAL
#    trumpets: fanfare D5 – A4 – D5 (held), then the chord
place(brass("D5", 0.24, dyn=1.0, attack=0.02, release=0.05), FINAL, 0.20, pan=0.15)
place(brass("A4", 0.16, dyn=1.0, attack=0.02, release=0.04), FINAL + 0.24, 0.20, pan=0.15)
place(brass("D5", ring - 0.4, dyn=1.0, attack=0.03, release=1.2), FINAL + 0.40, 0.22, pan=0.15)
place(brass("F#5", ring - 0.4, dyn=0.9, attack=0.03, release=1.2), FINAL + 0.40, 0.14, pan=0.2)
place(brass("A5", ring - 0.4, dyn=0.9, attack=0.03, release=1.2), FINAL + 0.40, 0.11, pan=0.1)
#    horns + trombones
for nn, g in [("D4", 0.17), ("F#4", 0.12), ("A4", 0.13)]:
    place(brass(nn, ring, dyn=0.95, voices=4, attack=0.05, release=1.4), FINAL, g, pan=-0.3)
for nn, g in [("D2", 0.17), ("A2", 0.15), ("D3", 0.13)]:
    place(brass(nn, ring, dyn=0.9, voices=3, attack=0.05, release=1.4), FINAL, g, pan=0.45)
#    full strings
for nn, g, pan in [("D2", 0.32, 0.5), ("D3", 0.26, 0.4), ("A3", 0.2, 0.2), ("F#4", 0.17, -0.3),
                   ("D5", 0.17, -0.55), ("A5", 0.13, -0.6), ("D6", 0.09, -0.65)]:
    place(strings(nn, ring, bright=1.0, voices=8, attack=0.05, release=1.6), FINAL, g, pan)
#    percussion
place(timpani_hit("D2", ring, 1.0), FINAL, 0.7, pan=0.0)
place(bass_drum(ring), FINAL, 0.55, pan=0.0)
place(cymbal(ring), FINAL, 0.30, pan=-0.1)
place(cymbal(ring) * 0.7, FINAL + 0.01, 0.18, pan=0.3)
#    celesta sparkle on top
for k, nn in enumerate(["D6", "A6", "F#6"]):
    place(celesta(nn, 2.0), FINAL + 0.42 + 0.11 * k, 0.12, pan=-0.4 + 0.3 * k)


# ------------------------------------------------------------------ hall + master
def hall_ir(seconds, seed):
    r = np.random.default_rng(seed)
    n = int(seconds * SR)
    t = np.arange(n) / SR
    ir = r.standard_normal(n) * np.exp(-t * 6.9 / seconds)
    ir = np.convolve(ir, np.ones(5) / 5, mode="same")                # air absorption (darker tail)
    ir[: int(0.018 * SR)] = 0                                          # pre-delay
    for d, g in [(0.011, 0.5), (0.017, 0.4), (0.023, 0.35), (0.031, 0.3), (0.041, 0.22)]:  # early reflections
        ir[int(d * SR)] += g
    return ir


def convolve(x, ir):
    size = 1 << int(np.ceil(np.log2(len(x) + len(ir))))
    return np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[: len(x)]


wetL = convolve(L, hall_ir(2.6, 1))
wetR = convolve(R, hall_ir(2.6, 2))
peak_dry = max(np.abs(L).max(), np.abs(R).max())
wetL *= peak_dry / (np.abs(wetL).max() + 1e-9)
wetR *= peak_dry / (np.abs(wetR).max() + 1e-9)
mix = 0.34
outL = (1 - mix) * L + mix * wetL
outR = (1 - mix) * R + mix * wetR

t = np.arange(N) / SR
fade = np.clip((DUR - t) / 0.7, 0, 1) ** 1.5 * np.clip(t / 0.03, 0, 1)
st = np.stack([outL, outR], axis=1) * fade[:, None]
st /= np.abs(st).max() + 1e-9
st = np.tanh(st * 1.5) / np.tanh(1.5)                                   # gentle bus compression
st *= 0.89 / (np.abs(st).max() + 1e-9)

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "roku", "sounds", "intro.wav")
os.makedirs(os.path.dirname(out), exist_ok=True)
with wave.open(out, "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes((st * 32767).astype("<i2").tobytes())
print("wrote", os.path.normpath(out), f"({DUR:.1f}s stereo)")
