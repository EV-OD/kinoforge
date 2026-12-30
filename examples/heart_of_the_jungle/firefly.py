"""Jugnu: a firefly 5 cm long, built like a real one: a head with faceted eyes and jointed feelers, a shield behind it,
two hard wing cases over clear veined wings, a body in rings with the lamp at its end, and six legs that stand on something.

He faces -Y, and his feet stand on z = 0. Sizes below are in units of MM.
"""

import math

import bpy
import jungle as J
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

from kinoforge.core.figure import Part, ball, grid, smooth, tube, unit
from kinoforge.tools.character import build_mesh

MM = .0009  # drawn 6 cm long, shown a little smaller: he has to fit a child's palm
N = 512
# where he sits: in the frame of her right hand's bone, and the height of the skin under each foot (front, middle, back; his left, then right)
SEAT = Matrix(((.0776, -.1743, .9816, .0081), (.3993, -.8968, -.1908, .0557), (.9135, .4067, 0, .0005), (0, 0, 0, 1)))
PALM_FEET = (-3.5, -3.5, -2.8, -4.2, -4.8, 2.2)
rng = np.random.default_rng(12)


# ---------------------------------------------------------------- painted surfaces

def noise(fu, fv, seed=0):
    """Smooth noise that repeats, fu x fv lumps over the picture."""
    r = np.random.default_rng(seed)
    g = r.random((fv, fu))
    y, x = np.meshgrid(np.arange(N) / N * fv, np.arange(N) / N * fu, indexing="ij")
    i, j = y.astype(int), x.astype(int)
    a, b = y - i, x - j
    a, b = a * a * (3 - 2 * a), b * b * (3 - 2 * b)
    q = lambda p, k: g[p % fv, k % fu]  # noqa: E731
    return (q(i, j) * (1 - b) + q(i, j + 1) * b) * (1 - a) + (q(i + 1, j) * (1 - b) + q(i + 1, j + 1) * b) * a


def cells(nu, nv, seed=1, wander=.25):
    """Distance to the middle of the nearest cell in a honeycomb (0 = middle, about 1 = edge)."""
    r = np.random.default_rng(seed)
    off = r.uniform(-wander, wander, (nv, nu, 2))
    y, x = np.meshgrid(np.arange(N) / N * nv, np.arange(N) / N * nu, indexing="ij")
    best = np.full((N, N), 9.0)
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            i, j = np.floor(y).astype(int) + di, np.floor(x).astype(int) + dj
            o = off[i % nv, j % nu]
            best = np.minimum(best, np.hypot(x - (j + .5 + .5 * (i % 2) - .25 + o[..., 0]), y - (i + .5 + o[..., 1])))
    return np.clip(best / .62, 0, 1)


V, U = np.meshgrid(np.arange(N) / N, np.arange(N) / N, indexing="ij")
rgb = lambda h: np.array([int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)])  # noqa: E731


def mix(a, b, k):
    return a + (b - a) * np.clip(k, 0, 1)[..., None]


def image(name, px, data=False):
    im = bpy.data.images.new(name, N, N, is_data=data)
    out = np.ones((N, N, 4), np.float32)
    out[..., :3] = np.clip(px, 0, 1)
    im.pixels.foreach_set(out.ravel())
    im.pack()
    return im


