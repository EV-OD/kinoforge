"""Sound effects made from numbers: no downloads, no licences, a new take for every seed."""

from __future__ import annotations

import numpy as np

SR = 44100


def _t(d):
    return np.arange(int(d * SR)) / SR


def _noise(n, r, lo=20.0, hi=18000.0, tilt=0.0):
    """Noise between two frequencies; tilt -1 is brown-ish, 0 white."""
    f = np.fft.rfftfreq(n, 1 / SR)
    s = np.fft.rfft(r.standard_normal(n))
    g = 1 / (1 + (lo / np.maximum(f, 1)) ** 4) / (1 + (f / hi) ** 4) * np.maximum(f, 20) ** tilt
    x = np.fft.irfft(s * g, n)
    return x / (np.abs(x).max() + 1e-9)


def _sweep(n, r, centre, width=.5):
    """Noise whose band follows a moving centre frequency."""
    out, w = np.zeros(n + 4096), np.hanning(4096)
    f = np.fft.rfftfreq(4096, 1 / SR)
    for i in range(0, n, 1024):
        c = centre[min(i, n - 1)]
        g = np.exp(-(np.log(np.maximum(f, 1) / c) / width) ** 2)
        out[i:i + 4096] += np.fft.irfft(np.fft.rfft(r.standard_normal(4096) * w) * g, 4096) * w
    x = out[:n]
    return x / (np.abs(x).max() + 1e-9)


def _slow(n, r, rate, lo=0.0, hi=1.0):
    k = max(4, int(n / SR * rate) + 3)
    p = np.interp(np.arange(n), np.linspace(0, n, k), r.random(k))
    w = max(1, int(SR / rate / 2))
    if w < n:  # a running mean
        c = np.cumsum(np.pad(p, (w, w), "edge"))
        p = (c[w:w + n] - c[:n]) / w
    return lo + (hi - lo) * p


def _bell(t, f, decay, parts=((1, 1), (2.76, .5), (5.4, .25), (8.9, .12))):
    return sum(a * np.sin(2 * np.pi * f * k * t) * np.exp(-t * decay * k ** .6) for k, a in parts)


def _put(x, y, at):
    i = int(at * SR)
    m = min(len(y), len(x) - i)
    if m > 0:
        x[i:i + m] += y[:m]


def whoosh(d, r):
    t = _t(d)
    p = t / d
    return _sweep(len(t), r, 300 * (9 ** np.sin(np.pi * p) ** 1.3)) * np.sin(np.pi * p) ** 2.2


def riser(d, r):
    t = _t(d)
    p = t / d
    return (_sweep(len(t), r, 200 * 30 ** p) * .7 + np.sin(2 * np.pi * np.cumsum(80 * 8 ** p) / SR) * .35) * p ** 2.2 * np.minimum(1, (d - t) / .02)


def impact(d, r):
    t = _t(d)
    body = np.sin(2 * np.pi * np.cumsum(38 + 90 * np.exp(-t * 14)) / SR) * np.exp(-t * 4 / d)
    return body + _noise(len(t), r, 60, 2500, -.4) * np.exp(-t * 22) * .8 + _noise(len(t), r, 30, 300, -.5) * np.exp(-t * 5 / d) * .35


def sparkle(d, r):
    x, t = np.zeros(int(d * SR)), _t(min(d, 1.2))
    scale = np.array([0, 2, 4, 7, 9, 12, 14, 16, 19, 21, 24])
    for i in range(max(4, int(d * 13))):
        at = (i + r.random() * .7) / max(4, int(d * 13)) * d * .75
        k = min(len(scale) - 1, int(at / d * 11 + r.integers(0, 3)))
        _put(x, _bell(t, 1046.5 * 2 ** (scale[k] / 12), 6 + 5 * r.random()) * r.uniform(.3, 1), at)
    return x


def chime(d, r):
    t = _t(d)
    return sum(_bell(np.maximum(t - i * .11, 0), f, 3.2 / d * 1.5) * (t >= i * .11) for i, f in enumerate((783.99, 987.77, 1174.66)))


def pop(d, r):
    t = _t(d)
    return np.sin(2 * np.pi * np.cumsum(380 + 900 * np.minimum(1, t / .05)) / SR) * np.exp(-t * 45) * np.minimum(1, t / .002)


def click(d, r):
    t = _t(d)
    return _noise(len(t), r, 1500, 9000) * np.exp(-t * 500) + np.sin(2 * np.pi * 1900 * t) * np.exp(-t * 260) * .4


def wind(d, r):
    n = int(d * SR)
    g = _slow(n, r, .55, .25, 1)
    return _sweep(n, r, 220 + 520 * g, .45) * g ** 1.4 + _noise(n, r, 40, 300, -.5) * .25


def rain(d, r):
    n = int(d * SR)
    x = _noise(n, r, 900, 9000, -.25) * _slow(n, r, .8, .32, .42)
    for _ in range(int(d * 70)):
        t = _t(.03)
        _put(x, np.sin(2 * np.pi * r.uniform(1200, 5200) * t) * np.exp(-t * r.uniform(150, 500)) * r.random() ** 3 * .6, r.random() * d)
    return x


