"""Music and sound for Kanxi's Café, made from scratch with numpy: bansuri, madal and a plucked string in a slow 6/8, and the forest and water."""

import sys
import wave
from pathlib import Path

import numpy as np

sys.path.append(str(Path(__file__).resolve().parent.parent / "smallest_star"))
from score import SR, hz  # noqa: E402

EIGHTH = .30  # six to a bar of 1.8 s
BAR = 6 * EIGHTH


# how loud a song is through the film, (second, volume): 1 is full. It is lower still wherever they speak.
SONG = [(0, .55), (6, .55), (9, .7), (15, .95), (27, .95), (29, 1.1), (35, 1.1), (37, .8), (54, .85), (57, 1), (60, .85), (65, .85), (71, .85), (75, .8), (77.6, 1.15), (79.5, 1), (81, .8), (87.8, .85), (89, 1.1), (90, 1.1)]


def recording(path, start, n, spoken):
    """A song (wav) that begins at `start` seconds. spoken: [(from, to)]. Under speech it does not only get quieter: the singer steps back,
    the sound turns warm and wide, and it stays so through short gaps, so it never pumps."""
    with wave.open(str(path)) as w:
        r, ch = w.getframerate(), w.getnchannels()
        x = np.frombuffer(w.readframes(int((n / SR + 2) * r)), "<i2").reshape(-1, ch)[:, [0, -1]] / 32768
    k = np.arange(int(len(x) * SR / r)) * r / SR
    x = np.stack([np.interp(k, np.arange(len(x)), x[:, c]) for c in (0, 1)], 1)
    i, t = int(start * SR), np.arange(n) / SR
    x = np.pad(x, ((i, 0), (0, 0)))[:n]
    x = np.pad(x, ((0, n - len(x)), (0, 0)))
    x *= .085 / np.sqrt((x[i:] ** 2).mean())

    joined = []
    for a, b in sorted(spoken):
        if joined and a - joined[-1][1] < 3.2:
            joined[-1][1] = b
        else:
            joined.append([a, b])
    soft, deep = np.zeros(n), np.zeros(n)
    for a, b in joined:
        soft = np.maximum(soft, np.clip(np.minimum((t - a + 1.5) / 1.4, (b + 1.9 - t) / 1.7), 0, 1))
    for a, b in spoken:
        deep = np.maximum(deep, np.clip(np.minimum((t - a + .5) / .45, (b + .6 - t) / .55), 0, 1))
    soft, deep = (q * q * (3 - 2 * q) for q in (soft, deep))

    N = 1 << int(np.ceil(np.log2(n + 3 * SR)))
    f = np.fft.rfftfreq(N, 1 / SR)
    mid, side = (np.fft.rfft(q, N) for q in ((x[:, 0] + x[:, 1]) / 2, (x[:, 0] - x[:, 1]) / 2))
    voice = np.clip((f - 180) / 160, 0, 1) * np.clip((5200 - f) / 1800, 0, 1)
    warm = 1 / (1 + (f / 3400) ** 2) ** .8
    mid, side = mid * (1 - .62 * voice) * warm, side * 1.25 * warm
    q = np.arange(int(2.6 * SR)) / SR
    rng = np.random.default_rng(5)
    tail = [np.fft.rfft(rng.normal(size=len(q)) * np.exp(-q * 2.4) * np.minimum(1, q / .03), N) for _ in (0, 1)]
    room = 1 / np.sqrt((np.exp(-q * 4.8)).sum())
    y = np.stack([np.fft.irfft((mid + g * side) * (1 + .42 * room * h / (1 + (f / 2600) ** 2)), N)[:n] for g, h in zip((1, -1), tail)], 1)
    hall = np.sqrt((x[i:] ** 2).mean() / (y[i:] ** 2).mean())  # equally loud, so SONG and the numbers below mean what they say
    vol = np.interp(t, *zip(*SONG)) * (1 - .40 * soft) * (1 - .52 * deep)
    return (x * np.cos(soft * np.pi / 2)[:, None] + y * hall * np.sin(soft * np.pi / 2)[:, None]) * vol[:, None]


