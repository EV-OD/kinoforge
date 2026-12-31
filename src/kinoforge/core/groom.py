"""Hair and beards grown strand by strand, the way they sit on a real head.

Every hair starts on the skin inside a natural hairline, follows the growth direction (out from the crown whorl, or away
from a parting), bends under gravity, stays outside the head and gathers with its neighbours into locks that narrow
towards the tip. Units are head heights, as in `figure.Head`.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .figure import MOUTH_Z, NOSE_Z, Head, Part, ball, gauss, smooth, tube, unit

CENTRE = np.array([0, 0, .5])
WHORL = unit(np.array([-.13, .50, .86]))  # behind the top of the head and a little to one side, as on most people
STYLES = ("short", "bob", "long", "bun", "pigtails", "curly", "bald")
BEARDS = ("beard", "goatee", "moustache", "stubble", "trimmed")


@dataclass
class Strands:
    """Hairs of equal point count. `tone` 0-1 picks the shade, `width` scales the thickness, `group` is the bone they ride on."""
    pts: np.ndarray
    tone: np.ndarray
    width: np.ndarray
    group: str = ""


@dataclass
class Groom:
    strands: list[Strands] = field(default_factory=list)
    parts: list[Part] = field(default_factory=list)


# ---- the head as hair feels it

def angles(d):
    d = unit(d)
    return np.arctan2(d[..., 0], -d[..., 1]), np.arcsin(np.clip(d[..., 2], -1, 1))


def direction(az, el):
    return np.stack([np.sin(az) * np.cos(el), -np.cos(az) * np.cos(el), np.sin(el)], -1)


class Skull:
    """Distance from the middle of the head to the skin in any direction, looked up from a table."""

    def __init__(self, head: Head, face=False):
        self.na, self.ne = 240, 120
        A, E = np.meshgrid(np.linspace(-math.pi, math.pi, self.na + 1), np.linspace(-math.pi / 2 + .01, math.pi / 2 - .01, self.ne + 1), indexing="ij")
        a, e, fn = A.copy(), E.copy(), head.surface if face else head.base
        for _ in range(14):
            v = fn(a, e) - CENTRE
            a1, e1 = angles(v)
            a = a + .7 * ((A - a1 + math.pi) % math.tau - math.pi)
            e = np.clip(e + .7 * (E - e1), -math.pi / 2 + .005, math.pi / 2 - .005)
        self.r = np.linalg.norm(fn(a, e) - CENTRE, axis=-1)

    def __call__(self, d):
        a, e = angles(d)
        x = (a + math.pi) / math.tau * self.na
        y = np.clip((e + math.pi / 2 - .01) / (math.pi - .02), 0, 1) * self.ne
        i, j = np.clip(x.astype(int), 0, self.na - 1), np.clip(y.astype(int), 0, self.ne - 1)
        u, v, r = x - i, y - j, self.r
        return (r[i, j] * (1 - u) + r[i + 1, j] * u) * (1 - v) + (r[i, j + 1] * (1 - u) + r[i + 1, j + 1] * u) * v

    def at(self, d, off=0.0):
        d = unit(d)
        return CENTRE + d * (self(d) + off)[..., None]


def hairline(az, recede=0.0):
    """Lowest elevation the scalp hair reaches at an azimuth (0 = front): a rounded forehead, temples that step back,
    a sideburn before the ear, a clear arch over it and a nape."""
    a = np.abs(az)
    line = np.interp(a, [0, .30, .55, .78, .96, 1.10, 1.22, 1.33, 1.41, 1.48, 1.62, 1.78, 1.90, 2.06, 2.45, math.pi],
                     [.80, .79, .77, .66, .46, .24, -.02, -.17, -.12, .05, .12, .05, -.30, -.56, -.68, -.66])
    return line + recede * (.10 * gauss(a / .5) + .26 * gauss((a - .62) / .24))


def cover(az, el, recede=0.0):
    """How densely hair grows here, 0-1: a soft edge, not a cut line."""
    wob = .018 * np.sin(az * 23) + .014 * np.sin(az * 51 + 1)
    return smooth(-.035, .085, el - hairline(az, recede) + wob)


# ---- growing

def tangent(d, v):
    return v - d * (v * d).sum(-1, keepdims=True)


def grow(skull, roots, first, length, height, n, *, flow=None, gravity=0.0, stiff=.55, hug=0.0, body=(), face=None):
    """Walk every hair from its root. flow(d, p) gives the combing direction; height(k) the wanted distance from the skin
    at each step; hug 1 keeps a hair on that height, 0 lets it fall free; body holds capsules (a, b, radius) to stay out of."""
    p, t = skull.at(roots, -.004), unit(first)  # from just under the skin
    out, ds = [p], (np.asarray(length) / (n - 1))[:, None]
    down = np.array([0, 0, -1.0])
    for k in range(1, n):
        d = unit(p - CENTRE)
        want = down * gravity
        if flow is not None:
            want = want + flow(d, p, k / (n - 1))
        t = unit(t * stiff + want * (1 - stiff))
        q = p + t * ds
        v = q - CENTRE
        r = np.linalg.norm(v, axis=1)
        d = v / r[:, None]
        R = skull(d) + height(k / (n - 1))
        inside = r < R
        r2 = np.where(inside, R, r + (R - r) * hug)
        q = CENTRE + d * r2[:, None]
        for a, b, rad in body:
            ab = b - a
            s = np.clip(((q - a) @ ab) / max(ab @ ab, 1e-9), 0, 1)[:, None]
            c = a + s * ab
            w = q - c
            if abs(ab[0]) > .1:  # shoulders send hair to the front or the back, not outwards
                w = w * (.35, 1, .5) + np.where(w[:, 1:2] < .02, -1, 1) * np.array([0, .035, 0])
            dist, near = np.linalg.norm(w, axis=1, keepdims=True), np.linalg.norm(q - c, axis=1, keepdims=True)
            q = np.where(near < rad, c + w / np.maximum(dist, 1e-6) * rad, q)
        t = unit(q - p + 1e-9)
        p = q
        out.append(p)
    return np.stack(out, 1)


def nearest(a, b):
    """For every point of a, the index of the nearest point of b."""
    return np.concatenate([np.argmin(((x[:, None] - b[None]) ** 2).sum(-1), 1) for x in np.array_split(a, max(1, len(a) // 800))])


def clump(pts, rng, count, pull, power=1.4, spread=.25, ragged=.12):
    """Gather hairs into locks: each follows the nearest leading hair more and more towards the tip.
    Returns the new points and the lock number of every hair."""
    lead = rng.choice(len(pts), min(count, len(pts)), replace=False)
    own = nearest(pts[:, 0], pts[lead, 0])
    k = np.linspace(0, 1, pts.shape[1])
    g = pts[lead][own]
    # tips on opposite sides of a parting never belong together
    far = np.linalg.norm(pts[:, -1] - g[:, -1], axis=1)
    keep = pull * smooth(.42, .16, far) * np.clip(rng.normal(1, .18, len(pts)), .2, 1.25)
    w = np.clip(keep[:, None] * k ** power, 0, 1 - spread * .5)[..., None]
    p = pts + (g - pts) * w
    if ragged:
        p = shorten(p, np.clip(1 - np.abs(rng.normal(0, ragged, len(lead)))[own] - np.abs(rng.normal(0, ragged * .5, len(pts))), .45, 1))
    return p, own


def shorten(p, end):
    """Cut every hair to a share of its length, keeping the point count."""
    n = p.shape[1]
    x = np.linspace(0, 1, n)[None] * np.asarray(end)[:, None] * (n - 1)
    i = np.minimum(x.astype(int), n - 2)
    f = (x - i)[..., None]
    r = np.arange(len(p))[:, None]
    return p[r, i] * (1 - f) + p[r, i + 1] * f


def resample(p, n):
    """The same hairs with another number of points."""
    if p.shape[1] == n:
        return p
    x = np.linspace(0, p.shape[1] - 1, n)
    i = np.minimum(x.astype(int), p.shape[1] - 2)
    f = (x - i)[None, :, None]
    return p[:, i] * (1 - f) + p[:, i + 1] * f


def frizz(p, rng, amount, waves=2.0):
    """Nobody's hairs run parallel: a slow private wander, nothing at the root."""
    k = np.linspace(0, 1, p.shape[1])[None, :, None]
    f, a = rng.uniform(.6, 1.4, (len(p), 1, 3)) * waves * math.tau / 2, rng.uniform(0, math.tau, (len(p), 1, 3))
    return p + (np.sin(k * f + a) - np.sin(a)) * rng.normal(0, amount, (len(p), 1, 3)) * k ** .7


