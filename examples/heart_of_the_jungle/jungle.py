"""The jungle: plants, trees, traps, a stone guardian and a gem, all built from numpy shapes.

Each place in the story is its own set, 80 m apart. The still parts of a set are one collection, drawn through one
instance, so a set that is off screen costs nothing.
"""

import math

import bpy
import numpy as np

from kinoforge.core.figure import Part, ball, gauss, grid, smooth, tube, unit
from kinoforge.core.motion import write_curves
from kinoforge.core.util import color as rgba
from kinoforge.tools.character import build_mesh

APART = 80
S = bpy.context.scene


def O(k, x=0, y=0, z=0):  # noqa: E743
    return (APART * k + x, y, z)


# ---------------------------------------------------------------- materials that sit in mist

class Fog:
    """Mist inside every material: noise-free, nearly free to render, and one place to animate it."""

    def __init__(self):
        g = self.g = bpy.data.node_groups.new("Jungle mist", "ShaderNodeTree")
        g.interface.new_socket("Shader", in_out="INPUT", socket_type="NodeSocketShader")
        g.interface.new_socket("Shader", in_out="OUTPUT", socket_type="NodeSocketShader")
        N = lambda t, n=None: self._n(t, n)  # noqa: E731
        i, o, cam, geo, sep = N("NodeGroupInput"), N("NodeGroupOutput"), N("ShaderNodeCameraData"), N("ShaderNodeNewGeometry"), N("ShaderNodeSeparateXYZ")
        self.dens, self.low, self.high = N("ShaderNodeValue", "density"), N("ShaderNodeRGB", "low"), N("ShaderNodeRGB", "high")
        L = g.links.new
        far = self._m("SUBTRACT", cam.outputs["View Distance"], 3.0)
        far = self._m("MAXIMUM", far, 0.0)
        ex = self._m("EXPONENT", self._m("MULTIPLY", self._m("MULTIPLY", far, self.dens.outputs[0]), -1.0), 0)
        a = self._m("SUBTRACT", 1.0, ex)
        L(geo.outputs["Position"], sep.inputs[0])
        up = N("ShaderNodeMapRange")
        L(sep.outputs[2], up.inputs[0])
        up.inputs[1].default_value, up.inputs[2].default_value = -.5, 11
        mix = N("ShaderNodeMix")
        mix.data_type = "RGBA"
        L(up.outputs[0], mix.inputs[0])
        L(self.low.outputs[0], mix.inputs[6])
        L(self.high.outputs[0], mix.inputs[7])
        em, ms = N("ShaderNodeEmission"), N("ShaderNodeMixShader")
        L(mix.outputs[2], em.inputs[0])
        L(a, ms.inputs[0])
        L(i.outputs[0], ms.inputs[1])
        L(em.outputs[0], ms.inputs[2])
        L(ms.outputs[0], o.inputs[0])

    def _n(self, t, n):
        x = self.g.nodes.new(t)
        if n:
            x.name = n
        return x

    def _m(self, op, a, b):
        x = self.g.nodes.new("ShaderNodeMath")
        x.operation = op
        for s, v in zip(x.inputs, (a, b)):
            if isinstance(v, (int, float)):
                s.default_value = v
            else:
                self.g.links.new(v, s)
        return x.outputs[0]

    def wrap(self, m):
        nt = m.node_tree
        if not nt or any(n.type == "GROUP" and n.node_tree == self.g for n in nt.nodes):
            return
        out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None)
        if out and out.inputs[0].links:
            src = out.inputs[0].links[0].from_socket
            x = nt.nodes.new("ShaderNodeGroup")
            x.node_tree = self.g
            nt.links.new(src, x.inputs[0])
            nt.links.new(x.outputs[0], out.inputs[0])

    def keys(self, rows, bg):
        """rows: [(frame, density, low, high)]"""
        fr = [r[0] for r in rows]
        lo, hi = (np.array([rgba(r[i]) for r in rows]) for i in (2, 3))
        write_curves(self.g, 'nodes["density"].outputs[0].default_value', fr, np.array([r[1] for r in rows], float))
        write_curves(self.g, 'nodes["low"].outputs[0].default_value', fr, lo)
        write_curves(self.g, 'nodes["high"].outputs[0].default_value', fr, hi)
        nt = bg.id_data  # the sky behind it all: the same mist, thicker towards the ground
        tc, sep, up, mix = (nt.nodes.new(t) for t in ("ShaderNodeTexCoord", "ShaderNodeSeparateXYZ", "ShaderNodeMapRange", "ShaderNodeMix"))
        mix.data_type, mix.name = "RGBA", "sky"
        up.inputs[1].default_value, up.inputs[2].default_value = -.06, .42
        nt.links.new(tc.outputs["Generated"], sep.inputs[0])
        nt.links.new(sep.outputs[2], up.inputs[0])
        nt.links.new(up.outputs[0], mix.inputs[0])
        nt.links.new(mix.outputs[2], bg.inputs[0])
        write_curves(nt, 'nodes["sky"].inputs[6].default_value', fr, lo * .75 + hi * .25)
        write_curves(nt, 'nodes["sky"].inputs[7].default_value', fr, hi)


