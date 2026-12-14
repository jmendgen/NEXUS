#!/usr/bin/env python3
"""Alternative 7-second NEXUS intro cue, "Hollywood studio" style -> tools/build/intro_studio.wav

Same timing as the animation (roku/data/intro.json): letters lock in at 2.1 2.7 3.3 3.9 4.5 s,
title complete + flash at 4.6 s, fade to black from ~6.5 s. Original material only:

  0.0 s        low brass "braam" + sub boom on D: the logo is about to happen
  0.4 – 4.6 s  driving spiccato string ostinato in D minor (accelerating crescendo),
               wordless choir pad rising underneath, horns state a 4-note motif (D – A – Bb – A)
  2.1 – 4.5 s  every letter lock-in lands on a low drum impact + choir stab, climbing in pitch
  3.4 – 4.6 s  riser (reverse cymbal + string run), then a split-second "suck-back" of silence
  4.6 s        TUTTI on D MAJOR (the minor -> major turn is the payoff): full brass chord with
               trumpets on top, choir "ah", full strings, timpani + taiko + sub drop, cymbal crash
  4.6 – 7.0 s  the chord holds and blooms in a big hall; a final soft timpani roll settles it.

Instruments are shared with tools/make_intro_sound.py (the current intro). The live app still uses
roku/sounds/intro.wav; pass --install to replace it with this cue.
Requires numpy.  Usage: python3 tools/make_intro_studio.py [--install]
"""
import os
import sys
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))

# borrow the instrument definitions (everything above "the cue") from the current intro generator
_src = open(os.path.join(HERE, "make_intro_sound.py")).read()
_src = _src.split("# ------------------------------------------------------------------ the cue")[0]
exec(compile(_src, "make_intro_sound.py", "exec"))      # defines SR, DUR, N, L, R, place, strings, brass, …
rng = np.random.default_rng(2049)


# ------------------------------------------------------------------ extra instruments
def choir(note, length, vowel="ah", voices=10, attack=0.6, release=1.0, dyn=1.0):
    """Wordless choir: detuned voices through vowel formants, slow vibrato, a little breath."""
    form = {"ah": [(730, 1.0, 90), (1090, 0.6, 110), (2440, 0.25, 160)],
            "oh": [(570, 1.0, 80), (840, 0.55, 100), (2410, 0.15, 160)]}[vowel]
    n = int(length * SR)
    t = np.arange(n) / SR
    f = hz(note)
    out = np.zeros(n)
    for _ in range(voices):
        det = 2 ** (rng.uniform(-14, 14) / 1200)
        fc = f * det * (1 + 0.006 * np.sin(2 * np.pi * rng.uniform(4.6, 5.8) * t + rng.uniform(0, 6)))

        def w(k):
            fk = k * f
            g = sum(a * np.exp(-((fk - c) / bw) ** 2 / 2) for c, a, bw in form)
            return (0.12 / k + g * (0.6 + 0.4 * dyn)) * (fk < 8000)
        out += additive(fc, n, w)
    out /= voices
    breath = rng.standard_normal(n)
    breath = np.convolve(breath, np.ones(8) / 8, mode="same") * 0.02
    return (out + breath) * env(n, attack, release)


def spiccato(note, length=0.16, vel=1.0):
    """Short bowed string stroke (section of 5)."""
    return strings(note, length, bright=0.55 + 0.4 * vel, voices=5, attack=0.012, release=0.07) * vel


def impact(length=2.5, pitch=48, vel=1.0):
    """Big cinematic drum: taiko body + sub sweep + a burst of noise."""
    n = int(length * SR)
    t = np.arange(n) / SR
    f = pitch + 70 * np.exp(-t / 0.035)
    body = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 3.2)
    sub = np.sin(2 * np.pi * np.cumsum(pitch * 0.62 + 18 * np.exp(-t / 0.2)) / SR) * np.exp(-t * 1.6) * 0.8
    skin = rng.standard_normal(n)
    skin = np.convolve(skin, np.ones(14) / 14, mode="same") * np.exp(-t * 38) * 1.4
    return vel * np.tanh(1.6 * (body + sub + skin))


def braam(note, length, dyn=1.0):
    """Low brass blast with overdriven edge (several horns + trombones in unison/octave)."""
    x = brass(note, length, dyn=dyn, voices=5, attack=0.04, release=length * 0.6, scoop=False)
    y = brass(note[:-1] + str(int(note[-1]) + 1), length, dyn=dyn, voices=4, attack=0.04,
              release=length * 0.6, scoop=False) * 0.5
    return np.tanh(2.2 * (x + y)) / np.tanh(2.2)