def curl(p, own, rng, radius, turns, start=.0, tight=.35):
    """Coil each lock around its own path; hairs of one lock turn together."""
    m = own.max() + 1
    ph, tr, rr = rng.uniform(0, math.tau, m)[own], (turns * rng.uniform(.75, 1.25, m))[own], (radius * rng.uniform(.7, 1.25, m))[own]
    sg = np.where(rng.random(m) < .5, -1, 1)[own]
    k = np.linspace(0, 1, p.shape[1])
    t = unit(np.gradient(p, axis=1) + 1e-9)
    ref = unit(p[:, :1] - CENTRE)
    s = unit(np.cross(t, np.broadcast_to(ref, t.shape)) + 1e-9)
    u = np.cross(s, t)
    a = ph[:, None] + sg[:, None] * tr[:, None] * math.tau * k + rng.normal(0, tight, len(p))[:, None]
    r = rr[:, None] * smooth(start, start + .30, k) * rng.uniform(.75, 1.2, len(p))[:, None]
    return p + ((np.cos(a) - np.cos(ph)[:, None] * (1 - k)) * r)[..., None] * s + (np.sin(a) * r)[..., None] * u


def tones(own, rng, layer=None):
    """Shade per hair: whole locks differ, single hairs a little more, and hair underneath is darker."""
    t = .50 + .20 * rng.normal(0, 1, own.max() + 1)[own] + .11 * rng.normal(0, 1, len(own))
    if layer is not None:
        t = t + .34 * (layer - .62)
    return np.clip(t, 0, 1)


