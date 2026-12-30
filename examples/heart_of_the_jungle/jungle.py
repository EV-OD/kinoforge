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
from kinoforge.tools import nature as N
from kinoforge.tools.character import build_mesh
from kinoforge.tools.nature import boulder, card, plant_material, trunk, vine  # noqa: F401  (the film uses some of these through this file)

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
        g.interface.new_socket("Alpha", in_out="INPUT", socket_type="NodeSocketFloat").default_value = 1  # no mist in the holes of a leaf picture
        g.interface.new_socket("Shader", in_out="OUTPUT", socket_type="NodeSocketShader")
        N = lambda t, n=None: self._n(t, n)  # noqa: E731
        i, o, cam, geo, sep = N("NodeGroupInput"), N("NodeGroupOutput"), N("ShaderNodeCameraData"), N("ShaderNodeNewGeometry"), N("ShaderNodeSeparateXYZ")
        self.dens, self.low, self.high = N("ShaderNodeValue", "density"), N("ShaderNodeRGB", "low"), N("ShaderNodeRGB", "high")
        L = g.links.new
        far = self._m("SUBTRACT", cam.outputs["View Distance"], 3.0)
        far = self._m("MAXIMUM", far, 0.0)
        # thicker near the ground, in slow drifting banks
        bank = N("ShaderNodeTexNoise", "banks")
        bank.noise_dimensions = "4D"
        bank.inputs["Scale"].default_value, bank.inputs["Detail"].default_value = .32, 2
        L(geo.outputs["Position"], bank.inputs["Vector"])
        d = bank.inputs["W"].driver_add("default_value").driver
        d.expression = "frame / 190"
        low = self._m("EXPONENT", self._m("MULTIPLY", self._m("MAXIMUM", sep.outputs[2], 0.0), -1.5), 0)
        pit = N("ShaderNodeMapRange")  # but clear down in a chasm, so its depth shows
        L(sep.outputs[2], pit.inputs[0])
        pit.inputs[1].default_value, pit.inputs[2].default_value = -1.0, -.1
        low = self._m("MULTIPLY", low, pit.outputs[0])
        thick = self._m("ADD", self._m("MULTIPLY", self._m("MULTIPLY", low, bank.outputs[0]), 3.2), 1.0)
        ex = self._m("EXPONENT", self._m("MULTIPLY", self._m("MULTIPLY", self._m("MULTIPLY", far, self.dens.outputs[0]), thick), -1.0), 0)
        a = self._m("MULTIPLY", self._m("SUBTRACT", 1.0, ex), i.outputs[1])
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
            if "map cut" in nt.nodes:
                nt.links.new(nt.nodes["map cut"].outputs[0], x.inputs[1])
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
        self.bark, self.rock = plant_material("Plant bark"), plant_material("Plant stone")
        # the ground: fallen leaves, a trodden muddy path where the mesh is painted green, moss where it is painted blue
        K.material_maps(material="Jungle floor", kind="forest_floor", tile=1.25, normal_strength=1.3, displacement=.03)
        K.material_layer(material="Jungle floor", kind="moss", where="paint", channel=2, amount=.55, softness=.30, tile=.55)
        K.material_layer(material="Jungle floor", kind="mud", where="paint", channel=1, amount=.52, softness=.22, tile=1.35, relief=1.4)
        self.floor = bpy.data.materials["Jungle floor"]
        self.stem = plant_material("Plant stem")
        self.dirt = plant_material("Plant vine")

    def mat(self, name, color, rough=.8, **more):
        self.K.material_set(name=name, color=color, roughness=rough, more=more or None)
        return bpy.data.materials[name]

    def glow(self, name, color, strength):
        self.K.material_set(name=name, color="#000000", emission=color, emission_strength=strength)
        return bpy.data.materials[name]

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