class Kit:
    """Materials and plant shapes, made once and shared by every set."""

    def __init__(self, K):
        self.K = K
        self.fog = Fog()
        self.rng = np.random.default_rng(11)
        P = self.pbr
        self.bark = P("Jungle bark", "bark", 1.6, ["#241a14", "#6d5a44"], 1.6)
        self.rock = P("Old stone", "stone", 1.7, ["#3b423f", "#8f968a"], 1.4)
        self.floor = P("Jungle floor", "clay", 1.8, ["#2a2116", "#6b5637"], 1.5)
        self.moss(self.floor, "#23401f", .0, tint=True)
        self.moss(self.rock, "#3f6a2c", .55)
        self.moss(self.bark, "#2f5a2c", .35)
        self.leaf = [self.leafy(f"Leaf {i}", c, d) for i, (c, d) in enumerate((("#1d5a33", "#4f9a3f"), ("#17513f", "#3a8a6a"), ("#3f6a1f", "#8aa83a"), ("#12342a", "#1f5a43")))]
        self.stem = self.mat("Stem", "#3e6b2f", .6)
        self.dirt = self.mat("Root", "#4a3626", .85)
        self.cap = self.glow("Mushroom glow", "#4fe0d0", 1.6)
        self.pale = self.mat("Mushroom stem", "#cfe6d8", .6, subsurface=.3)

    def mat(self, name, color, rough=.8, **more):
        self.K.material_set(name=name, color=color, roughness=rough, more=more or None)
        return bpy.data.materials[name]

    def glow(self, name, color, strength):
        self.K.material_set(name=name, color="#000000", emission=color, emission_strength=strength)
        return bpy.data.materials[name]

    def pbr(self, name, kind, tile, colors, n=1.0):
        self.K.material_maps(material=name, kind=kind, tile=tile, colors=colors, normal_strength=n)
        return bpy.data.materials[name]

    def moss(self, m, color, at, tint=False):
        """Green where the surface faces up, or where the mesh is painted."""
        nt = m.node_tree
        b = next(x for x in nt.nodes if x.type == "BSDF_PRINCIPLED")
        old = b.inputs["Base Color"].links[0].from_socket
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.inputs[7].default_value = rgba(color)
        nt.links.new(old, mix.inputs[6])
        if tint:
            v, s = nt.nodes.new("ShaderNodeVertexColor"), nt.nodes.new("ShaderNodeSeparateColor")
            v.layer_name = "tint"
            nt.links.new(v.outputs[0], s.inputs[0])
            nt.links.new(s.outputs[0], mix.inputs[0])
        else:
            g, s, r = (nt.nodes.new(k) for k in ("ShaderNodeNewGeometry", "ShaderNodeSeparateXYZ", "ShaderNodeMapRange"))
            nt.links.new(g.outputs["Normal"], s.inputs[0])
            nt.links.new(s.outputs[2], r.inputs[0])
            r.inputs[1].default_value, r.inputs[2].default_value = at - .25, at + .25
            nt.links.new(r.outputs[0], mix.inputs[0])
        nt.links.new(mix.outputs[2], b.inputs["Base Color"])

    def leafy(self, name, dark, light):
        """Leaves let light through and differ a little from plant to plant."""
        m = self.mat(name, dark, .45)
        nt = m.node_tree
        b = next(x for x in nt.nodes if x.type == "BSDF_PRINCIPLED")
        out = next(x for x in nt.nodes if x.type == "OUTPUT_MATERIAL")
        info, mix, tr, ms = (nt.nodes.new(k) for k in ("ShaderNodeObjectInfo", "ShaderNodeMix", "ShaderNodeBsdfTranslucent", "ShaderNodeMixShader"))
        mix.data_type = "RGBA"
        mix.inputs[6].default_value, mix.inputs[7].default_value = rgba(dark), rgba(light)
        nt.links.new(info.outputs["Random"], mix.inputs[0])
        nt.links.new(mix.outputs[2], b.inputs["Base Color"])
        nt.links.new(mix.outputs[2], tr.inputs[0])
        ms.inputs[0].default_value = .35
        nt.links.new(b.outputs[0], ms.inputs[1])
        nt.links.new(tr.outputs[0], ms.inputs[2])
        nt.links.new(ms.outputs[0], out.inputs[0])
        return m

    def proto(self, name, part, mats, flat=False):
        o = build_mesh(name, part, mats)
        me = o.data
        if flat:
            me.polygons.foreach_set("use_smooth", [False] * len(me.polygons))
        bpy.data.objects.remove(o)
        return me


# ---------------------------------------------------------------- plant shapes

def blade(base, d, ln, w, droop=.5, fold=.25, heart=False, n=9, mat=0, up=(0, 0, 1)):
    """One leaf: rises along d, bends over, folded at the midrib."""
    d, up = unit(np.array(d, float)), np.array(up, float)
    s = unit(np.cross(d, up))
    u = np.linspace(0, 1, n)[:, None]
    mid = np.array(base) + d * ln * u - np.array([0, 0, 1]) * ln * droop * u ** 2
    q = u[:, 0]
    half = w * (np.sin(np.pi * q ** .62) if heart else np.sin(np.pi * (q * .93 + .07)) ** .8) + .002
    k = np.linspace(-1, 1, 5)
    nrm = unit(np.cross(s, d))
    v = mid[:, None] + s * (half[:, None] * k[None])[..., None] + nrm * (abs(k)[None] * half[:, None] * fold)[..., None]
    if heart:  # the lobes behind the stalk
        v[:3] -= d * (abs(k)[None, :, None] * ln * .10)
    return grid(v, mat=mat)