def scalp_roots(rng, n, recede=0.0, keep=None, part=None):
    """Evenly spread roots inside the hairline, thinning out at its edge, and
    closer together where hair is combed away: behind the hairline and along a parting at x = part(y).
    Returns directions, their angles and the distance to the edge."""
    m = n * 12
    az, el = rng.uniform(-math.pi, math.pi, m), np.arcsin(rng.uniform(-.70, 1, m))
    d = direction(az, el)
    want = 1 + 1.1 * gauss((el - hairline(az, recede) - .03) / .07) * (np.abs(az) < 1.2)
    if part is not None:
        want = want + (1.8 + 2.5 * smooth(.0, -.35, d[:, 1])) * gauss((d[:, 0] - part(d[:, 1])) / .045) * (el > .1)
    ok = rng.random(m) * 3.2 < cover(az, el, recede) * want
    if keep is not None:
        ok &= keep(az, el)
    az, el = az[ok][:n], el[ok][:n]
    return direction(az, el), az, el, np.clip(el - hairline(az, recede), 0, None)


def whorl_flow(d, swirl=.9):
    """Growth direction: out from the crown, turning round it."""
    away = -tangent(d, np.broadcast_to(WHORL, d.shape))
    w = np.arccos(np.clip(d @ WHORL, -1, 1))[:, None]
    away = away / np.maximum(np.linalg.norm(away, axis=1, keepdims=True), 1e-6)
    return unit(away + np.cross(WHORL, d) / np.maximum(np.sin(w), .05) * swirl * gauss(w / .42))


# ---- styles

def hair(head: Head, style: str, rng, *, length=1.0, volume=1.0, recede=0.0, density=1.0, body=(), tuck=0) -> Groom:
    if style not in STYLES:
        raise ValueError(f"hair is one of {', '.join(STYLES)}")
    g = Groom()
    if style == "bald":
        return g
    skull = Skull(head)
    {"short": _short, "curly": _curly, "bob": _loose, "long": _loose, "bun": _tied, "pigtails": _tied}[style](
        g, skull, style, rng, length, volume, recede, density, list(body), **({"tuck": tuck} if style == "long" else {}))
    _under(g, skull, style, rng, recede, density)
    return g


def _under(g, skull, style, rng, recede, density):
    """The undercoat: short hair lying flat on the scalp, combed like the hair above it, so no skin shows where that parts or lifts."""
    loose = style in ("bob", "long")
    px = {"bob": .10, "long": .13}.get(style, 0)

    def parting(y):
        return px * smooth(.5, -.3, y)

    d, _, _, edge = scalp_roots(rng, int((6400 if loose else 11000) * density), recede, part=parting if loose else None)
    side = np.where(d[:, :1] > parting(d[:, 1:2]) + rng.normal(0, .022, (len(d), 1)), 1.0, -1.0) * np.array([1.0, 0, 0])

    def flow(q, p, k):
        up = smooth(.25, .85, q[:, 2:])
        return tangent(q, side + np.array([0, .42, -.2])) * up + tangent(q, side * .5 + np.array([0, .55, -.8])) * (1 - up) if loose else whorl_flow(q)

    L, H = .075 + .05 * smooth(0, .2, edge), .003 + .007 * rng.random(len(d))
    p = grow(skull, d, flow(d, None, 0) + d * .12, L, lambda k: H * min(1, k * 3), 6, flow=flow, stiff=.4, hug=.9)
    _add(g, frizz(p, rng, .003), rng, np.zeros(len(d), int), .25 + .3 * rng.random(len(d)), edge, width=1.7)


def _add(g, p, rng, own, layer, edge=None, group="", width=1.0):
    w = width * rng.uniform(.8, 1.2, len(p))
    if edge is not None:
        w = w * (.55 + .45 * smooth(0, .16, edge))  # fine hairs along the hairline
    g.strands.append(Strands(p, tones(own, rng, layer), w, group))


