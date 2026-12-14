"""NEXUS pre-play sting: a 3.2-second cue for the short logo ident that plays before a movie or
episode -> tools/build/sting.wav

Same orchestra as the launch intro (tools/make_intro_sound.py), scaled down to match
docs/mockups/intro-sting: a soft shimmer as the point of light opens, a quick celesta sparkle as
the letters trace on (0.52-1.0 s), a warm D major chord on the glint (1.5 s), a high ping for the
heart, one soft heartbeat, then a falling shimmer as the title folds back into the line.
"""
import os
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))

# borrow the instruments from the launch intro generator (everything above "the cue")
_src = open(os.path.join(HERE, "make_intro_sound.py")).read()
_src = _src.split("# ------------------------------------------------------------------ the cue")[0]
exec(compile(_src, "make_intro_sound.py", "exec"))      # defines SR, hz, env, place, strings, brass, celesta, …

DUR = 3.2
N = int(SR * DUR)
L = np.zeros(N)
R = np.zeros(N)
rng = np.random.default_rng(2032)
TRACE = [0.52, 0.64, 0.76, 0.88, 1.0]
GLINT = 1.5

# the point of light: a quiet cymbal shimmer and a low D pad that carries the whole sting
place(cymbal(0.6, swell=0.6), 0.0, 0.07, pan=0.1)
place(strings("D3", 2.9, bright=0.35, attack=0.7, release=0.9), 0.05, 0.22, pan=0.35)
place(strings("A3", 2.7, bright=0.4, attack=0.8, release=0.9), 0.25, 0.14, pan=-0.3)

# letters tracing on: a celesta sparkle per letter, a harp run underneath
for i, (t0, nn) in enumerate(zip(TRACE, ["D5", "E5", "F#5", "A5", "B5"])):
    place(celesta(nn, 1.6), t0, 0.20, pan=-0.4 + 0.2 * i)
harp_gliss(GLINT - 0.04, ["D4", "F#4", "A4", "B4", "D5", "F#5"], span=0.30)

# the glint: a warm, soft D major chord (horns + strings), a celesta on top, a light timpani
for nn, pan in [("D4", -0.2), ("F#4", 0.1), ("A4", 0.3)]:
    place(brass(nn, 1.3, dyn=0.45, voices=2, attack=0.10, release=0.7, scoop=False), GLINT, 0.11, pan=pan)
for nn in ["D5", "A5"]:
    place(strings(nn, 1.4, bright=0.8, voices=7, attack=0.12, release=0.8), GLINT, 0.10, pan=-0.5)
place(celesta("D6", 2.0), GLINT, 0.22, pan=0.0)
place(timpani_hit("D2", 1.6, 0.5), GLINT, 0.30, pan=0.05)

# the heart: a high ping as it pops, then one soft heartbeat
place(celesta("F#6", 1.2), GLINT + 0.1, 0.14, pan=0.45)
for dt, g in [(0.62, 0.22), (0.78, 0.14)]:
    place(bass_drum(0.8), GLINT + 0.08 + dt, g, pan=0.0)

# the fold: a falling shimmer as the title closes back into a point
n = int(0.7 * SR)
t = np.arange(n) / SR
fall = sum(np.sin(2 * np.pi * np.cumsum(hz(nn) * (1 - 0.25 * t / 0.7)) / SR) for nn in ["D6", "A6"]) * 0.5
fall *= np.clip(t / 0.25, 0, 1) * np.clip((0.7 - t) / 0.3, 0, 1)
place(fall, 2.4, 0.05, pan=-0.2)


# ------------------------------------------------------------------ hall + master
def hall_ir(seconds, seed):
    r = np.random.default_rng(seed)
    m = int(seconds * SR)
    tt = np.arange(m) / SR
    ir = r.standard_normal(m) * np.exp(-tt * 6.9 / seconds)
    ir = np.convolve(ir, np.ones(5) / 5, mode="same")
    ir[: int(0.02 * SR)] = 0
    return ir


def convolve(x, ir):
    size = 1 << int(np.ceil(np.log2(len(x) + len(ir))))
    return np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[: len(x)]


wetL = convolve(L, hall_ir(2.4, 31))
wetR = convolve(R, hall_ir(2.4, 32))
peak = max(np.abs(L).max(), np.abs(R).max())
wetL *= peak / (np.abs(wetL).max() + 1e-9)
wetR *= peak / (np.abs(wetR).max() + 1e-9)
mix = 0.35
T = np.arange(N) / SR
fade = np.clip((DUR - T) / 0.45, 0, 1) ** 1.5 * np.clip(T / 0.01, 0, 1)
st = np.stack([(1 - mix) * L + mix * wetL, (1 - mix) * R + mix * wetR], axis=1) * fade[:, None]
st /= np.abs(st).max() + 1e-9
st = np.tanh(st * 1.6) / np.tanh(1.6)
st *= 0.80 / (np.abs(st).max() + 1e-9)          # a little quieter than the launch intro

out = os.path.join(HERE, "build", "sting.wav")
os.makedirs(os.path.dirname(out), exist_ok=True)
with wave.open(out, "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes((st * 32767).astype("<i2").tobytes())
print("wrote", os.path.normpath(out), f"({DUR:.1f}s stereo)")