def fern(r, n=11, ln=.9):
    ps = []
    for i in range(n):
        a = i / n * math.tau + r.uniform(-.2, .2)
        d, L = np.array([math.cos(a), math.sin(a), 0]), ln * r.uniform(.7, 1.1)
        q = np.linspace(0, 1, 16)[:, None]
        c = d * L * q * .95 + np.array([0, 0, 1]) * L * (.95 * q - .85 * q ** 2.2)
        ps.append(tube(c, np.linspace(.008, .002, 16) * ln, n=4, caps=False, mat=1))
        t = unit(np.gradient(c, axis=0))
        for j in range(2, 15):
            for sg in (-1, 1):
                s = np.cross(t[j], (0, 0, 1)) * sg
                w = .26 * L * math.sin(math.pi * (j / 16) ** .75)
                ps.append(blade(c[j], s + t[j] * .55, w, w * .17, .25, .15, n=4))
    return Part.join(ps)


def broadleaf(r, n=8, ln=.62):
    ps = []
    for i in range(n):
        a = i / n * math.tau + r.uniform(-.3, .3)
        e = r.uniform(.45, 1.15)
        d = np.array([math.cos(a) * math.cos(e), math.sin(a) * math.cos(e), math.sin(e)])
        h = ln * r.uniform(.8, 1.7)
        q = np.linspace(0, 1, 8)[:, None]
        c = d * h * q + np.array([0, 0, .15]) * h * q * (1 - q)
        ps.append(tube(c, np.linspace(.018, .009, 8) * ln / .6, n=6, caps=False, mat=1))
        o = unit(np.array([d[0], d[1], .12]))
        ps.append(blade(c[-1], o, ln * r.uniform(.8, 1.15), ln * .36, .55, .22, heart=True, n=12))
    return Part.join(ps)


def grass(r, n=16, ln=.26):
    ps = []
    for _ in range(n):
        a = r.uniform(0, math.tau)
        d = np.array([math.cos(a) * .5, math.sin(a) * .5, 1])
        ps.append(blade((math.cos(a) * r.uniform(0, .10), math.sin(a) * r.uniform(0, .10), -.02), d, ln * r.uniform(.5, 1.3), ln * .05, .35, .1, n=5))
    return Part.join(ps)


def trunk(r, R=1.0, h=17, arms=5):
    th = np.linspace(0, math.tau, 72, endpoint=False)[None]
    z = (np.linspace(0, 1, 46) ** 1.7 * h)[:, None]
    ph = r.uniform(0, 6)
    fl = np.exp(-z / 1.35)
    root = np.clip(np.cos((th * arms + ph) + .35 * np.sin(th * 2)), 0, 1) ** 1.6
    rad = R * (.62 + .30 * np.exp(-z / 5) + fl * (.28 + 1.55 * root) + .045 * np.sin(th * 11 + z * .7) + .03 * np.sin(th * 19 - z * 1.3) + .06 * np.sin(th * 3 + z * .5))
    bend = np.sin(z * .22 + ph) * R * .35 * smooth(0, 6, z)
    return grid(np.stack(np.broadcast_arrays(np.cos(th) * rad + bend, np.sin(th) * rad, z - .25), -1), closed=True)


def canopy(r, n=330, size=(3.6, 3.6, 1.5)):
    ps = []
    for _ in range(n):
        d = unit(r.normal(size=3))
        d[2] = abs(d[2]) * .8 - .25
        p = d * size * r.uniform(.6, 1.0)
        ps.append(blade(p, unit(d + r.normal(size=3) * .5 - (0, 0, .4)), r.uniform(.45, .85), r.uniform(.13, .22), .5, .2, n=5))
    return Part.join(ps)


def liana(r, h=6.0):
    q = np.linspace(0, 1, 22)
    c = np.stack([.18 * np.sin(q * 5 + r.uniform(0, 6)), .15 * np.sin(q * 4 + r.uniform(0, 6)), -h * q], -1)
    ps = [tube(c, .022, n=6, mat=1)]
    for j in range(2, 22):
        for _ in range(2):
            a = r.uniform(0, math.tau)
            ps.append(blade(c[j], (math.cos(a), math.sin(a), -.3), r.uniform(.12, .22), .05, .6, .2, n=5))
    return Part.join(ps)


def mushrooms(r):
    ps = []
    for i in range(6):
        a, d, h = r.uniform(0, math.tau), .10 * i ** .6, r.uniform(.08, .24)
        x, y = math.cos(a) * d * 1.6, math.sin(a) * d * 1.6
        ps.append(tube([(x, y, -.03), (x * 1.1, y * 1.1, h * .6), (x * 1.15, y * 1.15, h)], [.018, .012, .010], n=8, mat=1))
        q = h * .38
        t = np.linspace(0, math.pi / 2, 7)[:, None]
        th = np.linspace(0, math.tau, 18, endpoint=False)[None]
        ps.append(grid(np.stack(np.broadcast_arrays(x * 1.15 + np.cos(t) * np.cos(th) * q, y * 1.15 + np.cos(t) * np.sin(th) * q, h - .012 + np.sin(t) * q * .75), -1), closed=True, caps=True))
    return Part.join(ps)