def _short(g, skull, style, rng, length, volume, recede, density, body):
    n = int(6600 * density)
    d, az, el, edge = scalp_roots(rng, n, recede)
    a = np.abs(az)
    front, layer = smooth(1.05, .45, a), rng.random(len(d)) ** .7
    top = smooth(.30, .95, el)
    # clipped close round the ears and nape, longer on top, longest over the forehead
    L = (.036 + .100 * smooth(.04, .70, edge) + .150 * top + .050 * front * top) * length * rng.uniform(.82, 1.1, len(d))
    H = (.003 + .030 * smooth(0, .75, edge) + .040 * top + .022 * front * top) * volume * (.30 + .70 * layer)
    sweep = np.array([1.0, .25, .10])

    def flow(q, p, k):
        z = smooth(.55, .95, q[:, 2:]) * smooth(.45, -.35, q[:, 1:2]) * smooth(-.42, -.12, q[:, :1])
        return unit(whorl_flow(q) * (1 - .55 * z) + tangent(q, np.broadcast_to(sweep, q.shape)) * z * 1.05)

    first = d * (.35 + .5 * front * top)[:, None] + flow(d, None, 0)
    p = grow(skull, d, first, L, lambda k: H * (1 - (1 - k) ** 2.2), 9, flow=flow, stiff=.45, hug=.55)
    p, own = clump(p, rng, 380, .60, spread=.4, ragged=.14)
    p = frizz(p, rng, .0045 * (1 + top[:, None, None]))
    _add(g, p, rng, own, layer, edge)


def _curly(g, skull, style, rng, length, volume, recede, density, body):
    n = int(6400 * density)
    d, az, el, edge = scalp_roots(rng, n, recede)
    top, layer = smooth(-.1, .9, el), rng.random(len(d)) ** .8
    L = (.10 + .16 * smooth(0, .5, edge) + .09 * top) * length * rng.uniform(.8, 1.1, len(d))
    H = (.020 + .070 * smooth(0, .55, edge) + .045 * top) * volume * (.25 + .75 * layer)
    p = grow(skull, d, d * 1.2 + whorl_flow(d), L, lambda k: H * (1 - (1 - k) ** 2), 18, flow=lambda q, p, k: whorl_flow(q) * .8 + q * .5, stiff=.6, hug=.35, gravity=.25)
    p, own = clump(p, rng, 430, .97, power=.55, spread=.16, ragged=.12)
    p = curl(p, own, rng, .021, 2.3, start=.05, tight=.42)
    p = frizz(p, rng, .006, 3)
    _add(g, p, rng, own, layer, edge)


def _loose(g, skull, style, rng, length, volume, recede, density, body, tuck=0):
    """Falls from a side parting: bob to the jaw with a fringe, long over the shoulders."""
    bob = style == "bob"
    part_x = .10 if bob else .13
    n = int((6400 if bob else 6800) * density)

    def parting(y):
        return part_x * smooth(.5, -.3, y)

    d, az, el, edge = scalp_roots(rng, n, recede, part=parting)
    layer = rng.random(len(d)) ** .75
    side = np.where(d[:, 0] > parting(d[:, 1]) + rng.normal(0, .006 if bob else .020, len(d)), 1.0, -1.0)
    fringe = bob & (np.abs(az) < .85) & (el > .72)
    side3 = side[:, None] * np.array([1.0, 0, 0])
    limit = np.where((side == tuck) | (abs(tuck) == 2), 1.90, 1.02 if bob else .98)  # tucked hair passes behind the ear

    def flow(q, p, k):
        a = np.abs(np.arctan2(q[:, 0], -q[:, 1]))
        up = smooth(.25, .85, q[:, 2:])
        out = tangent(q, side3 * 1.0 + np.array([0, .42, -.2])) * up  # off the parting and back
        back = whorl_flow(q, .4) * smooth(-.1, .5, q[:, 1:2]) * up
        clear = tangent(q, side3 * .9 + np.array([0, .9 if bob else .55, 0])) * (smooth(limit + .22, limit - .10, a) * smooth(1.0, .8, q[:, 2]) * (p[:, 2] > .05 if p is not None else 1))[:, None]
        return out * .9 + back * .8 + clear * (.8 if bob else 1.3)

    goal = (.12 if bob else -.62 * length)  # height where the cut ends
    top = skull.at(d)
    L = (top[:, 2] - goal) * (1.10 if bob else 1.04) + .16 * smooth(.6, 1, d[:, 2]) + .08
    L = np.maximum(L * (length if bob else 1), .12) * (1 - (.03 if bob else .16) * (1 - layer)) * rng.uniform(.96, 1.02, len(d))
    H = ((.052 if bob else .058) * smooth(.0, .4, edge) + .018 + .020 * smooth(.9, .2, np.abs(d[:, 2]))) * volume * (.25 + .75 * layer)
    m = 16 if bob else 20
    f = ~fringe
    first = flow(d, top, 0) + d * .55 + side3 * .3
    p = grow(skull, d[f], first[f], L[f], lambda k: H[f] * (1 - (1 - k) ** 6), m, flow=lambda q, pp, k: _pick(flow, f, q, pp, k, side3), stiff=.5, gravity=1.0, hug=0, body=body)
    if bob:  # the ends turn in under the jaw
        k = np.linspace(0, 1, m)[None, :, None]
        inw = unit((CENTRE - p[:, -1:]) * (1, 1, 0))
        p = p + inw * .075 * np.clip((k - .62) / .38, 0, 1) ** 2
        p = trim(p, goal + .012 * rng.normal(0, 1, len(p)))
    p, own = clump(p, rng, 230 if bob else 210, .62 if bob else .80, power=1.6, spread=.35, ragged=.015 if bob else .07)
    if not bob:
        p = curl(p, own, rng, .030, 1.4, start=.28, tight=.25)
    p = frizz(p, rng, .0055)
    _add(g, p, rng, own, layer[f], edge[f])
    if bob:
        q = np.nonzero(fringe)[0]
        a = az[q]
        Lf = (.40 + .05 * rng.normal(0, .5, len(q))) * np.ones(len(q)) + (el[q] - .80) * .42
        go = np.stack([.10 * np.sign(a) + a * .22 + .10, -1.0 * np.ones(len(q)), np.zeros(len(q))], -1)
        p = grow(skull, d[q], d[q] * .5 + go, Lf, lambda k: (.020 + .034 * layer[q]) * (1 - (1 - k) ** 4), 12, flow=lambda dd, pp, k: tangent(dd, go) * .8, stiff=.5, gravity=.9, hug=.6)
        p = trim(p, .715 + .030 * np.abs(p[:, -1, 0]) / .2 * -1 + .010 * rng.normal(0, 1, len(q)))
        p, own = clump(p, rng, 34, .60, power=1.3, ragged=.03)
        _add(g, frizz(p, rng, .004), rng, own, layer[q])


