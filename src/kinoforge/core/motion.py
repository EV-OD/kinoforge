"""Body motion maths: poses as armature-space rotations, two-bone IK, a foot-locked walk planner, human hand trajectories."""

from __future__ import annotations

import math

import bpy
import numpy as np
from mathutils import Euler, Matrix, Quaternion, Vector

from ..tools.animation import fcurves, key

FINGERS = ("thumb", "index", "middle", "ring", "pinky")
UP, FWD = Vector((0, 0, 1)), Vector((0, -1, 0))
IDENT = Quaternion()


def rot(axis, deg) -> Quaternion:
    return Quaternion({"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}[axis] if isinstance(axis, str) else axis, math.radians(deg))


def ease(t):
    """Minimum-jerk profile: how human hands actually accelerate."""
    t = min(1.0, max(0.0, t))
    return t * t * t * (10 - 15 * t + 6 * t * t)


def frame_of(d, side) -> Matrix:
    """Orthonormal frame with x = d and z close to side."""
    d = Vector(d).normalized()
    s = Vector(side)
    s = s - d * s.dot(d)
    s = s.normalized() if s.length > 1e-6 else d.orthogonal().normalized()
    m = Matrix((d, s.cross(d), s))
    return m.transposed()


class Rig:
    """Rest pose of an armature, for composing poses without evaluating the scene.

    A pose maps bone -> D, the rotation (in armature space) that carries the bone from rest to its pose."""

    def __init__(self, arm):
        self.arm = arm
        self.bones = {b.name: b for b in arm.data.bones}
        self.R = {n: b.matrix_local.to_quaternion() for n, b in self.bones.items()}
        self.h = {n: b.head_local.copy() for n, b in self.bones.items()}
        self.t = {n: b.tail_local.copy() for n, b in self.bones.items()}
        self.par = {n: b.parent.name if b.parent else None for n, b in self.bones.items()}

    def basis(self, bone, D, Dp) -> Quaternion:
        r = self.R[bone]
        return r.inverted() @ Dp.inverted() @ D @ r

    def delta(self, bone, basis, Dp) -> Quaternion:
        r = self.R[bone]
        return Dp @ r @ basis @ r.inverted()

    def dir(self, bone) -> Vector:
        return (self.t[bone] - self.h[bone]).normalized()

    def length(self, bone) -> float:
        return (self.t[bone] - self.h[bone]).length

    def ik(self, upper, lower, root, target, pole):
        """Rotations of a two-bone limb reaching target, bending towards pole. Returns D upper, D lower."""
        a, b = self.length(upper), self.length(lower)
        v = Vector(target) - Vector(root)
        d = min(max(v.length, abs(a - b) + 1e-4), (a + b) * .9995)
        n = v.normalized() if v.length > 1e-6 else -UP
        p = Vector(pole) - n * Vector(pole).dot(n)
        p = p.normalized() if p.length > 1e-6 else n.orthogonal().normalized()
        c = (a * a + d * d - b * b) / (2 * a * d)
        c = max(-1, min(1, c))
        mid = n * (a * c) + p * (a * math.sqrt(1 - c * c))
        end = n * d
        rest_pole = FWD if upper.startswith("thigh") else -FWD
        du = frame_of(mid, p) @ frame_of(self.dir(upper), rest_pole).transposed()
        dl = frame_of(end - mid, p) @ frame_of(self.dir(lower), rest_pole).transposed()
        return du.to_quaternion(), dl.to_quaternion()

    # curves

    def sample(self, bone, frame) -> Quaternion:
        c = self._curves().get(bone)
        e = Euler([c[i].evaluate(frame) if c and c[i] else self.arm.pose.bones[bone].rotation_euler[i] for i in range(3)], "XYZ")
        return e.to_quaternion()

    def _curves(self):
        out = {}
        for f in fcurves(self.arm):
            if f.data_path.endswith("rotation_euler") and '"' in f.data_path:
                out.setdefault(f.data_path.split('"')[1], [None] * 3)[f.array_index] = f
        return out

    def write(self, frames, rows: dict[str, list[Quaternion]]) -> None:
        """Key rotations on every given frame, replacing what was there in that range."""
        for bone, qs in rows.items():
            self.arm.pose.bones[bone].rotation_mode = "XYZ"
            prev, vals = None, []
            for q in qs:
                e = q.to_euler("XYZ", prev) if prev else q.to_euler("XYZ")
                prev = e
                vals.append(tuple(e))
            write_curves(self.arm, f'pose.bones["{bone}"].rotation_euler', frames, np.array(vals))


def write_curves(id_, path, frames, values, interpolation="LINEAR") -> None:
    """Fast bulk keyframing: replaces keys inside the range, keeps the ones outside."""
    values = np.asarray(values, float)
    if values.ndim == 1:
        values = values[:, None]
        single = True
    else:
        single = False
    have = {f.array_index: f for f in fcurves(id_) if f.data_path == path}
    if len(have) < values.shape[1]:
        target, _, prop = path.rpartition(".")
        t = id_.path_resolve(target) if target else id_
        key(t, prop, frames[0])
        have = {f.array_index: f for f in fcurves(id_) if f.data_path == path}
    for i in range(values.shape[1]):
        fc = have[0 if single else i]
        n = len(fc.keyframe_points)
        co = np.zeros(n * 2)
        fc.keyframe_points.foreach_get("co", co)
        co = co.reshape(-1, 2)
        inter = [k.interpolation for k in fc.keyframe_points]
        keep = [(x, y, it) for (x, y), it in zip(co, inter) if x < frames[0] - .01 or x > frames[-1] + .01]
        allk = sorted(keep + [(f, v, interpolation) for f, v in zip(frames, values[:, i])])
        fc.keyframe_points.clear()
        fc.keyframe_points.add(len(allk))
        fc.keyframe_points.foreach_set("co", np.array([k[:2] for k in allk], float).ravel())
        for k, a in zip(fc.keyframe_points, allk):
            k.interpolation = a[2]
        fc.update()


def overlay(rig: Rig, f0: int, f1: int, fn, fade_in=8, fade_out=10, additive=False) -> None:
    """Blend a motion over whatever is already animated. fn(frame) -> {bone: basis rotation}."""
    frames = list(range(int(f0), int(f1) + 1))
    new = [fn(f) for f in frames]
    names = {b for d in new for b in d}
    old = {}
    for b in names:
        c = rig._curves().get(b)
        pb = rig.arm.pose.bones[b].rotation_euler
        old[b] = [Euler([c[i].evaluate(f) if c and c[i] else pb[i] for i in range(3)], "XYZ").to_quaternion() for f in frames]
        if not c:  # hold the pose before the motion starts
            write_curves(rig.arm, f'pose.bones["{b}"].rotation_euler', [f0 - 1], np.array([tuple(pb)]))
    rows = {}
    for b in names:
        row = []
        for i, f in enumerate(frames):
            w = min(ease((f - f0) / fade_in) if fade_in else 1, ease((f1 - f) / fade_out) if fade_out else 1)
            q = new[i].get(b)
            if q is None:
                row.append(old[b][i])
            elif additive:
                row.append(old[b][i] @ Quaternion().slerp(q, w))
            else:
                row.append(old[b][i].slerp(q, w))
        rows[b] = row
    rig.write(frames, rows)


# ---- hands: (knuckle, middle, tip) curl in degrees, spread; thumb: (base, middle, tip), across

HANDS = {
    "relaxed": dict(index=(14, 22, 12, 2), middle=(20, 28, 15, 0), ring=(26, 33, 18, -2), pinky=(30, 34, 20, -6), thumb=(6, 12, 14, 6)),
    "open": dict(index=(2, 5, 3, 7), middle=(3, 6, 3, 1), ring=(5, 8, 4, -6), pinky=(5, 9, 5, -14), thumb=(-10, 2, 2, -14)),
    "flat": dict(index=(3, 4, 2, 0), middle=(3, 4, 2, 0), ring=(4, 5, 3, 0), pinky=(5, 6, 3, -1), thumb=(2, 6, 6, 8)),
    "fist": dict(index=(74, 96, 52, 0), middle=(78, 98, 54, 0), ring=(80, 96, 54, 0), pinky=(82, 92, 52, 2), thumb=(24, 34, 40, 40)),
    "point": dict(index=(0, 4, 2, 0), middle=(70, 92, 50, 0), ring=(76, 94, 52, 0), pinky=(80, 90, 50, 0), thumb=(18, 34, 34, 34)),
    "pinch": dict(index=(46, 44, 24, 0), middle=(30, 36, 18, 0), ring=(26, 32, 16, -3), pinky=(22, 28, 14, -8), thumb=(20, 16, 16, 30)),
    "grip": dict(index=(48, 54, 28, 2), middle=(52, 56, 30, 0), ring=(56, 56, 30, -1), pinky=(58, 54, 28, -3), thumb=(16, 24, 24, 34)),
    "cup": dict(index=(24, 24, 12, 2), middle=(26, 25, 12, 0), ring=(27, 26, 13, -2), pinky=(28, 27, 14, -5), thumb=(8, 14, 12, 18)),
    "peace": dict(index=(0, 3, 2, 9), middle=(0, 3, 2, -8), ring=(76, 94, 52, 0), pinky=(80, 90, 50, 0), thumb=(24, 38, 40, 42)),
    "thumbs_up": dict(index=(74, 96, 52, 0), middle=(78, 98, 54, 0), ring=(80, 96, 54, 0), pinky=(82, 92, 52, 2), thumb=(-16, -4, -8, -30)),
    "claw": dict(index=(8, 52, 34, 8), middle=(8, 54, 34, 1), ring=(10, 54, 34, -6), pinky=(12, 52, 34, -14), thumb=(0, 24, 26, 0)),
}
_c = HANDS["fist"]
HANDS["one"] = HANDS["point"]
HANDS["two"] = HANDS["peace"]
HANDS["three"] = {**HANDS["peace"], "ring": (2, 5, 3, -14)}
HANDS["four"] = {**HANDS["open"], "thumb": _c["thumb"]}
HANDS["five"] = HANDS["open"]


def finger_basis(shape: dict, side: str) -> dict[str, Quaternion]:
    out = {}
    sg = 1 if side == "L" else -1
    for f in FINGERS:
        a, b, c, sp = shape[f]
        if f == "thumb":
            first = rot("z", sg * -sp * .55) @ rot("y", sg * sp * .5) @ rot("x", a)
        else:
            first = rot("z", sg * sp) @ rot("x", a)
        out |= {f"{f}.1.{side}": first, f"{f}.2.{side}": rot("x", b), f"{f}.3.{side}": rot("x", c)}
    return out


def mix_hand(a: dict, b: dict, t: float) -> dict:
    """Fingers don't move together: the little finger side leads, the thumb arrives last."""
    out = {}
    for i, f in enumerate(("pinky", "ring", "middle", "index", "thumb")):
        k = ease(t * 1.28 - i * .07)
        out[f] = tuple(x + (y - x) * k for x, y in zip(a[f], b[f]))
    return out


class ArmPose:
    """Where one hand is: wrist relative to the shoulder in arm lengths (out, forward, up), finger and palm directions."""

    def __init__(self, wrist, fingers, palm, hand="relaxed", elbow=(.55, -.25, -.8)):
        self.wrist, self.fingers, self.palm, self.elbow = (Vector(v) for v in (wrist, fingers, palm, elbow))
        self.hand = HANDS[hand] if isinstance(hand, str) else hand


def arm_basis(rig: Rig, side: str, p: ArmPose, hand: dict) -> dict[str, Quaternion]:
    """Local rotations for shoulder to fingertips, solved in the chest's frame."""
    sg = 1 if side == "L" else -1
    ua, fa, ha, sh = (f"{b}.{side}" for b in ("upper_arm", "forearm", "hand", "shoulder"))

    def conv(v):
        return Vector((v.x * sg, -v.y, v.z))

    S = rig.h[ua]
    A = rig.length(ua) + rig.length(fa)
    if p.wrist.x < 0:  # "in" is measured to the body's midline, whatever the shoulder width
        p.wrist.x *= abs(S.x) / A / .34
    lift = max(0.0, p.wrist.z - .1) * 22  # the collarbone helps when the hand goes up
    Ds = rot("y", -sg * lift) if lift else Quaternion()
    S = rig.h[sh] + Ds @ (S - rig.h[sh])
    Du, Df = rig.ik(ua, fa, S, S + conv(p.wrist) * A, conv(p.elbow))
    palm_rest = Vector((-sg, 0, 0))
    Dh = (frame_of(conv(p.fingers), conv(p.palm)) @ frame_of(rig.dir(ha), palm_rest).transposed()).to_quaternion()
    # the forearm turns with the hand, as radius and ulna do
    ax = (Df @ rig.dir(fa)).normalized()
    rel = Dh @ Df.inverted()
    v = Vector((rel.x, rel.y, rel.z)).dot(ax)
    tw = 2 * math.atan2(v, rel.w)
    tw = (tw + math.pi) % math.tau - math.pi
    Df = Quaternion(ax, tw * .72) @ Df
    ax2 = (Du @ rig.dir(ua)).normalized()
    Du2 = Quaternion(ax2, max(-.5, min(.5, tw * .15))) @ Du
    out = {sh: rig.basis(sh, Ds, Quaternion()), ua: rig.basis(ua, Du2, Ds), fa: rig.basis(fa, Df, Du2), ha: rig.basis(ha, Dh, Df)}
    return out | finger_basis(hand, side)


def arm_track(rig: Rig, side: str, keys: list[tuple[float, ArmPose]], seed=0):
    """Frame -> local rotations through timed arm poses: minimum-jerk speed, curved paths, the wrist and fingers trailing."""
    rng = np.random.default_rng(seed)
    ph = rng.uniform(0, 6.28, 6)

    def seg(f):
        for i in range(len(keys) - 1):
            if f <= keys[i + 1][0]:
                a, b = keys[i], keys[i + 1]
                return a[1], b[1], (f - a[0]) / max(b[0] - a[0], 1e-6)
        return keys[-1][1], keys[-1][1], 1.0

    def fn(f):
        a, b, t = seg(max(f, keys[0][0]))
        k = ease(t)
        w = a.wrist.lerp(b.wrist, k)
        d = b.wrist - a.wrist
        if d.length > .12:  # hands travel on arcs, bowing outward and forward
            bow = Vector((.45, .8, .1)) - d.normalized() * Vector((.45, .8, .1)).dot(d.normalized())
            w = w + bow * d.length * .16 * math.sin(math.pi * k)
        w = w + Vector([.004 * math.sin(f * .11 * (1 + i * .3) + ph[i]) for i in range(3)])  # living hands are never quite still
        al, bl, tl = seg(max(f - 1.6, keys[0][0]))
        kl = ease(tl)
        fg, pm = al.fingers.lerp(bl.fingers, kl), al.palm.lerp(bl.palm, kl)
        if fg.length < .05:
            fg = bl.fingers
        ah, bh, th = seg(max(f - 2.2, keys[0][0]))
        p = ArmPose(w, fg, pm, elbow=a.elbow.lerp(b.elbow, k))
        return arm_basis(rig, side, p, mix_hand(ah.hand, bh.hand, th))

    return fn


# ---- walking

GAITS = {  # speed m/s for a 0.85 m leg, step/leg ratio at that speed, duty, arm swing, elbow, lean, bounce, head pitch, width, sway, heel rise, clearance
    "natural": dict(speed=1.18, step=.80, duty=.62, arm=24, elbow=14, lean=2, crouch=.006, head=2, width=.72, sway=1.0, rise=52, lift=.10),
    "happy": dict(speed=1.45, step=.82, duty=.60, arm=36, elbow=34, lean=-1, crouch=.010, head=-6, width=.75, sway=1.3, rise=60, lift=.17, hop=.022),
    "sad": dict(speed=.70, step=.52, duty=.68, arm=9, elbow=8, lean=9, crouch=.022, head=20, width=.75, sway=.9, rise=34, lift=.05),
    "tired": dict(speed=.75, step=.50, duty=.68, arm=13, elbow=10, lean=12, crouch=.035, head=14, width=.95, sway=1.7, rise=34, lift=.05),
    "sneaky": dict(speed=.55, step=.60, duty=.66, arm=14, elbow=62, lean=20, crouch=.085, head=-8, width=.80, sway=.9, rise=58, lift=.24),
    "confident": dict(speed=1.45, step=.86, duty=.61, arm=30, elbow=16, lean=-2, crouch=.004, head=-2, width=.72, sway=1.35, rise=54, lift=.10),
    "old": dict(speed=.62, step=.42, duty=.70, arm=10, elbow=26, lean=14, crouch=.030, head=2, width=1.0, sway=1.3, rise=28, lift=.05),
    "run": dict(speed=3.2, step=1.22, duty=.36, arm=46, elbow=88, lean=11, crouch=.040, head=-6, width=.45, sway=.7, rise=66, lift=.36, hop=.045),
}


def polyline(points, step=.04):
    """Rounded path through waypoints: positions by arc length."""
    p = np.asarray(points, float)
    if len(p) > 2:
        q = [p[0]]
        for i in range(len(p) - 1):
            a, b, c, d = p[max(i - 1, 0)], p[i], p[i + 1], p[min(i + 2, len(p) - 1)]
            for t in np.linspace(0, 1, 24)[1:]:  # centripetal-ish Catmull-Rom
                q.append(.5 * ((2 * b) + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3))
        p = np.array(q)
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
    n = max(2, int(s[-1] / step))
    u = np.linspace(0, s[-1], n)
    return u, np.stack([np.interp(u, s, p[:, i]) for i in (0, 1)], -1)


def drift(rng, *rates):
    """Slow, never repeating wander between about -1 and 1: the small irregularity of a living body."""
    w = [(r * rng.uniform(.8, 1.25), rng.uniform(0, math.tau), 1 / (i + 1)) for i, r in enumerate(rates)]
    tot = sum(a for *_, a in w)
    return lambda t: sum(a * np.sin(math.tau * f * t + p) for f, p, a in w) / tot


def walk(rig: Rig, points, start: int, fps: float, style="natural", speed=None, ground=None, **tweak) -> dict:
    """Plan footsteps along a path, then solve the whole body around feet that never slide."""
    g = {**GAITS[style], **tweak}
    hum = float(g.get("human", 1))  # 0 = a perfect machine, 1 = a person
    rng = np.random.default_rng(int(g.get("seed", start * 7 + 3)))
    leg = rig.length("thigh.L") + rig.length("shin.L")
    ankle = rig.h["foot.L"]
    k = leg / .85
    v = speed or g["speed"] * math.sqrt(k)  # equal Froude number: small characters step quicker, not just shorter
    u, xy = polyline(points)
    D = float(u[-1])
    if D < .05:
        return {"end": start, "steps": 0}
    step = g["step"] * leg * (v / (g["speed"] * math.sqrt(k))) ** .5
    N = max(1, round(D / step))
    step = D / N
    T = step / v
    duty = g["duty"]
    sw = (1 - duty) * 2 * T
    t0 = .18 + sw * .5
    head0 = np.unwrap(np.arctan2(np.gradient(xy[:, 1]), np.gradient(xy[:, 0])))
    ker = np.hanning(max(3, int(.5 / (u[1] - u[0])) | 1))
    pad = len(ker) // 2
    head_s = np.convolve(np.pad(head0, pad, "edge"), ker / ker.sum(), "valid")
    z_at = ground or (lambda x, y: 0.0)
    first = 1 if g.get("first", "L") == "L" else -1
    # no two steps are alike, and one leg is always a little quicker than the other
    limp = .022 * hum * rng.choice([-1, 1])
    land = [t0 + (i - .5) * T + T * (limp * (-1) ** i + float(np.clip(rng.normal(0, .022), -.05, .05)) * hum) for i in range(1, N + 1)]
    land.append(land[-1] + T * .95)
    total = land[-1] + .30
    n = int(math.ceil(total * fps)) + 1
    ts = np.arange(n) / fps

    def pos(s, lat):
        s = min(max(s, 0), D)
        c = np.array([np.interp(s, u, xy[:, i]) for i in (0, 1)])
        h = float(np.interp(s, u, head_s))
        left = np.array([-math.sin(h), math.cos(h)])
        q = c + left * lat
        return q, h

    # body progress through the middle of each pair of footfalls, monotone cubic
    kt = np.array([0, land[0] - T * .55, *land[:-1], land[-1], total + 1])
    kb = np.array([0, step * .10, *[(i - .5) * step for i in range(1, N + 1)], D, D])
    dk = np.diff(kb) / np.diff(kt)
    m = np.zeros(len(kt))
    for i in range(1, len(kt) - 1):
        m[i] = 0 if dk[i - 1] * dk[i] <= 0 else 2 * dk[i - 1] * dk[i] / (dk[i - 1] + dk[i])

    def body(t):
        i = min(max(np.searchsorted(kt, t) - 1, 0), len(kt) - 2)
        h = kt[i + 1] - kt[i]
        x = (t - kt[i]) / h
        return ((1 + 2 * x) * (1 - x) ** 2 * kb[i] + x * (1 - x) ** 2 * h * m[i] + x * x * (3 - 2 * x) * kb[i + 1] + x * x * (x - 1) * h * m[i + 1])

    width = abs(rig.h["thigh.L"].x) * g["width"]
    # footprints per side: (s, t_land, t_lift)
    side = rng.normal(0, 1, (2, 3))
    prints = {1: [[0, -1, None, 1, 7]], -1: [[0, -1, None, 1, 7]]}
    for i, tl in enumerate(land):
        sd = first * (1 if i % 2 == 0 else -1)
        s_new = min((i + 1) * step, D)
        if i < N - 1:
            s_new = min(s_new + step * hum * float(np.clip(rng.normal(0, .030), -.06, .06)), D)
        dur = sw if 0 < i < N else sw * .92
        prints[sd][-1][2] = tl - dur
        prints[sd].append([s_new, tl, None, 1 + hum * float(np.clip(rng.normal(0, .10), -.2, .2)), 7 + hum * (1.6 * side[(sd + 1) // 2][0] + float(rng.normal(0, 1.3)))])
    ball = rig.t["foot.L"]
    heel = Vector((ankle.x, ankle.y + .030 * leg / .48, 0))

    def strike(i, p):  # shorter steps land flatter
        return (18 if duty > .5 else 6) * min(1, abs(p[i][0] - p[i - 1][0]) / (1.6 * step) if i else 0) * (.45 if style in ("sad", "tired", "old", "sneaky") else 1)

    def rise(i, p):
        return g["rise"] * min(1, abs(p[i + 1][0] - p[i][0]) / (1.7 * step) + .15)

    def planted(sd, p, pitch):
        """Ankle world position and heading for a footprint, rolled by pitch (+ = toes up, - = heel up)."""
        q, h = pos(p[0], sd * width * p[3])
        z = z_at(*q)
        pv = heel if pitch > 0 else Vector((ball.x, ball.y, 0))
        a = Vector((0, ankle.y, ankle.z)) - Vector((0, pv.y, pv.z))
        a = rot("x", -pitch) @ a + Vector((0, pv.y, pv.z)) - Vector((0, ankle.y, 0))
        a = rot("z", math.degrees(h) + 90 + sd * p[4]) @ a
        return Vector((q[0], q[1], z)) + a, h + math.radians(sd * (p[4] - 7))

    def foot(sd, t):
        p = prints[sd]
        for i, (_, tl, to, *_) in enumerate(p):
            if to is None or t < to:
                if t >= tl or i == 0:
                    hs = strike(i, p) * (1 - ease((t - tl) / (.17 * 2 * T))) if i else 0
                    up = 0.0
                    if to is not None:
                        a0 = to - (.36 if duty > .5 else .22) * 2 * T
                        x = min(1, max(0, (t - a0) / (to - a0)))
                        up = rise(i, p) * x ** 1.45
                    a, h = planted(sd, p[i], hs if hs > up else -up)
                    return a, h, (hs if hs > up else -up), min(up, 44), True
                break
        i = next(i for i, q in enumerate(p) if q[2] is not None and q[2] <= t < p[i + 1][1])
        s, _, to, *_ = p[i]
        s2, tl2, *_ = p[i + 1]
        x = (t - to) / (tl2 - to)
        r0, r1 = -rise(i, p), strike(i + 1, p)
        a0, h0 = planted(sd, p[i], r0)
        a1, h1 = planted(sd, p[i + 1], r1)
        e = x * x * (3 - 2 * x) * .75 + x * .25
        a = a0.lerp(a1, e)
        amp = g["lift"] * leg * min(1, abs(s2 - s) / (1.2 * step) + .25)
        a.z += amp * (1 + .22 * hum * math.sin(i * 2.7 + sd)) * (math.sin(math.pi * x ** .72) ** 1.4)
        pitch = r0 * (1 - ease(x / .62)) + (r1 + 3) * ease((x - .45) / .5)
        return a, h0 + (h1 - h0) * e, pitch, 44 * max(0, 1 - x * 4) * (r0 < -20), False

    feet = {sd: [foot(sd, t) for t in ts] for sd in (1, -1)}
    sb = np.array([body(t) for t in ts])
    vel = np.gradient(sb, ts)
    env = np.clip(vel / v, 0, 1.15)
    env = np.convolve(np.pad(env, 3, "edge"), np.ones(7) / 7, "valid")
    phase = np.interp(ts, [land[0] - T, *land], [0, *[(i + 1) * math.pi for i in range(len(land))]])
    if duty > .5:  # the body slows as it climbs over the standing leg and falls forward into the next step
        sb = np.clip(sb + hum * .016 * leg * env * np.sin(2 * phase), 0, D)
    root = []
    for s in sb:
        q, h = pos(s, 0)
        root.append((q[0], q[1], z_at(*q), h))
    root = np.array(root)
    root[:, 2] = np.convolve(np.pad(root[:, 2], 6, "edge"), np.hanning(15)[1:-1] / np.hanning(15).sum(), "valid")
    sway = -first * np.sin(phase) * env * abs(rig.h["thigh.L"].x) * .36 * g["sway"]
    amp = 1 + .16 * hum * drift(rng, .45, .9)(ts)
    yaw = first * np.cos(phase) * env * (6.0 if duty > .5 else 9) * amp  # degrees, + turns left side back
    drop = first * np.sin(phase + .30 * hum) * env * 3.8 * g["sway"] * amp
    turn = first * np.cos(phase - .30 * hum) * env * (6.0 if duty > .5 else 9) * amp  # the chest answers a moment later
    look, nod, tilt, roll, bend = (drift(rng, a, b)(ts) * hum for a, b in ((.17, .41), (.23, .5), (.15, .37), (.31, .7), (.27, .6)))
    swing_amp = {sd: (1 + .09 * hum * side[(sd + 1) // 2][1]) * (1 + .20 * hum * drift(rng, .33, .8)(ts)) for sd in (1, -1)}
    lag = {sd: .22 + .10 * hum * (.6 + .3 * float(np.tanh(side[(sd + 1) // 2][2]))) for sd in (1, -1)}
    ahead = 3.5 * hum * np.clip(1 - abs(ts - land[0] * .55) / (land[0] * .75), 0, 1)  # leaning into the first step
    over = ts - land[-1]
    settle = np.where(over > -.12, -3.2 * hum * np.exp(-np.maximum(over, 0) * 5) * np.sin(np.clip(over + .12, 0, 9) * 9), 0) * min(1, v / 1.1)
    hipz = rig.h["thigh.L"].z
    rows: dict[str, list] = {}
    hip_loc = []
    # pelvis height: as high as both planted legs allow
    zmax = np.zeros(n)
    Lmax = leg * (.998 if duty > .5 else .97)
    for i in range(n):
        inv = Matrix.Rotation(-(root[i, 3] + math.pi / 2), 3, "Z")
        lim = [hipz]
        for sd in (1, -1):
            a, _, _, _, st = feet[sd][i]
            q = inv @ (a - Vector(root[i, :3]))
            hx = Vector((sway[i] + sd * abs(rig.h["thigh.L"].x), rig.h["thigh.L"].y, 0))
            d2 = (q.x - hx.x) ** 2 + (q.y - hx.y) ** 2
            if st:
                lim.append(q.z + math.sqrt(max(Lmax ** 2 - d2, .2 * leg ** 2)))
        zmax[i] = min(lim) - hipz
    r = max(1, round((.03 + .03 * hum * (duty > .5)) * fps))
    low = np.array([zmax[max(0, i - r): i + r + 1].min() for i in range(n)])
    w = np.hanning(2 * r + 3)[1:-1]
    low = np.convolve(np.pad(low, r, "edge"), w / w.sum(), "valid")
    if duty > .5:  # the knee gives as it takes the weight, then straightens
        give = sum(np.exp(-((ts - tl - .24 * T) / (.17 * T)) ** 2) for tl in land)
        low -= hum * g.get("give", .020) * leg * give * np.minimum(1, env * 1.2)
    low -= g["crouch"] * leg * np.minimum(1, env * 1.2)
    if g.get("hop"):
        low += g["hop"] * leg * env * (np.cos(2 * phase + (0 if duty < .5 else math.pi)) * .5 + (.5 if duty < .5 else -.5))
    slip = 0.0
    for i in range(n):
        inv = Matrix.Rotation(-(root[i, 3] + math.pi / 2), 3, "Z")
        off = Vector((sway[i], 0, low[i]))
        Dp = rot("z", yaw[i]) @ rot("y", drop[i]) @ rot("x", g["lean"] * .25 * env[i])
        hp = rig.h["hips"] + off
        D = {"hips": Dp}
        lean = g["lean"] * min(1, env[i] * 1.3)
        breath = math.sin(ts[i] * 1.7) * .6
        lead = lean + ahead[i] + settle[i] + .9 * bend[i]
        D["spine"] = rot("z", yaw[i] * .1) @ rot("y", -drop[i] * .35 + .8 * roll[i]) @ rot("x", lead * .7)
        D["chest"] = rot("z", -turn[i] * .85 + look[i]) @ rot("y", -drop[i] * .55 + 1.2 * roll[i]) @ rot("x", lead + breath)
        D["neck"] = rot("z", -turn[i] * .3 + 2.2 * look[i]) @ rot("x", lead * .6 + g["head"] * .4 * min(1, env[i]) + .7 * nod[i])
        D["head"] = (rot("z", -turn[i] * .08 + 4.5 * look[i]) @ rot("y", drop[i] * .15 + 2.0 * tilt[i])
                     @ rot("x", g["head"] * min(1, env[i]) + 1.8 * nod[i] + (1.2 + .5 * hum) * math.cos(2 * phase[i] - .5 - .35 * hum) * env[i]))
        for sd, sn in ((1, "L"), (-1, "R")):
            a, h, pitch, tb, st = feet[sd][i]
            q = inv @ (a - Vector(root[i, :3]))
            hj = hp + Dp @ (rig.h[f"thigh.{sn}"] - rig.h["hips"])
            dh = math.degrees(h - root[i, 3])
            pole = rot("z", dh * .6 + sd * 5) @ FWD
            Dt, Ds = rig.ik(f"thigh.{sn}", f"shin.{sn}", hj, q, pole)
            D[f"thigh.{sn}"], D[f"shin.{sn}"] = Dt, Ds
            if st:
                an = hj + Dt @ (rig.t[f"thigh.{sn}"] - rig.h[f"thigh.{sn}"]) + Ds @ (rig.t[f"shin.{sn}"] - rig.h[f"shin.{sn}"])
                slip = max(slip, (an - q).length)
            Rh = rot("z", dh + sd * 7)
            D[f"foot.{sn}"] = Rh @ rot("x", -pitch)
            D[f"toe.{sn}"] = Rh @ rot("x", -(pitch + tb)) if tb else D[f"foot.{sn}"]
            # arms swing against the leg on their side, elbow and wrist trailing
            c0 = first * sd
            k_ = swing_amp[sd][i]
            swing = c0 * np.cos(phase[i] - lag[sd]) * env[i] * k_  # + = arm forward
            fore = c0 * np.cos(phase[i] - lag[sd] - .40 - .15 * hum) * env[i] * k_
            ang = -swing * g["arm"] + g["arm"] * .12 * env[i] - lean * .4
            inw = sd * (5 + 1.5 * hum * side[(sd + 1) // 2][1] * .4 - 2 * abs(swing)) + .8 * roll[i]
            Da = rot("z", -turn[i] * .5) @ rot("y", inw) @ rot("x", ang)
            flex = g["elbow"] * (.55 + .45 * env[i]) + (13 if g["elbow"] < 50 else 10) * max(-.6, fore) * env[i]
            Df = Da @ rot("z", sd * (-14 - 7 * hum * max(0, fore))) @ rot("x", -flex)
            D[f"shoulder.{sn}"] = D["chest"] @ rot("z", -sd * 2.5 * swing)
            D[f"upper_arm.{sn}"], D[f"forearm.{sn}"] = Da, Df
            D[f"hand.{sn}"] = Df @ rot("x", -(5 + 4 * hum) * c0 * np.cos(phase[i] - lag[sd] - .9 - .3 * hum) * env[i] * k_) @ rot("y", sd * 6)
            fist = min(1, max(0, (g["elbow"] - 40) / 40)) * .7
            hand = {f: tuple(x + (y - x) * fist + (2.5 * math.sin(phase[i] - 1.3) if j < 2 else 0) for j, (x, y) in enumerate(zip(HANDS["relaxed"][f], HANDS["fist"][f]))) for f in FINGERS}
            for b, bq in finger_basis(hand, sn).items():
                rows.setdefault(b, []).append(bq)
        for b, d in D.items():
            par = rig.par[b]
            rows.setdefault(b, []).append(rig.basis(b, d, D.get(par, IDENT) if par else IDENT))
        hip_loc.append(tuple(rig.R["hips"].inverted() @ off))
    frames = [start + i for i in range(n)]
    rig.write(frames, rows)
    write_curves(rig.arm, 'pose.bones["hips"].location', frames, np.array(hip_loc))
    write_curves(rig.arm, "location", frames, root[:, :3])
    hd = np.unwrap(root[:, 3] + math.pi / 2)
    now = rig.arm.rotation_euler.z
    hd += round((now - hd[0]) / math.tau) * math.tau
    write_curves(rig.arm, "rotation_euler", frames, np.stack([np.zeros(n), np.zeros(n), hd], -1))
    rig.arm.location = root[-1, :3]
    rig.arm.rotation_euler.z = hd[-1]
    return {"end": frames[-1], "steps": N + 1, "step_length": round(step, 3), "cadence_per_min": round(60 / T), "speed": round(v, 2), "foot_error_m": round(slip, 4)}


def ground_from(name: str | None):
    if not name:
        return None
    o = bpy.data.objects[name]
    dg = bpy.context.evaluated_depsgraph_get()
    ev = o.evaluated_get(dg)
    mi, mw = o.matrix_world.inverted(), o.matrix_world

    def z(x, y):
        a, b = mi @ Vector((x, y, 1000)), mi @ Vector((x, y, -1000))
        ok, p, *_ = ev.ray_cast(a, (b - a).normalized())
        return (mw @ p).z if ok else 0.0

    return z