def ocean(d, r):
    n, t = int(d * SR), _t(d)
    g = sum(np.clip(np.sin(2 * np.pi * t / p + r.random() * 6), 0, 1) ** 2.2 for p in (7.3, 11.1)) * .6 + .12
    return _noise(n, r, 80, 1400, -.6) * g + _noise(n, r, 1500, 8000, -.3) * g ** 2 * .45


def fire(d, r):
    n = int(d * SR)
    x = _noise(n, r, 60, 700, -.5) * _slow(n, r, 4, .15, .4)
    for _ in range(int(d * 16)):
        t = _t(.02)
        _put(x, _noise(len(t), r, 900, 9000) * np.exp(-t * r.uniform(200, 900)) * r.random() ** 2.5, r.random() * d)
    return x


def thunder(d, r):
    t = _t(d)
    n = len(t)
    return _noise(n, r, 25, 180, -.6) * _slow(n, r, 5, .3, 1) * np.exp(-t * 3 / d) * np.minimum(1, t / .05) + _noise(n, r, 200, 5000, -.4) * np.exp(-t * 11) * .7


def heartbeat(d, r):
    x, t = np.zeros(int(d * SR)), _t(.25)
    b = np.sin(2 * np.pi * np.cumsum(42 + 40 * np.exp(-t * 30)) / SR) * np.exp(-t * 17)
    for i in np.arange(0, d, .86):
        _put(x, b, i)
        _put(x, b * .65, i + .27)
    return x


def footsteps(d, r):
    x, t = np.zeros(int(d * SR)), _t(.22)
    for i in np.arange(.08, d - .15, .5):
        y = _noise(len(t), r, 90, 420, -.3) * np.exp(-t * 32) + _noise(len(t), r, 900, 5200, -.2) * np.exp(-((t - .06) / .035) ** 2) * .28
        _put(x, y * r.uniform(.7, 1), i + r.uniform(-.015, .015))
    return x


def crickets(d, r):
    t = _t(d)
    x = np.zeros(len(t))
    for _ in range(4):
        f, p, ph = r.uniform(3900, 4900), r.uniform(.55, .95), r.random()
        c = ((t / p + ph) % 1)
        x += np.sin(2 * np.pi * f * t) * (np.sin(2 * np.pi * 32 * t) > 0) * (c < .32) * np.sin(np.pi * np.clip(c / .32, 0, 1)) * r.uniform(.3, 1)
    return x


def laser(d, r):
    t = _t(d)
    return np.sign(np.sin(2 * np.pi * np.cumsum(180 + 2400 * np.exp(-t * 9 / d)) / SR)) * np.exp(-t * 4 / d) * .6


KINDS = {  # name -> (maker, usual seconds, loops, room)
    "whoosh": (whoosh, .7, 0, .1), "riser": (riser, 3, 0, .2), "impact": (impact, 2, 0, .3), "sparkle": (sparkle, 1.8, 0, .4), "chime": (chime, 2.2, 0, .35), "pop": (pop, .2, 0, 0),
    "click": (click, .08, 0, 0), "wind": (wind, 12, 1, 0), "rain": (rain, 12, 1, 0), "ocean": (ocean, 24, 1, 0), "fire": (fire, 10, 1, 0), "thunder": (thunder, 5, 0, .4), "heartbeat": (heartbeat, 5.16, 0, .1),
    "footsteps": (footsteps, 4, 0, .08), "crickets": (crickets, 12, 1, 0), "laser": (laser, .4, 0, .1),
}


def make(kind: str, seconds: float | None = None, seed: int = 0) -> np.ndarray:
    """Stereo samples, peak 0.8. Ambiences loop without a seam."""
    fn, d, loops, room = KINDS[kind]
    d = seconds or d
    cross = min(1.5, d / 4) if loops else 0
    chans = []
    for ch in range(2):
        # each ear hears its own noise in an ambience, the same event otherwise
        x = fn(d + cross, np.random.default_rng(seed * 2 + ch if loops else seed))
        if cross:
            c = int(cross * SR)
            n = len(x) - c
            w = np.sqrt(np.linspace(0, 1, c))
            head = x[:c] * w + x[n:n + c] * w[::-1]
            x = np.concatenate([head, x[c:n]])
        if room:
            r = np.random.default_rng(seed + 100 + ch)
            t = _t(1.1)
            ir = r.standard_normal(len(t)) * np.exp(-t * 6.5)
            m = len(x) + len(t)
            wet = np.fft.irfft(np.fft.rfft(x, m) * np.fft.rfft(ir / np.sqrt((ir ** 2).sum()), m), m)
            x = np.pad(x, (0, len(t))) + wet * room
        chans.append(x)
    y = np.stack(chans, 1)
    if not loops:  # no clicks at the ends
        k = min(len(y) // 8, int(.01 * SR))
        y[-k:] *= np.linspace(1, 0, k)[:, None]
    return y / (np.abs(y).max() + 1e-9) * .8