def _pick(flow, mask, q, p, k, side3):
    """Call a flow made for all roots with only some of them."""
    full, fp = np.tile([0, 0, 1.0], (len(mask), 1)), np.zeros((len(mask), 3))
    full[mask], fp[mask] = q, p
    return flow(full, fp, k)[mask]


def trim(p, z):
    """Scissors: end every hair where it passes the height z."""
    below = p[..., 2] < np.asarray(z)[:, None]
    i = np.where(below.any(1), below.argmax(1), p.shape[1] - 1)
    return shorten(p, np.clip(i / (p.shape[1] - 1), .25, 1))


def comb_to(skull, d, tie, H, rng, n=12, sag=.03):
    """Hairs drawn over the scalp from their roots to where they are tied."""
    b = np.asarray(tie, float)
    w = np.arccos(np.clip(d @ b, -.999, .999))[:, None]
    q = np.linspace(0, 1, n)[None]
    v = (np.sin((1 - q) * w) / np.sin(w))[..., None] * d[:, None] + (np.sin(q * w) / np.sin(w))[..., None] * b
    v = v + (sag * np.sin(q * math.pi) * rng.normal(0, 1, len(d))[:, None])[..., None] * np.cross(d, b)[:, None]
    v[..., 2] -= .05 * np.sin(q * math.pi) * smooth(0, 1.2, w)  # the weight of the hair
    return skull.at(v, H[:, None] * (1 - (1 - q) ** 3) * (1 - .35 * q ** 2) + .003)


PIGTAIL = unit(np.array([.8824, .4585, -.0998]))
BUN = direction(np.array(math.pi), np.array(.56))