def riser(length):
    """Reverse-cymbal style noise swell with rising brightness."""
    n = int(length * SR)
    t = np.arange(n) / SR
    x = rng.standard_normal(n)
    hi = x - np.convolve(x, np.ones(4) / 4, mode="same")
    lo = np.convolve(x, np.ones(24) / 24, mode="same")
    p = t / length
    return (lo * (1 - p) + hi * p * 1.4) * p ** 3


# ------------------------------------------------------------------ the cue
STOPS = [2.10, 2.70, 3.30, 3.90, 4.50]
FINAL = 4.60
ring = DUR - FINAL

# 1) opening braam + sub boom (the screen is still dark)
place(braam("D2", 2.4, dyn=0.85), 0.0, 0.22, pan=0.0)
place(impact(3.0, pitch=40, vel=0.9), 0.0, 0.38, pan=0.0)
place(cymbal(2.4, swell=0) * 0.5, 0.02, 0.10, pan=-0.2)

# 2) driving spiccato ostinato in D minor, accelerating: eighths, then sixteenths from 3.3 s
pattern_lo = ["D3", "D3", "A2", "D3", "D3", "A2", "Bb2", "A2"]
pattern_hi = ["D4", "F4", "A4", "F4", "D4", "F4", "Bb4", "A4"]
tt, k = 0.55, 0
while tt < FINAL - 0.16:
    step = 0.15 if tt < 3.3 else 0.075
    p = (tt - 0.55) / (FINAL - 0.55)
    vel = 0.35 + 0.65 * p ** 1.3
    place(spiccato(pattern_lo[k % 8], 0.15, vel), tt, 0.30, pan=0.35)
    if tt > 1.2:
        place(spiccato(pattern_hi[k % 8], 0.13, vel), tt + 0.004, 0.18, pan=-0.45)
    tt += step
    k += 1

# 3) choir pad rising under the build: D minor, opening upward
place(choir("D3", FINAL - 0.6, "oh", attack=2.2, release=0.2), 0.6, 0.20, pan=0.2)
place(choir("A3", FINAL - 1.4, "oh", attack=1.8, release=0.2), 1.4, 0.16, pan=-0.2)
place(choir("F4", FINAL - 2.4, "ah", attack=1.4, release=0.2), 2.4, 0.13, pan=-0.35)
place(strings("D2", FINAL, bright=0.35, attack=1.8, release=0.1), 0.0, 0.35, pan=0.45)

# 4) horn motif (original): D – A – Bb – A, stated broad, second time an octave up
motif = [("D4", 0.7, 0.55), ("A4", 1.25, 0.45), ("Bb4", 1.75, 0.25), ("A4", 2.05, 0.6)]
for nn, st, ln in motif:
    place(brass(nn, ln, dyn=0.7, voices=4, attack=0.08, release=0.2), st, 0.20, pan=-0.25)
for nn, st, ln in [("D5", 2.9, 0.3), ("A5", 3.2, 0.3), ("Bb5", 3.5, 0.2), ("A5", 3.7, 0.7)]:
    place(brass(nn, ln, dyn=0.85, voices=3, attack=0.04, release=0.15), st, 0.13, pan=0.15)

# 5) letter lock-ins: drum impact + choir stab, climbing  (D  F  A  C  D)
for i, (stop, nn) in enumerate(zip(STOPS, ["D4", "F4", "A4", "C5", "D5"])):
    place(impact(1.4, pitch=46 + 6 * i, vel=0.55 + 0.1 * i), stop, 0.45, pan=0.0)
    place(choir(nn, 0.45, "ah", voices=8, attack=0.02, release=0.3, dyn=1.0), stop, 0.16 + 0.02 * i, pan=-0.1)
    place(celesta(nn.replace("4", "6").replace("5", "6"), 1.4), stop + 0.005, 0.07, pan=0.3)

# 6) riser into the hit, with a rising string run and timpani roll
place(riser(FINAL - 3.3), 3.3, 0.22, pan=0.0)
run = ["D4", "E4", "F4", "G4", "A4", "Bb4", "C5", "D5", "E5", "F5", "G5", "A5"]
for j, nn in enumerate(run):
    place(spiccato(nn, 0.09, 0.8), FINAL - 0.62 + j * 0.044, 0.12, pan=-0.5)
for k2, st in enumerate(np.arange(3.6, FINAL - 0.14, 1 / 18)):
    vel = 0.15 + 0.6 * ((st - 3.6) / (FINAL - 3.6)) ** 1.6
    place(timpani_hit("A2" if k2 % 2 else "D2", 0.5, vel), st, 0.33, pan=0.05)

# 7) TUTTI on D major
for nn, g in [("D5", 0.20), ("F#5", 0.15), ("A5", 0.13)]:                               # trumpets
    place(brass(nn, ring, dyn=1.0, voices=3, attack=0.02, release=1.3), FINAL, g, pan=0.15)