def flower(r, n=7):
    ps = []
    for ring, (e, ln) in enumerate(((.35, .13), (.85, .10))):
        for i in range(n):
            a = (i + ring * .5) / n * math.tau
            ps.append(blade((0, 0, 0), (math.cos(a) * math.cos(e), math.sin(a) * math.cos(e), math.sin(e)), ln, .030, .30, .3, n=7))
    ps.append(ball((0, 0, .03), (.020, .020, .018), 10, 7, mat=1))
    return Part.join(ps)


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
        t = np.linspace(-1, 1, 380)
        w = np.sign(t) * abs(t) ** 2.2 * 34
        yy = w if not chasm else np.unique(np.concatenate([w, np.linspace(chasm[1] - 1.2, chasm[0] + 1.2, 110)]))
        X, Y = np.meshgrid(w, yy)
        g = grid(np.stack([X, Y, self.z(X, Y)], -1))
        on = smooth(path * .95, path * .55, abs(X) + .18 * np.sin(Y * 2.1) + .10 * np.sin(X * 6 + Y * 4))
        if chasm:
            on = np.maximum(on, smooth(-.15, -.8, self.z(X, Y)))
        edge = np.exp(-((abs(X) - path * 1.15 + .2 * np.sin(Y * 1.7 + 1)) / .42) ** 2) * (.55 + .45 * np.sin(Y * 1.1 + X * 2)) + .35 * smooth(.2, .9, noise2(X * 1.4, Y * 1.4, seed + 3))
        g.tint = np.stack([0 * X, np.clip(on, 0, 1), np.clip(edge, 0, 1) * (1 - on), 1 + 0 * X], -1).reshape(-1, 4)
        self.add(kit.proto(f"Ground {k}", g, [kit.floor]))
        self.fill(dense, walls)

    def z(self, x, y):
        x, y = np.asarray(x, float), np.asarray(y, float)
        off = smooth(self.path, self.path + 2.6, abs(x))
        rut = .035 * np.exp(-((abs(x) - self.path * .42) / .16) ** 2) + .012 * np.sin(x * 7 + y * 3) * np.sin(y * 5.3 - x * 2)
        h = -rut * (1 - off) + off * (.22 + .30 * noise2(x, y, self.seed)) + 1.7 * smooth(5, 16, abs(x))
        if self.chasm:
            a, b = self.chasm
            wob = .16 * np.sin(x * 2.3) + .10 * np.sin(x * 5.1 + 1)
            cut = smooth(a + wob, a - .45 + wob, y) * smooth(b - wob, b + .45 - wob, y)
            h = h * (1 - cut) - 15 * cut
        return h

    def add(self, me, loc=(0, 0, 0), rot=(0, 0, 0), scale=1.0):
        o = bpy.data.objects.new(f"{me.name} {self.k}", me)
        o.location, o.rotation_euler = loc, rot
        if me.name.startswith(("Grass", "Litter", "Pebble")):
            o.visible_shadow = False  # too small to miss, and thousands of them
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
        self.scatter(m["grass"], int(760 * q), self.path * .90, (6, *A[1:]), (.6, 1.6))
        self.scatter(m["litter"], int(210 * q), self.path * .05, (3.2, *A[1:]), (.6, 1.5), tilt=.05)
        self.scatter(m["bush"], int(70 * q), self.path + .75, (10, *A[1:]), (.6, 1.6), .05)
        if self.meadow is not None:
            for _ in range(900):
                x, y = r.uniform(-9, 9), r.uniform(self.meadow, 12)
                if abs(x) > .75 + r.uniform(0, .5):
                    self.add(m["grass"][r.integers(4)], (x, y, float(self.z(x, y))), (0, 0, r.uniform(0, 6)), r.uniform(.6, 1.3))
        self.scatter(m["fern"], int(120 * q), self.path + .45, (11, *A[1:]), (.6, 1.35))
        self.scatter(m["broad"], int(95 * q), self.path + .65, (12, *A[1:]), (.7, 1.7))
        self.scatter(m["shroom"], int(26 * q), self.path + .10, (5, *A[1:]), (.7, 1.5))
        self.scatter(m["rock"], int(30 * q), self.path + .45, A, (.2, .7), .2, .4)
        self.scatter(m["pebble"], int(70 * q), self.path * .55, (2.2, *A[1:]), (.02, .075), .1, .5)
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
                self.add(m["trunk"][r.integers(len(m["trunk"]))], (x, y, float(self.z(x, y)) - .1), (r.normal(0, .04), r.normal(0, .04), r.uniform(0, 6)), (s, s, r.uniform(.9, 1.2)))
                for _ in range(2):
                    self.add(m["liana"][r.integers(len(m["liana"]))], (x + r.uniform(-2.4, 2.4), y + r.uniform(-2, 2), r.uniform(5.5, 9)), (0, 0, r.uniform(0, 6)), r.uniform(.6, 1.3))
            if self.meadow is not None:  # a far line of trees beyond the meadow
                for i in range(22):
                    self.add(m["canopy"][i % len(m["canopy"])], ((i - 10.5) * 1.9 + r.uniform(-.6, .6), 25 + r.uniform(0, 5), r.uniform(1.2, 3.0)), (0, 0, r.uniform(0, 6)), r.uniform(1.0, 1.5))
            for y0 in (-22, 21):  # the path never ends in empty air
                if self.meadow is None or y0 < 0:
                    for i in range(9):  # undergrowth and low branches close the gaps between the trunks
                        self.add(m["canopy"][i % len(m["canopy"])], ((i - 4) * 1.7 + r.uniform(-.7, .7), y0 - math.copysign(r.uniform(0, 1.5), y0), r.uniform(1.0, 5.5)), (r.normal(0, .3), r.normal(0, .3), r.uniform(0, 6)), r.uniform(.8, 1.3))
                    for i in range(6):
                        x, y, s = (i - 2.5) * 2.2 + r.uniform(-.9, .9), y0 + math.copysign(r.uniform(0, 6), y0), r.uniform(.3, .9)
                        self.add(m["trunk"][r.integers(len(m["trunk"]))], (x, y, float(self.z(x, y)) - .1), (0, 0, r.uniform(0, 6)), (s, s, 1.1))
            for _ in range(int(78 * q)):
                x, y = r.uniform(-17, 17), r.uniform(-24, 25)
                if self.meadow is not None and y > self.meadow + 1.5:
                    continue
                self.add(m["canopy"][r.integers(len(m["canopy"]))], (x, y, r.uniform(8, 13) + (2.5 if abs(x) < 3 else 0)), (r.normal(0, .2), r.normal(0, .2), r.uniform(0, 6)), r.uniform(.8, 1.5))