def _tied(g, skull, style, rng, length, volume, recede, density, body):
    tails = style == "pigtails"
    d, az, el, edge = scalp_roots(rng, int(6800 * density), recede, part=(lambda y: 0 * y) if tails else None)
    layer = rng.random(len(d)) ** .8
    H = (.012 + .034 * smooth(0, .5, edge)) * volume * (.35 + .65 * layer)
    ties = [(PIGTAIL * (sg, 1, 1), sg) for sg in (1, -1)] if tails else [(BUN, 0)]
    for tie, sg in ties:
        s = np.ones(len(d), bool) if not sg else (d[:, 0] + .010 * np.sin(d[:, 1] * 30) > 0) == (sg > 0)
        part = np.clip(np.abs(d[s, 0]) / .10, .25, 1) if sg else 1.0  # flat along the parting
        p = comb_to(skull, d[s], tie, H[s] * part, rng)
        p, own = clump(p, rng, 130, .35, power=.9, spread=.6, ragged=0)
        _add(g, frizz(p, rng, .0028), rng, own, layer[s], edge[s])
        q = skull.at(tie[None], np.array([.030 * volume]))[0]
        o = unit(q - CENTRE)
        s1 = unit(np.cross(o, (0, 0, 1.0)))
        s2 = np.cross(o, s1)
        if tails:
            _tail(g, q, o, s1, s2, sg, rng, length, density)
        else:
            _bun(g, q, o, s1, s2, rng, density)
    # short hairs too short for the tie: a wispy fringe and strands by the ears
    n = int((1000 if tails else 220) * density)
    f, fa, fe, _ = scalp_roots(rng, n * 7, recede, lambda a, e: (np.abs(a) < .80) & (e - hairline(a, recede) < (.24 if tails else .10)))
    f, fa = f[:n], fa[:n]
    lay = rng.random(len(f))
    go = np.stack([(.30 + fa * .75), -np.ones(len(f)) * .8, np.zeros(len(f))], -1) if tails else tangent(f, np.tile([0, 1.0, .1], (len(f), 1))) * 1.2 + f * .4
    Lf = (.20 if tails else .07) * rng.uniform(.65, 1.1, len(f)) * (1 + .35 * np.abs(fa))
    p = grow(skull, f, f * .8 + go, Lf, lambda k: (.012 + .022 * lay) * (1 - (1 - k) ** 3), 10, flow=lambda q, pp, k: tangent(q, go), stiff=.55, gravity=.55 if tails else 0, hug=.5)
    p, own = clump(p, rng, 34 if tails else 60, .72 if tails else .2, power=1.0, ragged=.12)
    _add(g, frizz(p, rng, .006), rng, own, lay, width=.85 if tails else .45)
    for sg in (1, -1):
        m = int(34 * density)
        a = sg * rng.normal(1.06, .035, m)
        r = direction(a, hairline(a, recede) + rng.uniform(.0, .06, m))
        p = grow(skull, r, r + np.array([sg * .5, 0, 0]), rng.uniform(.26, .40, m), lambda k, m=m: np.full(m, .026) * k ** .5, 14, stiff=.6, gravity=1.0)
        p, own = clump(p, rng, 3, .85, power=.8, ragged=.12)
        _add(g, frizz(curl(p, own, rng, .012, .8, start=.3), rng, .008), rng, own, np.full(m, .7), width=.9)


def _tail(g, q, o, s1, s2, sg, rng, length, density):
    for k in (.006, .020, .034):  # a wound band
        c = math.tau * np.linspace(0, 1, 25)
        g.parts.append(tube(q + o * k + .037 * (np.cos(c)[:, None] * s1 + np.sin(c)[:, None] * s2), .010, n=8, caps=False, mat=6))
    n, m = int(1700 * density), 14
    k = np.linspace(0, 1, m)[None, :]
    side = "L" if sg > 0 else "R"

    def path(k):
        k = np.asarray(k)[..., None]
        return q + o * (.02 + .115 * np.sin(np.clip(k * 1.25, 0, 1) * math.pi / 2)) + np.array([sg * .02, 0, -.56 * length]) * k ** 1.45

    a, r = rng.uniform(0, math.tau, n), np.sqrt(rng.random(n))
    prof = np.interp(k[0], [0, .10, .32, .62, .85, 1], [.030, .046, .090, .084, .054, .016])
    # turn the round section from the band to hanging
    e1 = unit(np.array([o[1], -o[0], 0]))
    e2a, e2b = np.cross(o, e1), unit(o * (1, 1, 0))
    mixk = smooth(0, .4, k)[..., None]
    e2 = unit(e2a * (1 - mixk) + e2b * mixk)
    p = path(np.repeat(k, n, 0)) + (np.cos(a) * r)[:, None, None] * prof[None, :, None] * e1 + (np.sin(a) * r)[:, None, None] * prof[None, :, None] * e2 * .85
    p = shorten(p, np.clip(1 - np.abs(rng.normal(0, .17, n)), .5, 1))
    mid = p + 0
    own = nearest(np.stack([a, r * 2, 0 * a], -1), np.stack([rng.uniform(0, math.tau, 22), rng.uniform(.6, 2, 22), np.zeros(22)], -1))
    lead = np.stack([mid[own == i].mean(0) if (own == i).any() else mid[0] for i in range(22)])[own]
    p = p + (lead - p) * (.55 * k ** 1.3)[..., None]
    p = frizz(curl(p, own, rng, .013, 1.1, start=.25, tight=.2), rng, .007)
    _add(g, p, rng, own, r, group=f"hair.{side}")
    core = tube(path(np.linspace(0, .80, 12)), np.interp(np.linspace(0, .8, 12), k[0], prof) * .70, n=10, mat=2)
    core.group = f"hair.{side}"
    g.parts.append(core)


def _bun(g, q, o, s1, s2, rng, density):
    """A tail wound round itself: ropes of hair coiled over a core."""
    c = q + o * .070
    g.parts.append(ball(c, (.090,) * 3, mat=2))
    for turn in range(3):
        n, m = int(420 * density), 30
        th = np.linspace(0, math.tau * 1.12, m)[None]
        rad, up = (.108, .078, .034)[turn], (-.020, .044, .082)[turn]
        a, r = rng.uniform(0, math.tau, n)[:, None], np.sqrt(rng.random(n))[:, None]
        tw = a + th * 1.6
        thick = (.046, .042, .036)[turn] * (.55 + .45 * np.sin(np.clip(th / th.max(), 0, 1) * math.pi) ** .5)
        ph = turn * 2.1 + rng.normal(0, .10, n)[:, None]
        R = rad + np.cos(tw) * r * thick
        p = c + (np.cos(th + ph) * R)[..., None] * s1 + (np.sin(th + ph) * R)[..., None] * s2 + (up + np.sin(tw) * r * thick)[..., None] * o
        own = (a[:, 0] / math.tau * 7).astype(int)
        _add(g, frizz(p, rng, .0035), rng, own, r[:, 0])


