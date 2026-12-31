"""Take the roughness out of a spoken line: follow the pitch, and average each moment with its neighbours one pitch period away.
The voice repeats every period and stays; noise does not, and falls. Only the low part is treated: higher up a real voice is mostly
breath, and forcing that to repeat makes it buzz."""

import wave
from pathlib import Path

import numpy as np


def track(x, r, lo=75, hi=330):
    """(sample positions, period in samples, how voiced 0..1), every 5 ms"""
    n, hop = int(.045 * r), int(.005 * r)
    win = np.hanning(n)
    norm = np.fft.irfft(np.abs(np.fft.rfft(win, 2 * n)) ** 2)[: n]
    at, T, V = [], [], []
    pad = np.pad(x, n)
    a, b = int(r / hi), int(r / lo)
    for c in range(0, len(x), hop):
        s = pad[c + n - n // 2: c + n - n // 2 + n]
        s = (s - s.mean()) * win
        q = np.fft.irfft(np.abs(np.fft.rfft(s, 2 * n)) ** 2)[: n]
        q = q / (q[0] + 1e-9) / np.maximum(norm / norm[0], .05)
        k = a + int(np.argmax(q[a:b] * np.linspace(1.04, 1, b - a)))  # prefer the shorter period: no octave slips
        y0, y1, y2 = q[k - 1], q[k], q[k + 1]
        at.append(c)
        T.append(k + .5 * (y0 - y2) / (y0 - 2 * y1 + y2 - 1e-9))
        V.append(float(np.clip((y1 - .45) / .3, 0, 1)) * (s.std() > 60))
    T, V = np.array(T), np.array(V)
    med = np.array([np.median(T[max(0, i - 3): i + 4]) for i in range(len(T))])
    V *= np.abs(T / med - 1) < .12
    return np.array(at), med, np.convolve(V, np.ones(5) / 5, "same")


def split(x, r, edge):
    """(low, high) parts that add up to x again."""
    X, f = np.fft.rfft(x), np.fft.rfftfreq(len(x), 1 / r)
    low = np.fft.irfft(X * np.clip((edge * 1.35 - f) / (edge * .7), 0, 1), len(x))
    return low, x - low


def smooth_voice(src: Path, dst: Path, amount=.8, edge=1100, breath=.8, higher=1.0):
    """amount: how strongly to filter voiced sound below `edge` Hz. breath: how much of the sound above it to keep while a vowel sounds.
    higher: 1.05 raises the voice by 5 % and shortens it as much, with nothing added."""
    with wave.open(str(src)) as w:
        r, ch = w.getframerate(), w.getnchannels()
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16)[::ch].astype(float)
    if higher != 1:
        n = int(len(x) / higher)
        X = np.fft.rfft(x)
        X[int(len(X) * .98 / higher):] = 0
        x = np.interp(np.arange(n) * higher, np.arange(len(x) * 4) / 4, np.fft.irfft(X, len(x) * 4) * 4)
    i = np.arange(len(x))
    at, T, V = track(x, r)
    T, v = np.interp(i, at, T), np.interp(i, at, V)
    low, high = split(x, r, edge)
    near = [np.interp(i + k * T, i, low) for k in (-1, 1)]
    y = low * (1 - .5 * v * amount) + .25 * v * amount * (near[0] + near[1]) + high * (1 - (1 - breath) * v)
    y *= .8 * 32767 / max(1, np.abs(y).max())
    with wave.open(str(dst), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(r)
        w.writeframes(y.astype("<i2").tobytes())