def compose(path, m, fps, voices, song=None, song_at=1.0):
    """song: a recording to use in place of the flute music. Water, steps and the rest stay."""
    end = m["END"] / fps
    n = int((end + .5) * SR)
    t_all = np.arange(n) / SR
    rng = np.random.default_rng(27)
    dry, wet = np.zeros((n, 2)), np.zeros((n, 2))
    at = {k: (v - 1) / fps for k, v in m.items() if isinstance(v, int)}
    talk = np.zeros(n)  # everything steps back while he speaks
    for k, (_, s) in voices.items():
        a, b = at[k], at[k] + s
        talk = np.maximum(talk, np.clip(np.minimum((t_all - a + .5) / .4, (b + .7 - t_all) / .6), 0, 1))

    def put(x, t, gain=1.0, pan=0.0, send=.35):
        i = int(t * SR)
        if i >= n or i < 0:
            return
        x = x[: n - i] * gain
        st = np.stack([x * np.sqrt((1 - pan) / 2), x * np.sqrt((1 + pan) / 2)], 1)
        dry[i: i + len(x)] += st
        wet[i: i + len(x)] += st * send

    def band(x, lo, hi):
        f = np.fft.rfftfreq(len(x), 1 / SR)
        return np.fft.irfft(np.fft.rfft(x) * np.clip((f - lo * .7) / (lo * .3 + 1), 0, 1) * np.clip((hi * 1.4 - f) / (hi * .4), 0, 1), len(x))

    def flute(notes, t0, gain, breath=.10):
        """notes: [(name, start, length)] in eighths, played in one breath with slides between them."""
        T0, T1 = notes[0][1] * EIGHTH, (notes[-1][1] + notes[-1][2]) * EIGHTH + .25
        k = int((T1 - T0) * SR)
        t = np.arange(k) / SR
        p, a = np.zeros(k), np.zeros(k)
        for name, s, ln in notes:
            i, j = int((s * EIGHTH - T0) * SR), int(((s + ln) * EIGHTH - T0) * SR)
            p[i:] = np.log2(hz(name))
            a[i: j] = 1
            a[i: i + int(.025 * SR)] = .55  # each note is spoken with the tongue
        w = np.hanning(int(.075 * SR))
        p = np.convolve(np.pad(p, len(w), mode="edge"), w / w.sum(), "same")[len(w): -len(w)]
        w = np.hanning(int(.11 * SR))
        a = np.convolve(a, w / w.sum(), "same")
        held = np.convolve(a, np.ones(int(.5 * SR)) / int(.5 * SR), "full")[:k]
        ph = 2 * np.pi * np.cumsum(2 ** (p + .0075 * held ** 3 * np.sin(2 * np.pi * 5.1 * t))) / SR
        x = np.sin(ph) + .34 * np.sin(2 * ph + .4) + .11 * np.sin(3 * ph) + .03 * np.sin(4 * ph)
        air = band(rng.normal(size=k), 1500, 6500)
        put((x + breath * 2.2 * air) * a * (.86 + .14 * np.sin(2 * np.pi * 5.1 * t + 1)), t0 + T0, gain, .12, .75)

    def pluck(f, d=1.7, soft=.5):
        k, N = int(d * SR), int(SR / f)
        b = rng.uniform(-1, 1, N)
        for _ in range(2):
            b = b * (1 - soft / 2) + np.roll(b, 1) * soft / 2
        out = np.zeros(k)
        for i in range(0, k, N):  # one period at a time
            q = min(N, k - i)
            out[i: i + q] = b[:q]
            b = .497 * (b + np.roll(b, 1))
        return out * np.minimum(1, np.arange(k) / 40) * np.clip((k - np.arange(k)) / 4000, 0, 1)

    def drum(f, bend, decay, tap, d=.7):
        t = np.arange(int(d * SR)) / SR
        ph = 2 * np.pi * np.cumsum(f * (1 + bend * np.exp(-t * 28))) / SR
        return (np.sin(ph) + .35 * np.sin(1.52 * ph) * np.exp(-t * 14)) * np.exp(-t * decay) + tap * band(rng.normal(size=len(t)), 900, 4200) * np.exp(-t * 95)

    def pad(f, d):
        t = np.arange(int(d * SR)) / SR
        x = sum(np.sin(2 * np.pi * f * (1 + e) * k * t + e * 900) / k ** 2.1 for e in (-.0028, .0009, .0031) for k in (1, 2, 3, 4))
        return x / 3 * np.clip(t / (d * .35), 0, 1) * np.clip((d - t) / (d * .4), 0, 1)

    def bell(f, d=2.6):
        t = np.arange(int(d * SR)) / SR
        return sum(a * np.sin(2 * np.pi * f * k * t) * np.exp(-t * q) for k, a, q in ((1, 1, 1.9), (2.0, .3, 3.2), (2.98, .18, 5), (5.4, .08, 9))) * np.minimum(1, t * 700)

    low, high, slap = drum(78, .55, 6.5, .12), drum(210, .12, 15, .5), drum(330, .05, 32, 1.0, .25)
    chords = {"D": ("D3", "A3", "D4", "F#4"), "Bm": ("B2", "F#3", "B3", "D4"), "G": ("G2", "D3", "B3", "G4"), "A": ("A2", "E3", "A3", "E4"), "Em": ("E3", "B3", "E4", "G4")}
    tune = {  # five notes, D E F# A B, as hill songs like it
        "a": [("A4", 0, 2), ("B4", 2, 1), ("D5", 3, 3), ("E5", 6, 1), ("F#5", 7, 2), ("E5", 9, 1), ("D5", 10, 2)],
        "b": [("B4", 0, 2), ("D5", 2, 1), ("E5", 3, 2), ("D5", 5, 1), ("B4", 6, 1), ("A4", 7, 5)],
        "c": [("F#5", 0, 3), ("A5", 3, 2), ("F#5", 5, 1), ("E5", 6, 2), ("D5", 8, 1), ("E5", 9, 3)],
        "d": [("D5", 0, 2), ("E5", 2, 1), ("D5", 3, 1), ("B4", 4, 2), ("A4", 6, 2), ("B4", 8, 1), ("D5", 9, 3)],
    }

    def bars(t0, seq, gain, beat=0.0, tunes=None, octave=False, harp=True):
        """One chord a bar; a tune every two bars."""
        for i, c in enumerate(seq):
            t = t0 + i * BAR
            ns = chords[c]
            for j, q in enumerate(ns):
                put(pad(hz(q), BAR * 1.5), t - .15, .050 * gain, (-.5, .3, -.2, .5)[j], .6)
            if harp:
                for j, k in enumerate((0, 1, 2, 3, 2, 1)):
                    put(pluck(hz(ns[k])), t + j * EIGHTH + rng.normal(0, .006), gain * (.20 if j else .27), (-.35, -.1, .1, .3)[k], .35)
            if beat:
                for j, d, v in ((0, low, 1.0), (2, high, .42), (3, low, .55), (3, slap, .38), (4, high, .34), (5, high, .55)):
                    put(d, t + j * EIGHTH + rng.normal(0, .005), beat * v * .42 * rng.uniform(.85, 1.1), -.12 if d is low else .15, .22)
            if tunes and i % 2 == 0 and i // 2 < len(tunes) and tunes[i // 2] != "-":
                flute(tune[tunes[i // 2]], t, .150 * gain)
                if octave:
                    flute([(q[:-1] + str(int(q[-1]) - 1), s, ln) for q, s, ln in tune[tunes[i // 2]]], t + .02, .060 * gain, .02)

    # the trail: hardly any music, a bell for each colour, then the string and a first breath of flute
    for t, q in ((4.65, "D5"), (7.45, "F#5"), (8.0, "A5")):
        put(bell(hz(q)), t, .075, 0, .9)
    for i, t in enumerate(np.arange(8.45, 10.3, .13)):
        put(bell(hz(("D5", "E5", "F#5", "A5", "B5")[i % 5]) * (2 if i > 6 else 1), 1.2), float(t), .022, (i % 5 - 2) * .25, 1)
    bars(10.0, ["D", "Bm", "G", "A", "D", "Bm", "G", "Em", "A", "A"], .62, tunes=["-", "-", "a", "-", "-"])
    flute(tune["b"], 10 + 7 * BAR, .085)
    # the leaves open at 28.6: the drum comes in with the waterfall
    t0 = at["wide"] - BAR
    bars(t0, ["A", "D", "G", "D", "A", "Bm", "G", "A", "D"], 1.0, tunes=None)
    bars(t0 + BAR, ["D", "G", "D", "A", "Bm", "G", "A", "D", "G", "A", "D", "Bm", "G", "A", "D"], .30, beat=1.0, harp=False)
    for i, k in enumerate("adcb"):
        flute(tune[k], t0 + BAR * (1 + 2 * i), .150, .08)
    bars(t0 + 9 * BAR, ["G", "A", "D", "Bm", "G", "A", "D"], .85)
    flute(tune["c"], at["burger"] - .2, .135)
    # the bench: only the string, then only the flute, then nothing
    bars(60.4, ["Bm", "G", "D", "A"], .55, tunes=["d"])
    bars(at["d"] + .2, ["G", "D", "Em"], .28, harp=False)
    flute([("A4", 0, 3), ("B4", 3, 1), ("D5", 4, 8)], at["d"] + voices["d"][1] + .35, .115)
    # midnight
    new = at["new"]
    put(pad(hz("A3"), 3.0) + pad(hz("E4"), 3.0), new - 2.4, .09, 0, .9)
    for i, q in enumerate(("D4", "A4", "D5", "F#5")):
        put(bell(hz(q), 4.5), new + i * .03, (.17, .10, .10, .06)[i], (i - 1.5) * .3, 1)
    bars(new, ["D", "G", "D", "Bm", "G", "A", "D"], 1.0, beat=0.0, tunes=["a"], octave=True)
    bars(new, ["D", "G"], .1, beat=.8, harp=False)
    bars(at["f"] - .3, ["G", "D"], .1, beat=.55, harp=False)
    flute(tune["d"], new + 4 * BAR, .125)
    for _ in range(46):
        put(bell(hz(("D6", "E6", "F#6", "A6", "B6")[rng.integers(5)]), .9), new + .2 + rng.exponential(1.3), .014 * rng.uniform(.4, 1), rng.uniform(-.8, .8), 1)

    duck = 1 - .62 * talk
    dry *= duck[:, None]
    wet *= duck[:, None]
    if song:
        wet[:] = 0
        dry[:] = recording(song, song_at, n, [(at[k], at[k] + q) for k, (_, q) in voices.items()])

    # ---- what happens in the picture
    def thud(t, g):  # a shoe on earth and leaves
        k = np.arange(int(.12 * SR)) / SR
        put(np.sin(2 * np.pi * 95 * k) * np.exp(-k * 45) + .55 * band(rng.normal(size=len(k)), 500, 3800) * np.exp(-k * 32), t, g, rng.uniform(-.1, .1), .15)

    for a, b, r, g in ((.35, 2.7, .52, .13), (10.2, 15.3, .54, .06), (15.7, 19.8, .54, .035), (24.1, 27.8, .42, .075), (28.2, 34, .60, .045)):
        for t in np.arange(a, b, r):
            thud(float(t) + rng.normal(0, .015), g * rng.uniform(.8, 1.15))

    def noise(t, d, lo, hi, g, shape=1.5, pan=0.0):
        x = band(rng.normal(size=int(d * SR)), lo, hi)
        put(x / x.std() * np.sin(np.pi * np.linspace(0, 1, len(x)) ** .7) ** shape, t, g, pan, .2)

    noise(3.7, 1.1, 900, 5000, .010)  # cloth as she bends
    noise(21.02, .09, 1200, 6000, .050)
    noise(21.35, .07, 1200, 6000, .028)
    noise(21.62, .07, 1200, 6000, .022)
    noise(22.7, .5, 900, 5000, .012, pan=.2)
    noise(28.4, 1.6, 700, 7000, .040)
    for f in m["lamps"]:
        put(bell(hz("A5") * 2 ** (rng.choice([0, 3, 7]) / 12), .8), f / fps, .020, rng.choice([-.4, .4]), .8)
    noise(42.2, .5, 900, 5000, .010)
    op = at["open"]
    for k, a in ((1, 1), (2.76, .6), (5.4, .35), (8.9, .18)):  # the silver cover rings
        t = np.arange(int(2.2 * SR)) / SR
        put(np.sin(2 * np.pi * 1180 * k * t) * np.exp(-t * (2.4 + k)), op, .030 * a, -.1, .6)
    k = int((60 - op - .2) * SR)  # the sparkler
    x = band(rng.normal(size=k), 3500, 12000)
    pops = np.convolve((rng.random(k) < 90 / SR) * rng.uniform(.3, 1, k), np.exp(-np.arange(500) / 90), "full")[:k] * rng.normal(size=k)
    q = np.arange(k) / SR
    put((x / x.std() * .010 + pops * .06) * np.minimum(1, q / .3) * np.clip((k / SR - q) / .5, 0, 1), op + .25, 1, 0, .15)

    # ---- the place itself: crickets on the path, water that grows, softer while he says it
    cr = np.sin(2 * np.pi * 4350 * t_all) * (np.sin(2 * np.pi * 27 * t_all) > .1) * ((t_all * 1.35) % 1 < .34) + .6 * np.sin(2 * np.pi * 3900 * t_all) * (np.sin(2 * np.pi * 23 * t_all) > .2) * ((t_all * 1.02 + .4) % 1 < .30)
    cg = np.interp(t_all, [0, 10, 24, 30, end], [1, .8, .5, .15, .12])
    wg = np.interp(t_all, [0, 20, 24, 28, 28.9, 31, 36, 45, 60, 65.5, 71, 75, 77.6, end], [0, 0, .05, .14, .32, 1, .55, .34, .46, .26, .14, .5, .62, .5]) * (1 - .55 * talk)
    for ch in (0, 1):
        w = band(rng.normal(size=n), 120, 900) * 1.5 + band(rng.normal(size=n), 900, 6000) * .55
        dry[:, ch] += w / w.std() * .042 * wg + np.roll(cr, ch * 700) * .0055 * cg

    L = int(2.8 * SR)
    q = np.arange(L) / SR
    N = 1 << int(np.ceil(np.log2(n + L)))
    f = np.fft.rfftfreq(N, 1 / SR)
    for ch in (0, 1):
        ir = rng.normal(size=L) * np.exp(-q * 2.3) * np.minimum(1, q / .015)
        r = np.fft.irfft(np.fft.rfft(wet[:, ch], N) * np.fft.rfft(ir, N) / (1 + (f / 4000) ** 2), N)[:n]
        dry[:, ch] += r / np.sqrt((ir ** 2).sum()) * .62
    x = dry * (np.clip((end - t_all) / 1.6, 0, 1) * np.clip(t_all / .8, 0, 1))[:, None]
    x = np.tanh(x * 1.35) * .8
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return path