# ---- the beard

def beard_zone(head: Head, v, az, style="beard"):
    """Where facial hair grows on skin points v: returns density, length share and the three areas (moustache, chin, cheek)."""
    x, z = v[..., 0], v[..., 2]
    ax, mw = np.abs(x), head.p["mouth_width"]
    lz = z - head.mouth_line(x)
    a = np.abs(az)
    # moustache: from the nose to just above the lip, reaching past the mouth corners
    low = .022 - .040 * smooth(mw * .80, mw * 1.30, ax)
    mo = smooth(low, low + .012, lz) * smooth(NOSE_Z - .012 - .30 * np.clip(ax - .045, 0, 1), NOSE_Z - .035 - .30 * np.clip(ax - .045, 0, 1), z) * smooth(mw * 1.42, mw * 1.22, ax)
    mo = mo * (1 - .55 * gauss(ax / .010))
    # cheek line: from the sideburn down in a shallow curve to the corner of the mouth
    line = np.interp(a, [0, .40, .62, .85, 1.05, 1.20, 1.45], [.16, .165, .185, .225, .31, .49, .52])
    fr = smooth(-.03, -.045 - .02 * smooth(.03, .06, ax), lz) + smooth(mw * 1.02, mw * 1.22, ax)  # clear of the lower lip
    patch = gauss(ax / .022) * smooth(-.030, -.040, lz)  # soul patch
    ck = smooth(line + .012, line - .022, z) * np.clip(np.maximum(fr * np.where(z > MOUTH_Z - .085, smooth(mw * .55, mw * 1.05, ax), 1), patch), 0, 1)
    ck = ck * smooth(1.50, 1.40, a) * smooth(-.42, -.30, -v[..., 1] - .30 * (z > .12))
    chin = gauss(x / .135) * smooth(.20, .10, z)
    if style == "moustache":
        ck = ck * 0
    if style == "trimmed":  # a narrow moustache and a small beard on the point of the chin, bare between, thin along the jaw
        mo = mo * smooth(mw * 1.20, mw * .90, ax) * smooth(.044, .026, lz - .010 * smooth(.02, .05, ax)) * 1.6
        tuft = .42 * smooth(.135, .030, ax) * smooth(MOUTH_Z - .074, MOUTH_Z - .125, z + .10 * ax)
        ck = np.clip(ck * .004 * smooth(.20, .10, z) + tuft * smooth(-.10, -.20, v[..., 1]) + .12 * gauss(ax / .014) * smooth(-.034, -.044, lz), 0, 1)
    if style == "goatee":
        ck = ck * smooth(mw * 1.5, mw * 1.25, ax) * smooth(-.18, -.24, v[..., 1])
    return np.clip(mo + ck, 0, 1), mo, ck, chin


