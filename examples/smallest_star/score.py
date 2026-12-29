"""Original music and sound for The Smallest Star, synthesized from scratch with numpy."""

import wave

import numpy as np

SR = 44100
NOTE = {n: i for i, n in enumerate("C C# D D# E F F# G G# A A# B".split())}


def hz(n):
    return 440 * 2 ** ((NOTE[n[:-1]] + 12 * (int(n[-1]) + 1) - 69) / 12)


def compose(path, m, fps):
    dur = m["END"] / fps + .5
    n = int(dur * SR)
    rng = np.random.default_rng(5)
    dry, wet = np.zeros((n, 2)), np.zeros((n, 2))

    def put(x, at, gain=1.0, pan=0.0, send=.4):
        i = int(at * SR)
        if i >= n or i < 0:
            return
        x = x[: n - i] * gain
        st = np.stack([x * np.sqrt((1 - pan) / 2), x * np.sqrt((1 + pan) / 2)], 1)
        dry[i: i + len(x)] += st
        wet[i: i + len(x)] += st * send

    def box(f, d=2.6):  # music box: inharmonic bell partials
        t = np.arange(int(d * SR)) / SR
        x = sum(a * np.sin(2 * np.pi * f * k * t) * np.exp(-t * q) for k, a, q in ((1, 1, 2.0), (2.0, .35, 3.4), (3.01, .16, 5), (5.43, .10, 9), (8.2, .04, 14)))
        return x * np.minimum(1, t * 900)

    def strings(f, d, bright=1.0):
        t = np.arange(int(d * SR)) / SR
        x = np.zeros_like(t)
        for det in (-.0032, -.0011, .0014, .0035):
            ph = 2 * np.pi * f * (1 + det) * t + .10 * np.sin(2 * np.pi * (4.9 + det * 90) * t + det * 900) * np.minimum(1, t / 1.2)
            x += sum(np.sin(k * ph) / k ** (1.75 - .25 * bright) for k in range(1, 7))
        a, r = min(1.0, d * .35), min(1.4, d * .4)
        return x / 6 * np.minimum(1, t / a) * np.clip((d - t) / r, 0, 1)

    def bass(f, d):
        t = np.arange(int(d * SR)) / SR
        return (np.sin(2 * np.pi * f * t) + .25 * np.sin(4 * np.pi * f * t)) * np.minimum(1, t / .05) * np.exp(-t * .9)

    beat = 60 / 78
    bar = beat * 3  # a slow waltz in D
    chords = {"D": ("D3", "A3", "D4", "F#4"), "G": ("G2", "B3", "D4", "G4"), "A": ("A2", "A3", "C#4", "E4"), "Bm": ("B2", "B3", "D4", "F#4"),
              "Em": ("E3", "G3", "B3", "E4"), "F#m": ("F#2", "A3", "C#4", "F#4"), "Gm": ("G2", "A#3", "D4", "G4")}
    prog = "D G D A Bm G Em A".split()
    tune = [[("F#5", 0, 2), ("A5", 2, 1)], [("B5", 0, 2), ("A5", 2, 1)], [("F#5", 0, 1), ("E5", 1, 1), ("D5", 2, 1)], [("E5", 0, 3)],
            [("D5", 0, 1), ("F#5", 1, 1), ("B5", 2, 1)], [("A5", 0, 2), ("G5", 2, 1)], [("F#5", 0, 1), ("G5", 1, 1), ("E5", 2, 1)], [("A5", 0, 3)]]
    T = {k: v / fps for k, v in m.items()}
    talk = [(T["hello"] - .2, T["C2"] + .2), (T["tomas"] - .2, T["E"]), (T["believe"] - .2, T["believe"] + 1.8)]

    def level(t):  # the music steps back for dialogue and opens up for the flight
        v = .62 if t < T["B"] else .55
        if any(a - .6 < t < b for a, b in talk):
            v = .24
        if t > T["H"]:
            v = .75
        if t > T["rel"]:
            v = 1.0
        return v

    # bars are laid so a downbeat lands exactly when the stars come out
    first = T["I"] % bar
    k = 0
    at = first
    bi = int((T["I"] - first) / bar + .5)
    while at < T["END"] - 3.2:
        rel = k - bi  # 0 at the burst
        c = prog[rel % 8]
        g = level(at)
        ns = chords[c]
        big = at >= T["rel"]
        put(bass(hz(ns[0]), bar * 1.2), at, .20 * g, 0, .15)
        for i, q in enumerate(ns[1:]):
            put(strings(hz(q), bar * 1.25, 1.3 if big else .8), at - .12, (.085 if big else .050) * g, (-.5, .1, .5)[i], .7)
            put(box(hz(q) * 2, 1.6), at + beat * (i % 3), .050 * g, (-.4, .0, .4)[i], .6)
        if at > 1.0:
            for q, b, _ in tune[rel % 8]:
                put(box(hz(q)), at + b * beat, .17 * g, .1, .7)
                if big:
                    put(strings(hz(q), beat * 1.9, 1.6), at + b * beat - .06, .13 * g, -.15, .8)
                    put(strings(hz(q) * 2, beat * 1.7, .8), at + b * beat - .06, .035 * g, .35, .9)
        at += bar
        k += 1
    for i, q in enumerate(("D3", "A3", "D4", "F#4", "A4", "D5")):  # the last chord
        put(strings(hz(q), min(4.6, dur - at), 1.0), at, .085, (-.4, .4, -.2, .2, -.1, .1)[i], .9)
        put(box(hz(q) * 2, 3.0), at + i * .14, .10, 0, .9)

    # stars sound like glass
    def sparkle(t0, t1, count, gain, lo=6, hi=8, up=True):
        scale = ["D", "E", "F#", "A", "B"]
        for i in range(count):
            u = (i + rng.random()) / count
            o = lo + int((hi - lo) * (u if up else 1 - u) + rng.random() * .8)
            put(box(hz(scale[rng.integers(5)] + str(min(o, 8))), 1.1), t0 + (t1 - t0) * u, gain * rng.uniform(.4, 1), rng.uniform(-.8, .8), .9)

    def whoosh(t0, d, gain, a=500, b=3500):
        t = np.arange(int(d * SR)) / SR
        x = rng.normal(size=len(t))
        f = np.fft.rfftfreq(len(t), 1 / SR)
        lo, hi = (np.fft.irfft(np.fft.rfft(x) * np.exp(-((f - c) / (c * .55)) ** 2), len(t)) for c in (a, b))
        u = t / d
        y = lo * (1 - u) + hi * u
        put(y / abs(y).max() * np.sin(np.pi * u) ** 1.5, t0, gain, 0, .5)

    fall, land = T["fall"], T["sit"]
    whoosh(fall - .1, land - fall + .3, .16, 2600, 700)
    sparkle(fall, land + .3, 26, .055, up=False)
    put(bass(hz("D3"), 1.2), land, .22, 0, .5)
    sparkle(land, land + 1.2, 9, .05)
    for i, q in enumerate(("A6", "F#6")):  # Pip's sad little answer
        put(box(hz(q), .9), T["pip"] + .15 + i * .28, .10, .2, .6)
    for i, q in enumerate(("F#6", "E6", "D6")):
        put(box(hz(q), .9), T["pip"] + 1.15 + i * .20, .075, .2, .6)
    for i, q in enumerate(("D6", "F#6", "A6", "D7")):  # and the brave one
        put(box(hz(q), 1.4), T["believe"] + 1.10 + i * .11, .11, .1, .8)
    sparkle(T["rel"], T["I"], 40, .035)
    whoosh(T["rel"] + .2, T["I"] - T["rel"], .10, 400, 4200)
    t = np.arange(int(3 * SR)) / SR
    boom = np.sin(2 * np.pi * (44 * t + 9 * (1 - np.exp(-t * 6)))) * np.exp(-t * 1.6)
    put(boom, T["I"], .42, 0, .4)
    cym = rng.normal(size=len(t)) * np.exp(-t * 1.5)
    f = np.fft.rfftfreq(len(t), 1 / SR)
    cym = np.fft.irfft(np.fft.rfft(cym) * np.clip((f - 3500) / 4000, 0, 1), len(t))
    put(cym, T["I"], .10, 0, .6)
    sparkle(T["I"], T["I"] + 4, 60, .045)

    # night: a breath of wind and crickets, gone once the music takes over
    t = np.arange(n) / SR
    f = np.fft.rfftfreq(n, 1 / SR)
    wind = np.fft.irfft(np.fft.rfft(rng.normal(size=n)) * np.exp(-((f - 260) / 200) ** 2), n)
    wind = wind / abs(wind).max() * (.7 + .3 * np.sin(t * .7))
    cr = np.sin(2 * np.pi * 4350 * t) * (np.sin(2 * np.pi * 27 * t) > .1) * ((t * 1.35) % 1 < .34) + .6 * np.sin(2 * np.pi * 3900 * t) * (np.sin(2 * np.pi * 23 * t) > .2) * ((t * 1.02 + .4) % 1 < .30)
    fade = np.clip(t / 1.5, 0, 1) * np.interp(t, [0, T["H"], T["rel"] + 1, dur], [1, 1, .25, .15])
    for ch, d in ((0, 0), (1, 700)):
        dry[:, ch] += (.050 * np.roll(wind, d) + .0065 * np.roll(cr, d)) * fade
    # footsteps on the stones while Mira runs up
    for i in range(9):
        s = T["B"] + .25 + i * .37
        if s < T["C"] - 1.0:
            q = np.arange(int(.09 * SR)) / SR
            put((np.sin(2 * np.pi * 150 * q) + .5 * rng.normal(size=len(q))) * np.exp(-q * 70), s, .055, 0, .3)

    # a hall: exponentially decaying noise, by convolution
    L = int(2.6 * SR)
    q = np.arange(L) / SR
    N = 1 << int(np.ceil(np.log2(n + L)))
    for ch in (0, 1):
        ir = rng.normal(size=L) * np.exp(-q * 2.5) * np.minimum(1, q / .012)
        spec = np.fft.rfft(ir, N)
        fr = np.fft.rfftfreq(N, 1 / SR)
        r = np.fft.irfft(np.fft.rfft(wet[:, ch], N) * spec / (1 + (fr / 4200) ** 2), N)[:n]
        dry[:, ch] += r / np.sqrt((ir ** 2).sum()) * .62
    x = dry * np.clip((dur - t) / 2.2, 0, 1)[:, None]
    x = np.tanh(x / np.percentile(abs(x), 99.95) * .95) * .85
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((x * 32767).astype("<i2").tobytes())
    return path
