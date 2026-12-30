"""Geometry for stylised characters: pure numpy, no bpy. Heads are modelled at height 1 (chin at z=0), facing -Y."""

from __future__ import annotations

import math

import numpy as np


def gauss(*terms):
    return np.exp(-sum(np.square(t) for t in terms))


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def unit(v):
    v = np.asarray(v, float)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


class Part:
    """A mesh with per-face material index, UVs, tint colours and shape-key offsets."""

    def __init__(self, v, f, mat=0, uv=None, tint=None, keys=None, wrap=0.0):
        self.v = np.asarray(v, float)
        self.f = [tuple(int(i) for i in x) for x in f]
        self.mat = list(mat) if isinstance(mat, (list, tuple, np.ndarray)) else [mat] * len(self.f)
        self.uv = np.zeros((len(self.v), 2)) if uv is None else np.asarray(uv, float)
        self.tint = np.zeros((len(self.v), 4)) if tint is None else np.asarray(tint, float)
        self.keys = keys or {}
        self.wrap = np.full(len(self.v), wrap)  # where u repeats round a closed shape, so textures cross the seam cleanly

    @staticmethod
    def join(parts: list[Part]) -> Part:
        n, out = 0, Part(np.zeros((0, 3)), [])
        names = {k for p in parts for k in p.keys}
        for p in parts:
            out.f += [tuple(i + n for i in f) for f in p.f]
            out.mat += p.mat
            n += len(p.v)
        out.v = np.vstack([p.v for p in parts])
        out.uv = np.vstack([p.uv for p in parts])
        out.tint = np.vstack([p.tint for p in parts])
        out.wrap = np.concatenate([p.wrap for p in parts])
        out.keys = {k: np.vstack([p.keys.get(k, np.zeros_like(p.v)) for p in parts]) for k in sorted(names)}
        return out


def frames(pts, up=(0, -1, 0)):
    """Tangent, side and up vectors along a curve, without twisting."""
    pts = np.asarray(pts, float)
    t = unit(np.gradient(pts, axis=0))
    s = np.zeros_like(pts)
    u = np.asarray(up, float)
    for i, ti in enumerate(t):
        u = u - ti * u.dot(ti)
        if np.linalg.norm(u) < 1e-4:
            u = np.cross(ti, (1, 0, 0)) if abs(ti[0]) < .9 else np.cross(ti, (0, 1, 0))
        u = unit(u)
        s[i] = np.cross(ti, u)
    return t, s, np.cross(s, t)


def tube(pts, radii, flat=1.0, n=16, up=(0, -1, 0), caps=True, mat=0, twist=0.0) -> Part:
    """Tube through points with a radius per point; round caps. flat squashes it along `up` (number or one per point)."""
    pts, radii = np.asarray(pts, float), np.broadcast_to(np.asarray(radii, float), (len(pts),)).copy()
    flat = np.broadcast_to(np.asarray(flat, float), (len(pts),)).copy()
    if caps:
        t = unit(np.gradient(pts, axis=0))
        k = np.array([math.pi / 2 * a / 4 for a in range(1, 5)])
        a = np.stack([pts[0] - t[0] * radii[0] * flat[0] * math.sin(x) for x in k[::-1]])
        b = np.stack([pts[-1] + t[-1] * radii[-1] * flat[-1] * math.sin(x) for x in k])
        c = np.maximum(np.cos(k), .02)
        pts = np.vstack([a, pts, b])
        radii = np.concatenate([radii[0] * c[::-1], radii, radii[-1] * c])
        flat = np.concatenate([[flat[0]] * 4, flat, [flat[-1]] * 4])
    _, s, u = frames(pts, up)
    th = np.linspace(0, math.tau, n, endpoint=False)
    tw = np.linspace(0, twist, len(pts))[:, None]
    ca, sa = np.cos(th[None] + tw), np.sin(th[None] + tw)
    v = pts[:, None] + radii[:, None, None] * (ca[..., None] * s[:, None] + (sa * flat[:, None])[..., None] * u[:, None])
    uv = np.stack(np.broadcast_arrays(th[None] / math.tau, np.linspace(0, 1, len(pts))[:, None]), -1)
    return grid(v, uv, closed=True, caps=True, mat=mat)


def grid(v, uv=None, closed=False, caps=False, mat=0) -> Part:
    """Quads over a rows x columns array of points."""
    r, c = v.shape[:2]
    f = []
    for i in range(r - 1):
        for j in range(c if closed else c - 1):
            k = (j + 1) % c
            f.append((i * c + j, i * c + k, (i + 1) * c + k, (i + 1) * c + j))
    if caps:
        f += [tuple(range(c))[::-1], tuple(range((r - 1) * c, r * c))]
    if uv is None:
        uv = np.stack(np.meshgrid(np.linspace(0, 1, c), np.linspace(0, 1, r)), -1)
    return Part(v.reshape(-1, 3), f, mat, np.asarray(uv).reshape(-1, 2))


def ball(center, size, n=24, m=16, mat=0) -> Part:
    el = np.linspace(-math.pi / 2 + .03, math.pi / 2 - .03, m)[:, None]
    az = np.linspace(0, math.tau, n, endpoint=False)[None]
    d = np.stack(np.broadcast_arrays(np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)), -1)
    return grid(np.asarray(center) + d * np.asarray(size), closed=True, caps=True, mat=mat)


# ---- the head

DEFAULT_FACE = {
    "width": .41, "depth": .45, "jaw": .30, "cheeks": 1.0, "chin": 1.0, "nose": 1.0, "nose_width": 1.0, "mouth_width": .105,
    "lips": 1.0, "round": .35, "eye_size": .118, "eye_spacing": .170, "eye_height": .455, "eye_open": 1.0, "ears": 1.0, "brow": 1.0,
    "wrinkles": 0.0,
}
MOUTH_Z, NOSE_Z = .20, .325