def flower(r, n=7):
    ps = []
    for ring, (e, ln) in enumerate(((.35, .13), (.85, .10))):
        for i in range(n):
            a = (i + ring * .5) / n * math.tau
            ps.append(blade((0, 0, 0), (math.cos(a) * math.cos(e), math.sin(a) * math.cos(e), math.sin(e)), ln, .030, .30, .3, n=7))
    ps.append(ball((0, 0, .03), (.020, .020, .018), 10, 7, mat=1))
    return Part.join(ps)


def boulder(r, size=1.0, n=48, m=32, flat=.8):
    b = ball((0, 0, 0), (1, 1, 1), n, m)
    d = unit(b.v)
    f = np.ones(len(d))
    for _ in range(16):  # chipped faces: cut by random planes
        p, h = unit(r.normal(size=3)), r.uniform(.72, .95)
        c = d @ p
        f = np.minimum(f, np.where(c > .05, h / np.maximum(c, .05), 9))
    f += .02 * np.sin(d @ np.array([19, 13, 17])) * np.sin(d @ np.array([11, 23, 7]))
    b.v = d * f[:, None] * size * (1, 1, flat)
    return b


def noise2(x, y, s=0):
    return np.sin(x * .55 + s) * np.cos(y * .47 + s * 2) * .5 + .3 * np.sin(x * 1.3 + y * .9 + s) + .2 * np.sin(x * 2.4 - y * 2.1 + s * 3)


# ---------------------------------------------------------------- a set

class Place:
    def __init__(self, kit, k, seed, path=1.05, keep=(), chasm=None, meadow=None, dense=1.0, walls=True):
        """keep: [(x, y, radius)] left free of plants for cameras and traps. chasm: (near y, far y)."""
        self.kit, self.k, self.path, self.keep, self.chasm, self.meadow = kit, k, path, keep, chasm, meadow
        self.r = np.random.default_rng(seed)
        self.seed = seed
        c = self.col = bpy.data.collections.new(f"Set {k}")
        e = self.empty = bpy.data.objects.new(f"Set {k}", None)
        S.collection.objects.link(e)
        e.instance_type, e.instance_collection, e.location = "COLLECTION", c, O(k)
        t = np.linspace(-1, 1, 260)
        w = np.sign(t) * abs(t) ** 1.7 * 34
        yy = w if not chasm else np.unique(np.concatenate([w, np.linspace(chasm[1] - 1.2, chasm[0] + 1.2, 90)]))
        X, Y = np.meshgrid(w, yy)
        g = grid(np.stack([X, Y, self.z(X, Y)], -1))
        on = smooth(path * .95, path * .55, abs(X) + .18 * np.sin(Y * 2.1) + .10 * np.sin(X * 6 + Y * 4))
        if chasm:
            on = np.maximum(on, smooth(-.15, -.8, self.z(X, Y)))
        g.tint = np.stack([1 - on * .92, on, 0 * X, 1 + 0 * X], -1).reshape(-1, 4)
        self.add(kit.proto(f"Ground {k}", g, [kit.floor]))
        self.fill(dense, walls)

    def z(self, x, y):
        x, y = np.asarray(x, float), np.asarray(y, float)
        off = smooth(self.path, self.path + 2.6, abs(x))
        h = off * (.22 + .30 * noise2(x, y, self.seed)) + 1.7 * smooth(5, 16, abs(x))
        if self.chasm:
            a, b = self.chasm
            wob = .16 * np.sin(x * 2.3) + .10 * np.sin(x * 5.1 + 1)
            cut = smooth(a + wob, a - .45 + wob, y) * smooth(b - wob, b + .45 - wob, y)
            h = h * (1 - cut) - 15 * cut
        return h

    def add(self, me, loc=(0, 0, 0), rot=(0, 0, 0), scale=1.0):
        o = bpy.data.objects.new(f"{me.name} {self.k}", me)
        o.location, o.rotation_euler = loc, rot
        o.scale = (scale,) * 3 if np.isscalar(scale) else scale
        self.col.objects.link(o)
        return o

    def free(self, x, y, clear):
        if abs(x) < clear or any(math.hypot(x - a, y - b) < r for a, b, r in self.keep):
            return False
        if self.meadow is not None and y > self.meadow:
            return False
        return not (self.chasm and self.chasm[1] - .35 < y < self.chasm[0] + .35)

    def scatter(self, mes, n, clear, area, size=(.8, 1.3), sink=0.0, tilt=.12):
        r = self.r
        made = 0
        for _ in range(n * 12):
            if made >= n:
                break
            # thicker near the path, where the camera looks
            x = r.choice([-1, 1]) * (clear + r.exponential(area[0] * .38))
            y = r.uniform(*area[1:])
            if abs(x) > area[0] or not self.free(x, y, clear):
                continue
            made += 1
            s = r.uniform(*size)
            self.add(mes[r.integers(len(mes))], (x, y, float(self.z(x, y)) - sink * s), (r.normal(0, tilt), r.normal(0, tilt), r.uniform(0, math.tau)), s)

    def fill(self, q, walls):
        m, r = shapes(self.kit), self.r
        A = (13, -17, 13)
        self.scatter(m["grass"], int(520 * q), self.path * .93, (8, *A[1:]), (.7, 1.5))
        if self.meadow is not None:
            for _ in range(900):
                x, y = r.uniform(-9, 9), r.uniform(self.meadow, 12)
                if abs(x) > .75 + r.uniform(0, .5):
                    self.add(m["grass"][r.integers(4)], (x, y, float(self.z(x, y))), (0, 0, r.uniform(0, 6)), r.uniform(.6, 1.3))
        self.scatter(m["fern"], int(120 * q), self.path + .45, (11, *A[1:]), (.6, 1.35))
        self.scatter(m["broad"], int(95 * q), self.path + .65, (12, *A[1:]), (.7, 1.7))
        self.scatter(m["shroom"], int(26 * q), self.path + .10, (5, *A[1:]), (.7, 1.5))
        self.scatter(m["rock"], int(26 * q), self.path + .5, A, (.2, .7), .2, .4)
        if walls:
            made = []
            for _ in range(600):
                if len(made) >= int(46 * q):
                    break
                x, y = r.choice([-1, 1]) * r.uniform(3.2, 19), r.uniform(-24, 27)
                if not self.free(x, y, 3.0) or any(math.hypot(x - a, y - b) < 2.7 for a, b in made) or any(math.hypot(x - a, y - b) < c + 1.6 for a, b, c in self.keep):
                    continue
                made.append((x, y))
                s = r.uniform(.55, 1.15)
                self.add(m["trunk"][r.integers(3)], (x, y, float(self.z(x, y)) - .1), (r.normal(0, .04), r.normal(0, .04), r.uniform(0, 6)), (s, s, r.uniform(.9, 1.2)))
                for _ in range(2):
                    self.add(m["liana"][r.integers(2)], (x + r.uniform(-2.4, 2.4), y + r.uniform(-2, 2), r.uniform(5.5, 9)), (0, 0, r.uniform(0, 6)), r.uniform(.6, 1.3))
            for _ in range(int(78 * q)):
                x, y = r.uniform(-17, 17), r.uniform(-24, 25)
                if self.meadow is not None and y > self.meadow - 1:
                    continue
                self.add(m["canopy"][r.integers(2)], (x, y, r.uniform(8, 13) + (2.5 if abs(x) < 3 else 0)), (r.normal(0, .2), r.normal(0, .2), r.uniform(0, 6)), r.uniform(.8, 1.5))