def paint(m, color, height, depth=1.0, glow=None):
    """Gives a material a colour picture and the relief that goes with it."""
    gy, gx = np.gradient(height)
    n = np.stack([-gx * depth * 40, -gy * depth * 40, np.ones_like(gx)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    nt = m.node_tree
    b = next(x for x in nt.nodes if x.type == "BSDF_PRINCIPLED")
    uv, mp = nt.nodes.new("ShaderNodeTexCoord"), nt.nodes.new("ShaderNodeMapping")
    nt.links.new(uv.outputs["UV"], mp.inputs[0])

    def tex(im):
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = im
        nt.links.new(mp.outputs[0], t.inputs[0])
        return t.outputs[0]
    nt.links.new(tex(image(f"{m.name}_color", color)), b.inputs["Base Color"])
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nt.links.new(tex(image(f"{m.name}_normal", n * .5 + .5, True)), nm.inputs["Color"])
    nt.links.new(nm.outputs[0], b.inputs["Normal"])
    if glow is not None:
        nt.links.new(tex(image(f"{m.name}_glow", glow)), b.inputs["Emission Color"])
    return m


def surfaces(kit):
    fine, broad = noise(90, 90, 2), noise(9, 9, 3)
    pits = cells(46, 46, 4)
    coat = paint(kit.mat("Jugnu coat", "#4a2c1c", .42, coat=.35, coat_roughness=.3), mix(rgb("#2c1810"), rgb("#7a4a2a"), .25 + .5 * broad + .25 * (fine - .5)), .35 * smooth(0, .8, pits) + .4 * fine, .13)
    # wing cases: raised ribs along them, rows of pits between, a pale edge
    ribs = .5 + .5 * np.cos(U * math.tau * 7)
    edge = np.maximum(smooth(.13, .03, U), smooth(.87, .97, U))
    case = mix(mix(rgb("#24130d"), rgb("#6d3b20"), .2 + .45 * broad + .35 * ribs * fine), rgb("#e0a24e"), edge * (.75 + .25 * fine))
    shell = paint(kit.mat("Jugnu wing case", "#4a2616", .30, coat=.7, coat_roughness=.14), case, ribs * .8 + .16 * cells(28, 64, 5, .1), .34)
    # the shield: amber, darker in the middle
    spot = np.exp(-(((U - .5) / .15) ** 2 + ((V - .5) / .24) ** 2))
    rose = mix(mix(rgb("#d98a3a"), rgb("#f2bf73"), .3 + .5 * broad), rgb("#3a1a10"), spot * 1.25 + .12 * (fine > .8))
    shield = paint(kit.mat("Jugnu shield", "#d98a3a", .32, coat=.6, coat_roughness=.2), rose, .25 * pits + .5 * broad, .12)
    # eyes: thousands of small lenses
    hexa = cells(84, 84, 6, 0)
    eye = paint(kit.mat("Jugnu eyes", "#1a0c08", .12, coat=1, coat_roughness=.05), mix(rgb("#a85a22"), rgb("#1c0a06"), smooth(.12, .62, V)) * (1 - .25 * smooth(.6, 1, hexa))[..., None], 1 - hexa ** 2, .035)
    # the lamp: cloudy, brightest in its middle, with fine rings across
    rings = .5 + .5 * np.cos(V * math.tau * 12)
    cloud = .55 * noise(14, 12, 7) + .45 * noise(34, 30, 8)
    skin = mix(rgb("#e8b04a"), rgb("#fff0b8"), .2 + .8 * cloud)
    g = (.30 + .85 * cloud ** 1.3) * (.80 + .20 * rings)
    lamp = paint(kit.mat("Jugnu light", "#ffd673", .34, coat=.3), skin, .2 * rings + .8 * cloud, .10, glow=np.array([1, .55, .10]) * g[..., None] + np.array([0, .10, .06]) * (g ** 3)[..., None])
    b = next(x for x in lamp.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
    b.inputs["Emission Color"].default_value = (.80, .46, .09, 1)
    wing = kit.mat("Jugnu wings", "#ffe9c4", .12, alpha=.28, coat=.5)
    return {"coat": coat, "lamp": lamp, "eye": eye, "shine": kit.glow("Jugnu eye shine", "#ffffff", 2.2), "shell": shell, "shield": shield, "wing": wing,
            "vein": kit.mat("Jugnu veins", "#7a4a22", .5), "fur": kit.mat("Jugnu fur", "#e9c07a", .85)}


# ---------------------------------------------------------------- shapes

COAT, LAMP, EYE, SHINE, SHELL, SHIELD, FUR = range(7)


def rings(y0, y1, z0, z1, radii, flat, n, mat, groove=.10, per=9):
    """A body in rings: each swells a little and tucks under the next."""
    k = np.linspace(0, 1, n * per + 1)
    y, z = y0 + (y1 - y0) * k, z0 + (z1 - z0) * k ** 1.6
    r = np.interp(k, np.linspace(0, 1, len(radii)), radii)
    t = (k * n) % 1
    r = r * (1 - groove * np.exp(-(np.minimum(t, 1 - t) / .10) ** 2) + .035 * np.sin(np.pi * t))
    return tube(np.stack([0 * y, y, z], 1), r, flat, n=36, up=(0, 0, 1), mat=mat)


def dome(center, size, y_from=-1.0, y_to=1.0, under=-.18, n=26, m=20, mat=0, thick=.10, half=None):
    """A curved plate, part of an egg, with a rolled edge so it has thickness. half = -1 or 1 keeps one side."""
    a0, a1 = (-math.pi / 2 - under, math.pi / 2 + under) if half is None else ((0, math.pi / 2 - under) if half > 0 else (-math.pi / 2 + under, 0))
    a = np.linspace(a0, a1, n)
    y = np.sin(np.linspace(math.asin(y_from), math.asin(y_to), m))
    out = []
    for k in (1.0, 1 - thick):
        c = np.sqrt(np.maximum(1 - y ** 2, .0009))[:, None]
        out.append(np.stack(np.broadcast_arrays(np.sin(a)[None] * c * k, y[:, None] * (1 - (1 - k) * .3), np.cos(a)[None] * c * k), -1))
    v = np.concatenate([out[0], out[1][:, ::-1]], 1)  # over the top, then back beneath
    u = np.concatenate([np.linspace(0, 1, n), np.linspace(1, 0, n)])
    uv = np.stack(np.broadcast_arrays(u[None], np.linspace(0, 1, m)[:, None]), -1)
    return grid(np.array(center) + v * np.array(size), uv, closed=True, caps=True, mat=mat)


def bristles(points, normals, ln, r=.10, bend=.5, mat=FUR):
    ps = []
    for p, q in zip(points, normals):
        d = unit(np.array(q) + rng.normal(0, .22, 3))
        k = ln * rng.uniform(.65, 1.2)
        ps.append(tube([p, p + d * k * .5, p + d * k + np.array([0, bend * k * .4, -.12 * k])], [r, r * .7, r * .15], n=4, caps=False, mat=mat))
    return Part.join(ps)


def body(parts):
    ps = [rings(1, 15, 12.2, 12.2, [8.2, 9.8, 10.4], .78, 3, COAT), rings(14.4, 36, 12.2, 12.0, [10.2, 11.0, 10.7, 9.2, 6.2], .84, 4, LAMP, groove=.12),
          ball((0, -4.5, 11.8), (8.6, 8.4, 7.4), 28, 18, COAT), dome((0, -7.0, 11.6), (11.4, 9.2, 9.0), under=-.10, mat=SHIELD, thick=.07)]
    a = rng.uniform(-2.6, 2.6, 420)
    e = np.stack([np.sin(a) * 7.6, np.full(420, -12.2) + rng.uniform(-1.4, 1.4, 420), 11.6 + np.cos(a) * 6.3], 1)
    ps.append(bristles(e, np.stack([np.sin(a) * .8, np.full(420, -.5), np.cos(a) * .8], 1), 4.2, .13))
    a, y = rng.uniform(1.9, 4.4, 90), rng.uniform(-9, 3, 90)  # and a soft belly
    ps.append(bristles(np.stack([np.sin(a) * 7.8, y, 11.4 + np.cos(a) * 6.6], 1), np.stack([np.sin(a), 0 * a, np.cos(a)], 1), 2.0))
    return Part.join(ps)


def head_():
    """Round the neck: y = 0 is where it joins."""
    ps = [ball((0, -7.2, .6), (7.7, 7.0, 7.0), 32, 22, COAT), ball((0, -13.2, -2.4), (3.0, 1.7, 2.0), 18, 12, COAT)]
    for s in (-1, 1):
        ps += [ball((s * 5.0, -10.0, 1.9), (5.0, 4.9, 5.7), 34, 24, EYE), ball((s * 5.0 + .8, -14.3, 4.3), (1.0, .6, 1.15), 12, 8, SHINE), ball((s * 5.0 - 1.5, -14.55, .7), (.42, .32, .42), 8, 6, SHINE),
               tube([(s * 1.9, -14.0, -3.6), (s * 2.3, -15.0, -4.6), (s * 2.0, -15.4, -5.6)], [.42, .40, .5], n=7, mat=SHIELD)]
    a = rng.uniform(-1.2, 1.2, 60)
    y = rng.uniform(-11, -4, 60)
    c = np.sqrt(np.clip(1 - ((y + 7.2) / 7.0) ** 2, .05, 1))
    ps.append(bristles(np.stack([np.sin(a) * 7.4 * c, y, .6 + np.cos(a) * 6.8 * c], 1), np.stack([np.sin(a), 0 * a - .1, np.cos(a)], 1), 1.5, .08))
    return Part.join(ps)


def feeler(s):
    """Eleven beads on a curve, the last one lit."""
    t = np.linspace(0, 1, 12)[:, None]
    p = np.array([0, 0, 0]) + t * np.array([s * 7.5, -7.5, 17.0]) + np.sin(t * np.pi * .9) * np.array([s * 1.5, 4.0, 2.0])
    ps = [tube([p[i], p[i] * .4 + p[i + 1] * .6, p[i + 1]], [.30, .48, .34], n=8, mat=COAT) for i in range(11)]
    return Part.join([ball((0, 0, 0), (.95, .95, .8), 12, 8, COAT), *ps, ball(p[-1], (1.2, 1.2, 1.4), 14, 10, LAMP)])


HIPS = [(5.0, -9.0, 7.0), (6.0, -2.5, 6.2), (6.0, 4.0, 6.6)]
FEET = [(13.5, -20.0), (19.5, -3.0), (17.0, 15.5)]


def leg(i, s, z=0.0):
    """Hip at the origin; the foot reaches a surface at height z."""
    h = np.array(HIPS[i])
    foot = np.array([*FEET[i], z + .5])
    d = foot - h
    side = np.array([d[0], d[1], 0]) / math.hypot(d[0], d[1])
    ln = math.hypot(d[0], d[1])
    knee = side * ln * .46 + np.array([0, 0, 5.2])
    ankle = side * ln * .80 + np.array([0, 0, d[2] + 1.3])
    toe = side * ln * 1.0 + np.array([0, 0, d[2]])
    tip = toe + side * 1.6
    across = np.array([-side[1], side[0], 0])
    q = lambda *a: np.array([x * np.array([s, 1, 1]) for x in a])  # noqa: E731
    ps = [tube(q((0, 0, 0), side * 2.4 + np.array([0, 0, .6])), [1.7, 1.45], n=10, mat=COAT), tube(q(side * 2.0 + np.array([0, 0, .5]), side * ln * .25 + np.array([0, 0, 3.6]), knee), [1.1, 1.35, .85], n=10, mat=COAT),
          ball(q(knee)[0], (.98,) * 3, 10, 8, SHIELD), tube(q(knee, (knee + ankle) / 2 + side * .5, ankle), [.78, .72, .52], n=8, mat=COAT), ball(q(ankle)[0], (.66,) * 3, 8, 6, SHIELD),
          tube(q(ankle, ankle * .5 + toe * .5 + np.array([0, 0, -.15]), toe), [.50, .52, .48], n=8, mat=COAT)]
    ps += [tube(q(toe, toe + side * .9 + across * c * .7 + np.array([0, 0, .25]), tip + across * c * .8 + np.array([0, 0, -.45])), [.36, .27, .10], n=6, mat=COAT) for c in (-1, 1)]
    ps += [tube(q(p := knee + (ankle - knee) * k, p + across * c * 1.3 + side * .5 - np.array([0, 0, .6])), [.13, .03], n=4, caps=False, mat=COAT) for k in (.3, .5, .7, .88) for c in (-1, 1)]  # spurs on the shin
    return Part.join(ps)


def case(s):
    """One wing case, hinged at its front inner corner (the origin)."""
    p = dome((0, 12.2, -6.3), (12.3, 14.6, 9.9), y_from=-.86, y_to=.985, under=-.05, mat=0, thick=.06, half=s)
    p.v[:, 0] += s * .18
    return p


def wing(s, ln, w, back):
    """A clear wing: a thin sheet, and the veins that hold it."""
    d = unit(np.array([s, back, .06]))
    e = np.array([-d[1], d[0], 0]) * s
    n, k = 22, 9
    t = np.linspace(0, 1, n)
    lead, trail = w * .30 * np.sin(np.pi * t ** .8) ** .7, w * .74 * np.sin(np.pi * t ** .62) ** .85
    at = lambda a, b: d * ln * a - e * (np.interp(a, t, trail) * max(b, 0) - np.interp(a, t, lead) * max(-b, 0)) + np.array([0, 0, .7 * math.sin(a * 3) + .35 * math.cos(b * 7)])  # noqa: E731
    v = np.array([[at(a, b) for b in np.linspace(-1, 1, k)] for a in t])
    ps = [grid(v)]
    for b0, b1, r in ((-1, -1, .34), (-.55, -.7, .22), (-.05, -.3, .20), (.1, .25, .18), (.2, .62, .16), (.35, 1, .16)):
        a = np.linspace(.01, .97 if b1 < 0 else .90, 14)
        ps.append(tube([at(x, b0 + (b1 - b0) * x) for x in a], np.linspace(r, r * .35, 14), n=5, mat=1))
    for a in (.35, .52, .68, .82):  # cross veins
        ps.append(tube([at(a, -.62), at(a + .03, -.2), at(a + .02, .2), at(a - .02, .55)], .09, n=4, mat=1))
    return Part.join(ps)


def perch(arm, x, y, names):
    """A seat on her left shoulder, on the slope of the cloth, in the frame of its bone. He looks the way she does."""
    v, f = [], []
    for n in names:
        me = bpy.data.objects[n].data
        k = len(v)
        v += [q.co.copy() for q in me.vertices]
        f += [tuple(i + k for i in p.vertices) for p in me.polygons]
    t = BVHTree.FromPolygons(v, f)
    hits = np.array([h for dx in (-13, 0, 13) for dy in (-15, -4, 12) if (h := t.ray_cast(Vector((x + dx * MM, y + dy * MM, 2)), Vector((0, 0, -1)))[0])])
    a, b, c = np.linalg.lstsq(np.c_[hits[:, :2], np.ones(len(hits))], hits[:, 2], rcond=None)[0]  # the plane that fits the cloth best
    up = Vector((-a, -b, 1)).normalized()
    side = Vector((math.cos(.24), math.sin(.24), 0))
    ahead = up.cross(side).normalized()
    m = Matrix((ahead.cross(up), ahead, up)).transposed().to_4x4()
    m.translation = Vector((x, y, a * x + b * y + c)) + up * 3.5 * MM
    return arm.data.bones["shoulder.L"].matrix_local.inverted() @ m


class Firefly:
    """feet: height in mm of the surface under each foot when he sits (front, middle, back; his left then right)."""

    def __init__(self, kit, feet=(0,) * 6):
        self.kit, M = kit, surfaces(kit)
        main = [M[k] for k in ("coat", "lamp", "eye", "shine", "shell", "shield", "fur")]
        root = self.root = J.empty("Jugnu", (0, 0, 0))
        root["fly"] = 1.0  # 0 = sitting, wings folded away; 1 = in the air
        self.lamp = M["lamp"]

        def add(name, part, mats, at=(0, 0, 0), parent=root):
            part.v = part.v * MM
            o = build_mesh(name, part, mats, parent)
            o.parent = parent
            o.location = Vector(at) * MM
            return o
        self.body = add("Jugnu body", body(M), main)
        self.head = add("Jugnu head", head_(), main, (0, -11.5, 12.6))
        self.feelers = [add(f"Jugnu feeler {s}", feeler(s), main, (s * 2.6, -10.5, 6.2), self.head) for s in (-1, 1)]
        self.legs = [add(f"Jugnu leg {i} {s}", leg(i, s, feet[i + (3 if s < 0 else 0)]), main, (s * HIPS[i][0], *HIPS[i][1:])) for s in (1, -1) for i in range(3)]
        self.cases = [add(f"Jugnu wing case {s}", case(s), [M["shell"]], (0, -1.5, 17.0)) for s in (-1, 1)]
        self.wings = []
        for s in (-1, 1):
            self.wings.append(add(f"Jugnu wing {s}", Part.join([wing(s, 47, 15, .20), wing(s, 33, 13, .95)]), [M["wing"], M["vein"]], (s * 3.0, 1.0, 17.2)))
        self.parts = [self.body, self.head, *self.feelers, *self.legs, *self.cases, *self.wings]
        kit.K.light_add(type="POINT", name="Jugnu glow", location=[0, 0, 0], energy=1, color="#ffb347", size=.05)
        self.light = bpy.data.objects["Jugnu glow"]
        self.light.parent = root
        self.light.location = (0, .022, .055)
        clear = bpy.data.collections.new("Jugnu lets his own light through")
        for o in self.parts:
            clear.objects.link(o)
        self.light.light_linking.blocker_collection = clear
        for c in clear.collection_objects:
            c.light_linking.link_state = "EXCLUDE"
        for o in self.wings:
            o.visible_shadow = False
        self.parts.append(self.light)

    def power(self, keys):
        J.curve(*J.strength(self.lamp), [(f, 2.2 * v) for f, v in keys])
        J.curve(self.light.data, "energy", [(f, 1.3 * v) for f, v in keys])

    def act(self, frames, fly):
        """Wings, legs, feelers and head for every frame. fly: 0 sitting to 1 flying, one value per frame."""
        fr = np.asarray(frames, float)
        a = np.convolve(np.pad(np.asarray(fly, float), 3, mode="edge"), np.ones(5) / 5, "same")[3:-3]  # the cases need a moment to open
        rad = np.radians
        z = 0 * fr
        twitch = lambda seed, n=26: sum(np.exp(-((fr - c) / 1.6) ** 2) * k for c, k in zip(*(lambda r: (r.uniform(fr[0], fr[-1], int(len(fr) / n)), r.normal(0, 1, int(len(fr) / n))))(np.random.default_rng(seed))))  # noqa: E731
        put = lambda o, path, *c: J.curve(o, path, list(zip(fr.tolist(), np.stack(c, 1).tolist())), "LINEAR")  # noqa: E731
        for o, s in zip(self.cases, (-1, 1)):
            put(o, "rotation_euler", rad(24) * a, s * rad(-20) * a, s * rad(-62) * a - s * rad(1.2) * (1 - a))
        for o, s in zip(self.wings, (-1, 1)):
            beat = np.sin(fr * 2.4)
            put(o, "rotation_euler", z + rad(4), s * rad(-12 - 34 * beat) * a, s * rad(55) * (1 - a))
            k = np.clip(a * 1.6 - .1, .001, 1)
            put(o, "scale", k, k, k)
        for i, (o, s) in enumerate(zip(self.feelers, (-1, 1))):
            w = rad(7) * np.sin(fr * .16 + i * 1.3) + rad(4) * np.sin(fr * .37 + i) + rad(13) * twitch(40 + i)
            put(o, "rotation_euler", w - rad(16) * a, .4 * s * w, z)
        turn = twitch(50, 60)
        turn = np.convolve(np.pad(turn, 6, mode="edge"), np.ones(9) / 9, "same")[6:-6]
        put(self.head, "rotation_euler", rad(-7) + rad(2.5) * np.sin(fr * .09) + rad(6) * a, rad(4) * np.sin(fr * .053 + 1), rad(26) * turn + rad(4) * np.sin(fr * .071))
        for i, o in enumerate(self.legs):
            s = 1 if i < 3 else -1
            put(o, "rotation_euler", a * rad((-22, 8, 30)[i % 3]) + a * rad(5) * np.sin(fr * .5 + i), s * a * rad(38), z)
        breath = 1 + .012 * np.sin(fr * .22)
        put(self.body, "scale", breath, 1 + 0 * fr, breath)