class Head:
    def __init__(self, **face):
        self.p = {**DEFAULT_FACE, **face}

    def half(self, z, ce):
        """Half width at height z. `round` fills the jaw out, so the face ends in a soft curve and not in a point."""
        p, t = self.p, np.clip((.5 - z) / .5, 0, 1)
        full = np.maximum(ce, 1e-6) ** (1 - .42 * p["round"] * smooth(0, .75, t))
        return p["width"] * full * (1 - p["jaw"] * t ** 1.5) * (1 + (.10 - .02 * p["round"]) * gauss((z - .30) / .16))

    def base(self, az, el):
        p = self.p
        ce = np.cos(el)
        x, y, z = np.sin(az), -np.cos(az) * ce, np.sin(el)
        Z = .5 + .5 * z
        t = np.clip((.5 - Z) / .5, 0, 1)
        X = x * self.half(Z, ce)
        y = np.where(y < 0, -np.cos(az) * np.maximum(ce, 1e-6) ** (1 - .22 * p["round"] * smooth(0, .8, t)), y)
        Y = np.where(y < 0, y * p["depth"] * (1 - .10 * t ** 2), y * p["depth"] * 1.08 * (1 - .28 * t ** 1.2))
        Z = Z + .22 * smooth(-.25, .9, y) * smooth(.45, 0, Z)
        return np.stack(np.broadcast_arrays(X, Y, Z), -1)

    def surface(self, az, el):
        """Point on the face for an azimuth (0 = front, + = character's left) and elevation."""
        p, v = self.p, self.base(az, el)
        x, z, front = v[..., 0], v[..., 2], smooth(.05, -.55, v[..., 1] / p["depth"])
        ax, ex, ez = abs(x), p["eye_spacing"], p["eye_height"]
        d = np.zeros_like(x)
        rnd = p["round"]
        d -= .036 * gauss((ax - ex) / .105, (z - ez) / .085)  # sockets
        d += .010 * rnd * gauss((ax - ex) / .10, (z - ez + .135) / .030)  # the soft pad under the eye
        d += .016 * p["brow"] * gauss((ax - ex * .95) / .13, (z - ez - .145) / .045)
        d += .012 * gauss(x / .2, (z - .78) / .16)
        w, nl = .040 * p["nose_width"], p["nose"]
        d += .062 * nl * gauss(x / (w * 1.08)) * np.where(z > NOSE_Z, gauss((z - NOSE_Z) / .052), gauss((z - NOSE_Z) / .030))
        d += .026 * nl * gauss(x / (w * 1.25), (z - NOSE_Z - .004) / .034)  # round tip
        d -= .016 * nl * gauss((ax - w * .62) / .012, (z - NOSE_Z + .030) / .010)  # nostrils
        d += .020 * nl * gauss(x / (w * 1.0)) * smooth(ez + .07, ez - .06, z) * smooth(NOSE_Z - .03, NOSE_Z, z)
        d += .026 * nl * gauss((ax - w * 1.05) / .020, (z - NOSE_Z + .010) / .022)
        d += .022 * gauss(x / .15, (z - MOUTH_Z) / .10)  # muzzle
        d -= .007 * gauss(x / .012, (z - (NOSE_Z + MOUTH_Z) / 2 - .012) / .030)  # philtrum
        d += .034 * p["chin"] * gauss(x / .085, (z - .075) / .050)
        d -= .008 * rnd * gauss((ax - .150) / .035, (z - .215) / .055)  # where the cheek folds beside the mouth
        mw, lz = p["mouth_width"], z - self.mouth_line(x)
        along = np.sqrt(np.clip(1 - (x / (mw * 1.06)) ** 2, 0, 1))
        cupid = 1 - .25 * gauss(x / .016) + .12 * gauss((ax - .026) / .02)
        full = along ** (1 + 1.4 * rnd)  # young lips are fullest in the middle
        d += .017 * p["lips"] * full * cupid * gauss((lz - .017) / .0145)
        d += .022 * p["lips"] * full * gauss((lz + .020) / .017)
        d -= .010 * along * gauss((lz + .050) / .018)
        d -= .010 * gauss((ax - mw * 1.08) / .018, lz / .022)  # corners tuck in
        if p["wrinkles"]:
            fold = ax - (.075 + (NOSE_Z + .02 - z) * .55)
            d -= .012 * p["wrinkles"] * gauss(fold / .011) * smooth(.14, .20, z) * smooth(.36, .31, z)
            d -= .006 * p["wrinkles"] * smooth(-.2, 1, np.sin((z - .66) * 150)) * gauss(x / .17, (z - .74) / .07)
        out = unit(v - (0, 0, .5))
        r = v.copy()
        r[..., 1] -= d * front
        fat = .030 * gauss((ax - .235) / .10, (z - .285) / .085) + .026 * rnd * gauss((ax - .25) / .11, (z - .215) / .085)
        r += out * (p["cheeks"] * fat * front)[..., None]
        return r

    def mouth_line(self, x):
        mw = self.p["mouth_width"]
        return MOUTH_Z + .012 * np.clip((x / mw) ** 2, 0, 1.6)

    def at(self, x, z):
        """Front surface point at a given x, z (arrays allowed)."""
        x, z = np.asarray(x, float), np.asarray(z, float)
        el = np.arcsin(np.clip((z - .5) / .5, -1, 1))
        k = self.half(z, np.cos(el))
        return self.surface(np.arcsin(np.clip(x / k, -1, 1)), el)

    # expression offsets for points on or near the face; side: +1 above the lip line, -1 below
    def keys(self, v, side):
        p = self.p
        x, y, z = v[:, 0], v[:, 1], v[:, 2]
        ax, sx, mw = abs(x), np.sign(x), p["mouth_width"]
        front = smooth(.12, -.12, y)
        dz = z - self.mouth_line(x)
        inside = np.sqrt(np.clip(1 - (x / mw) ** 2, 0, 1))
        beyond = np.clip(ax - mw, 0, None)
        k = {}
        # jaw: hinge near the ears; the slit opens to an ellipse
        far = np.where(side < 0, 1.0, 0.0)
        slit = .5 - .5 * side * inside
        blend = gauss(dz / (.042 + .9 * beyond))
        wj = (far + (slit - far) * blend) * smooth(.30, -.06, y) * np.where(side > 0, gauss(np.clip(dz, 0, None) / .06), 1)
        a = math.radians(19)
        hy, hz = .02, .36
        ry, rz = y - hy, z - hz
        k["jaw_open"] = np.stack([np.zeros_like(x) - x * .05 * wj, (ry * math.cos(a) - rz * math.sin(a) - ry) * wj,
                                  (ry * math.sin(a) + rz * math.cos(a) - rz) * wj], -1)
        lip = gauss(dz / .05, beyond / .05) * front

        def zero():
            return np.zeros_like(v)

        for s, sg in (("L", 1), ("R", -1)):
            half = smooth(-.035, .035, x * sg)
            c = gauss((ax - mw) / .070, dz / .062) * front * half
            cheek = gauss((ax - .20) / .085, (z - .31) / .06) * front * half
            d = zero()
            d[:, 0] = sg * (.036 * c + .012 * cheek)
            d[:, 1] = .016 * c - .020 * cheek
            d[:, 2] = .042 * c + .020 * cheek
            k[f"smile.{s}"] = d
            d = zero()
            d[:, 2] = -.036 * c
            d[:, 0] = sg * .006 * c
            k[f"frown.{s}"] = d
        d = zero()  # "ee": corners back, lips part
        c = gauss((ax - mw) / .07, dz / .055) * front
        d[:, 0], d[:, 1] = sx * .030 * c, .012 * c
        d[:, 2] = side * .013 * inside * gauss(dz / .035) * front
        k["wide"] = d
        d = zero()  # "oo": corners in, lips forward
        r = gauss(ax / (mw * 1.5), dz / .06) * front
        d[:, 0], d[:, 1] = -x * .48 * r, -.042 * r
        d[:, 2] = side * .012 * r * gauss(x / (mw * .55)) * gauss(dz / .03)
        k["round"] = d
        d = zero()  # m, b, p: lips pressed and rolled in
        d[:, 1] = .016 * inside * gauss(dz / .022) * front
        d[:, 2] = -side * .007 * inside * gauss((abs(dz) - .018) / .02) * front
        k["press"] = d
        d = zero()  # f, v: lower lip under the upper teeth
        low = (side < 0) * inside * gauss(dz / .030) * front
        d[:, 1], d[:, 2] = .020 * low, .010 * low
        up = (side > 0) * inside * gauss(dz / .035) * front
        d[:, 2] += .012 * up
        k["f_lip"] = d
        d = zero()
        d[:, 2] = .024 * up
        d[:, 2] += .010 * gauss((ax - .06) / .04, (z - NOSE_Z) / .035) * front
        k["upper_up"] = d
        d = zero()
        puff = gauss((ax - .19) / .08, (z - .23) / .08) * front
        d[:, 0], d[:, 1] = sx * .035 * puff, -.020 * puff
        k["puff"] = d
        d = zero()  # lips parted, a relaxed or breathing mouth
        d[:, 2] = -.012 * lip * inside * (side < 0) * gauss(dz / .03)
        k["part"] = d
        for s, sg in (("L", 1), ("R", -1)):
            half = smooth(-.02, .05, x * sg)
            b = gauss((ax - p["eye_spacing"]) / .12, (z - p["eye_height"] - .15) / .07) * front * half
            d = zero()
            d[:, 2] = .030 * b
            k[f"brow_up.{s}"] = d
        inner = gauss((ax - .07) / .06, (z - p["eye_height"] - .14) / .06) * front
        d = zero()
        d[:, 2], d[:, 0], d[:, 1] = -.022 * inner, -sx * .012 * inner, -.006 * inner
        k["brow_angry"] = d
        d = zero()
        d[:, 2], d[:, 0] = .024 * inner, -sx * .008 * inner
        k["brow_sad"] = d
        return k

    def mesh(self) -> Part:
        """Face skin with a real mouth opening and cavity. Materials: 0 skin, 1 mouth."""
        p = self.p

        def warp(lo, hi, n, bumps):
            t = np.linspace(lo, hi, 4000)
            w = 1 + sum(a * gauss((t - c) / s) for a, c, s in bumps)
            cw = np.cumsum(w)
            return np.interp(np.linspace(cw[0], cw[-1], n), cw, t)

        em = math.asin((MOUTH_Z - .5) / .5)
        el = warp(-math.pi / 2 + .04, math.pi / 2 - .04, 150, [(3.2, em, .10), (1.2, math.asin((NOSE_Z - .5) / .5), .12)])
        im = int(np.argmin(abs(el - em)))
        el[im] = em
        half = warp(0, math.pi, 97, [(2.4, 0, .34)])
        az = np.concatenate([-half[::-1][:-1], half])[:-1]  # -pi..pi, front in the middle
        nr, nc = len(el), len(az)
        A, E = np.meshgrid(az, el)
        base = self.base(A, E)
        # bend the rows near the mouth onto the lip line
        pull = gauss((base[..., 2] - MOUTH_Z) / .05) * smooth(.4, -.2, base[..., 1])
        E = np.arcsin(np.clip(np.sin(E) + 2 * (self.mouth_line(base[..., 0]) - MOUTH_Z) * pull, -1, 1))
        V = self.surface(A, E)
        mid = nc // 2
        jr = int(np.argmin(abs(V[im, mid:mid + nc // 4, 0] - p["mouth_width"])))
        j0, j1 = mid - jr, mid + jr
        v = V.reshape(-1, 3)
        uv = np.stack([A / math.tau + .5, E / math.pi + .5], -1).reshape(-1, 2)
        side = np.where(np.repeat(np.arange(nr), nc) >= im, 1.0, -1.0)
        # the lower lip gets its own copy of the slit row (corners shared)
        cols = np.arange(j0 + 1, j1)
        low0 = len(v)
        v = np.vstack([v, V[im, cols]])
        uv = np.vstack([uv, uv.reshape(nr, nc, 2)[im, cols]])
        side = np.concatenate([side, -np.ones(len(cols))])
        lowmap = {int(im * nc + c): low0 + i for i, c in enumerate(cols)}
        f, mats = [], []
        for i in range(nr - 1):
            for j in range(nc):
                k = (j + 1) % nc
                q = [i * nc + j, i * nc + k, (i + 1) * nc + k, (i + 1) * nc + j]
                if i == im - 1:
                    q = [lowmap.get(x, x) for x in q]
                f.append(tuple(q))
                mats.append(0)
        f += [tuple(range(nc))[::-1], tuple(range((nr - 1) * nc, nr * nc))]
        mats += [0, 0]
        keys = self.keys(v, side)
        lz = v[:, 2] - self.mouth_line(v[:, 0])
        # cavity: loops continuing in from both lips
        upper = [im * nc + c for c in range(j0, j1 + 1)]
        lower = [lowmap.get(x, x) for x in upper]
        loop = upper + lower[-2:0:-1]
        n = len(loop)
        prev, extra, ek = loop, [], {k: [] for k in keys}
        euv = []
        sgn = np.array([1.0] * len(upper) + [-1.0] * (n - len(upper)))
        along = np.sqrt(np.clip(1 - (v[loop][:, 0] / p["mouth_width"]) ** 2, 0, 1))
        for step, (dy, dzz, keep) in enumerate([(.010, .003, 1), (.024, .010, .95), (.07, .022, .8), (.16, .012, .55)]):
            pts = v[loop].copy()
            pts[:, 1] += dy
            pts[:, 2] += sgn * along * (dzz if step else 0)
            pts[:, 0] *= 1 - .12 * step * .5
            start = len(v) + sum(len(e) for e in extra)
            extra.append(pts)
            euv.append(uv[loop])
            for kn, kd in keys.items():
                ek[kn].append(kd[loop] * keep)
            cur = list(range(start, start + n))
            for a in range(n):
                b = (a + 1) % n
                f.append((prev[a], prev[b], cur[b], cur[a]))
                mats.append(0 if step < 1 else 1)
            prev = cur
        nu = len(upper)
        for a in range(nu - 1):  # close the back
            ua, ub = prev[a], prev[a + 1]
            la = prev[0] if a == 0 else prev[n - a]
            lb = prev[nu - 1] if a + 1 == nu - 1 else prev[n - a - 1]
            q = [ua, ub, lb, la]
            q = [x for i, x in enumerate(q) if x not in q[:i]]
            f.append(tuple(q))
            mats.append(1)
        nskin = len(v)
        v = np.vstack([v, *extra])
        keys = {k: np.vstack([keys[k], *ek[k]]) for k in keys}
        uv = np.vstack([uv, *euv])
        # tint: r = blush, g = lips
        x, z = v[:, 0], v[:, 2]
        front = smooth(0, -.2, v[:, 1])
        blush = .85 * gauss((abs(x) - .235) / .075, (z - .295) / .060) + .55 * gauss(x / .05, (z - NOSE_Z) / .035)
        lips = np.zeros(len(v))
        al = np.sqrt(np.clip(1 - (x[:nskin] / (p["mouth_width"] * 1.03)) ** 2, 0, 1))
        al = al ** (1 + .9 * p["round"])
        top = .036 * al * (1 - .25 * gauss(x[:nskin] / .014))
        lips[:nskin] = np.where(lz >= 0, smooth(top + .004, top - .006, lz), smooth(-.041 * al - .004, -.041 * al + .006, lz))
        lips[:nskin] *= smooth(0, .25, al)
        lips[nskin:nskin + n] = 1
        w = .040 * p["nose_width"]
        dark = .75 * gauss((abs(x) - w * .62) / .011, (z - NOSE_Z + .030) / .008) + .16 * gauss((abs(x) - p["eye_spacing"]) / .13, (z - p["eye_height"]) / .09)
        dark += .18 * gauss(x / .07, (z - MOUTH_Z + .062) / .012)
        dark[nskin:] = 0
        tint = np.stack([blush * front, lips * front, dark * front, np.ones(len(v))], -1)
        return Part(v, f, mats, uv, tint, keys)

    def eye_center(self, s: int):
        p = self.p
        c = self.at(s * p["eye_spacing"], p["eye_height"])
        return c + np.array([0, p["eye_size"] * .66, 0])

    def lids(self, s: int) -> list[Part]:
        """Upper and lower lid shells plus lashes. Materials: 0 skin, 3 lashes.

        Shape keys move in straight lines, which would cut through the eyeball half way, so `_arc` pushes the lids out mid-blink.
        """
        p = self.p
        c, r = self.eye_center(s), p["eye_size"]
        n, m = 30, 12
        u = np.linspace(-1, 1, n)
        az = u * math.radians(82)
        arc = np.sqrt(np.clip(1 - np.abs(u) ** 2.3, 0, 1))
        cant = math.radians(5) * u * s
        meet = math.radians(-13) + cant + math.radians(-6) * arc
        up_open = math.radians(1) + cant + math.radians(33 * p["eye_open"]) * arc
        lo_open = math.radians(-3) + cant - math.radians(36 * p["eye_open"]) * arc

        def dome(e):  # the lid bulges over the cornea, wherever it looks
            return .055 * np.exp(-(az / .62) ** 2 - (e / .62) ** 2)

        def shell(edge, far, rr, thick):
            rest = up_open if far > 0 else lo_open  # the lid sinks into the face only behind where it rests open; in front of the eye it must stay outside
            rows = []
            for k in range(m):
                t = k / (m - 1)
                e = edge + (far - edge) * t
                rad = (rr * (1 + dome(e) + thick * math.exp(-((t - .06) / .13) ** 2)) * (1 - .24 * smooth(.10, .55, (e - rest) / (far - rest))))[:, None]
                if k == 0:
                    rad = r * .985
                rows.append(c + rad * np.stack([np.sin(az) * np.cos(e), -np.cos(az) * np.cos(e), np.sin(e)], -1))
            return np.stack(rows)

        out = []
        top, bot = math.radians(100), math.radians(-100)
        R = r * 1.035
        for edge, shut, far, name in ((up_open, meet - math.radians(3), top, "up"), (lo_open, meet + math.radians(6), bot, "lo")):
            b = shell(edge, far, R, .045)
            part = grid(b)
            sq = edge + (shut - edge) * (.30 if name == "up" else .55)
            wide = edge + math.radians(14 if name == "up" else -5) * arc
            lash = []
            part.keys = {f"blink.{'L' if s > 0 else 'R'}": (shell(shut, far, R, .045) - b).reshape(-1, 3),
                         f"squint.{'L' if s > 0 else 'R'}": (shell(sq, far, R, .045) - b).reshape(-1, 3),
                         "eyes_wide": (shell(wide, far, R, .045) - b).reshape(-1, 3),
                         f"_arc.{'L' if s > 0 else 'R'}": (shell((edge + shut) / 2, far, R, .045) - (b + shell(shut, far, R, .045)) / 2).reshape(-1, 3)}
            t = np.repeat(np.linspace(0, 1, m), n)
            part.tint = np.stack([.25 * smooth(.5, 0, t), .0 * t, .35 * smooth(.35, .1, t), np.ones(len(t))], -1)
            if name == "lo":
                part.f = [f[::-1] for f in part.f]
            out.append(part)

            def line(e, rr=R * 1.012, lift=name == "up", k0=arc):
                d = np.stack([np.sin(az) * np.cos(e), -np.cos(az) * np.cos(e), np.sin(e)], -1)
                w = (.0058 if lift else .0030) * (.35 + .65 * k0) * (r / .112)
                flick = np.clip(u * s - .55, 0, 1)[:, None] * np.array([s * .030, 0, .026]) if lift else 0
                return tube(c + d * (rr * (1 + dome(e)))[:, None] + flick, w, n=6, caps=False, mat=3)

            if name == "up" or p.get("lower_lash"):
                lash = line(edge)
                lash.keys = {f"blink.{'L' if s > 0 else 'R'}": line(shut).v - lash.v,
                             f"squint.{'L' if s > 0 else 'R'}": line(sq).v - lash.v, "eyes_wide": line(wide).v - lash.v,
                             f"_arc.{'L' if s > 0 else 'R'}": line((edge + shut) / 2).v - (lash.v + line(shut).v) / 2}
                out.append(lash)
            if name == "up":  # single lashes, curling up and out
                pick, lr = np.linspace(4, n - 2, 17).astype(int), np.random.default_rng(3)
                jit = lr.uniform(-.12, .12, len(pick))

                def hairs(e, droop=0.0, pick=pick, jit=jit):
                    ps = []
                    for i, jx in zip(pick, jit):
                        d = np.array([math.sin(az[i]) * math.cos(e[i]), -math.cos(az[i]) * math.cos(e[i]), math.sin(e[i])])
                        o = u[i] * s
                        ln = r * (.16 + .16 * np.clip(o + .3, 0, 1)) * (1 + jx)
                        side = np.array([(u[i] * .75 + jx * .5), 0, 0])
                        q = np.linspace(0, 1, 5)[:, None]
                        out_ = unit(d * (1, 1, .3) + side)
                        ps.append(tube(c + d * R * (1.010 + dome(e)[i]) + out_ * ln * q + np.array([0, 0, 1]) * ln * (.75 * q ** 2 - droop * q), np.array([.0026, .0024, .0018, .0011, .0004]) * r / .112, n=4, caps=False, mat=3))
                    return Part.join(ps)
                h_ = hairs(edge)
                sd_ = "L" if s > 0 else "R"
                h_.keys = {f"blink.{sd_}": hairs(shut, .9).v - h_.v, f"squint.{sd_}": hairs(sq, .3).v - h_.v, "eyes_wide": hairs(wide, -.1).v - h_.v,
                           f"_arc.{sd_}": hairs((edge + shut) / 2, .45).v - (h_.v + hairs(shut, .9).v) / 2}
                out.append(h_)
        for part in out:  # a closing lid lets go of squint and wide eyes; added together they would overshoot into the eyeball
            side = "L" if s > 0 else "R"
            part.keys |= {f"_unsquint.{side}": -part.keys[f"squint.{side}"], f"_unwide.{side}": -part.keys["eyes_wide"]}
        return out

    def brow(self, s: int, thick=1.0) -> Part:
        """Eyebrow of single hairs that fan upwards near the nose and lie flat towards the temple."""
        p, rng = self.p, np.random.default_rng(5)
        parts = []
        side = "L" if s > 0 else "R"
        for i in range(210):
            u = (i + rng.uniform(-.5, .5)) / 210
            w = .019 * thick * math.sin(min(1, max(0, .20 + u * .80)) * math.pi) ** .7
            x = p["eye_spacing"] - .095 + .20 * u
            z = p["eye_height"] + .148 + .032 * math.sin(u * 2.3) - .022 * u ** 2 + rng.uniform(-.9, .6) * w
            a = math.radians(np.interp(u, [0, .25, 1], [74, 34, -14]) + rng.normal(0, 9))
            ln = np.interp(u, [0, .5, 1], [.030, .036, .024]) * rng.uniform(.8, 1.15) * (.6 + .4 * thick)
            q = np.linspace(0, 1, 4)
            pts = self.at(s * (x + math.cos(a) * ln * q), z + math.sin(a) * ln * q - .004 * q ** 2) + np.stack([0 * q, -.002 - .006 * np.sin(q * 2.2), 0 * q], -1)
            t = tube(pts, np.array([.0021, .0021, .0015, .0004]) * (.7 + .3 * thick), n=4, caps=False, mat=3)
            k = self.keys(pts[:1], np.ones(1))
            t.keys = {n: np.repeat(k[n] * 1.25, len(t.v), 0) for n in (f"brow_up.{side}", "brow_angry", "brow_sad")}
            parts.append(t)
        return Part.join(parts)

    def teeth(self) -> list[Part]:
        """Upper and lower rows and a tongue. Materials: 4 teeth, 5 tongue."""
        mw = self.p["mouth_width"]
        u = np.linspace(-1, 1, 25)
        x = u * mw * .92
        y = self.at(0, MOUTH_Z)[1] + .030 + .10 * u ** 2
        out = []
        for z, h, low in ((MOUTH_Z + .010, .013, False), (MOUTH_Z - .020, .011, True)):
            pts = np.stack([x, y + (.007 if low else 0), np.full_like(x, z)], -1)
            t = tube(pts, h, flat=.45, n=10, up=(0, -1, 0), mat=4)
            groove = 1 - .10 * (abs(np.sin(np.clip(t.v[:, 0] / mw, -1, 1) * 11)) < .22)
            t.v[:, 1] = t.v[:, 1] * groove + (1 - groove) * (t.v[:, 1] + .01)
            if low:
                t.keys = {"jaw_open": self._jaw(t.v)}
            out.append(t)
        yt = self.at(0, MOUTH_Z)[1]
        pts = np.array([[0, yt + .20, MOUTH_Z - .035], [0, yt + .12, MOUTH_Z - .024], [0, yt + .060, MOUTH_Z - .030]])
        t = tube(pts, [.05, .052, .038], flat=.38, n=14, up=(0, 0, 1), mat=5)
        lift = smooth(yt + .17, yt + .05, t.v[:, 1])[:, None]
        t.keys = {"jaw_open": self._jaw(t.v) * .9, "tongue_up": lift * np.array([0, -.022, .030])}
        out.append(t)
        return out

    @staticmethod
    def _jaw(v):
        a, hy, hz = math.radians(19), .02, .36
        ry, rz = v[:, 1] - hy, v[:, 2] - hz
        return np.stack([np.zeros(len(v)), ry * math.cos(a) - rz * math.sin(a) - ry,
                         ry * math.sin(a) + rz * math.cos(a) - rz], -1)

    def ear(self, s: int) -> Part:
        k = self.p["ears"]
        n, m = 26, 14
        th = np.linspace(0, math.tau, n, endpoint=False)
        rows = []
        for i in range(m):
            t = i / (m - 1)
            rad = np.sin(t * math.pi) ** .6 if i not in (0, m - 1) else .02
            shape = 1 + .16 * np.sin(th) - .06 * np.cos(2 * th)
            depth = -math.cos(t * math.pi) * .022
            dish = .020 * (t > .5) * (1 - rad) ** .7 + .009 * (t > .5) * gauss((rad - .62) / .16)
            rows.append(np.stack([np.full(n, depth - dish), np.cos(th) * .052 * rad * shape, np.sin(th) * .078 * rad * shape], -1))
        v = np.stack(rows) * k
        a = math.radians(24)  # flare out from the head
        x, y = v[..., 0].copy(), v[..., 1].copy()
        v[..., 0], v[..., 1] = x * math.cos(a) + y * math.sin(a), -x * math.sin(a) + y * math.cos(a)
        v[..., 0] *= s
        side = self.surface(np.array(s * 1.62), np.array(math.asin((.42 - .5) / .5)))
        v = v + side + (s * .008, 0, 0)
        part = grid(v, closed=True, caps=True)
        if s < 0:
            part.f = [f[::-1] for f in part.f]
        part.tint = np.tile([.45, 0, 0, 1], (len(part.v), 1))
        return part


# ---- hair

def hairline(az):
    """Lowest elevation the scalp hair reaches at an azimuth (0 = front)."""
    a = abs(az)
    return np.interp(a, [0, .55, 1.0, 1.35, 1.75, 2.2, math.pi], [.86, .80, .55, .10, -.12, -.42, -.55])


def on_scalp(head: Head, d, off):
    """Point `off` above the scalp in direction d (from the head's centre)."""
    d = unit(d)
    az, el = np.arctan2(d[..., 0], -d[..., 1]), np.arcsin(np.clip(d[..., 2], -1, 1))
    b = head.base(az, el)
    return b + unit(b - (0, 0, .5)) * np.asarray(off)[..., None]


def resample(p, n):
    """Even points along many polylines at once: (count, any, 3) -> (count, n, 3)."""
    d = np.concatenate([np.zeros((len(p), 1)), np.cumsum(np.linalg.norm(np.diff(p, axis=1), axis=2), 1)], 1)
    d /= np.maximum(d[:, -1:], 1e-9)
    q = np.linspace(0, 1, n)
    return np.stack([np.stack([np.interp(q, d[i], p[i, :, k]) for k in range(3)], -1) for i in range(len(p))])


STRAND = 12


def fuzz(pts, radii, rng, n, up=(0, 0, 1), flat=.6, frizz=.10):
    """Single hairs that follow one lock: they fill it, meet towards the tip and never lie quite parallel."""
    pts = resample(np.asarray(pts, float)[None], STRAND)[0]
    rad = np.interp(np.linspace(0, 1, STRAND), np.linspace(0, 1, len(radii)), radii)
    _, s, u = frames(pts, up)
    a, r = rng.uniform(0, math.tau, n), np.sqrt(rng.uniform(.25, 1.25, n))
    q = np.linspace(0, 1, STRAND)
    twist = a[:, None] + rng.normal(0, .5, n)[:, None] * q
    wob = 1 + frizz * np.sin(q * rng.uniform(3, 9, n)[:, None] + a[:, None]) * q
    k = r[:, None] * rad * wob
    out = pts + (np.cos(twist) * k)[..., None] * s + (np.sin(twist) * k * flat)[..., None] * u
    cut = rng.uniform(.80, 1.0, n)
    return resample_to(out, cut)


def resample_to(p, end):
    """Shorten each strand to a share of its length."""
    q = np.linspace(0, 1, p.shape[1])
    return np.stack([np.stack([np.interp(q * e, q, x[:, k]) for k in range(3)], -1) for x, e in zip(p, end)])


def combed(head: Head, tie, sg, rng, vol, n):
    """Hairs brushed from a centre parting and the hairline to where they are tied."""
    az = sg * rng.uniform(.0, math.pi, n * 2)
    el = np.arcsin(rng.uniform(-.55, 1, n * 2))
    ok = el > hairline(az) - rng.exponential(.012, n * 2)
    az, el = az[ok][:n], el[ok][:n]
    a = np.stack([np.sin(az) * np.cos(el), -np.cos(az) * np.cos(el), np.sin(el)], -1)
    edge = np.clip((el - hairline(az)) / .22, 0, 1)
    b = np.asarray(tie, float)
    w = np.arccos(np.clip(a @ b, -1, 1))[:, None]
    q = np.linspace(0, 1, STRAND)[None]
    d = (np.sin((1 - q) * w) / np.sin(w))[..., None] * a[:, None] + (np.sin(q * w) / np.sin(w))[..., None] * b
    d = d + (.030 * np.sin(q * math.pi) * rng.normal(0, 1, len(a))[:, None])[..., None] * np.cross(a, b)[:, None]
    part = np.clip(abs(a[:, 0]) / .07, .55, 1)
    lay = rng.uniform(.80, 1.16, len(a))
    off = vol * lay[:, None] * (np.minimum(edge, part)[:, None] * (1 - q) ** 3 + 1 - (1 - q) ** 3) * (1 - .25 * q) + .004
    return on_scalp(head, d, off)


def hair(head: Head, style: str, rng, length=1.0, volume=1.0, mat=2, strands: list | None = None) -> list[Part]:
    """Hair as solid locks. Give a list as `strands` to also get single hairs over them: [(points, group)], group "" or L / R for a tied tail."""
    if style == "bald":
        return []
    fine = np.random.default_rng(77)
    vol = {"short": .052, "bob": .062, "long": .055, "bun": .038, "pigtails": .045, "curly": .05}[style] * volume
    # cap
    n, m = 140, 44
    az = np.linspace(-math.pi, math.pi, n, endpoint=False)
    low = hairline(az)
    if style in ("short", "curly"):
        low = np.maximum(low, np.interp(abs(az), [0, 1.35, 1.75, math.pi], [-9, .12, -.02, -.38]))
    t = np.linspace(0, 1, m)[:, None]
    el = low + (math.pi / 2 - .02 - low) * t
    A = np.broadcast_to(az, el.shape)
    d = np.stack([np.sin(A) * np.cos(el), -np.cos(A) * np.cos(el), np.sin(el)], -1)
    ripple = .006 * np.sin(A * 38 + 3 * np.sin(A * 5) + el * 2) * np.cos(el)
    off = vol * smooth(-.02, .22, t) + ripple - .006 * (t < .01)
    if strands is not None:
        off = off * .74
    parts = [grid(on_scalp(head, d, off), closed=True, caps=True, mat=mat if strands is None else 3)]
    if style == "curly":
        for _ in range(int(1000 * length)):
            a, e = rng.uniform(-math.pi, math.pi), math.asin(rng.uniform(-.35, 1))
            if e < max(hairline(a) - .03, np.interp(abs(a), [0, 1.3, 1.75, math.pi], [.70, .15, .02, -.40])):
                continue
            q = on_scalp(head, np.array([math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)]),
                         np.array(vol * rng.uniform(1.0, 2.4)))
            k = np.linspace(0, math.tau * rng.uniform(1.0, 1.7), 13)
            ax1, ax2 = unit(rng.normal(size=3)), unit(rng.normal(size=3))
            r = .034 * rng.uniform(.7, 1.25)
            pts = q + r * (np.cos(k)[:, None] * ax1 + np.sin(k)[:, None] * ax2) + np.cross(ax1, ax2) * (k[:, None] * .006)
            if strands is not None:
                strands.append((fuzz(pts, np.full(13, .023), fine, 14, frizz=.3), ""))
            parts.append(tube(pts, .021 * np.sin(np.linspace(.35, 2.8, 13)), n=6, mat=mat))
        return parts

    crown = unit(np.array([.10, .30, 1.0]))
    part_x = .13  # side parting

    def lock(a0, e0, a1, e1, drop, w, lift=1.0, curl=0.0, seg=15, tip=.18, wave=0.0, bend=0.0):
        """One clump: along the scalp from (a0, e0) to (a1, e1), then hanging `drop` below that."""
        s = np.linspace(0, 1, seg)
        ns = max(4, int(seg * (1 if drop <= 0 else .55)))
        k = np.linspace(0, 1, ns)
        A, E = a0 + (a1 - a0) * k ** 1.15, e0 + (e1 - e0) * k
        d = np.stack([np.sin(A) * np.cos(E), -np.cos(A) * np.cos(E), np.sin(E)], -1)
        o = vol * lift * (.55 + .75 * np.sin(np.clip(k * 1.1, 0, 1) * math.pi * .62))
        pts = on_scalp(head, d, o)
        if drop > 0:
            h = np.linspace(0, 1, seg - ns + 1)[1:, None]
            out = unit(pts[-1] * (1, 1, 0))
            p = pts[-1] + h * np.array([0, 0, -drop]) + out * (.020 * np.sin(h * math.pi) - bend * h ** 2)
            pts = np.vstack([pts, p])
        if wave:
            sidev = np.cross(unit(pts[-1] * (1, 1, 0)), (0, 0, 1))
            pts = pts + np.sin(s * 7 + a0 * 3)[:, None] * sidev * wave * s[:, None]
        if curl:
            pts = pts + (s[:, None] ** 3) * unit(pts[-1] - (0, 0, .4)) * curl
        prof = np.interp(s, [0, .18, .6, 1], [.45, 1, .9, tip])
        up = unit(pts[len(pts) // 2] - (0, 0, .5))
        if strands is None:
            parts.append(tube(pts, w * prof, flat=.42, n=8, up=up, mat=mat))
        else:
            parts.append(tube(pts, w * prof * .72, flat=.36, n=6, up=up, mat=mat))
            strands.append((fuzz(pts, w * prof * 1.12, fine, max(8, int(900 * w)), up, .5), ""))

    j = rng.uniform
    if style == "short":
        ca, ce = math.atan2(crown[0], -crown[1]), math.asin(crown[2])
        for i in range(95):
            a = -math.pi + math.tau * (i + j(-.3, .3)) / 95
            e_end = hairline(np.array(a)) + j(-.03, .16)
            for ring in range(2):
                e1 = e_end + ring * j(.28, .42)
                lock(a - .25 + j(-.1, .1), min(1.45, e1 + j(.45, .7)), a + j(.05, .25), e1, 0, .042 * j(.8, 1.2),
                     lift=1.0 + ring * .35, curl=.030 * length * j(.2, 1.4), tip=.10)
        for i in range(15):  # swept fringe
            f = i / 14
            a = -.62 + 1.25 * f
            lock(part_x * 3 + j(-.1, .1), 1.22 + j(-.06, .06), a, .72 - .14 * math.sin(f * 3) + j(-.05, .05), 0,
                 .046 * j(.85, 1.15), lift=1.5 + .3 * math.sin(f * 3), curl=.045 * length * j(.4, 1.2), tip=.10)
        del ca, ce
        return parts
    fringe_n = 13
    tied = style == "pigtails" and strands is not None
    if tied:  # a soft side-swept fringe, thin enough to see the forehead through
        for i in range(17):
            f = i / 16
            a = -.80 + 1.60 * f
            lock(part_x * .3 + a * .30, 1.22, a + .10 * np.sign(a) + j(-.04, .04), .60 - .16 * a * a - .05 * math.sin(f * 9) + j(-.03, .03), 0, .040 * j(.7, 1.2), lift=1.05 + j(0, .2), curl=.016 * j(.5, 1.5), tip=.10)
    elif style in ("bob", "long", "pigtails"):
        for ring in range(3):
            for i in range(fringe_n):
                f = (i + .5 * (ring % 2)) / (fringe_n - 1)
                a = -.92 + 1.84 * f
                sweep = -.16 if style == "bob" else .22 * (1 if a > part_x else -1)
                e = {"bob": .40, "long": .52 + .10 * (1 - min(1, abs(a - part_x) / .5)), "pigtails": .44}[style]
                lock(part_x + a * .40, 1.30, a + sweep + j(-.05, .05), e - .10 * a * a + ring * .055 + j(-.035, .035), 0,
                     .058 * j(.75, 1.2), lift=1.10 + ring * .16, curl=.022 * j(.5, 1.5), tip=.22)
    if style in ("bob", "long"):
        drop = {"bob": .30, "long": .92}[style] * length
        for ring in range(3):
            cnt = 27
            for i in range(cnt):
                a = (.78 if style == "bob" else 1.02) + (math.tau - (1.56 if style == "bob" else 2.04)) * (i + .5 * (ring % 2) + j(-.25, .25)) / cnt
                a = a if a <= math.pi else a - math.tau
                lock(a * .8, 1.25 - ring * .22, a, .10 - .05 * ring, drop * j(.93, 1.05) * (1 - .07 * ring) + .10 * (abs(a) > 2),
                     .076 * j(.7, 1.25), lift=(1.15 - ring * .12) * j(.92, 1.12), wave=.016 if style == "bob" else .034,
                     bend=.055 if style == "bob" else -.02, tip=.35 if style == "bob" else .12, seg=20)
    if style in ("bun", "pigtails"):
        ends = [(math.pi, .62)] if style == "bun" else [(2.05, -.10), (-2.05, -.10)]
        for i in range(54):
            a = -math.pi + math.tau * i / 54 + j(-.03, .03)
            e0 = hairline(np.array(a)) + .03
            ea, ee = min(ends, key=lambda q: abs((a - q[0] + math.pi) % math.tau - math.pi))
            da = (ea - a + math.pi) % math.tau - math.pi
            if not tied:
                lock(a, max(e0, -.45), a + da * .97, ee + j(-.05, .05), 0, .040, lift=.85, tip=.5)
        for ea, ee in ends:
            d = np.array([math.sin(ea) * math.cos(ee), -math.cos(ea) * math.cos(ee), math.sin(ee)])
            q = on_scalp(head, d, np.array(vol * .8))
            o = unit(q - (0, 0, .5))
            if style == "bun":
                c = q + o * .095
                for i in range(16):
                    k = np.linspace(0, 2.7, 14)
                    tw = i / 16 * math.tau
                    s1 = unit(np.cross(o, (1, 0, 0)))
                    s2 = np.cross(o, s1)
                    rr = .115 * np.sin(np.clip(k + .2, 0, math.pi))
                    ang = tw + k * .9
                    parts.append(tube(c - o * (.095 * np.cos(k + .2))[:, None] * 1.0 + rr[:, None] *
                                      (np.cos(ang)[:, None] * s1 + np.sin(ang)[:, None] * s2), .034, flat=.6, n=7, up=o, mat=mat))
                parts.append(ball(c, (.105,) * 3, mat=mat))
            else:
                sgn = 1 if ea > 0 else -1
                if tied:
                    strands.append((combed(head, d, sgn, fine, vol, 8500), ""))
                    for k in (.012, .028, .043):  # a wound band
                        c = math.tau * np.linspace(0, 1, 25)
                        s1 = unit(np.cross(o, (0, 0, 1)))
                        parts.append(tube(q + o * k + .040 * (np.cos(c)[:, None] * s1 + np.sin(c)[:, None] * np.cross(o, s1)), .011, n=8, caps=False, mat=6))
                else:
                    parts.append(tube(np.stack([q + o * .01, q + o * .045]), .045, n=14, mat=6))
                for i in range(15):
                    a = i / 15 * math.tau
                    s = np.linspace(0, 1, 18)[:, None]
                    side = np.array([math.cos(a), math.sin(a), 0]) * .070
                    belly = np.sin(np.clip(s * 1.05, 0, 1) * math.pi) ** .8
                    pts = q + o * (.03 + .10 * np.sin(s * 1.9)) + side * belly + np.array([sgn * .03, 0, -.52 * length]) * s ** 1.25
                    pts = pts + np.sin(s * 6 + a) * .012
                    rr = .036 * np.interp(s[:, 0], [0, .2, .7, 1], [.7, 1, .9, .15])
                    t = tube(pts, rr * (.8 if tied else 1), flat=.7, n=7, mat=mat)
                    t.group = f"hair.{'L' if sgn > 0 else 'R'}"
                    parts.append(t)
                    if tied:
                        strands.append((fuzz(pts + side * s * .25, rr * 1.7, fine, 230, frizz=.35), t.group))
        for sg in (-1, 1):  # loose strands frame the face
            for k in range(3 if tied else 1):
                lock(sg * (.55 + .12 * k), 1.0, sg * (1.02 + .07 * k), .28, .20 - .04 * k, .020 - .004 * k, lift=1.2, wave=.012 + .006 * k, tip=.12, seg=18)
    return parts


def beard(head: Head, rng, length=1.0, mat=2) -> list[Part]:
    """Full beard with moustache; follows the jaw."""
    parts = []
    for _ in range(190):
        a = rng.uniform(-1.45, 1.45)
        e = rng.uniform(-1.05, -.42)
        q = head.surface(np.array(a), np.array(e))
        if q[2] > .135 and abs(q[0]) < head.p["mouth_width"] * 1.35 or q[2] > .13 + .34 * max(0, abs(q[0]) - .16):
            continue
        s = np.linspace(0, 1, 9)[:, None]
        out = unit((q - (0, 0, .42)) * (1, 1, .3))
        L = (.10 + .13 * gauss(q[0] / .16)) * length * rng.uniform(.8, 1.15)
        pts = q - out * .012 + out * .062 * np.sin(s * 1.7) + np.array([-q[0] * .35, 0, -1]) * L * s ** 1.2
        pt = tube(pts, .030 * np.interp(s[:, 0], [0, .3, 1], [.8, 1, .1]), flat=.5, n=6, mat=mat)
        pt.keys = {"jaw_open": Head._jaw(np.repeat(q[None], len(pt.v), 0))}
        parts.append(pt)
    for sg in (-1, 1):
        for i in range(7):
            s = np.linspace(0, 1, 12)[:, None]
            q = head.at(sg * (.012 + .012 * i), .262 - .004 * i)
            e = head.at(sg * (.135 + .012 * i), .185 - .012 * i)
            pts = q * (1 - s) + e * s + np.array([0, -.022, .010]) * np.sin(s * math.pi) + (0, -.012, 0)
            parts.append(tube(pts, .016 * np.interp(s[:, 0], [0, .4, 1], [.7, 1, .12]), flat=.6, n=6, mat=mat))
    return parts


def smooth_mesh(v, edges, steps=6, k=.5, keep=.52):
    """Taubin smoothing: removes voxel steps without shrinking."""
    v = v.copy()
    deg = np.bincount(edges.ravel(), minlength=len(v)).clip(1)[:, None]
    for _ in range(steps):
        for f in (k, -keep):
            s = np.zeros_like(v)
            np.add.at(s, edges[:, 0], v[edges[:, 1]])
            np.add.at(s, edges[:, 1], v[edges[:, 0]])
            v += f * (s / deg - v)
    return v


def seg_dist(p, a, b):
    d = b - a
    t = np.clip(((p - a) @ d) / max(d @ d, 1e-12), 0, 1)
    return np.linalg.norm(p - (a + t[:, None] * d), axis=1)