for nn, g in [("D4", 0.18), ("F#4", 0.14), ("A4", 0.15), ("D5", 0.10)]:                 # horns
    place(brass(nn, ring, dyn=1.0, voices=5, attack=0.04, release=1.5), FINAL, g, pan=-0.3)
place(braam("D2", ring, dyn=1.0), FINAL, 0.30, pan=0.35)                                # trombones + tuba
place(brass("A2", ring, dyn=0.95, voices=3, attack=0.04, release=1.5), FINAL, 0.14, pan=0.45)
for nn, g, pan in [("D2", 0.32, 0.5), ("D3", 0.26, 0.4), ("A3", 0.2, 0.2), ("F#4", 0.17, -0.3),
                   ("D5", 0.17, -0.55), ("A5", 0.13, -0.6), ("D6", 0.09, -0.65)]:       # strings
    place(strings(nn, ring, bright=1.0, voices=8, attack=0.04, release=1.7), FINAL, g, pan)
for nn, g, pan in [("D3", 0.16, 0.3), ("A3", 0.14, 0.1), ("D4", 0.15, -0.1),
                   ("F#4", 0.13, -0.25), ("A4", 0.11, -0.4)]:                           # choir
    place(choir(nn, ring, "ah", voices=10, attack=0.06, release=1.6), FINAL, g, pan)
place(impact(ring, pitch=38, vel=1.0), FINAL, 0.75, pan=0.0)                            # percussion
place(timpani_hit("D2", ring, 1.0), FINAL, 0.6, pan=0.0)
place(bass_drum(ring), FINAL, 0.45, pan=0.0)
place(cymbal(ring), FINAL, 0.32, pan=-0.15)
place(cymbal(ring) * 0.7, FINAL + 0.012, 0.2, pan=0.3)
for k3, nn in enumerate(["D6", "A6", "F#6", "D7"]):                                      # sparkle
    place(celesta(nn, 2.0), FINAL + 0.35 + 0.1 * k3, 0.09, pan=-0.4 + 0.25 * k3)
for k4, st in enumerate(np.arange(5.6, 6.6, 1 / 14)):                                   # settling roll
    vel = 0.35 * (1 - (st - 5.6) / 1.0) + 0.05
    place(timpani_hit("D2", 0.5, vel), st, 0.25, pan=0.0)

# 8) suck-back: a 70 ms near-silence right before the hit makes it land harder
t_all = np.arange(N) / SR
duck = 1 - 0.92 * np.clip(1 - np.abs(t_all - (FINAL - 0.045)) / 0.04, 0, 1)
pre = t_all < FINAL
L[pre] *= duck[pre]
R[pre] *= duck[pre]


# ------------------------------------------------------------------ hall + master
def hall_ir(seconds, seed):
    r = np.random.default_rng(seed)
    n = int(seconds * SR)
    t = np.arange(n) / SR
    ir = r.standard_normal(n) * np.exp(-t * 6.9 / seconds)
    ir = np.convolve(ir, np.ones(5) / 5, mode="same")
    ir[: int(0.024 * SR)] = 0
    for d, g in [(0.013, 0.5), (0.019, 0.42), (0.027, 0.35), (0.037, 0.3), (0.049, 0.22)]:
        ir[int(d * SR)] += g
    return ir


def convolve(x, ir):
    size = 1 << int(np.ceil(np.log2(len(x) + len(ir))))
    return np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[: len(x)]


wetL = convolve(L, hall_ir(3.4, 11))
wetR = convolve(R, hall_ir(3.4, 12))
peak_dry = max(np.abs(L).max(), np.abs(R).max())
wetL *= peak_dry / (np.abs(wetL).max() + 1e-9)
wetR *= peak_dry / (np.abs(wetR).max() + 1e-9)
mix = 0.38
outL = (1 - mix) * L + mix * wetL
outR = (1 - mix) * R + mix * wetR

fade = np.clip((DUR - t_all) / 0.8, 0, 1) ** 1.5 * np.clip(t_all / 0.01, 0, 1)
st = np.stack([outL, outR], axis=1) * fade[:, None]
st /= np.abs(st).max() + 1e-9
st = np.tanh(st * 2.2) / np.tanh(2.2)                                   # louder, more "trailer" bus glue
st *= 0.89 / (np.abs(st).max() + 1e-9)

if "--install" in sys.argv:
    out = os.path.join(HERE, "..", "roku", "sounds", "intro.wav")
else:
    out = os.path.join(HERE, "build", "intro_studio.wav")
os.makedirs(os.path.dirname(out), exist_ok=True)
with wave.open(out, "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes((st * 32767).astype("<i2").tobytes())
print("wrote", os.path.normpath(out), f"({DUR:.1f}s stereo)")