_shapes = {}


def shapes(kit):
    if not _shapes:
        P = N.plant_mesh
        _shapes.update({k: [P(kind, f"{label} {i}", 10 * i + 3) for i in range(n)] for k, kind, label, n in (
            ("grass", "grass", "Grass", 5), ("fern", "fern", "Fern", 4), ("broad", "broadleaf", "Broadleaf", 4), ("bush", "bush", "Bush", 3), ("shroom", "mushrooms", "Mushrooms", 3),
            ("rock", "boulder", "Rock", 4), ("trunk", "tree_trunk", "Trunk", 3), ("canopy", "canopy", "Canopy", 3), ("liana", "liana", "Liana", 3), ("litter", "fallen_leaves", "Litter", 5))})
        _shapes["pebble"] = [P("boulder", f"Pebble {i}", 50 + i, n=16, m=10) for i in range(4)]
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
            K = kit.K
            K.material_maps(material="Snapper skin", kind="vine", tile=.5, projection="uv", colors=["#1d2c0c", "#93a53c"], normal_strength=1.5)
            K.material_layer(material="Snapper skin", kind="leather", where="paint", channel=0, amount=.5, softness=.55, tile=.12, colors=["#3a0a1c", "#b0304a"])
            K.material_maps(material="Snapper mouth", kind="skin", tile=.22, projection="uv", colors=["#4a0618", "#d8405f"], normal_strength=2)
            for m_, wet in (("Snapper mouth", .8), ("Snapper skin", .25)):
                b_ = next(x for x in bpy.data.materials[m_].node_tree.nodes if x.type == "BSDF_PRINCIPLED")
                b_.inputs["Coat Weight"].default_value, b_.inputs["Coat Roughness"].default_value = wet, .12
                b_.inputs["Subsurface Weight"].default_value, b_.inputs["Subsurface Scale"].default_value = .18, .03
            kit.mat("Snapper teeth", "#e9ddb0", .28, subsurface=.2, coat=.5)
            kit.glow("Snapper spots", "#ff7ab0", 1.3)
        M = [bpy.data.materials[n] for n in ("Snapper skin", "Snapper mouth", "Snapper teeth", "Snapper spots")] + [plant_material("Plant heart leaf")]
        self.size = size
        self.root = empty(f"Snapper {i}", loc)
        self.root.rotation_euler.z = heading
        q = np.linspace(0, 1, 14)[:, None]
        c = np.stack([.10 * np.sin(q[:, 0] * 5), .38 * np.sin(q[:, 0] * math.pi) * .9, h * q[:, 0]], -1)
        ps = []
        for a in range(7):
            t = a / 7 * math.tau + r.uniform(-.2, .2)
            ps.append(card((0, 0, .02), (math.cos(t), math.sin(t), r.uniform(.4, .8)), .8 * size, .34, .7, .22, 10, 5, mat=4, curl=.3, shape="heart"))
        ps.append(ball((0, 0, .02), (.17 * size, .17 * size, .10 * size), 24, 12))
        build_mesh(f"Snapper {i} base", Part.join(ps), M, self.root)
        st = vine(f"Snapper {i} stalk", c, .085 * size, [M[0], plant_material("Plant leaf")], leaves=5, cords=4, tail=.35, thorns=34, seed=i, leaf=.16)
        st.parent = self.root
        self.head = empty(f"Snapper {i} head", tuple(c[-1]), self.root)
        self.jaws = []
        for sg in (1, -1):
            el = np.linspace(0, math.pi / 2, 30)[:, None]
            az = np.linspace(0, math.tau, 96, endpoint=False)[None]
            rim = np.array([.34, .44, .25]) * size
            ph = r.uniform(0, 6)

            def shell(k, inner, el=el, az=az, sg=sg, rim=rim, ph=ph):
                if inner:  # ridged gums and a soft palate
                    q = 1 + .030 * np.sin(el * 26) * np.cos(el) + .02 * np.sin(az * 9 + ph)
                else:  # swollen ribs, warts, a puckered lip
                    q = (1 + .040 * np.cos(az * 11 + .5 * np.sin(el * 5)) * np.sin(el * 2) ** .7 + .018 * np.sin(az * 23 + el * 17 + ph) * np.sin(el * 13 + ph)
                         + .10 * np.exp(-(el / .10) ** 2) * (1 + .25 * np.sin(az * 31)))
                x = np.cos(el) * np.sin(az) * rim[0] * k * q
                y = -np.cos(el) * np.cos(az) * rim[1] * k * q - rim[1] * .92
                return np.stack(np.broadcast_arrays(x, y, sg * np.sin(el) * rim[2] * k * q), -1)
            uv = np.stack(np.broadcast_arrays(az / math.tau * 4, el / math.pi * 2), -1)
            out, inn = grid(shell(1.0, False), uv, closed=True), grid(shell(.88, True), uv, closed=True, mat=1)
            out.wrap[:] = inn.wrap[:] = 4
            blush = np.broadcast_to(np.exp(-(el / .42) ** 2) * .9 + .15 * np.sin(az * 11), (30, 96)).ravel()  # red round the lips
            out.tint = np.stack([np.clip(blush, 0, 1), 0 * blush, 0 * blush, 1 + 0 * blush], -1)
            ps = [out, inn]
            a, b = shell(1.0, False)[0], shell(.88, True)[0]
            ps.append(grid(np.stack([a, a * .6 + b * .4 - (0, 0, sg * .022 * size), a * .3 + b * .7 - (0, 0, sg * .020 * size), b]), closed=True, mat=1))
            for t in np.linspace(-2.3, 2.3, 25):  # long outer fangs and a second row behind
                for row, (kr, big) in enumerate(((.96, 1.0), (.84, .55))):
                    tt = t + row * .09 + r.uniform(-.03, .03)
                    p = np.array([math.sin(tt) * rim[0] * kr, -math.cos(tt) * rim[1] * kr - rim[1] * .92, 0])
                    o = np.array([math.sin(tt), -math.cos(tt), 0])
                    ln = .16 * size * big * (.65 + .35 * math.cos(tt)) * r.uniform(.75, 1.2)
                    dn = np.array([0, 0, -sg * ln])
                    ps.append(tube([p - dn * .1, p + o * ln * .22 + dn * .35, p + o * ln * .30 + dn * .75, p + o * ln * .18 + dn * 1.15], np.array([.017, .013, .008, .0012]) * size * (.6 + .4 * big), n=8, mat=2))
            if sg < 0:  # a tongue that lolls
                q_ = np.linspace(0, 1, 16)
                tg = tube(np.stack([.04 * np.sin(q_ * 5) * size, -rim[1] * (.5 + 1.1 * q_), -rim[2] * (.62 - .55 * np.sin(q_ * 2.4))], -1), np.interp(q_, [0, .6, 1], [.075, .06, .014]) * size, flat=.42, n=18, up=(0, 0, 1), mat=1)
                ps.append(tg)
            for _ in range(11):
                t, e = r.uniform(0, math.tau), r.uniform(.5, 1.4)
                p = np.array([math.cos(e) * math.sin(t) * rim[0], -math.cos(e) * math.cos(t) * rim[1] - rim[1] * .92, sg * math.sin(e) * rim[2]]) * (.87, .95, .87)
                ps.append(ball(p, (.014 * size * r.uniform(.6, 1.3),) * 3, 8, 6, mat=3))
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


