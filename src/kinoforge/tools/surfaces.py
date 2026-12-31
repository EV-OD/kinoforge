"""Texture maps: normal, displacement, roughness, ambient occlusion. Generate, apply, bake. Plus tone mapping."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal

import bpy
import numpy as np

from ..core.registry import ToolError, tool
from ..core.util import color as rgba
from ..core.util import existing, obj, out_path, select_only
from .materials import ensure, principled

Kind = Literal["fabric", "knit", "cable_knit", "rib_knit", "jersey", "denim", "wool_check", "herringbone", "plaid", "leather", "skin", "scales", "brick", "cobblestone", "tiles", "roof_tiles", "wood", "bark", "stone", "sand",
               "snow", "hammered_metal", "grass", "paper", "clay", "moss", "forest_floor", "mud", "vine", "leaf", "heart_leaf", "fern", "foliage"]
MAKER = 3  # raise when a pattern changes, so old pictures are not reused
CUTOUTS = {"leaf", "heart_leaf", "fern", "foliage"}  # one picture each, with an outline: for cards, not for tiling


def fft_noise(n, beta, rng, stretch=(1, 1)):
    """Seamless fractal noise, 0-1. beta: 1 fine .. 3 broad."""
    fy, fx = np.fft.fftfreq(n)[:, None] * n * stretch[1], np.fft.rfftfreq(n)[None] * n * stretch[0]
    k = np.sqrt(fx ** 2 + fy ** 2)
    k[0, 0] = 1
    a = k ** (-beta) * np.exp(2j * np.pi * rng.random(k.shape))
    a[0, 0] = 0
    z = np.fft.irfft2(a, (n, n))
    lo, hi = np.percentile(z, [.5, 99.5])
    return np.clip((z - lo) / (hi - lo), 0, 1)


def cells(n, c, rng, jitter=.9, squash=1.0, offset=False):
    """Seamless Voronoi: distance to the nearest and second nearest point, and a random value per cell."""
    pj = rng.random((c, c, 2)) * jitter + (1 - jitter) / 2
    val = rng.random((c, c))
    y, x = np.mgrid[0:n, 0:n] / n * c
    d1, d2, ident = np.full((n, n), 9.0), np.full((n, n), 9.0), np.zeros((n, n))
    iy, ix = y.astype(int), x.astype(int)
    far = 1 if squash > .6 else 2 if squash > .34 else 3
    for oy in range(-far, far + 1):
        for ox in (-1, 0, 1):
            cy, cx = iy + oy, ix + ox
            p = pj[cy % c, cx % c]
            sh = .5 * (cy % 2) if offset else 0
            d = np.hypot((cx + p[..., 0] + sh - x), (cy + p[..., 1] - y) * squash)
            near = d < d1
            d2 = np.where(near, d1, np.minimum(d2, d))
            ident = np.where(near, val[cy % c, cx % c], ident)
            d1 = np.where(near, d, d1)
    return d1, d2, ident


def sm(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def gauss_(t):
    return np.exp(-np.square(t))


def leaf_(u, v, f1, f2, f3, heart, rng, marks=True):
    """One leaf standing up in the picture, stalk at the bottom. u: -0.5..0.5 across, v: 0..1 along."""
    au, t = abs(u), np.clip(v, 1e-4, 1)
    if heart:
        w = .47 * np.sin(np.pi * np.clip(t * .93 + .07, 0, 1) ** .56) ** .82
        w = np.where(t < .16, np.maximum(w, 0) * sm(-.03, .10, t + au * .16), w)
        notch = sm(.0, .035, t - (.085 - au * .55)) if marks else 1
    else:
        w, notch = .30 * np.sin(np.pi * t ** .80) ** .95 * (1 - .25 * t), 1
    w = w * (1 + .035 * np.sin(v * 95 + 7 * f3) + .02 * np.sin(v * 41))
    a = sm(0, .012, w - au) * notch * sm(1.0, .985, v) * sm(0, .008, v)
    rib = gauss_(u / (.016 * (1.15 - .8 * t)))
    k = 8 if heart else 11
    line = (v - au * (.62 if heart else .80) + .10 * au ** 2) * k
    d = abs(line - np.round(line)) / k
    side = gauss_(d / (.0062 * (1.2 - .8 * np.clip(au / np.maximum(w, 1e-3), 0, 1)))) * sm(1.02, .85, au / np.maximum(w, 1e-3)) * (np.round(line) > 0)
    c1, c2, _ = cells(len(np.atleast_2d(u)), 30, rng) if marks and u.shape[0] == u.shape[1] else (0 * u, 0 * u + 1, 0)
    net = 1 - sm(.0, .14, c2 - c1)
    puff = np.clip(d * k * 2, 0, 1) ** .6
    h = np.clip(.42 + .30 * puff + .06 * f1 - .22 * rib - .16 * side - .05 * net, 0, 1)
    edge = sm(.55, 1, au / np.maximum(w, 1e-3))
    tone = np.clip(.22 + .30 * f3 + .16 * f2 + .14 * puff + .55 * rib + .34 * side + .08 * net + .10 * edge, 0, 1)
    spots = sm(.80, .90, f2) * sm(.5, .7, f3)
    return h, tone, np.clip(.40 + .16 * f2 + .10 * side + .25 * spots, 0, 1), ("#123a17", "#8fb24a"), .05, {"alpha": a, "brown": np.clip(.75 * spots + .55 * edge ** 5 * f3, 0, 1)}


def frond(u, v, f1, f2, f3):
    """A fern frond: leaflets on both sides of a stem, each with its own midrib and teeth."""
    au, k = abs(u), 18
    s = np.where(u > 0, 0, .5)
    vv = (v - au * .42) * k + s
    i, ph = np.floor(vv), vv % 1 - .5
    at = np.clip((i + .5 - s) / k, 0, 1)
    ln = .47 * np.sin(np.pi * np.clip(at * .94 + .05, 0, 1) ** .62) ** .9 * (1 - .35 * at)
    q = np.clip(au / np.maximum(ln, 1e-3), 0, 1.2)
    half = .50 * np.clip(1 - q, 0, 1) ** .34 * (1 + .14 * np.sin(au * 260))
    a = np.maximum(sm(0, .10, half - abs(ph)) * (q < 1) * (at > .02), sm(0, .003, .0085 * (1.2 - v) - au))
    rib, stem = gauss_(ph / .07) * (q < 1), gauss_(u / .009)
    h = np.clip(.38 + .35 * (1 - (abs(ph) * 2) ** 2) - .15 * rib + .4 * stem + .06 * f1, 0, 1)
    tone = np.clip(.14 + .40 * f3 + .20 * v + .22 * rib + .50 * stem + .12 * f2 + .15 * q, 0, 1)
    return h, tone, .52 + .16 * f2, ("#0f3314", "#86ab42"), .03, {"alpha": a, "brown": np.clip(sm(.84, .95, f3) * .5 + .55 * stem * sm(.5, .0, v), 0, 1)}


def stamp(n, rng, count, size, wrap=True, spread=None):
    """Leaves laid over each other in one picture. Yields pixel index, leaf coordinates, and a random number per leaf."""
    for j in range(count):
        cx, cy, a, L = spread(j) if spread else (rng.random(), rng.random(), rng.uniform(0, 2 * np.pi), rng.uniform(*size))
        r = int(L * n * .62) + 2
        gy, gx = np.mgrid[-r:r + 1, -r:r + 1]
        iy, ix = gy + int(cy * n), gx + int(cx * n)
        ca, sa = np.cos(a), np.sin(a)
        x, y = (ix / n - cx), (iy / n - cy)
        u, v = (x * ca + y * sa) / L, (-x * sa + y * ca) / L + .5
        if wrap:
            iy, ix = iy % n, ix % n
            ok = np.ones_like(iy, bool)
        else:
            ok = (iy >= 0) & (iy < n) & (ix >= 0) & (ix < n)
        ok &= (v > 0) & (v < 1) & (abs(u) < .5)
        yield j, iy[ok], ix[ok], u[ok], v[ok], rng.random()


def litter(n, rng, f1, f2, f3):
    """Forest floor: dark earth under fallen leaves, twigs and bits of moss."""
    d1, _, i = cells(n, 26, rng, 1.0)
    crumb = np.clip(1 - (d1 / .55) ** 2, 0, 1) * i
    h = .22 * f3 + .16 * f2 + .10 * crumb
    col = np.stack([.10 + .10 * f2 + .06 * crumb, .070 + .070 * f2 + .04 * crumb, .045 + .035 * f2 + .02 * crumb], -1)
    green = sm(.52, .70, f3 * .7 + f2 * .3)[..., None]
    col = col * (1 - green) + green * np.stack([.12 + .16 * f1, .17 + .20 * f1, .05 + .04 * f1], -1)
    h = h + .10 * green[..., 0] * f1
    rough = .95 + 0 * h
    tones = np.array([[.38, .22, .10], [.48, .33, .14], [.27, .15, .08], [.55, .42, .18], [.33, .30, .13], [.42, .17, .08]])
    for j, iy, ix, u, v, k in stamp(n, rng, 330, (.055, .13)):
        w = .30 * np.sin(np.pi * v ** .85) ** .9
        inside = abs(u) < w
        iy, ix, u, v, w = iy[inside], ix[inside], u[inside], v[inside], w[inside]
        rib = gauss_(u / .02) + .5 * gauss_(((v * 9 - abs(u) * 7) % 1 - .5) / .12)
        curl = (abs(u) / np.maximum(w, .01)) ** 2
        lay = .34 + .42 * j / 330 + .10 * curl + .05 * rib
        top = lay > h[iy, ix]
        iy, ix, rib, curl, lay = iy[top], ix[top], rib[top], curl[top], lay[top]
        h[iy, ix] = lay
        c = tones[int(k * 5.99)] * (.55 + .45 * rng.random())
        col[iy, ix] = c * (.72 + .28 * f1[iy, ix] + .30 * rib - .25 * curl)[:, None]
        rough[iy, ix] = .62 + .25 * f2[iy, ix]
    for _ in range(26):  # twigs
        t = np.linspace(0, 1, 260)
        p, a, L = rng.random(2), rng.uniform(0, 6.28), rng.uniform(.10, .30)
        b = .03 * np.sin(t * 4 + a) * L * 3
        for o in np.linspace(-1, 1, 7):
            X = ((p[0] + np.cos(a) * L * t - np.sin(a) * (b + o * .0035)) * n).astype(int) % n
            Y = ((p[1] + np.sin(a) * L * t + np.cos(a) * (b + o * .0035)) * n).astype(int) % n
            h[Y, X] = .80 + .14 * np.sqrt(1 - .95 * o * o)
            col[Y, X] = np.array([.22, .15, .10]) * (.6 + .5 * (1 - abs(o)))
    return np.clip(h, 0, 1), np.clip(h, 0, 1), rough, ("#241a10", "#7a6038"), .05, {"color": np.clip(col, 0, 1)}


def sprig(n, rng, f1, f2, f3):
    """A leafy branch end on one card, for tree crowns."""
    h, tone, a, brown = np.zeros((n, n)), np.zeros((n, n)), np.zeros((n, n)), np.zeros((n, n))
    rough = .5 + .2 * f2
    y, x = np.mgrid[0:n, 0:n] / n
    for bend, x0, y0, y1 in ((.05, .5, 0, .80), (.30, .52, .22, .72), (-.32, .48, .15, .66)):
        t = np.clip((y - y0) / (y1 - y0), 0, 1)
        on = (abs(x - (x0 + bend * t ** 1.3)) < .0065 * (1.3 - t)) & (y > y0) & (y < y1)
        a[on], tone[on], h[on], brown[on] = 1, .3, .3, .9
    spots = []
    for bend, x0, y0, y1, m in ((.30, .52, .22, .72, 11), (-.32, .48, .15, .66, 11), (.05, .5, 0, .80, 13)):
        for j in range(m):
            t = (j + .8) / m
            sg = 1 if j % 2 else -1
            cx, cy = x0 + bend * t ** 1.3, y0 + (y1 - y0) * t
            ang = -np.arctan2(bend, y1 - y0) - sg * (1.05 - .75 * t) + rng.normal(0, .16)
            L = .25 * (1 - .35 * t) * rng.uniform(.8, 1.1)
            spots.append((cx - np.sin(ang) * L * .5, cy + np.cos(ang) * L * .5, ang, L))
    for j, iy, ix, u, v, k in stamp(n, rng, len(spots), None, False, lambda j: spots[j]):
        w = .24 * np.sin(np.pi * v ** .75) ** .95
        ok = abs(u) < w
        iy, ix, u, v = iy[ok], ix[ok], u[ok], v[ok]
        rib = gauss_(u / .022)
        side = gauss_(((v * 9 - abs(u) * 7.5) % 1 - .5) / .11)
        a[iy, ix], brown[iy, ix] = 1, .5 * (k > .93)
        h[iy, ix] = np.clip(.25 + .55 * j / len(spots) + .18 * (1 - rib) - .06 * side, 0, 1)
        tone[iy, ix] = np.clip(.10 + .45 * k + .30 * rib + .16 * side + .15 * f1[iy, ix], 0, 1)
    return h, tone, rough, ("#12321a", "#7fa33f"), .03, {"alpha": a, "brown": brown}


def make(kind: str, n: int, rng):
    """height 0-1, tone 0-1 (mixes the two colours), roughness 0-1, default colours, relief as a share of the tile."""
    y, x = np.mgrid[0:n, 0:n] / n
    f1, f2, f3 = fft_noise(n, 1.0, rng), fft_noise(n, 1.7, rng), fft_noise(n, 2.3, rng)
    tau = 2 * np.pi
    if kind == "fabric":
        k = 40
        warp, weft = abs(np.sin(x * k * np.pi)), abs(np.sin(y * k * np.pi))
        over = (np.floor(x * k) + np.floor(y * k)) % 2
        h = np.where(over > 0, warp ** .6 * (.55 + .45 * weft), weft ** .6 * (.55 + .45 * warp)) * .85 + f1 * .15
        return h, .35 + .5 * h * f2 + .15 * over, .88 - .1 * h, ("#3a4c68", "#7288a8"), .008
    if kind == "knit":
        k = 14
        u, v = (x * k) % 1 - .5, (y * k * 1.0 + abs((x * k) % 1 - .5) * 1.1) % 1
        h = np.sqrt(np.clip(1 - (abs(abs(u) - .24) / .25) ** 2, 0, 1)) * (.45 + .55 * np.sin(v * np.pi) ** .7)
        h = h * .9 + .1 * abs(np.sin((x + y) * 190 * np.pi)) * h
        return h, .25 + .6 * h * (.7 + .3 * f2), .92 - .08 * h, ("#5b2630", "#b8616a"), .022
    if kind in ("cable_knit", "rib_knit", "jersey"):
        def loops(X, Y):  # one stitch per unit: two legs leaning together
            u, w = X % 1 - .5, (Y + abs(X % 1 - .5) * 1.1) % 1
            return np.sqrt(np.clip(1 - ((abs(u) - .24) / .25) ** 2, 0, 1)) * (.45 + .55 * np.sin(w * np.pi) ** .7)

        fibre = .5 + .5 * np.sin((x * 3 + y) * 210 * np.pi + 7 * f1)
        if kind == "jersey":
            h = loops(x * 26, y * 34) * .8 + .2 * f1
            return h, .4 + .45 * h + .15 * f2, .90 - .06 * h, ("#c9c7c2", "#f5f3ee"), .003
        if kind == "rib_knit":
            q = (x * 5) % 1 - .5
            h = np.sqrt(np.clip(1 - (q / .40) ** 2, 0, 1)) * (.55 + .45 * loops(x * 15, y * 11))
            return h, np.clip(.05 + .8 * h + .12 * (f2 - .5) + .08 * fibre, 0, 1), .93 - .08 * h, ("#5b2630", "#b8616a"), .030
        back = .10 + .14 * abs(np.sin(x * 20 * np.pi) * np.sin(y * 20 * np.pi + (np.floor(x * 20) % 2) * np.pi / 2))
        h = back
        for s in (1, -1):  # two ropes that cross over each other
            c = .25 + s * .078 * np.cos(tau * y)
            q = (x - c) / .092
            rope = np.sqrt(np.clip(1 - q * q, 0, 1)) * (.70 + .22 * s * np.sin(tau * y))
            h = np.maximum(h, rope * (.62 + .38 * loops((x - c) * 21 + .5, y * 20)))
        for c in (.56, .94):  # a plain rib each side, seed stitch between them
            q = (x - c) / .042
            h = np.maximum(h, np.sqrt(np.clip(1 - q * q, 0, 1)) * .52 * (.6 + .4 * loops((x - c) * 24 + .5, y * 20)))
        i, j = np.floor((x - .61) * 24), np.floor(y * 24)
        seed = np.where((x > .61) & (x < .89), (.22 + .26 * ((i + j) % 2)) * abs(np.sin((x - .61) * 24 * np.pi) * np.sin(y * 24 * np.pi)) ** .5, 0)
        h = np.maximum(h, seed)
        return h, np.clip(.04 + .88 * h + .14 * (f2 - .5) + .08 * fibre, 0, 1), .94 - .10 * h, ("#5b2630", "#b8616a"), .060
    if kind == "plaid":  # a wool scarf: camel with black, cream and red, every thread its own colour, woven in twill
        m_ = 200
        hue = np.array([rgba(c, linear=False)[:3] for c in ("#b27a40", "#1d1b1c", "#d8cdbd", "#a8152a")])
        q = (np.arange(m_) + .5) / m_
        own = np.zeros(m_, int)
        for lo, hi, c in ((.34, .47, 1), (.47, .66, 2), (.66, .79, 1), (.05, .085, 3), (.115, .15, 3)):
            own[(q >= lo) & (q < hi)] = c
        ix, iy = np.minimum((x * m_).astype(int), m_ - 1), np.minimum((y * m_).astype(int), m_ - 1)
        over = (ix + iy) % 4 < 2
        h = np.abs(np.sin((x + y) * m_ / 4 * np.pi)) ** .6 * .7 + .3 * f1
        col = np.where(over[..., None], hue[own[ix]], hue[own[iy]]) * (.72 + .36 * h + .16 * (f2 - .5))[..., None]
        return h, h, .92 - .05 * h, ("#5a3a1c", "#c89a62"), .006, {"color": np.clip(col, 0, 1)}
    if kind in ("denim", "wool_check", "herringbone"):
        n_ = {"denim": 36, "wool_check": 50, "herringbone": 28}[kind]
        lean = y
        if kind == "herringbone":
            q = (x * 4) % 1
            lean = np.where((x * 4) % 2 < 1, y + q / 4, y - q / 4 + .25)
            wave_ = abs(np.sin(lean * n_ * np.pi))
        else:
            wave_ = abs(np.sin((x + y) * n_ * np.pi))
        slub = np.clip(.5 + .9 * (np.repeat(rng.random((n, 1)), n, 1) - .5) * .5 + .9 * (np.repeat(rng.random((1, n)), n, 0) - .5) * .5, 0, 1)  # threads are never equally thick
        h = wave_ ** .7 * .8 + .2 * f1
        tone = .22 + .45 * wave_ + .30 * (slub - .5) + .18 * (f1 - .5)
        if kind == "wool_check":  # fine lines crossing, four to the hand
            fine = lambda t: gauss_(((t * 2) % 1 - .5) / .022) * .55 + gauss_(((t * 2) % 1 - .30) / .012) * .35  # noqa: E731
            tone = tone * .8 + np.maximum(fine(x), fine(y)) * (.6 + .4 * wave_)
        return h, np.clip(tone, 0, 1), .88 - .08 * h, ("#2a2d33", "#6a6f79"), .006
    if kind == "leather":
        d1, d2, _ = cells(n, 42, rng)
        e = sm(.02, .28, d2 - d1)
        h = e * (.75 + .25 * f2)
        return h, .3 + .4 * h + .3 * f3, .42 + .3 * (1 - h), ("#3b2013", "#7a4a2b"), .006
    if kind == "skin":
        d1, d2, _ = cells(n, 70, rng)
        h = sm(0, .3, d2 - d1) * .7 + .3 * f2
        return h, .5 * f3 + .25 * h + .2, .46 + .16 * f2, ("#c98d6d", "#edbf9f"), .003
    if kind == "scales":
        d1, d2, i = cells(n, 18, rng, .15, 1.0, True)
        h = sm(.03, .35, d2 - d1) * (.7 + .3 * (y * 18 % 1))
        return h, .2 + .5 * i + .3 * h, .32 + .3 * (1 - h), ("#1f4a3a", "#6fae7c"), .02
    if kind in ("brick", "tiles"):
        ny, nx, gap = (8, 4, .055) if kind == "brick" else (6, 6, .04)
        r = np.floor(y * ny)
        u, v = (x * nx + (.5 * (r % 2) if kind == "brick" else 0)), y * ny
        c = np.floor(u) % nx
        tone = rng.random((ny, nx))[r.astype(int) % ny, c.astype(int)]
        du, dv = .5 - abs(u % 1 - .5), .5 - abs(v % 1 - .5)
        wob = (f2 - .5) * (.05 if kind == "brick" else 0)
        e = np.minimum(sm(gap * .3, gap * 1.1, du * ny / nx * (2 if kind == "brick" else 1) + wob), sm(gap * .6, gap * 1.8, dv + wob))
        h = e * (.80 + .2 * tone * (kind == "brick")) - e * (1 - f1) * (.16 if kind == "brick" else .02)
        return np.clip(h, 0, 1), np.where(e > .5, .35 + .5 * tone + .15 * f2, .02), np.where(e > .5, .85 if kind == "brick" else .22, .95), ("#6d6257", "#a8523a") if kind == "brick" else ("#8d8d88", "#dfe6e4"), .03
    if kind == "cobblestone":
        d1, d2, i = cells(n, 9, rng, .55)
        dome = np.clip(1 - (d1 / .72) ** 2, 0, 1) ** .6
        e = sm(.04, .24, d2 - d1)
        h = e * dome * (.75 + .25 * i) * (.88 + .12 * f1) + (1 - e) * f1 * .12
        return h, e * (.3 + .5 * i + .2 * f2), .9 - .25 * e * dome, ("#2f2f33", "#8b8a8c"), .05
    if kind == "roof_tiles":
        ny, nx = 10, 10
        r = np.floor(y * ny)
        u, v = (x * nx + .5 * (r % 2)) % 1 - .5, (y * ny) % 1
        tone = rng.random((ny, nx))[r.astype(int), (np.floor(x * nx + .5 * (r % 2)) % nx).astype(int)]
        edge = v + 1.1 * u ** 2
        h = np.where(edge > .28, .45 + .55 * (1 - (edge - .28)), .35 * (1 - v)) * (1 - sm(.44, .5, abs(u)) * .6)
        return h * (.92 + .08 * f1), .2 + .6 * tone + .2 * f2, .78 + .1 * f2, ("#5a2a22", "#b5583c"), .04
    if kind == "wood":
        g = fft_noise(n, 1.6, rng, (1.0, 16.0)).T
        ring = .5 + .5 * np.sin((x * 9 + f3 * 1.6 + g * .8) * tau)
        plank = np.minimum(x * 4 % 1, 1 - x * 4 % 1)
        e = sm(.005, .03, plank)
        tone = rng.random(4)[np.floor(x * 4).astype(int) % 4]
        h = e * (.72 + .16 * ring + .12 * g)
        return h, e * (.15 + .4 * ring * g + .25 * tone + .2 * g), .62 + .2 * (1 - ring), ("#3f2514", "#a5713f"), .012
    if kind == "bark":  # long plates that split as the tree grows, with fibres and small cross cracks
        d1, d2, i = cells(n, 8, rng, .95, .26)
        e1, e2, _ = cells(n, 16, rng, .95, .5)
        fib = fft_noise(n, 1.15, rng, (1.0, 7.0))
        gap = sm(.015, .26, d2 - d1 + (f2 - .5) * .22)
        small = sm(.0, .12, e2 - e1 + (f1 - .5) * .15)
        h = np.clip(gap * (.52 + .18 * i + .16 * small + .22 * fib), 0, 1)
        return h, np.clip(.04 + gap * (.18 + .30 * i + .34 * fib * small + .18 * f2), 0, 1), .95 - .12 * h, ("#1c130d", "#86694d"), .085
    if kind == "moss":
        d1, _, i = cells(n, 34, rng, 1.0)
        e1, _, k = cells(n, 80, rng, 1.0)
        tuft, fine = np.clip(1 - d1 / .85, 0, 1) ** .7, np.clip(1 - e1 / .85, 0, 1)
        h = .45 * f3 + .35 * tuft * (.6 + .4 * i) + .20 * fine
        return h, np.clip(.05 + .35 * tuft * i + .35 * fine * k + .35 * f3 - .1, 0, 1), .96 + 0 * x, ("#16240c", "#7f9a35"), .05
    if kind == "mud":  # a trodden path: pressed earth, pebbles, wet hollows
        d1, d2, i = cells(n, 11, rng, 1.0)
        d1 = d1 * (1 + (f2 - .5) * .9) + (f1 - .5) * .06
        peb = np.clip(1 - (d1 / (.08 + .24 * i ** 2)) ** 2, 0, 1) ** .5 * (i > .52)
        g1, _, j = cells(n, 30, rng, 1.0)
        grit = np.clip(1 - (g1 / .34) ** 2, 0, 1) * (j > .6)
        base = .55 * f3 + .28 * f2 + .10 * f1
        h = np.clip(np.maximum(base, peb * (.50 + .4 * i) + base * .35) + .08 * grit, 0, 1)
        wet = sm(.40, .26, base) * (peb < .15)
        tone = np.clip(.16 + .42 * f2 * f1 + .30 * f3 + .55 * peb * i * (.6 + .4 * f1) + .18 * grit - .22 * wet, 0, 1)
        return np.where(wet > .5, np.maximum(h, .27), h), tone, np.clip(.93 - .10 * peb - .72 * wet, .1, 1), ("#1d130b", "#8f7452"), .045
    if kind == "forest_floor":
        return litter(n, rng, f1, f2, f3)
    if kind == "vine":  # u runs round the stem, v along it
        cord = .5 + .5 * np.sin((x * 5 + y * 1.0) * tau + (f3 - .5) * 2.4)
        fib = fft_noise(n, 1.1, rng, (1.0, 9.0))
        ring = gauss_(((y * 3) % 1 - .5) / .055)
        h = np.clip(.18 + .50 * cord ** .7 * (.7 + .3 * fib) + .18 * fib + .28 * ring * (.6 + .4 * f1), 0, 1)
        warts = np.clip(1 - cells(n, 22, rng)[0] / .30, 0, 1)
        return np.clip(h + .12 * warts, 0, 1), np.clip(.08 + .45 * h * fib + .25 * f3 + .25 * ring + .12 * warts, 0, 1), .80 - .22 * h, ("#1f2a10", "#7f8f45"), .10
    if kind in ("leaf", "heart_leaf"):
        return leaf_(x - .5, y, f1, f2, f3, kind == "heart_leaf", rng)
    if kind == "fern":
        return frond(x - .5, y, f1, f2, f3)
    if kind == "foliage":
        return sprig(n, rng, f1, f2, f3)
    if kind == "stone":
        d1, d2, i = cells(n, 5, rng)
        cr = sm(0, .035, d2 - d1 + (f2 - .5) * .1)
        h = np.clip((.5 * f3 + .35 * f2 + .15 * f1) * (.75 + .25 * cr) + .1 * i, 0, 1)
        return h, .2 + .6 * f3 * f1 + .2 * cr, .85 - .1 * f2, ("#4b4d52", "#a3a39d"), .06
    if kind == "sand":
        w = .5 + .5 * np.sin((y * 11 + (f3 - .5) * 1.8) * tau)
        return .55 * w ** .8 + .25 * f1 + .2 * f3, .35 + .4 * w * f1 + .25 * f1, .93 + 0 * x, ("#b08d5b", "#e8cf9d"), .02
    if kind == "snow":
        return .75 * f3 + .2 * f2 + .05 * f1, .55 + .45 * f3, .55 + .25 * f1, ("#c3d3ea", "#ffffff"), .05
    if kind == "hammered_metal":
        d1, _, i = cells(n, 13, rng)
        h = np.clip((d1 / .75) ** 2, 0, 1) * .8 + .15 * f3
        return h, .4 + .4 * h + .2 * f2, .24 + .2 * f1, ("#6b4a22", "#c99a4e"), .02
    if kind == "grass":
        b = np.maximum(fft_noise(n, .7, rng, (5, 1)), fft_noise(n, .7, rng, (4, 1.4)).T)
        return b * .8 + .2 * f3, .15 + .5 * b * f2 + .35 * f3, .85 + 0 * x, ("#1f3d17", "#7da544"), .05
    if kind == "clay":
        d = fft_noise(n, 1.4, rng, (1, 7))
        return .5 * f3 + .35 * d + .15 * f2, .35 + .4 * f3 + .25 * d, .7 + .2 * f1, ("#9c5b41", "#d89671"), .012
    # paper
    fib = np.maximum(fft_noise(n, 1.1, rng, (1, 6)), fft_noise(n, 1.1, rng, (6, 1)))
    return .6 * fib + .4 * f1, .6 + .4 * f2 * fib, .95 + 0 * x, ("#d8cbb0", "#f6efdf"), .003


def write_png(path: str, a: np.ndarray, srgb=False, deep=False) -> str:
    h, w = a.shape[:2]
    rgb = np.repeat(a[..., None], 3, -1) if a.ndim == 2 else a
    px = np.concatenate([rgb, np.ones((h, w, 1))], -1).astype(np.float32)
    img = bpy.data.images.new("kf_tmp", w, h, float_buffer=deep, is_data=not srgb)
    img.pixels.foreach_set(px.ravel())
    s = bpy.context.scene.render.image_settings
    old = (s.file_format, s.color_depth, s.color_mode) if s.media_type == "IMAGE" else None
    img.filepath_raw, img.file_format = path, "PNG"
    if deep and old:
        s.file_format, s.color_depth, s.color_mode = "PNG", "16", "RGB"
        img.save(filepath=path)
        s.file_format, s.color_depth, s.color_mode = old
    else:
        img.save()
    bpy.data.images.remove(img)
    return path


def normal_of(h, relief):
    """OpenGL-style tangent normal map from a seamless height map; relief = height range / tile width."""
    n = len(h)
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * .5 * n * relief
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * .5 * n * relief
    v = np.stack([-dx, -dy, np.ones_like(h)], -1)
    return v / np.linalg.norm(v, axis=-1, keepdims=True) * .5 + .5


def ao_of(h, relief):
    f = np.fft.rfft2(h)
    n = len(h)
    k2 = np.fft.fftfreq(n)[:, None] ** 2 + np.fft.rfftfreq(n)[None] ** 2
    out = np.zeros_like(h)
    for r in (.006, .02, .05):
        out += np.clip(np.fft.irfft2(f * np.exp(-2 * (np.pi * r * n) ** 2 * k2), (n, n)) - h, 0, 1)
    return np.clip(1 - out * 1.1 * min(1.5, .5 + relief * 20), .15, 1)


@tool("materials")
def texture_maps(kind: Kind, name: str | None = None, size: int = 1024, colors: list[str] | None = None, seed: int = 0,
                 folder: str | None = None, height_map: str | None = None, relief: float | None = None) -> dict:
    """Generate a set of physically based maps as PNGs: color, normal, height (displacement), roughness and ao. Apply them with material_maps.

    Most kinds tile without a seam. leaf, heart_leaf, fern and foliage are single cut-out pictures with an alpha map, for cards.

    colors: [dark, light]; default suits the material
    height_map: build the normal and ao maps from your own greyscale image instead of a generated height
    relief: depth as a share of the tile width, e.g. 0.05
    """
    if not 64 <= size <= 4096:
        raise ToolError("size must be 64-4096")
    from ..core.paths import user_dir

    key_ = hashlib.sha1(repr((kind, size, seed, colors, relief, MAKER)).encode()).hexdigest()[:8]
    d = Path(folder).expanduser().resolve() if folder else user_dir("textures")
    base = str(d / (name or f"{kind}_{seed}_{size}_{key_}"))
    keys = ("color", "normal", "height", "roughness", "ao", *(("alpha",) if kind in CUTOUTS else ()))
    note = Path(f"{base}.json")
    if not height_map and not name and note.exists() and all(Path(f"{base}_{k}.png").exists() for k in keys):  # made before
        return {"maps": {k: f"{base}_{k}.png" for k in keys}, **json.loads(note.read_text())}
    h, tone, rough, cols, rel, *extra = make(kind, size, np.random.default_rng(seed))
    extra = extra[0] if extra else {}
    if height_map:
        img = bpy.data.images.load(existing(height_map))
        img.colorspace_settings.name = "Non-Color"
        img.scale(size, size)
        px = np.empty(size * size * 4, np.float32)
        img.pixels.foreach_get(px)
        bpy.data.images.remove(img)
        h = tone = px.reshape(size, size, 4)[..., :3].mean(-1)
    rel = relief or rel
    a, b = (np.array(rgba(c, linear=False)[:3]) for c in (colors or cols))
    ao = ao_of(h, rel)
    d.mkdir(parents=True, exist_ok=True)
    col = extra.get("color", a + (b - a) * np.clip(tone, 0, 1)[..., None])
    if "brown" in extra:
        k = extra["brown"][..., None]
        col = col * (1 - k) + k * np.array([.40, .27, .11]) * (.6 + .5 * tone[..., None])
    out = {"color": write_png(f"{base}_color.png", col * (.55 + .45 * ao[..., None]), srgb=True), "normal": write_png(f"{base}_normal.png", normal_of(h, rel)),
           "height": write_png(f"{base}_height.png", np.clip(h, 0, 1), deep=True), "roughness": write_png(f"{base}_roughness.png", np.clip(rough, 0, 1)), "ao": write_png(f"{base}_ao.png", ao)}
    if "alpha" in extra:
        out["alpha"] = write_png(f"{base}_alpha.png", extra["alpha"])
    facts = {"relief": rel, "seamless": kind not in CUTOUTS}
    if not name:
        note.write_text(json.dumps(facts))
    return {"maps": out, **facts}


@tool("materials")
def material_maps(material: str, maps: dict | None = None, kind: Kind | None = None, objects: list[str] | None = None, tile: float = 1,
                  normal_strength: float = 1, displacement: float = 0, projection: Literal["uv", "box"] = "box",
                  colors: list[str] | None = None, subdivide: int = 0, translucent: float = 0, vary: float = 0, solid_shadows: bool = False,
                  normal_format: Literal["OpenGL", "DirectX"] = "OpenGL") -> dict:
    """Build a full PBR material from texture maps: color, normal, displacement, roughness, metallic, ao. Works in EEVEE and Cycles.

    maps: {"color":"a.png","normal":"n.png","height":"h.png","roughness":"r.png","metallic":"m.png","ao":"ao.png"}
    kind: or generate a seamless set, e.g. brick, cobblestone, wood, knit
    tile: size of one repeat in metres (box) or UV units (uv)
    displacement: real geometric relief in metres (0 = off); needs a dense mesh, see subdivide
    projection: box needs no UVs
    subdivide: add subdivision levels to the objects so displacement has vertices to move
    translucent: 0-1, light shining through leaves, petals, paper or thin cloth
    vary: 0-1, every object gets its own shade, for plants and stones that share one material
    solid_shadows: cut-outs cast the shadow of their mesh and not of their picture. Many times faster in EEVEE: use it for plants whose cards are already cut to the leaf's outline
    normal_format: DirectX flips the green channel
    """
    relief = None
    if kind:
        g = texture_maps(kind, colors=colors)
        projection = "uv" if kind in CUTOUTS else projection
        maps, relief = {**g["maps"], **(maps or {})}, g["relief"]
    if not maps:
        raise ToolError("Give maps or a kind")
    if bad := set(maps) - {"color", "normal", "height", "roughness", "metallic", "ao", "alpha"}:
        raise ToolError(f"Unknown maps: {', '.join(bad)}. Use color, normal, height, roughness, metallic, ao, alpha")
    mat = ensure(material, {})
    nt, b = mat.node_tree, principled(mat)
    for n in [n for n in nt.nodes if n.name.startswith("map ")]:
        nt.nodes.remove(n)

    def node(t, name, **props):
        n = nt.nodes.new(t)
        n.name = f"map {name}"
        for k, v in props.items():
            setattr(n, k, v)
        return n

    co, mp = node("ShaderNodeTexCoord", "coords"), node("ShaderNodeMapping", "tiling")
    nt.links.new(co.outputs["UV" if projection == "uv" else "Object"], mp.inputs[0])
    mp.inputs["Scale"].default_value = (1 / tile,) * 3
    tex = {}
    for k, p in maps.items():
        t = tex[k] = node("ShaderNodeTexImage", k)
        t.image = bpy.data.images.load(existing(p), check_existing=True)
        t.image.colorspace_settings.name = "sRGB" if k == "color" else "Non-Color"
        if projection == "box":
            t.projection, t.projection_blend = "BOX", .2
        nt.links.new(mp.outputs[0], t.inputs[0])
    if "color" in tex:
        src = tex["color"].outputs[0]
        if "ao" in tex and not kind:
            m = node("ShaderNodeMix", "ao mix", data_type="RGBA", blend_type="MULTIPLY")
            m.inputs[0].default_value = .8
            nt.links.new(src, m.inputs[6])
            nt.links.new(tex["ao"].outputs[0], m.inputs[7])
            src = m.outputs[2]
        if vary:
            info, hs, hue, val = node("ShaderNodeObjectInfo", "each"), node("ShaderNodeHueSaturation", "shade"), node("ShaderNodeMapRange", "hue"), node("ShaderNodeMapRange", "value")
            hue.inputs[3].default_value, hue.inputs[4].default_value = .5 - .045 * vary, .5 + .035 * vary
            val.inputs[3].default_value, val.inputs[4].default_value = 1 - .45 * vary, 1 + .50 * vary
            wob = node("ShaderNodeMath", "other", operation="FRACT")
            mul = node("ShaderNodeMath", "times", operation="MULTIPLY")
            mul.inputs[1].default_value = 7.13
            nt.links.new(info.outputs["Random"], hue.inputs[0])
            nt.links.new(info.outputs["Random"], mul.inputs[0])
            nt.links.new(mul.outputs[0], wob.inputs[0])
            nt.links.new(wob.outputs[0], val.inputs[0])
            nt.links.new(hue.outputs[0], hs.inputs["Hue"])
            nt.links.new(val.outputs[0], hs.inputs["Value"])
            nt.links.new(src, hs.inputs["Color"])
            src = hs.outputs[0]
        nt.links.new(src, b.inputs["Base Color"])
        if translucent:
            out_ = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
            tr, mx = node("ShaderNodeBsdfTranslucent", "shine through"), node("ShaderNodeMixShader", "thin")
            mx.inputs[0].default_value = translucent
            nt.links.new(src, tr.inputs[0])
            nt.links.new(b.outputs[0], mx.inputs[1])
            nt.links.new(tr.outputs[0], mx.inputs[2])
            nt.links.new(mx.outputs[0], out_.inputs[0])
    if "alpha" in tex:  # a hard edge: no sorting trouble, and shadows stay cheap
        cut = node("ShaderNodeMath", "cut", operation="GREATER_THAN")
        cut.inputs[1].default_value = .5
        nt.links.new(tex["alpha"].outputs[0], cut.inputs[0])
        nt.links.new(cut.outputs[0], b.inputs["Alpha"])
        if translucent:
            hole, mh = node("ShaderNodeBsdfTransparent", "hole"), node("ShaderNodeMixShader", "outline")
            nt.links.new(cut.outputs[0], mh.inputs[0])
            nt.links.new(hole.outputs[0], mh.inputs[1])
            nt.links.new(mx.outputs[0], mh.inputs[2])
            nt.links.new(mh.outputs[0], out_.inputs[0])
            nt.links.remove(b.inputs["Alpha"].links[0])
            b.inputs["Alpha"].default_value = 1
        mat.surface_render_method = "DITHERED"
        mat.use_transparent_shadow = not solid_shadows
    for k, s in (("roughness", "Roughness"), ("metallic", "Metallic")):
        if k in tex:
            nt.links.new(tex[k].outputs[0], b.inputs[s])
    # tangent normal maps need UVs; with box projection the same relief comes from the height map
    if "normal" in tex and (projection == "uv" or "height" not in tex):
        n = node("ShaderNodeNormalMap", "normal map")
        n.inputs["Strength"].default_value = normal_strength
        src = tex["normal"].outputs[0]
        if normal_format == "DirectX":
            sep, inv, com = node("ShaderNodeSeparateColor", "split"), node("ShaderNodeMath", "flip", operation="SUBTRACT"), node("ShaderNodeCombineColor", "join")
            inv.inputs[0].default_value = 1
            nt.links.new(src, sep.inputs[0])
            nt.links.new(sep.outputs[1], inv.inputs[1])
            for i, o in ((0, sep.outputs[0]), (1, inv.outputs[0]), (2, sep.outputs[2])):
                nt.links.new(o, com.inputs[i])
            src = com.outputs[0]
        nt.links.new(src, n.inputs["Color"])
        nt.links.new(n.outputs[0], b.inputs["Normal"])
    elif "height" in tex:
        n = node("ShaderNodeBump", "relief")
        n.inputs["Strength"].default_value = min(1, normal_strength)
        n.inputs["Distance"].default_value = (relief or .03) * tile * max(1, normal_strength)
        nt.links.new(tex["height"].outputs[0], n.inputs["Height"])
        nt.links.new(n.outputs[0], b.inputs["Normal"])
    if displacement:
        if "height" not in tex:
            raise ToolError("Displacement needs a height map")
        d = node("ShaderNodeDisplacement", "displacement")
        d.inputs["Scale"].default_value, d.inputs["Midlevel"].default_value = displacement, .5
        nt.links.new(tex["height"].outputs[0], d.inputs["Height"])
        out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
        nt.links.new(d.outputs[0], out.inputs["Displacement"])
        mat.displacement_method = "BOTH"
        mat.max_vertex_displacement = displacement
    from .materials import assign

    for o in objects or []:
        x = obj(o, "MESH")
        assign(x, mat)
        if subdivide:
            m = x.modifiers.get("Displacement detail") or x.modifiers.new("Displacement detail", "SUBSURF")
            m.subdivision_type, m.levels, m.render_levels = "SIMPLE", subdivide, subdivide
    return {"material": mat.name, "maps": sorted(tex), "displacement": displacement, "assigned": objects or []}


@tool("materials")
def material_layer(material: str, kind: Kind | None = None, maps: dict | None = None, where: Literal["up", "paint", "noise", "all"] = "up",
                   amount: float = .5, softness: float = .2, tile: float = 1, colors: list[str] | None = None, relief: float = 1, channel: int = 0) -> dict:
    """Lay a second texture set over a material: moss on stones and trunks, mud on a path, snow on roofs, dust, rust. Its colour, roughness and relief all blend in.

    where: up (surfaces that face the sky), paint (a colour attribute called "tint"), noise (natural patches), all
    amount: 0-1, how much is covered
    softness: width of the blend
    channel: which channel of the paint to use: 0 red, 1 green, 2 blue
    """
    mat = bpy.data.materials.get(material)
    if not mat:
        raise ToolError(f"No material '{material}'")
    if kind:
        g = texture_maps(kind, colors=colors)
        maps = {**g["maps"], **(maps or {})}
        deep = g["relief"]
    elif not maps:
        raise ToolError("Give maps or a kind")
    else:
        deep = .04
    nt, b = mat.node_tree, principled(mat)
    k = sum(n.name.startswith("layer ") and n.name.endswith(" mask") for n in nt.nodes)

    def node(t, name, **props):
        n = nt.nodes.new(t)
        n.name = f"layer {k} {name}"
        for a_, v in props.items():
            setattr(n, a_, v)
        return n

    def math_(name, op, x, y):
        n = node("ShaderNodeMath", name, operation=op)
        for i, v in zip(n.inputs, (x, y)):
            if isinstance(v, (int, float)):
                i.default_value = v
            else:
                nt.links.new(v, i)
        return n.outputs[0]

    co, mp = node("ShaderNodeTexCoord", "coords"), node("ShaderNodeMapping", "tiling")
    nt.links.new(co.outputs["Object"], mp.inputs[0])
    mp.inputs["Scale"].default_value = (1 / tile,) * 3
    tex = {}
    for key_ in ("color", "height", "roughness"):
        if key_ in maps:
            t = tex[key_] = node("ShaderNodeTexImage", key_, projection="BOX", projection_blend=.25)
            t.image = bpy.data.images.load(existing(maps[key_]), check_existing=True)
            t.image.colorspace_settings.name = "sRGB" if key_ == "color" else "Non-Color"
            nt.links.new(mp.outputs[0], t.inputs[0])
    # the mask, broken up by noise and by the layer's own height so its edge looks grown and not cut
    big = node("ShaderNodeTexNoise", "patches")
    big.inputs["Scale"].default_value, big.inputs["Detail"].default_value = 2.2 / tile, 4
    nt.links.new(co.outputs["Object"], big.inputs[0])
    if where == "up":
        geo, sep = node("ShaderNodeNewGeometry", "facing"), node("ShaderNodeSeparateXYZ", "axis")
        nt.links.new(geo.outputs["Normal"], sep.inputs[0])
        base = math_("half", "MULTIPLY_ADD", sep.outputs[2], .5)
        nt.nodes[f"layer {k} half"].inputs[2].default_value = .5
    elif where == "paint":
        at, sep = node("ShaderNodeVertexColor", "paint", layer_name="tint"), node("ShaderNodeSeparateColor", "channels")
        nt.links.new(at.outputs[0], sep.inputs[0])
        base = sep.outputs[channel]
    else:
        base = big.outputs[0]
    v = math_("ragged", "ADD", base, math_("rag", "MULTIPLY", math_("centre", "SUBTRACT", big.outputs[0], .5), .9 if where != "noise" else 0))
    if "height" in tex:
        v = math_("grown", "ADD", v, math_("by height", "MULTIPLY", math_("mid", "SUBTRACT", tex["height"].outputs[0], .5), .35))
    mask = node("ShaderNodeMapRange", "mask", interpolation_type="SMOOTHSTEP")
    nt.links.new(v, mask.inputs[0])
    mid = 1 - amount if where != "noise" else .75 - .5 * amount
    mask.inputs[1].default_value, mask.inputs[2].default_value = mid - softness / 2, mid + softness / 2
    f = mask.outputs[0]
    if where == "all":
        nt.links.remove(mask.inputs[0].links[0])
        mask.inputs[0].default_value, f = 9, mask.outputs[0]

    def blend(name, socket, new, kind_):
        m = node("ShaderNodeMix", name, data_type=kind_)
        i = {"RGBA": (6, 7, 2), "FLOAT": (2, 3, 0), "VECTOR": (4, 5, 1)}[kind_]
        nt.links.new(f, m.inputs[0])
        if socket.links:
            nt.links.new(socket.links[0].from_socket, m.inputs[i[0]])
        elif kind_ == "VECTOR":
            geo = node("ShaderNodeNewGeometry", "plain")
            nt.links.new(geo.outputs["Normal"], m.inputs[i[0]])
        else:
            m.inputs[i[0]].default_value = socket.default_value
        nt.links.new(new, m.inputs[i[1]])
        nt.links.new(m.outputs[i[2]], socket)

    if "color" in tex:
        blend("color mix", b.inputs["Base Color"], tex["color"].outputs[0], "RGBA")
    if "roughness" in tex:
        blend("rough mix", b.inputs["Roughness"], tex["roughness"].outputs[0], "FLOAT")
    if "height" in tex and relief:
        n = node("ShaderNodeBump", "relief")
        n.inputs["Strength"].default_value, n.inputs["Distance"].default_value = min(1, relief), deep * tile * max(1, relief)
        nt.links.new(tex["height"].outputs[0], n.inputs["Height"])
        blend("relief mix", b.inputs["Normal"], n.outputs[0], "VECTOR")
    return {"material": mat.name, "layer": k, "where": where, "maps": sorted(tex)}


@tool("materials")
def maps_bake(low: str, high: str | None = None, maps: list[Literal["normal", "ao", "roughness", "color", "emission", "height"]] | None = None, size: int = 1024,
              folder: str | None = None, cage: float = 0.03, samples: int = 16, apply: bool = True) -> dict:
    """Bake detail into texture maps with Cycles: from a sculpted high-poly object onto a light one, or an object's own procedural material into images.

    low: object that receives the maps (UVs are made if missing)
    high: detailed source object
    cage: metres to search outwards for the high-poly surface
    apply: connect the baked maps to the low object's material
    """
    lo = obj(low, "MESH")
    maps = maps or ["normal", "ao"]
    s = bpy.context.scene
    old = s.render.engine, s.cycles.samples
    if not lo.data.uv_layers:
        select_only(lo)
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(island_margin=.02)
        bpy.ops.object.mode_set(mode="OBJECT")
    if not lo.data.materials or not lo.data.materials[0]:
        lo.data.materials.append(ensure(f"{low} baked", {}))
    out, files = {"normal": "NORMAL", "ao": "AO", "roughness": "ROUGHNESS", "color": "DIFFUSE", "emission": "EMIT", "height": "EMIT"}, {}
    from ..core.paths import user_dir

    d = Path(folder).expanduser().resolve() if folder else user_dir("textures")
    try:
        s.render.engine, s.cycles.samples = "CYCLES", samples
        for k in maps:
            if k == "height":
                raise ToolError("Bake normal instead, or make a height map with texture_maps")
            img = bpy.data.images.new(f"{low} {k}", size, size, is_data=k != "color")
            targets = []
            for m in lo.data.materials:
                t = m.node_tree.nodes.new("ShaderNodeTexImage")
                t.image, t.name = img, "kf bake"
                m.node_tree.nodes.active = t
                targets.append((m, t))
            if high:
                select_only(obj(high, "MESH"), lo, active=lo)
            else:
                select_only(lo)
            bpy.ops.object.bake(type=out[k], use_selected_to_active=bool(high), cage_extrusion=cage, margin=8, pass_filter={"COLOR"} if k == "color" else set())
            for m, t in targets:
                m.node_tree.nodes.remove(t)
            img.filepath_raw, img.file_format = out_path(str(d / f"{low}_{k}.png")), "PNG"
            img.save()
            files[k] = img.filepath_raw
    finally:
        s.render.engine, s.cycles.samples = old
    if apply:
        material_maps(lo.data.materials[0].name, {k: v for k, v in files.items() if k in ("normal", "ao", "roughness", "color")}, projection="uv")
    return {"object": low, "maps": files}


LOOKS = ("None", "Very Low Contrast", "Low Contrast", "Medium Low Contrast", "Base Contrast", "Medium High Contrast", "High Contrast", "Very High Contrast", "Punchy", "Greyscale", "Golden")


@tool("render")
def tone_map(transform: Literal["AgX", "Filmic", "ACES 2.0", "Khronos PBR Neutral", "Standard"] | None = None, look: str | None = None,
             exposure: float | None = None, gamma: float | None = None, temperature: float | None = None, tint: float | None = None,
             curve: list[list[float]] | None = None, reset: bool = False) -> dict:
    """Control how scene light becomes screen colour: tone mapping curve, contrast look, exposure, white balance and a custom curve.

    transform: AgX (natural highlights), Filmic, ACES 2.0 (punchy), Khronos PBR Neutral (true product colours), Standard (no compression, for 2D)
    look: None, Punchy, Golden, Greyscale, or Very Low ... Very High Contrast
    exposure: stops
    temperature: white balance in Kelvin; 6500 neutral, higher warms the picture
    curve: [[in,out],...] points 0-1, applied before the transform, e.g. [[0,0],[0.25,0.2],[0.75,0.82],[1,1]]
    """
    v = bpy.context.scene.view_settings
    if reset:
        v.view_transform, v.look, v.exposure, v.gamma, v.use_white_balance, v.use_curve_mapping = "AgX", "None", 0, 1, False, False
    if transform:
        try:
            v.view_transform = transform
        except TypeError:
            raise ToolError(f"This Blender build has no '{transform}' transform") from None
        v.look = "None"
    if look:
        for cand in (look, f"{v.view_transform} - {look}"):
            try:
                v.look = cand
                break
            except TypeError:
                continue
        else:
            raise ToolError(f"{v.view_transform} has no look '{look}'. Try: {', '.join(LOOKS)}")
    if exposure is not None:
        v.exposure = exposure
    if gamma is not None:
        v.gamma = gamma
    if temperature or tint is not None:
        v.use_white_balance = True
        if temperature:
            v.white_balance_temperature = temperature
        if tint is not None:
            v.white_balance_tint = tint
    if curve:
        v.use_curve_mapping = True
        c = v.curve_mapping.curves[3]
        while len(c.points) > 2:
            c.points.remove(c.points[1])
        pts = sorted(curve)
        c.points[0].location, c.points[-1].location = pts[0], pts[-1]
        for p in pts[1:-1]:
            c.points.new(*p)
        v.curve_mapping.update()
    return {"transform": v.view_transform, "look": v.look, "exposure": round(v.exposure, 3), "gamma": round(v.gamma, 3),
            "white_balance": round(v.white_balance_temperature) if v.use_white_balance else None, "curve": v.use_curve_mapping}