_shapes = {}


def shapes(kit):
    if not _shapes:
        r = kit.rng
        L, st = kit.leaf, kit.stem
        P = kit.proto
        _shapes.update(
            grass=[P(f"Grass {i}", grass(r), [L[i % 3]]) for i in range(4)],
            fern=[P(f"Fern {i}", fern(r), [L[i], st]) for i in range(3)],
            broad=[P(f"Broadleaf {i}", broadleaf(r), [L[i], st]) for i in range(4)],
            shroom=[P(f"Mushrooms {i}", mushrooms(r), [kit.cap, kit.pale]) for i in range(3)],
            rock=[P(f"Rock {i}", boulder(r), [kit.rock], True) for i in range(3)],
            trunk=[P(f"Trunk {i}", trunk(r), [kit.bark]) for i in range(3)],
            canopy=[P(f"Canopy {i}", canopy(r), [L[3]]) for i in range(2)],
            liana=[P(f"Liana {i}", liana(r), [L[i], kit.dirt]) for i in range(2)])
    return _shapes


# ---------------------------------------------------------------- things that move

def empty(name, loc, parent=None, size=.1):
    e = bpy.data.objects.new(name, None)
    S.collection.objects.link(e)
    e.empty_display_size, e.location, e.parent = size, loc, parent
    return e


def curve(id_, path, pts, interp="BEZIER"):
    write_curves(id_, path, [p[0] for p in pts], np.array([p[1] for p in pts], float), interp)