def cracks(d, r, seeds, width):
    """0 on a crack, 1 between: cells on a ball."""
    c = unit(r.normal(size=(seeds, 3)))
    w = d + .05 * np.sin(d[:, [1, 2, 0]] * 17) + .03 * np.sin(d[:, [2, 0, 1]] * 31)
    m = np.sort(np.arccos(np.clip(unit(w) @ c.T, -1, 1)), 1)
    return smooth(0, width, m[:, 1] - m[:, 0])


def guardian(kit, k, y):
    """A face as big as a house. Returns its parts; the mouth is a doorway when the jaw sinks."""
    r = np.random.default_rng(3)
    root = empty("Guardian", O(k, 0, y))
    eye = kit.glow("Guardian eyes", "#ffb03a", 0)
    dark = kit.mat("Guardian throat", "#1a0c12", .9)
    b = ball((0, 0, 0), (1, 1, 1), 340, 230)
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
    big, fine = cracks(d, r, 46, .07), cracks(d, r, 230, .035)
    v += d * (-.13 * (1 - big) - .045 * (1 - fine) + .03 * np.sin(d @ (13, 7, 11)) * np.sin(d @ (5, 17, 9)))[:, None]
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
    jaw = ball((0, 0, 0), (1, 1, 1), 260, 130)
    q = unit(jaw.v)
    f = np.ones(len(q))
    for _ in range(18):
        p, h = unit(r.normal(size=3)), r.uniform(.84, .97)
        c = q @ p
        f = np.minimum(f, np.where(c > .05, h / np.maximum(c, .05), 9))
    jaw.v = q * f[:, None] * (1.80, 2.0, 1.5) + (0, .16, 1.0)
    jaw.v += q * (-.11 * (1 - cracks(q, r, 30, .08)) - .04 * (1 - cracks(q, r, 150, .04)))[:, None]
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
    for i in range(17):  # roots and creepers hang from its brow and cheeks
        a = r.uniform(.15, math.pi - .15)
        o = bpy.data.objects.new(f"Guardian creeper {i}", m["liana"][i % 3])
        S.collection.objects.link(o)
        o.parent = root
        e = r.uniform(.1, .8)
        x_ = math.cos(a) * math.cos(e) * 2.85
        o.location = (x_, math.sin(a) * math.cos(e) * 2.35, 3.55 + math.sin(e) * 3.0)
        o.rotation_euler.z = r.uniform(0, 6)
        o.scale = (.75, .75, r.uniform(.12, .26) * (.6 if abs(x_) < 1.5 else 1.3))
        hair.append(o)
    nt = eye.node_tree  # fire behind the eye: bright at the centre, embers at the rim
    b_ = next(x for x in nt.nodes if x.type == "BSDF_PRINCIPLED")
    lw, ramp, nz, ad = (nt.nodes.new(t) for t in ("ShaderNodeLayerWeight", "ShaderNodeValToRGB", "ShaderNodeTexNoise", "ShaderNodeMath"))
    lw.inputs[0].default_value, nz.inputs["Scale"].default_value = .5, 9
    ad.operation, ad.inputs[1].default_value = "MULTIPLY_ADD", .5
    nt.links.new(nz.outputs[0], ad.inputs[0])
    nt.links.new(lw.outputs["Facing"], ad.inputs[2])
    nt.links.new(ad.outputs[0], ramp.inputs[0])
    el_ = ramp.color_ramp.elements
    el_[0].position, el_[0].color, el_[1].position, el_[1].color = .28, rgba("#fff0b8"), 1.0, rgba("#5a0f00")
    el_.new(.55).color = rgba("#ff9a22")
    nt.links.new(ramp.outputs[0], b_.inputs["Emission Color"])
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
            root["flap"] = 1.0  # 0 = folded
            d = w.driver_add("rotation_euler", 1).driver
            q = d.variables.new()
            q.name, q.type = "flap", "SINGLE_PROP"
            q.targets[0].id, q.targets[0].data_path = root, '["flap"]'
            d.expression = f"{s} * (.25 + .55 * flap * sin(frame * 2.4))"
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