def beard(head: Head, rng, *, style="beard", length=1.0, density=1.0):
    """Facial hair on the skin: strands, and where each is rooted (for the jaw to carry it). Returns Strands and roots."""
    stub = style == "stubble"
    n = int((5200 if stub else 2500 if style == "trimmed" else 3700) * density)
    m = n * 14
    az, el = rng.uniform(-1.55, 1.55, m), np.arcsin(rng.uniform(-1, .05, m))
    v = head.surface(az, el)
    dens, mo, ck, chin = beard_zone(head, v, az, "beard" if stub else style)
    ok = np.nonzero(rng.random(m) < dens)[0][:n]
    v, az, el, mo, ck, chin = v[ok], az[ok], el[ok], mo[ok], ck[ok], chin[ok]
    e = .01
    du, dv = head.surface(az + e, el) - v, head.surface(az, el + e) - v
    nor = unit(np.cross(du, dv))
    nor = nor * np.sign((nor * (v - CENTRE)).sum(-1, keepdims=True))
    is_mo = mo > ck
    sx = np.where(np.abs(v[:, 0]) < .004, np.where(rng.random(len(v)) < .5, -1, 1), np.sign(v[:, 0]))
    ax = np.abs(v[:, 0])
    # growth: whiskers of the lip part under the nose and run out and down, cheeks run down and forward, the chin hangs
    go_mo = np.stack([sx * 1.0, -.10 * np.ones(len(v)), -.30 - 2.4 * ax], -1)
    go_ck = np.stack([-sx * (.02 + .22 * smooth(.08, .28, ax)), -.30 * smooth(.05, .3, ax), -np.ones(len(v))], -1)
    go = np.where(is_mo[:, None], go_mo, go_ck)
    jaw = smooth(.36, .10, v[:, 2])
    L = np.where(is_mo, .058 + .24 * ax, .035 + .085 * jaw + .085 * chin) * length * rng.uniform(.72, 1.12, len(v))
    layer = rng.random(len(v))
    H = np.where(is_mo, .010 + .014 * layer, (.006 + .030 * jaw + .016 * chin) * (.3 + .7 * layer)) * min(1.3, length ** .5)
    if style == "trimmed":
        L = np.where(is_mo, .022 + .07 * ax, .018 + .020 * chin) * length * rng.uniform(.7, 1.15, len(v))
        H = .002 + .005 * layer
    if stub:
        L, H = np.full(len(v), .012) * rng.uniform(.6, 1.2, len(v)), np.full(len(v), .004)
    k = 4 if stub else 7
    skull = Skull(head, face=True)
    ds = (L / (k - 1))[:, None]
    p, t = v - nor * .003, unit(nor * .75 + unit(go) * .8)
    pts = [p]
    for i in range(1, k):
        t = unit(t * .55 + unit(go) * .45)
        q = p + t * ds
        w = q - CENTRE
        r = np.linalg.norm(w, axis=1)
        d = w / r[:, None]
        R = skull(d) + H * (1 - (1 - i / (k - 1)) ** 2) * np.where(is_mo, 1, 1)
        q = CENTRE + d * np.maximum(r, R)[:, None]
        t, p = unit(q - p + 1e-9), q
        pts.append(q)
    p, own = np.stack(pts, 1), np.zeros(len(v), int)
    if not stub:
        a, b = np.nonzero(is_mo)[0], np.nonzero(~is_mo)[0]
        if len(a):
            p[a], own[a] = clump(p[a], rng, 44, .50, power=1.2, ragged=.06)
        if len(b):
            p[b], o2 = clump(p[b], rng, 170, .50, power=1.3, ragged=.08)
            own[b] = o2 + 60
            p[b] = curl(p[b], o2, rng, .0015 if style == "trimmed" else .0045 + .004 * min(length, 2), .9, start=.1, tight=.8)
        p = frizz(p, rng, .0050 * min(1.5, length))
    edge = np.clip(np.maximum(mo, ck), .4, 1)
    return Strands(p, tones(own, rng, layer), (.60 if stub else .72 if style == "trimmed" else 1.0) * edge * rng.uniform(.8, 1.25, len(p))), v


def strips(s: Strands, radius, mat=0) -> Part:
    """Strands as a three-sided mesh, for hair that has to follow shape keys. UV: u = shade, v = root to tip."""
    p = s.pts
    n, k = p.shape[:2]
    t = unit(np.gradient(p, axis=1) + 1e-9)
    ref = np.where(np.abs(t[..., 1:2]) > .9, [1.0, 0, 0], [0, 1.0, 0])
    a = unit(np.cross(t, ref))
    b = np.cross(t, a)
    q = np.linspace(0, 1, k)
    r = np.interp(q, [0, .55, 1], [1, .9, .12])[None] * radius * s.width[:, None]
    th = np.arange(3) * math.tau / 3
    v = p[:, :, None] + r[..., None, None] * (np.cos(th)[:, None] * a[:, :, None] + np.sin(th)[:, None] * b[:, :, None])
    i = np.arange(n)[:, None, None] * k * 3 + np.arange(k - 1)[None, :, None] * 3
    j, j1 = np.arange(3)[None, None], (np.arange(3)[None, None] + 1) % 3
    f = np.stack(np.broadcast_arrays(i + j, i + j1, i + 3 + j1, i + 3 + j), -1).reshape(-1, 4)
    uv = np.stack(np.broadcast_arrays(s.tone[:, None, None], q[None, :, None] * np.ones((1, 1, 3))), -1).reshape(-1, 2)
    return Part(v.reshape(-1, 3), [tuple(x) for x in f.tolist()], mat, uv)


def shade(head: Head, part: Part, *, style="short", beard_style="", recede=0.0, ears=True):
    """Paint where hair roots darken the skin into the tint's alpha (1 = bare), so no gap shows a bald head."""
    v = part.v
    az, el = angles(v - CENTRE)
    # hairline() speaks in the head's own angles; the difference is small on the scalp
    s = np.zeros(len(v))
    if style != "bald":
        s = .985 * smooth(-.02, .09 if style in ("bob", "long", "bun", "pigtails") else .035, el - hairline(az, recede) - .01)
    if beard_style:
        dens = beard_zone(head, v, az, "beard" if beard_style == "stubble" else beard_style)[0] * (v[:, 1] < .15)
        s = np.maximum(s, dens * {"stubble": .42, "trimmed": .55}.get(beard_style, .72))
    part.tint[:, 3] = 1 - s