def strength(m):
    """Where a glowing material keeps its brightness."""
    b = next(x for x in m.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
    return m.node_tree, f'nodes["{b.name}"].inputs[{list(b.inputs).index(b.inputs["Emission Strength"])}].default_value'


class Snapper:
    """A plant with jaws."""

    def __init__(self, kit, i, loc, heading, h=1.7, size=1.0):
        r = np.random.default_rng(i + 40)
        if "Snapper skin" not in bpy.data.materials:
            kit.mat("Snapper skin", "#4f7a2a", .45, bump=.2, bump_scale=14)
            kit.mat("Snapper mouth", "#b01f4e", .28, subsurface=.25)
            kit.mat("Snapper teeth", "#f2e8c0", .35)
            kit.glow("Snapper spots", "#ff7ab0", 2.2)
        M = [bpy.data.materials[n] for n in ("Snapper skin", "Snapper mouth", "Snapper teeth", "Snapper spots")]
        self.root = empty(f"Snapper {i}", loc)
        self.root.rotation_euler.z = heading
        q = np.linspace(0, 1, 14)[:, None]
        c = np.stack([.10 * np.sin(q[:, 0] * 5), .38 * np.sin(q[:, 0] * math.pi) * .9, h * q[:, 0]], -1)
        ps = [tube(c, np.linspace(.085, .045, 14) * size, n=12)]
        for j in range(3, 13):
            a = r.uniform(0, math.tau)
            ps.append(tube([c[j], c[j] + np.array([math.cos(a), math.sin(a), .3]) * .10], [.014, .002], n=6, mat=2))
        for a in range(7):
            t = a / 7 * math.tau
            ps.append(blade((0, 0, .02), (math.cos(t), math.sin(t), .55), .75 * size, .15, .7, .3, n=10))
        build_mesh(f"Snapper {i} stalk", Part.join(ps), M, self.root)
        self.head = empty(f"Snapper {i} head", tuple(c[-1]), self.root)
        self.jaws = []
        for sg in (1, -1):
            el = np.linspace(0, math.pi / 2, 14)[:, None]
            az = np.linspace(0, math.tau, 40, endpoint=False)[None]
            rim = np.array([.34, .44, .25]) * size

            def shell(k, el=el, az=az, sg=sg, rim=rim):
                x = np.cos(el) * np.sin(az) * rim[0] * k
                y = -np.cos(el) * np.cos(az) * rim[1] * k - rim[1] * .92
                return np.stack(np.broadcast_arrays(x, y, sg * np.sin(el) * rim[2] * k), -1)
            ps = [grid(shell(1.0), closed=True), grid(shell(.90), closed=True, mat=1)]
            a, b = shell(1.0)[0], shell(.90)[0]
            ps.append(grid(np.stack([a, (a + b) / 2 - (0, 0, sg * .012), b]), closed=True))
            for t in np.linspace(-2.25, 2.25, 17):
                p = np.array([math.sin(t) * rim[0] * .95, -math.cos(t) * rim[1] * .95 - rim[1] * .92, 0])
                o = np.array([math.sin(t), -math.cos(t), 0])
                ln = .17 * size * (.7 + .3 * math.cos(t))
                ps.append(tube([p, p + o * ln * .35 - (0, 0, sg * ln * .6), p + o * ln * .30 - (0, 0, sg * ln * 1.15)], [.020 * size, .013 * size, .002], n=7, mat=2))
            for _ in range(9):
                t, e = r.uniform(0, math.tau), r.uniform(.5, 1.4)
                p = np.array([math.cos(e) * math.sin(t) * rim[0], -math.cos(e) * math.cos(t) * rim[1] - rim[1] * .92, sg * math.sin(e) * rim[2]]) * (.89, .97, .89)
                ps.append(ball(p, (.020 * size,) * 3, 8, 6, mat=3))
            self.jaws.append(build_mesh(f"Snapper {i} jaw {sg}", Part.join(ps), M, self.head))
        self.parts = [x for x in S.objects if x.name.startswith(f"Snapper {i} ") and x.type == "MESH"]

    def aim(self, keys):
        """keys: [(frame, world point, pitch)]"""
        w = self.root.rotation_euler.z
        hx, hy = self.root.location.x, self.root.location.y
        a = np.unwrap([math.atan2(p[1] - hy, p[0] - hx) + math.pi / 2 - w for _, p, _ in keys])
        a = (a - a[0]) + ((a[0] + math.pi) % math.tau - math.pi)
        curve(self.head, "rotation_euler", [(f, (math.radians(t), 0, x)) for (f, _, t), x in zip(keys, a)])

    def bite(self, keys):
        """keys: [(frame, opening in degrees)]"""
        for o, sg in zip(self.jaws, (1, -1)):
            curve(o, "rotation_euler", [(f, (-sg * math.radians(d), 0, 0)) for f, d in keys], "LINEAR")


def creeper(name, pts, radius, keys, m, bud=None, tail=.55):
    """A vine that grows along its path. keys: [(frame, 0..1)]"""
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions, cu.bevel_depth, cu.bevel_resolution, cu.use_fill_caps, cu.resolution_u = "3D", radius, 4, True, 4
    s = cu.splines.new("NURBS")
    s.points.add(len(pts) - 1)
    n = len(pts)
    for i, p in enumerate(pts):
        s.points[i].co = (*p, 1)
        s.points[i].radius = 1 - tail * (i / n) ** 2 + .16 * math.sin(i * 1.7)
    s.use_endpoint_u = True
    cu.materials.append(m)
    o = bpy.data.objects.new(name, cu)
    S.collection.objects.link(o)
    curve(cu, "bevel_factor_end", keys)
    cu.bevel_factor_mapping_end = "SPLINE"
    return o


def guardian(kit, k, y):
    """A face as big as a house. Returns its parts; the mouth is a doorway when the jaw sinks."""
    r = np.random.default_rng(3)
    root = empty("Guardian", O(k, 0, y))
    eye = kit.glow("Guardian eyes", "#ffb03a", 0)
    dark = kit.mat("Guardian throat", "#1a0c12", .9)
    b = ball((0, 0, 0), (1, 1, 1), 220, 150)
    d = unit(b.v)
    x, z, front = d[:, 0], d[:, 2], smooth(-.1, .5, d[:, 1])
    f = np.ones(len(d))
    for _ in range(26):
        p, h = unit(r.normal(size=3)), r.uniform(.84, .97)
        c = d @ p
        f = np.minimum(f, np.where(c > .05, h / np.maximum(c, .05), 9))
    v = d * f[:, None] * (2.75, 2.2, 3.1)
    bump = (.62 * gauss(x / .13, (z - .02) / .26) + .30 * gauss(x / .20, (z + .20) / .11)  # nose
            + .50 * gauss((abs(x) - .38) / .30, (z - .37) / .10)  # brow
            - .72 * gauss((abs(x) - .37) / .17, (z - .17) / .13)  # sockets
            + .34 * gauss((abs(x) - .56) / .17, (z + .13) / .15) - .10 * gauss((abs(x) - .30) / .05, (z + .22) / .2))
    v[:, 1] += bump * front
    crack = .035 * np.sin(x * 23 + 3 * np.sin(z * 9)) * np.sin(z * 19 + 2 * np.sin(x * 11)) + .02 * np.sin(x * 51) * np.sin(z * 47)
    v += d * crack[:, None]
    v[:, 2] += 3.55
    cut = 2.02 + .06 * np.sin(v[:, 0] * 6)
    v[:, 2] = np.maximum(v[:, 2], cut)
    b.v = v
    ps = [b]
    for i, tx in enumerate(np.linspace(-1.15, 1.15, 6)):
        t = boulder(r, .22, 20, 14, 1.25)
        t.v += (tx, 1.92 - .18 * abs(tx) ** 2, 1.93 + .05 * (i % 2))
        ps.append(t)
    for sg in (-1, 1):  # cheeks that stand like gateposts
        t = boulder(r, 1.0, 60, 40, 1.35)
        t.v = t.v * (.78, 1.5, 1.0) + (sg * 2.02, .05, 1.0)
        ps.append(t)
    top = build_mesh("Guardian head", Part.join(ps), [kit.rock], root)
    jaw = ball((0, 0, 0), (1, 1, 1), 120, 60)
    q = unit(jaw.v)
    f = np.ones(len(q))
    for _ in range(18):
        p, h = unit(r.normal(size=3)), r.uniform(.84, .97)
        c = q @ p
        f = np.minimum(f, np.where(c > .05, h / np.maximum(c, .05), 9))
    jaw.v = q * f[:, None] * (1.80, 2.0, 1.5) + (0, .16, 1.0)
    jaw.v[:, 1] += .35 * gauss(q[:, 0] / .4, (q[:, 2] + .1) / .35) * smooth(0, .5, q[:, 1])
    jaw.v[:, 2] = np.minimum(jaw.v[:, 2], 1.86)
    ps = [jaw]
    for tx in np.linspace(-.9, .9, 5):
        t = boulder(r, .19, 20, 14, 1.2)
        t.v += (tx, 1.70 - .2 * abs(tx) ** 2, 1.84)
        ps.append(t)
    jaw = build_mesh("Guardian jaw", Part.join(ps), [kit.rock], root)
    eyes, brows = [], []
    for sg in (-1, 1):
        e = build_mesh(f"Guardian eye {sg}", ball((0, 0, 0), (.33, .16, .25), 28, 18), [eye], root)
        e.location = (sg * 1.02, 1.50, 4.12)
        eyes.append(e)
        s = boulder(r, .5, 40, 26)
        s.v = s.v * (1.45, .62, .50)
        w = build_mesh(f"Guardian brow {sg}", s, [kit.rock], root)
        w.location = (sg * 1.02, 1.98, 4.58)
        brows.append(w)
    ps = []
    for _ in range(60):  # ferns and moss it slept under
        a, e = r.uniform(0, math.tau), r.uniform(.75, 1.4)
        ps.append((a, e))
    m = shapes(kit)
    hair = []
    for i, (a, e) in enumerate(ps[:34]):
        o = bpy.data.objects.new(f"Guardian fern {i}", m["fern" if i % 3 else "broad"][i % 3])
        S.collection.objects.link(o)
        o.parent = root
        o.location = (math.cos(a) * math.cos(e) * 2.4, math.sin(a) * math.cos(e) * 1.9, 3.4 + math.sin(e) * 2.95)
        o.rotation_euler = (-math.sin(a) * math.cos(e) * .9, math.cos(a) * math.cos(e) * .9, a)
        o.scale = (r.uniform(.7, 1.2),) * 3
        hair.append(o)
    back = build_mesh("Guardian throat", ball((0, -.75, 1.0), (2.2, .5, 2.2), 30, 20), [dark], root)
    return dict(root=root, top=top, jaw=jaw, eyes=eyes, brows=brows, hair=hair, eye=eye, back=back, all=[top, jaw, *eyes, *brows, *hair, back])


def gem_shape(R=.13):
    """A rose-cut stone: table, crown, girdle and a pointed pavilion."""
    v, n = [], 10
    for ring, (rr, z) in enumerate(((.52, .52), (.86, .30), (1.0, .02), (.62, -.55))):
        for i in range(n):
            a = (i + .5 * (ring % 2)) / n * math.tau
            v.append((math.cos(a) * rr * R, math.sin(a) * rr * R, z * R * 1.25))
    v += [(0, 0, -1.15 * R * 1.25), (0, 0, .56 * R * 1.25)]
    f = []
    for g in range(3):
        for i in range(n):
            a, b, c, d = g * n + i, g * n + (i + 1) % n, (g + 1) * n + i, (g + 1) * n + (i + 1) % n
            f += [(a, c, b), (b, c, d)] if g % 2 == 0 else [(a, c, d), (a, d, b)]
    f += [(3 * n + i, 4 * n, 3 * n + (i + 1) % n) for i in range(n)] + [(i, (i + 1) % n, 4 * n + 1) for i in range(n)]
    return Part(np.array(v), f)


class Firefly:
    def __init__(self, kit, R=.036):
        self.kit = kit
        root = self.root = empty("Jugnu", (0, 0, 0))
        self.lamp = kit.mat("Jugnu light", "#ffcf5e", .4, subsurface=.3)
        b = next(x for x in self.lamp.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
        b.inputs["Emission Color"].default_value = (1, .55, .10, 1)
        M = [kit.mat("Jugnu coat", "#4a2f24", .45), self.lamp, kit.mat("Jugnu eyes", "#0e0806", .1, coat=1), kit.glow("Jugnu eye shine", "#ffffff", 3)]
        ps = [ball((0, .9 * R, -.35 * R), (.80 * R, 1.15 * R, .80 * R), 24, 16, mat=1), ball((0, 0, 0), (.62 * R, .6 * R, .55 * R), 20, 14), ball((0, -.75 * R, .42 * R), (.78 * R, .70 * R, .70 * R), 26, 18)]
        for s in (-1, 1):
            ps += [ball((s * .36 * R, -1.28 * R, .52 * R), (.27 * R, .16 * R, .34 * R), 18, 12, mat=2), ball((s * .36 * R + .09 * R, -1.43 * R, .66 * R), (.085 * R,) * 3, 10, 8, mat=3),
                   tube([(s * .22 * R, -.8 * R, 1.0 * R), (s * .45 * R, -1.1 * R, 1.55 * R), (s * .75 * R, -1.45 * R, 1.75 * R)], .045 * R, n=6), ball((s * .78 * R, -1.48 * R, 1.77 * R), (.12 * R,) * 3, 10, 8, mat=1)]
        self.body = build_mesh("Jugnu body", Part.join(ps), M, root)
        wing = kit.mat("Jugnu wings", "#ffe9c4", .2, alpha=.45)
        self.wings = []
        for s in (-1, 1):
            p = Part.join([blade((0, 0, 0), (s, .55, .45), 2.3 * R, .62 * R, .1, .05, n=9), blade((0, .2 * R, 0), (s, 1.3, .1), 1.7 * R, .48 * R, .1, .05, n=9)])
            w = build_mesh(f"Jugnu wing {s}", p, [wing], root)
            w.location = (s * .15 * R, .1 * R, .5 * R)
            d = w.driver_add("rotation_euler", 1).driver
            d.expression = f"{s} * (.25 + .55 * sin(frame * 2.4))"
            self.wings.append(w)
            w.visible_shadow = False
        self.body.visible_shadow = False
        kit.K.light_add(type="POINT", name="Jugnu glow", location=[0, 0, 0], energy=1, color="#ffb347", size=.06)
        self.light = bpy.data.objects["Jugnu glow"]
        self.light.parent = root
        self.light.location = (0, -.06, .06)
        self.parts = [self.body, *self.wings, self.light]

    def power(self, keys):
        curve(*strength(self.lamp), [(f, 3.2 * v) for f, v in keys])
        curve(self.light.data, "energy", [(f, 1.6 * v) for f, v in keys])


def shaft(kit, k, x, y, r0=.5, r1=1.5, h=12, lean=(.18, .1), power=.5, color="#bfe8d0"):
    """A sunbeam: a soft cone that glows most where you look through its middle."""
    name = f"Beam {k} {x:.1f} {y:.1f}"
    m = kit.glow(name, color, power)
    nt = m.node_tree
    b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    em, tr, add, lw, uv, sep = (nt.nodes.new(t) for t in ("ShaderNodeEmission", "ShaderNodeBsdfTransparent", "ShaderNodeAddShader", "ShaderNodeLayerWeight", "ShaderNodeTexCoord", "ShaderNodeSeparateXYZ"))
    em.name = "beam"
    em.inputs[0].default_value = rgba(color)
    lw.inputs[0].default_value = .5

    def math_(op, a, c):
        q = nt.nodes.new("ShaderNodeMath")
        q.operation = op
        for s, v in zip(q.inputs, (a, c)):
            if isinstance(v, (int, float)):
                s.default_value = v
            else:
                nt.links.new(v, s)
        return q.outputs[0]
    nt.links.new(uv.outputs["UV"], sep.inputs[0])
    p = nt.nodes.new("ShaderNodeValue")
    p.name = "power"
    p.outputs[0].default_value = power
    face = math_("POWER", math_("SUBTRACT", 1.0, lw.outputs["Facing"]), 2.6)
    fade = math_("POWER", sep.outputs[1], 1.3)
    nt.links.new(math_("MULTIPLY", math_("MULTIPLY", face, fade), p.outputs[0]), em.inputs[1])
    nt.links.new(em.outputs[0], add.inputs[0])
    nt.links.new(tr.outputs[0], add.inputs[1])
    nt.links.new(add.outputs[0], out.inputs[0])
    nt.nodes.remove(b)
    m.surface_render_method = "BLENDED"
    m.use_backface_culling = True
    q, th = np.linspace(0, 1, 14)[:, None], np.linspace(0, math.tau, 48, endpoint=False)[None]
    rad = r1 + (r0 - r1) * q
    g = grid(np.stack(np.broadcast_arrays(np.cos(th) * rad + lean[0] * h * q, np.sin(th) * rad + lean[1] * h * q, q * h - .1), -1), closed=True)
    o = build_mesh(name, g, [m])
    o.location = O(k, x, y)
    o.visible_shadow = False
    o["nofog"] = 1
    return o
