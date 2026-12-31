"""What makes the place romantic: rhododendron trees in flower, an arch of roses over the bench, candles, lotus lamps on the
pool, lanterns, falling petals, and a café and a table that somebody took a long time over."""

import math
from pathlib import Path

import bpy
import cafe as C
import jungle as J
import numpy as np
from cafe import BENCH, CHOC, FALL_X, POOL, SEAT, TABLE, TOP, O, curve, link
from town import box, lathe, lit_object

from kinoforge.core.figure import Part, ball, grid, smooth, tube
from kinoforge.core.util import color as rgba
from kinoforge.tools.character import build_mesh

S = bpy.context.scene
TREES = ((3.75, 5.5, 1.1, .4), (-3.7, 5.3, 1.05, 2.2), (5.0, .6, 1.2, 4.0), (4.7, -3.6, 1.0, 1.2), (-2.75, -5.0, 1.0, 5.2), (-5.6, 3.0, 1.2, 3.1))


def shader(m):
    return next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")


def grain(m, scale, bump=.3, second=None, amount=.5, depth=.002, stretch=(1, 1, 1)):
    """Small unevenness, in the surface and in its colour: nothing real is one flat colour."""
    nt, b = m.node_tree, shader(m)
    N, L = nt.nodes.new, nt.links.new
    tc, mp, nz, bp = N("ShaderNodeTexCoord"), N("ShaderNodeMapping"), N("ShaderNodeTexNoise"), N("ShaderNodeBump")
    mp.inputs["Scale"].default_value = stretch
    nz.inputs["Scale"].default_value, nz.inputs["Detail"].default_value, nz.inputs["Roughness"].default_value = scale, 5, .6
    bp.inputs["Strength"].default_value, bp.inputs["Distance"].default_value = bump, depth
    L(tc.outputs["Object"], mp.inputs[0])
    L(mp.outputs[0], nz.inputs["Vector"])
    L(nz.outputs[0], bp.inputs["Height"])
    L(bp.outputs[0], b.inputs["Normal"])
    if second:
        mix, ramp = N("ShaderNodeMix"), N("ShaderNodeMapRange")
        mix.data_type = "RGBA"
        ramp.inputs[1].default_value, ramp.inputs[2].default_value, ramp.inputs[4].default_value = .38, .66, amount
        mix.inputs[6].default_value, mix.inputs[7].default_value = b.inputs["Base Color"].default_value, rgba(second)
        L(nz.outputs[0], ramp.inputs[0])
        L(ramp.outputs[0], mix.inputs[0])
        L(mix.outputs[2], b.inputs["Base Color"])
    return m


def turned(part, rot=0.0, loc=(0, 0, 0), scale=1.0, tip=0.0):
    c, s = math.cos(tip), math.sin(tip)
    part.v = part.v * scale @ np.array([[c, 0, -s], [0, 1, 0], [s, 0, c]])
    c, s = math.cos(rot), math.sin(rot)
    part.v = part.v @ np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]]) + np.asarray(loc, float)
    return part


def rose(r, petals=19, mat=0):
    """Petals wound round a bud, each one opening wider than the last."""
    ps = []
    for i in range(petals):
        q = i / (petals - 1)
        a, rad, h = i * 2.39996, .006 + .036 * q ** 1.1, .062 - .016 * q
        half = .55 + .62 * (1 - q)
        u, v = np.meshgrid(np.linspace(-1, 1, 7), np.linspace(0, 1, 6))
        w = half * np.sin(np.pi * (.16 + .70 * v)) ** .7
        out = rad * (.55 + .45 * v) + .030 * q * smooth(.45, 1, v) ** 2 + .004 * np.cos(u * 3 + i)
        z = h * v - .020 * q * smooth(.65, 1, v) ** 2 - .006 * u ** 2 * v
        ps.append(grid(np.stack([np.cos(a + u * w) * out, np.sin(a + u * w) * out, z], -1), mat=mat))
    for i in range(5):  # sepals
        a = i / 5 * math.tau
        ps.append(J.blade((0, 0, .002), (math.cos(a), math.sin(a), .25), .045, .008, .5, .2, n=5, mat=mat + 1))
    return Part.join(ps)


def truss(r, n=11):
    """The ball of flowers at the end of a rhododendron twig, in its ring of leathery leaves."""
    ps = []
    for i in range(n):
        z = 1 - (i + .5) / n * 1.05
        a, s = i * 2.39996, math.sqrt(max(0, 1 - z * z))
        d = np.array([s * math.cos(a), s * math.sin(a), max(z, -.05) + .15])
        d /= np.linalg.norm(d)
        x = np.cross(d, (0, 0, 1) if abs(d[2]) < .9 else (1, 0, 0))
        x /= np.linalg.norm(x)
        y, base = np.cross(d, x), d * .035
        for k in range(5):  # a bell of five lobes
            t = k / 5 * math.tau + a
            e = x * math.cos(t) + y * math.sin(t)
            ps.append(J.blade(base, d * .72 + e * .70, .072, .023, .10, .35, n=5, up=tuple(d)))
        ps.append(tube([base, base + d * .055], [.0022, .0008], n=4, caps=False, mat=1))
    for i in range(8):
        a = i / 8 * math.tau + r.normal(0, .1)
        ps.append(J.blade((0, 0, -.01), (math.cos(a), math.sin(a), r.uniform(-.05, .30)), r.uniform(.13, .19), .026, .45, .25, n=6, mat=2))
    return Part.join(ps)


def tree(r):
    """A low, wide, crooked tree. Returns (wood, [(tip, direction)])."""
    ps, tips = [], []

    def limb(p, d, ln, rad, depth):
        q, pts, dd = 7, [np.array(p, float)], np.array(d, float)
        for _ in range(q):
            dd = dd + r.normal(0, .13, 3) + (0, 0, .05)
            dd /= np.linalg.norm(dd)
            pts.append(pts[-1] + dd * ln / q)
        ps.append(tube(np.array(pts), np.linspace(rad, rad * .58, q + 1), n=10 if depth < 2 else 6))
        if depth == 3:
            tips.append((pts[-1], dd))
            tips.append((pts[4], dd + r.normal(0, .6, 3)))
            return
        for i in range((4, 3, 3)[depth]):
            a = i / (4, 3, 3)[depth] * math.tau + r.uniform(0, 1.2)
            side = np.array([math.cos(a), math.sin(a), 0])
            limb(pts[-1 - (i % 2)], dd * .55 + side * (.95, .85, .8)[depth] + (0, 0, .12), ln * (.80, .66, .62)[depth], rad * .52, depth + 1)

    limb((0, 0, -.15), (.12, 0, 1), 1.75, .115, 0)
    return Part.join(ps), tips


def candle(kit):
    """(glass jar, wax, flame) meshes, standing on their own foot."""
    jar = lathe(20, [(.036, 0), (.040, .004), (.041, .085), (.038, .092), (.036, .090), (.037, .008), (.004, .007)])
    wax = lathe(18, [(.033, .008), (.034, .050), (.030, .053), (.004, .049)])
    wick = tube([(0, 0, .048), (.001, 0, .062)], .0014, n=5, mat=1)
    fl = lathe(12, [(.0010, 0), (.0060, .006), (.0072, .014), (.0045, .027), (.0008, .042)])
    fl.v[:, 2] += .058
    return (kit.proto("Candle jar", jar, [kit.mat("Candle glass", "#ffe9cf", .05, alpha=.20, specular=.8)]),
            kit.proto("Candle wax", Part.join([wax, wick]), [kit.mat("Wax", "#ffd9a6", .5, subsurface=.5, emission="#ff9a40", emission_strength=.55), kit.iron]),
            kit.proto("Candle flame", fl, [kit.glow("Candle flame", "#ffb14d", 13)]))


def lotus(r):
    ps = []
    for ring, (n, e, ln, w) in enumerate(((9, .22, .150, .036), (8, .62, .125, .032), (6, 1.05, .095, .026))):
        for i in range(n):
            a = (i + ring * .5) / n * math.tau
            ps.append(J.blade((0, 0, .012), (math.cos(a) * math.cos(e), math.sin(a) * math.cos(e), math.sin(e)), ln, w, -.18, .45, n=7))
    ps.append(lathe(16, [(.004, .012), (.030, .014), (.034, .034), (.026, .032), (.004, .026)], 1))
    ps.append(lathe(28, [(.004, .003), (.13, .003), (.17, .008), (.165, .002), (.004, .001)], 2))
    return Part.join(ps)


def _curves(o):
    return [c for layer in o.animation_data.action.layers for strip in layer.strips for bag in strip.channelbags for c in bag.fcurves]


class Romance:
    def __init__(self, cafe):
        self.c, self.kit, self.K, self.g = cafe, cafe.kit, cafe.kit.K, cafe.glade
        self.r = np.random.default_rng(77)
        self.materials()
        self.trees()
        self.arch()
        self.candles()
        self.pool()
        self.lanterns()
        self.cafe()
        self.table()
        self.bench()
        self.ground()
        self.beams()

    def materials(self):
        kit, r = self.kit, self.r
        self.leaf = grain(kit.mat("Glossy leaf", "#2f6a2c", .32, coat=.3, subsurface=.15), 40, .25, "#6fa03a", .6)
        self.pet = {}
        for n, h in (("crimson", "#d81e3c"), ("rose", "#f2487c"), ("blush", "#ff9dbc"), ("cream", "#ffe6d8"), ("amber", "#ff8a2a"), ("lilac", "#b57bff")):
            m = kit.mat(f"Bloom {n}", h, .45, subsurface=.35)
            b = shader(m)
            b.inputs["Emission Color"].default_value, b.inputs["Emission Strength"].default_value = rgba(h), .05  # light through thin petals
            self.pet[n] = grain(m, 60, .15, "#fff2ea", .30)
        pistil = kit.mat("Pistil", "#ffe08a", .5)
        self.truss = [kit.proto(f"Truss {n}", truss(r), [self.pet[n], pistil, self.leaf]) for n in ("crimson", "rose", "blush")]
        self.rose = [kit.proto(f"Rose {n}", rose(r), [self.pet[n], self.leaf]) for n in ("crimson", "rose", "blush", "cream", "amber")]
        u, v = np.meshgrid(np.linspace(-1, 1, 5), np.linspace(0, 1, 6))
        w = .016 * np.sin(np.pi * (.08 + .84 * v)) ** .7
        one = grid(np.stack([u * w, .042 * (v - .5), .006 * u ** 2 + .008 * (v - .5) ** 2 * 4], -1))
        self.petal = [kit.proto(f"Loose petal {n}", one, [self.pet[n]]) for n in ("rose", "blush", "crimson")]
        self.fabric = {}
        for n, a, b in (("orange", "#8a2f06", "#f07a22"), ("plum", "#3b1030", "#a63f74"), ("teal", "#0b3f44", "#2fa09a"), ("cream", "#b9a583", "#fff4dc"), ("red", "#5f0d16", "#d2343f")):
            self.K.material_maps(material=f"Fabric {n}", kind="fabric", tile=.22, colors=[a, b], normal_strength=1.1)
            self.fabric[n] = bpy.data.materials[f"Fabric {n}"]
        self.K.material_maps(material="Honey wood", kind="wood", tile=.9, colors=["#4a2813", "#b87a45"], normal_strength=1.3, vary=.4)
        self.honey = bpy.data.materials["Honey wood"]
        self.K.material_maps(material="Counter tiles", kind="tiles", tile=.9, colors=["#e9e0cf", "#2b8f97"], normal_strength=1.0)
        self.tile = bpy.data.materials["Counter tiles"]

    # ---------------------------------------------------------------- flowers overhead

    def trees(self):
        kit, r = self.kit, self.r
        kinds = []
        for i in range(2):
            wood, tips = tree(np.random.default_rng(21 + i))
            kinds.append((kit.proto(f"Rhododendron {i}", wood, [kit.bark]), tips))
        spots = [(1, *t) for t in TREES] + [(0, 2.5, 3.4, .85, .5), (0, -2.6, .2, .9, 2.0), (0, 2.6, -4.2, .9, 3.3), (0, -2.5, -8.2, .9, 1.0), (0, 2.35, 8.3, .85, 2.6), (0, -2.45, 7.2, .9, 4.4)]
        fairy = {0: [], 1: []}
        for i, (k, x, y, s, turn) in enumerate(spots):
            me, tips = kinds[i % 2]
            home = self.g if k else self.c.path
            z = float(home.z(x, y)) - .05
            home.add(me, (x, y, z), (0, 0, turn), s)
            c, q = math.cos(turn), math.sin(turn)
            main = (0, 1, 1, 2, 0, 1)[i % 6]
            for p, _ in tips:
                if r.random() < .12:
                    continue
                at = (x + s * (p[0] * c - p[1] * q), y + s * (p[0] * q + p[1] * c), z + s * p[2])
                for _ in range(2):
                    fairy[k].append(ball(np.array(at) + r.normal(0, .10, 3) - (0, 0, .10), (.010,) * 3, 8, 6))
                kind = main if r.random() < .75 else r.integers(3)
                home.add(self.truss[kind], at, (r.normal(0, .5), r.normal(0, .5), r.uniform(0, 6)), s * r.uniform(1.0, 1.55))
        tiny = kit.glow("String bulbs tiny", "#ffd08a", 8)
        for k, ps in fairy.items():
            o = build_mesh(f"Tree bulbs {k}", Part.join(ps), [tiny])
            o.location, o.visible_shadow = O(k), False
        for n, (x, y, e, h) in enumerate(((1.9, 7.4, 9, "#ff8fae"), (-1.9, 6.4, 9, "#ffa07a"), (1.9, 2.9, 10, "#ff8fae"), (-1.9, -.3, 10, "#ff9f8f"), (1.9, -4.6, 11, "#ff8fb0"), (-1.8, -8.4, 11, "#ff9a80"))):
            self.K.light_add(type="POINT", name=f"Path blossom light {n}", location=list(O(0, x, y, 1.3)), energy=e, color=h, size=.3)
            bpy.data.objects[f"Path blossom light {n}"].data.use_shadow = False
        for n, (x, y, z, e, h) in enumerate(((2.9, 4.3, 1.2, 20, "#ff8fae"), (-2.9, 4.2, 1.2, 18, "#ff9f8f"), (4.1, .2, 1.1, 18, "#ff86b8"), (3.8, -3.6, 1.0, 13, "#ff9a7a"))):  # small lamps at their feet
            self.K.light_add(type="POINT", name=f"Blossom light {n}", location=list(O(1, x, y, z)), energy=e, color=h, size=.3)
            bpy.data.objects[f"Blossom light {n}"].data.use_shadow = False

    # ---------------------------------------------------------------- the arch over the bench

    def arch(self):
        r = self.r
        cx, cy, W, H = BENCH[0], BENCH[1] - .02, 1.52, 1.35
        t = np.linspace(0, 1, 60)
        a = np.clip((t - .30) / .40, 0, 1) * math.pi
        x = np.where(t < .30, -W, np.where(t > .70, W, -W * np.cos(a)))
        z = np.where(t < .30, H * t / .30, np.where(t > .70, H * (1 - t) / .30, H + 1.40 * np.sin(a)))
        line = np.stack([cx + x, 0 * x, z], -1)
        ps = [tube(line + (0, s, 0), .020, n=8) for s in (-.10, .10)]
        ps += [tube([line[i] + (0, -.10, 0), line[i] + (0, .10, 0)], .012, n=6) for i in range(3, 58, 5)]
        self.c.static("Arch", Part.join(ps), [self.honey], (0, cy, 0))
        bulbs = []
        for i in range(330):
            u = r.uniform(.03, .97)
            p = np.array([np.interp(u, t, line[:, j]) for j in range(3)])
            d = r.normal(size=3)
            d /= np.linalg.norm(d)
            at = p + d * r.uniform(.05, .13) + (0, cy, 0)
            tilt = (math.acos(np.clip(d[2], -1, 1)), 0, math.atan2(d[1], d[0]) + math.pi / 2)
            if i % 3 == 0:
                self.g.add(self.rose[(0, 1, 2, 3, 2, 1)[r.integers(6)]], at, tilt, r.uniform(1.1, 1.9))
            elif i % 3 == 1:
                self.g.add(self.leaves(), at, tilt, r.uniform(.7, 1.2))
            else:
                bulbs.append(ball(at + d * .05, (.0085,) * 3, 8, 6))
        o = build_mesh("Arch bulbs", Part.join(bulbs), [bpy.data.materials["String bulbs tiny"]])
        o.location, o.visible_shadow = O(1), False

    def leaves(self):
        if not hasattr(self, "_leaves"):
            r = self.r
            self._leaves = []
            for i in range(3):
                q = [J.blade((0, 0, 0), (math.cos(a), math.sin(a), r.uniform(.1, .7)), r.uniform(.10, .17), .030, .5, .25, True, mat=0) for a in np.linspace(0, 5.4, 7) + r.normal(0, .2, 7)]
                self._leaves.append(self.kit.proto(f"Leaf tuft {i}", Part.join(q), [self.leaf]))
        return self._leaves[self.r.integers(3)]

    # ---------------------------------------------------------------- small flames

    def light(self, at, s=1.0, jar=True):
        for me in self.flame_kit if jar else self.flame_kit[1:]:
            o = self.g.add(me, at, (0, 0, self.r.uniform(0, 6)), s)
            o.visible_shadow = me is not self.flame_kit[-1]

    def card(self, x, y):
        """A small folded card on the table, with her real name on it."""
        w, h, lean = .078, .082, .024
        sheets = Part.join([grid(np.array([[(-w, s * lean, 0), (w, s * lean, 0)], [(-w, 0, h), (w, 0, h)]])) for s in (-1, 1)])
        turn = math.radians(139)  # its face looks between the two cameras that see it
        self.c.static("Name card", sheets, [self.kit.mat("Card paper", "#fbf1dc", .8)], (x, y, TOP + .002), turn)
        ink = self.kit.mat("Card ink", "#8a1f2b", .6)
        im = ink.node_tree.nodes.new("ShaderNodeTexImage")
        im.image = bpy.data.images.load(str(Path(__file__).resolve().parent / "out" / "text" / "card.png"))
        ink.node_tree.links.new(im.outputs[1], shader(ink).inputs["Alpha"])
        ink.surface_render_method = "BLENDED"
        hw = w * .90
        hh = hw * im.image.size[1] / im.image.size[0]
        n, up = np.array([0, -h, lean]) / math.hypot(h, lean), np.array([0, lean, h]) / math.hypot(h, lean)
        mid = np.array([0, -lean / 2, h / 2]) + n * .0012
        v = np.array([[mid + up * hh * q + (s * hw, 0, 0) for s in (-1, 1)] for q in (-1, 1)])
        self.c.static("Name on the card", grid(v, uv=np.array([[(0, 0), (1, 0)], [(0, 1), (1, 1)]], float)), [ink], (x, y, TOP + .002), turn)

    def candles(self):
        r = self.r
        self.flame_kit = candle(self.kit)
        z = lambda x, y: float(self.g.z(x, y))  # noqa: E731
        spots = []
        for i, y in enumerate(np.arange(7.4, 2.2, -.62)):  # an aisle from the trees to the clearing
            for s in (-1, 1):
                spots.append((-.13 * y + .1 + s * (.98 + .05 * math.sin(i * 2)), y))
        for a in np.linspace(.2, 6.0, 11):  # round the table
            spots.append((TABLE[0] + 1.38 * math.cos(a), TABLE[1] + 1.38 * math.sin(a)))
        for s in (-1, 1):  # beside the bench
            spots += [(BENCH[0] + s * 1.08, BENCH[1] - .22), (BENCH[0] + s * 1.22, BENCH[1] + .02), (BENCH[0] + s * 1.02, BENCH[1] + .20)]
        for x, y in spots:
            x, y = x + r.normal(0, .04), y + r.normal(0, .04)
            if math.hypot(x - (TABLE[0] + .1), y - (TABLE[1] + .86)) < .4 or math.hypot(x - TABLE[0], y - (TABLE[1] - .72)) < .4 or math.hypot(x + .1, y - 4) < .5:
                continue
            for _ in range(r.integers(1, 3)):
                self.light((x, y, z(x, y) - .004), r.uniform(1.0, 1.7))
                x, y = x + r.choice([-1, 1]) * r.uniform(.10, .13), y + r.normal(0, .05)
        for a in np.linspace(.1, math.tau, 26):  # on the stones by the water
            if math.sin(a) < -.55:
                continue
            x, y = POOL[0] + math.cos(a) * POOL[2] * 1.17, POOL[1] + math.sin(a) * POOL[3] * 1.17
            if abs(x - BENCH[0]) < .8 and y > -4.2:
                continue
            self.light((x, y, z(x, y) + .02), r.uniform(1.2, 1.8))
        for n, (x, y, e) in enumerate(((0, 5.2, 7), (-.3, 3.0, 7), (TABLE[0], TABLE[1] + 1.2, 6), (BENCH[0] + 1.1, BENCH[1] - .1, 6), (BENCH[0] - 1.1, BENCH[1] - .1, 6))):
            self.K.light_add(type="POINT", name=f"Candle light {n}", location=list(O(1, x, y, .28)), energy=e, color="#ff9440", size=.2)
            q = bpy.data.objects[f"Candle light {n}"]
            q.data.use_shadow = False
            curve(q.data, "energy", [(f, e * (1 + .10 * math.sin(f * .31 + n) + .07 * math.sin(f * .83 + 2 * n))) for f in range(660, 2180, 4)])

    # ---------------------------------------------------------------- the water

    def pool(self):
        kit, r = self.kit, self.r
        pads = [kit.proto(f"Lotus {n}", lotus(r), [self.pet[n], kit.mat("Diya clay", "#b5562c", .6), self.leaf]) for n in ("rose", "blush", "cream", "amber")]
        made = []
        while len(made) < 21:
            a, q = r.uniform(0, math.tau), math.sqrt(r.uniform(.06, .80))
            x, y = POOL[0] + math.cos(a) * POOL[2] * q, POOL[1] + math.sin(a) * POOL[3] * q
            if y < -7.7 or any(math.hypot(x - u, y - v) < .55 for u, v in made) or (y > -6.6 and .8 < x < 2.3):  # the lens floats there
                continue
            made.append((x, y))
            s, p, me = r.uniform(1.0, 1.6), r.uniform(0, 6), pads[len(made) % 4]
            e = link(bpy.data.objects.new(f"Lotus {len(made)}", me))
            f = link(bpy.data.objects.new(f"Lotus flame {len(made)}", self.flame_kit[-1]))
            e.scale, f.scale, f.visible_shadow = (s,) * 3, (s * 1.5,) * 3, False
            fr = range(660, 2190, 14)
            way = [O(1, x + .07 * math.sin(t * .008 + p), y + .05 * math.cos(t * .010 + p), -.135 + .007 * math.sin(t * .055 + p)) for t in fr]
            curve(e, "location", list(zip(fr, way)))
            curve(f, "location", [(t, (w[0], w[1], w[2] - .055 * s)) for t, w in zip(fr, way)])
            curve(e, "rotation_euler", [(t, (.03 * math.sin(t * .05 + p), .03 * math.cos(t * .043 + p), p + .10 * math.sin(t * .006))) for t in fr])
        for n, x in enumerate((-.8, 3.0)):
            self.K.light_add(type="POINT", name=f"Lotus light {n}", location=list(O(1, x, -5.6, .35)), energy=12, color="#ff9a55", size=.4)
            bpy.data.objects[f"Lotus light {n}"].data.use_shadow = False
        # foam where the falls strike, and a thinner fall beside the great one
        foam = kit.mat("Foam", "#eaf8ff", .6, subsurface=.3)
        shader(foam).inputs["Emission Color"].default_value, shader(foam).inputs["Emission Strength"].default_value = rgba("#a9dcf2"), .18
        ps = []
        for _ in range(420):
            x, s = FALL_X + r.normal(0, .72), abs(r.normal(0, .030)) + .010
            ps.append(ball((x, -8.05 + abs(r.normal(0, .32)) - .12 * abs(x - FALL_X), -.13), (s * 1.6, s * 1.4, s * .7), 8, 5))
        self.c.static("Foam", Part.join(ps), [foam])
        for i, (x0, w, top) in enumerate(((3.55, .26, 5.4), (-1.35, .18, 4.6))):
            u, v = np.meshgrid(np.linspace(-1, 1, 10), np.linspace(0, 1, 40))
            z = top * (1 - v)
            y = -9.15 + .030 * (x0 - FALL_X) ** 2 + .35 + .55 * np.sqrt(v)
            x = x0 + u * w * (.8 + .5 * v) + .05 * np.sin(v * 8 + i)
            o = build_mesh(f"Side fall {i}", grid(np.stack([x, y, z - .12], -1), uv=np.stack([(u + 1) / 2, 1 - v], -1)), [C.falling(f"Side water {i}", .040, 4, .55, 7 + i)])
            o.location, o.visible_shadow = O(1), False

    # ---------------------------------------------------------------- lanterns

    def lanterns(self):
        kit, r = self.kit, self.r
        prof = [(.030, 0), (.075, .012), (.118, .055), (.134, .105), (.126, .158), (.088, .200), (.034, .216)]
        shade = lathe(28, prof)
        ribs = Part.join([lathe(28, [(q + .0008, z - .0018), (q + .0030, z), (q + .0008, z + .0018)]) for q, z in ((.075, .012), (.098, .034), (.118, .055), (.129, .080), (.134, .105), (.132, .132), (.126, .158), (.109, .182), (.088, .200))]
                         + [lathe(16, [(.004, .214), (.036, .214), (.036, .230), (.004, .232)]), lathe(16, [(.004, -.012), (.032, -.012), (.032, .003), (.004, .004)]),
                            *(tube([(.010 * math.cos(a), .010 * math.sin(a), -.010), (.013 * math.cos(a), .013 * math.sin(a), -.095)], .0017, n=4) for a in np.linspace(0, 5.6, 9))])
        paper, trim = kit.proto("Lantern paper", shade, [kit.light]), kit.proto("Lantern trim", ribs, [kit.gold])
        bulbs = self.c.bulbs
        spots = [tuple(bulbs[i] - (0, 0, .34)) for i in range(4, len(bulbs), 9)]
        for x, y, s, turn in TREES[:4]:
            for a in np.linspace(0, 5, 4):
                spots.append((x + .95 * s * math.cos(a + turn), y + .95 * s * math.sin(a + turn), r.uniform(1.75, 2.25)))
        for i, (x, y) in enumerate(((-1.75, 6.9), (1.7, 7.3), (-2.6, 8.1), (2.7, 8.6), (-1.5, 9.6), (1.45, 10.0), (3.6, 7.2), (-3.6, 7.4), (-.8, 11.6), (.9, 12.2), (2.2, 11.4), (-2.3, 11.2))):
            spots.append((x, y, 1.75 + .45 * math.sin(i * 2.4)))  # a crowd of them back among the trees
        cords, self.paper = [], []
        for i, (x, y, z) in enumerate(spots):
            if math.hypot(x - TABLE[0], y - TABLE[1]) < .9 or (abs(x - 1) < 1.1 and y < -1.5) or (abs(x - .8) < 1.6 and y < 2.9) or (x > .2 and 8.2 < y < 9.6 and x < 1.6) or (y > 2.5 and abs(x) < 1.0):
                continue
            s = r.uniform(.8, 1.35)
            col = ((1, .30, .05), (1, .16, .08), (1, .48, .08), (1, .20, .34), (.95, .30, .75))[i % 5]
            o = lit_object(f"Lantern {i}", paper, O(1, x, y, z), r.uniform(0, 6), col)
            o.color = (*col, .85)
            o.scale = (s,) * 3
            self.g.add(trim, (x, y, z), (0, 0, 0), s)
            cords.append(tube([(x, y, z + .23 * s), (x, y, z + .23 * s + .34)], .002, n=4))
            self.paper.append(o)
        self.c.static("Lantern cords", Part.join(cords), [kit.iron])

    # ---------------------------------------------------------------- the café, lived in

    def cafe(self):
        kit, r, st = self.kit, self.r, self.c.static
        at = (-4.3, -1.0, 0)
        # new boards, tiles and cloth over the old frame
        for o in self.g.col.objects:
            if o.name.startswith(("Cafe", "Chair", "Bench", "Sign")) and o.type == "MESH" and o.data.materials and o.data.materials[0].name == "Town wood":
                o.data.materials[0] = self.honey
        st("Counter front", box(.545, .560, -1.29, 1.29, .20, 1.06), [self.tile], at)
        q = np.linspace(0, 1, 40)
        for i, (y0, sg) in enumerate(((-1.90, 1), (1.90, -1))):  # curtains tied back
            rows = []
            for u, w, sh in ((0, .62, 0), (.25, .55, .01), (.5, .34, .05), (.62, .16, .07), (.8, .24, .06), (1, .30, .05)):
                y = y0 + sg * (q * w)
                rows.append(np.stack([1.40 + .035 * np.sin(q * 34) + sh, y, np.full(40, 2.50 - 2.15 * u)], -1))
            st(f"Curtain {i}", grid(np.stack(rows)), [self.fabric["orange"]], at)
        st("Rug", Part.join([box(.75, 1.9, -1.0, 1.0, .182, .192), *(box(.75 + i * .23, .81 + i * .23, -1.0, 1.0, .192, .194, 1 + i % 2) for i in range(5))]), [self.fabric["red"], self.fabric["cream"], self.fabric["teal"]], at)
        steel, brass = kit.mat("Machine steel", "#cfd4d8", .20, metallic=1), kit.gold
        red = kit.mat("Machine red", "#b3202a", .18, coat=1)
        ps = [box(.16, .52, .28, .86, 1.16, 1.20, 1), box(.14, .50, .30, .84, 1.42, 1.60, 1), box(.14, .30, .32, .82, 1.20, 1.42, 1), box(.13, .51, .29, .85, 1.60, 1.625)]
        for y in (.45, .69):  # the coffee machine: two heads, two handles, a rail
            ps += [turned(lathe(20, [(.004, 0), (.034, 0), (.036, .035), (.004, .036)]), 0, (.42, y, 1.385)), tube([(.45, y, 1.395), (.58, y, 1.385)], [.010, .014], n=10, mat=2), tube([(.42, y, 1.385), (.42, y, 1.365)], .006, n=8)]
        ps += [tube([(.50, .32, 1.55), (.54, .29, 1.50), (.54, .29, 1.30)], .006, n=8), turned(lathe(20, [(.004, 0), (.030, 0), (.030, .008), (.004, .009)]), 0, (.51, .57, 1.50))]
        o = st("Coffee machine", Part.join(ps), [steel, red, kit.mat("Handle", "#1a120e", .35)], at)
        o.data.polygons.foreach_set("use_smooth", [False] * len(o.data.polygons))
        # jars of sweets, a cake under glass, fruit
        sweets = [kit.mat(f"Sweet {c}", h, .2, coat=1) for c, h in CHOC.items()]
        clear = kit.mat("Jar glass", "#eaf6fa", .03, alpha=.14, specular=1)
        balls, glass = [], []
        for j, y in enumerate((-1.18, -.98, -.78, 1.08)):
            for _ in range(80):
                a, q_ = r.uniform(0, 6.3), .055 * math.sqrt(r.random())
                balls.append(ball((.36 + q_ * math.cos(a), y + q_ * math.sin(a), 1.155 + r.uniform(0, .15)), (.013, .013, .008), 8, 6, mat=(j * 2 + r.integers(2)) % 6 if j < 3 else r.integers(6)))
            glass.append(turned(lathe(28, [(.004, 0), (.066, 0), (.070, .02), (.070, .17), (.055, .20), (.055, .215)]), 0, (.36, y, 1.142)))
        st("Sweets", Part.join(balls), sweets, at)
        glass.append(turned(lathe(36, [(.150, .02), (.150, .12), (.110, .19), (.012, .215), (.014, .235), (.004, .245)]), 0, (.36, -.30, 1.20)))
        st("Jars", Part.join(glass), [clear], at).visible_shadow = False
        cream, choc = kit.mat("Icing", "#ffd6de", .4, subsurface=.3), grain(kit.mat("Cake", "#4a2212", .8), 90, .6, "#7a4222")
        ps = [lathe(36, [(.02, 1.142), (.06, 1.146), (.02, 1.16), (.02, 1.205), (.16, 1.21), (.165, 1.216), (.004, 1.217)], 2), lathe(36, [(.110, 1.217), (.112, 1.262), (.004, 1.263)], 1), lathe(36, [(.113, 1.262), (.115, 1.275), (.004, 1.276)]), lathe(36, [(.110, 1.275), (.112, 1.318), (.004, 1.319)], 1), lathe(36, [(.114, 1.312), (.116, 1.330), (.100, 1.336), (.004, 1.336)])]
        for i in range(10):
            a = i / 10 * math.tau
            ps += [ball((.092 * math.cos(a), .092 * math.sin(a), 1.342), (.013, .013, .011), 10, 8), ball((.092 * math.cos(a), .092 * math.sin(a), 1.357), (.0085,) * 3, 10, 8, mat=3)]
        for p in ps:
            p.v += (.36, -.30, 0)
        st("Cake on its stand", Part.join(ps), [cream, choc, kit.mat("China white", "#f6f3ea", .15, coat=1), kit.mat("Cherry", "#c3122a", .12, coat=1)], at)
        # pendant lamps, bunting, a board with a cup and a heart in chalk
        for i, y in enumerate((-1.0, 0, 1.0)):
            st(f"Pendant {i}", Part.join([lathe(28, [(.012, .16), (.03, .14), (.125, .015), (.130, 0), (.122, .004), (.02, .13)]), tube([(0, 0, .15), (0, 0, .62)], .004, n=5)]), [brass], (at[0] + .36, at[1] + y, 1.98))
            g = lit_object(f"Pendant bulb {i}", kit.proto("Pendant bulb", ball((0, 0, 0), (.032, .032, .038), 16, 12), [kit.light]), O(1, at[0] + .36, at[1] + y, 2.02), 0, (1, .62, .28))
            g.color = (1, .62, .28, 5)
        flags, cord = [], []
        cols = list(self.fabric.values())
        for a, b in (((1.62, -2.3, 2.44), (1.62, 2.3, 2.44)), ((2.1, 2.2, 2.42), (5.9, 5.6, 2.75)), ((2.1, -2.8, 2.42), (2.85, -2.9, 2.5))):
            a, b = np.array(a), np.array(b)
            n = int(np.linalg.norm(b - a) / .20)
            pts = [a + (b - a) * u - (0, 0, .30 * 4 * u * (1 - u) * min(1, n / 20)) for u in np.linspace(0, 1, n + 1)]
            cord.append(tube(np.array(pts), .003, n=4))
            for i in range(n):
                p, e = pts[i] * .9 + pts[i + 1] * .1, pts[i] * .1 + pts[i + 1] * .9
                m_ = (p + e) / 2 - (0, 0, .19)
                flags.append(grid(np.stack([np.stack([p, (p + e) / 2, e]), np.stack([p * .5 + m_ * .5, (p + e) / 4 + m_ / 2 + (.012, 0, 0), e * .5 + m_ * .5]), np.stack([m_ - (0, .002, 0), m_, m_ + (0, .002, 0)])]), mat=i % 5))
        st("Bunting", Part.join(flags), cols, at).visible_shadow = False
        st("Bunting cord", Part.join(cord), [kit.iron], at)
        t = np.linspace(0, math.tau, 40)
        heart = np.stack([0 * t + .022, .085 * np.sin(t) ** 3, .62 + .0055 * (13 * np.cos(t) - 5 * np.cos(2 * t) - 2 * np.cos(3 * t) - np.cos(4 * t))], -1)
        cup = [tube([(.022, -.08, .42), (.022, -.06, .32), (.022, .06, .32), (.022, .08, .42), (.022, -.08, .42)], .003, n=5), tube([(.022, .078, .40), (.022, .12, .385), (.022, .065, .345)], .003, n=5), tube([(.022, -.12, .305), (.022, .12, .305)], .003, n=5)]
        board = st("Menu board", Part.join([box(-.018, .018, -.20, .20, .10, .82), box(-.024, .024, -.225, -.20, 0, .845, 1), box(-.024, .024, .20, .225, 0, .845, 1), box(-.024, .024, -.20, .20, .82, .845, 1), box(-.024, .024, -.20, .20, .085, .11, 1)]), [kit.mat("Slate", "#1d2624", .9), self.honey], (-2.05, .95, .03), .25)
        board.data.polygons.foreach_set("use_smooth", [False] * len(board.data.polygons))
        st("Chalk", Part.join([tube(heart, .0035, n=5), *cup]), [kit.glow("Chalk", "#ffe9dc", .55)], (-2.05, .95, .03), .25)
        # flowers in pots along the front, and roses climbing the two front posts
        clay = grain(kit.mat("Clay pot", "#b8592f", .75), 30, .4, "#8c3d20", .7)
        for i, y in enumerate(np.linspace(-2.9, .55, 9)):
            if i in (4,):
                continue
            s = r.uniform(.8, 1.2)
            st(f"Pot {i}", lathe(24, [(.06 * s, 0), (.085 * s, .13 * s), (.098 * s, .135 * s), (.098 * s, .165 * s), (.084 * s, .165 * s), (.078 * s, .14 * s), (.004, .14 * s)]), [clay], (-2.15, float(y), .02))
            for _ in range(7):
                p = (-2.15 + r.normal(0, .05), float(y) + r.normal(0, .06), .17 * s + r.uniform(.03, .20))
                self.g.add(self.rose[(i * 2 + r.integers(2)) % 5] if r.random() < .6 else self.leaves(), p, (r.normal(0, .5), r.normal(.3, .4), r.uniform(0, 6)), r.uniform(.9, 1.35))
        for y in (-2.92, .92):
            for _ in range(46):
                z = r.uniform(.3, 2.5)
                self.g.add(self.rose[r.integers(5)] if r.random() < .45 else self.leaves(), (-2.80 + .07 * math.cos(z * 6) + r.normal(0, .03), y + .07 * math.sin(z * 6) + r.normal(0, .03), z), (r.uniform(.6, 1.6), 0, r.uniform(0, 6)), r.uniform(.7, 1.15))
        for n in ("Cafe light 0", "Cafe light 1", "Cafe light 2"):
            bpy.data.objects[n].data.energy *= 1.35

    # ---------------------------------------------------------------- the table

    def table(self):
        kit, r, st = self.kit, self.r, self.c.static
        x, y = TABLE
        cloth = next(o for o in self.g.col.objects if o.name.startswith("Cloth"))
        cloth.data.materials[0] = self.fabric["cream"]
        a = np.arange(96) / 96 * math.tau
        rows = [np.stack([np.cos(a) * q, np.sin(a) * q, np.full(96, z)], -1) for q, z in ((.476 + 0, TOP - .10), (.488, TOP - .19))]
        w = .020 * np.sin(a * 11)[:, None] * np.stack([np.cos(a), np.sin(a), 0 * a], -1)
        st("Cloth border", grid(np.stack([rows[0] + w * .72 + rows[0] * (.012, .012, 0), rows[1] + w * .9 + rows[1] * (.012, .012, 0)])[::-1], closed=True), [self.fabric["red"]], (x, y, 0))
        runner = grid(np.stack([np.stack([np.cos(a) * q, np.sin(a) * q, np.full(96, TOP + .0015)], -1) for q in (.255, .275)])[::-1], closed=True)
        st("Cloth ring", runner, [self.fabric["red"]], (x, y, 0))
        for sg in (-1, 1):  # cushions
            u, v = np.meshgrid(np.linspace(-1, 1, 22), np.linspace(-1, 1, 22))
            puff = .035 * (1 - abs(u) ** 3) * (1 - abs(v) ** 3)
            st(f"Cushion {sg}", Part.join([grid(np.stack([u * .185, v * .185, .475 + puff], -1)), grid(np.stack([u * .185, -v * .185, .475 - puff * .4], -1))]), [self.fabric["orange" if sg > 0 else "teal"]], (x + sg * .82, y, 0))
        # a small vase of roses, two shakes, candles: all kept away from his hand and from the lens
        vx, vy = x - .34, y - .16
        st("Vase", lathe(28, [(.022, 0), (.034, .010), (.040, .040), (.026, .085), (.020, .105), (.026, .118), (.020, .114)]), [grain(kit.mat("Glazed blue", "#1f6fa8", .10, coat=1), 25, .1, "#5fc0d8", .8)], (vx, vy, TOP))
        for i in range(8):
            q = i / 8 * math.tau
            p = (vx + .042 * math.cos(q) * (i > 0), vy + .042 * math.sin(q) * (i > 0), TOP + .150 + .025 * (i == 0) + r.uniform(-.01, .01))
            self.g.add(self.rose[(0, 1, 0, 2, 3, 0, 1, 2)[i]], p, (-.5 * math.sin(q) * (i > 0), .5 * math.cos(q) * (i > 0), 0), .62)
            self.g.add(self.leaves(), (p[0], p[1], p[2] - .035), (r.normal(0, .3), r.normal(0, .3), r.uniform(0, 6)), .42)
        shake, froth = kit.mat("Strawberry shake", "#f58fa4", .35, subsurface=.4), grain(kit.mat("Froth", "#fff3ec", .6, subsurface=.4), 60, .5)
        for j, (dx, dy) in enumerate(((-.375, .10), (-.02, -.42))):
            st(f"Shake {j}", Part.join([lathe(24, [(.024, .010), (.034, .135), (.004, .136)]), ball((0, 0, .142), (.033, .033, .022), 16, 10, mat=1), ball((.008, 0, .170), (.010,) * 3, 12, 8, mat=2),
                                        tube([(-.012, 0, .05), (-.022, .01, .225), (-.040, .015, .245)], .0045, n=8, mat=3)]), [shake, froth, bpy.data.materials["Cherry"], kit.mat("Straw", "#d0202c", .4)], (x + dx, y + dy, TOP))
            st(f"Shake glass {j}", lathe(28, [(.004, 0), (.032, 0), (.028, .010), (.038, .150), (.036, .150)]), [bpy.data.materials["Jar glass"]], (x + dx, y + dy, TOP)).visible_shadow = False
        self.light((x + .34, y - .16, TOP), .8)
        self.card(x + .23, y - .34)
        self.light((x - .20, y - .37, TOP), .8)
        for o in self.c.ring:  # sweets make room for all this
            p = np.array(o.location) - np.array(O(1, x, y, 0))
            if min(math.hypot(p[0] + .34, p[1] + .16) - .055, math.hypot(p[0] + .375, p[1] - .10) - .055, math.hypot(p[0] + .02, p[1] + .42) - .055, math.hypot(p[0] - .23, p[1] + .34) - .10, math.hypot(p[0] - .34, p[1] + .16) - .045, math.hypot(p[0] + .20, p[1] + .37) - .045) < 0:
                o.location.x, o.location.y = O(1, x + p[0] * .80, y + p[1] * .80)[:2]
        # the burger, good enough to eat
        M = bpy.data.materials
        for n, sc, bp, second, am, dp in (("Bun", 14, .22, "#8a4413", .75, .004), ("Bun inside", 90, .7, "#d9a864", .6, .003), ("Patty", 55, 1.0, "#6b3519", .8, .006), ("Cheese", 20, .08, "#ffc64a", .5, .002), ("Lettuce", 38, .5, "#a7d85a", .9, .004), ("Tomato", 30, .15, "#ff6a45", .5, .002)):
            grain(M[n], sc, bp, second, am, dp)
        shader(M["Patty"]).inputs["Coat Weight"].default_value, shader(M["Patty"]).inputs["Coat Roughness"].default_value = .35, .3  # still hot
        extra = []
        for q, z in ((.3, .1625), (2.4, .1625), (4.4, .1625)):  # pickles and rings of red onion looking out
            p = lathe(24, [(.004, 0), (.040, 0), (.042, .003), (.040, .006), (.004, .006)])
            extra.append(turned(p, q, (.125 * math.cos(q), .125 * math.sin(q), z), 1, .06))
        for q in (1.2, 3.3, 5.5):
            t = np.linspace(0, math.tau, 28)
            extra.append(tube(np.stack([.115 * math.cos(q) + .052 * np.cos(t), .115 * math.sin(q) + .052 * np.sin(t), np.full(28, .105)], -1), .0045, n=6, caps=False, mat=1))
        o = build_mesh("Burger extras", Part.join(extra), [grain(kit.mat("Pickle", "#6b8f24", .3, coat=.5), 60, .4, "#a9c04a"), kit.mat("Red onion", "#a63a78", .3, coat=.4, subsurface=.3)])
        o.location = self.c.burger.location

    def bench(self):
        x, y = BENCH
        u, v = np.meshgrid(np.linspace(-1, 1, 60), np.linspace(-1, 1, 24))
        fall = np.maximum(abs(v) * .30 - .195, 0)
        z = np.where(fall > 0, SEAT + .006 - fall * 1.9, SEAT + .008) + .003 * np.sin(u * 40) * (abs(v) > .7)
        yy = np.sign(v) * np.minimum(abs(v) * .30, .197 + .012 * np.sin(u * 22) * (fall > 0))
        self.c.static("Bench blanket", grid(np.stack([u * .74, yy, z], -1)), [self.fabric["plum"]], (x, y, 0))

    # ---------------------------------------------------------------- petals

    def ground(self):
        r, g = self.r, self.g
        n = 0
        while n < 900:
            if n < 420:  # a carpet up to the clearing
                y = r.uniform(1.8, 9)
                x = -.13 * y + .1 + r.normal(0, .38)
            elif n < 620:
                x, y = r.normal(BENCH[0], .9), r.normal(BENCH[1], .55)
            else:
                k = TREES[r.integers(5)]
                x, y = r.normal(k[0], 1.2), r.normal(k[1], 1.2)
            if math.hypot((x - POOL[0]) / POOL[2], (y - POOL[1]) / POOL[3]) < 1.12 or (-6.2 < x < -2.3 and -3.3 < y < 1.3):
                continue
            n += 1
            g.add(self.petal[r.integers(3)], (x, y, float(g.z(x, y)) + .028), (r.normal(0, .35), r.normal(0, .35), r.uniform(0, 6)), r.uniform(.8, 1.5)).visible_shadow = False
        p = self.c.path
        for _ in range(420):
            x, y = r.normal(0, .55), r.uniform(-14, 9)
            p.add(self.petal[r.integers(3)], (x, y, float(p.z(x, y)) + .024), (r.normal(0, .35), r.normal(0, .35), r.uniform(0, 6)), r.uniform(.7, 1.3)).visible_shadow = False
        for _ in range(150):  # wild flowers beside the path too
            x, y = r.choice([-1, 1]) * (1.05 + r.exponential(.55)), r.uniform(-14, 8)
            p.add((self.rose + self.truss)[r.integers(8)], (x, y, float(p.z(x, y)) + r.uniform(.05, .20)), (r.normal(0, .4), r.normal(0, .4), r.uniform(0, 6)), r.uniform(.7, 1.2))
        for me in self.truss * 26:  # low rhododendron bushes round the clearing
            a = r.uniform(0, math.tau)
            x, y = .6 + math.cos(a) * r.uniform(3.6, 5.0), 1.0 + math.sin(a) * r.uniform(3.8, 5.4)
            if (-6.4 < x < -1.9 and -3.4 < y < 1.6) or y < -3.4 or abs(x) < 1.5:
                continue
            g.add(me, (x, y, float(g.z(x, y)) + r.uniform(.15, .55)), (r.normal(0, .3), r.normal(0, .3), r.uniform(0, 6)), r.uniform(1.0, 1.7))

    def falling(self, spans, fps=24):
        """spans: [(set, first frame, last frame, how many)]: petals let go one by one, each falling its own way."""
        r = np.random.default_rng(8)
        for k, a, b, n in spans:
            for i in range(n):
                v, top = r.uniform(.28, .50), r.uniform(2.3, 3.6)
                t0 = int(r.uniform(a - 7 * fps, b))
                x, y = (r.uniform(-1.9, 1.9), r.uniform(-13, 8)) if k == 0 else ((r.uniform(-3.5, 4.2), r.uniform(-5.5, 6.5)))
                p, q, w = r.uniform(0, 6), r.uniform(.12, .30), r.uniform(1.4, 2.6)
                o = link(bpy.data.objects.new(f"Falling petal {k} {i}", self.petal[i % 3]))
                o.visible_shadow = False
                fr = np.arange(t0, t0 + int((top - .03) / v * fps) + 6, 6)
                t = (fr - t0) / fps
                curve(o, "location", [(int(f), O(k, x + q * math.sin(u * w + p) + .10 * u, y + q * .7 * math.cos(u * w * .8 + p), max(.03, top - v * u + .05 * math.sin(2 * (u * w + p))))) for f, u in zip(fr, t)])
                curve(o, "rotation_euler", [(int(f), (.9 * math.sin(u * w + p + 1), .9 * math.cos(u * w * .9 + p), p + u * 1.3)) for f, u in zip(fr, t)])
                s = r.uniform(.8, 1.3)
                curve(o, "scale", [(t0 - 1, (0, 0, 0)), (t0, (s,) * 3), (max(int(fr[-1]) + 60, t0 + 1), (s,) * 3)], "CONSTANT")
                for f, hide in ((min(a, t0) - 2, True), (max(a, t0), False), (b, True)):  # each set keeps its own petals
                    o.hide_render = hide
                    o.keyframe_insert("hide_render", frame=f)

    @staticmethod
    def clear_lens(limit=.05):
        """A petal that drifts right past the lens looks like a hat on somebody. Hide each one that grows wider than
        `limit` of the picture, for that whole shot. Returns {petal: [(first frame, last frame of the shot)]}."""
        sc = bpy.context.scene
        petals = [o for o in sc.objects if o.name.startswith("Falling petal")]
        others = [o for o in sc.objects if o.type not in ("CAMERA", "EMPTY", "ARMATURE") and o not in petals and not o.hide_viewport]
        for o in others:
            o.hide_viewport = True
        width = np.array([max(o.data.vertices, key=lambda v: v.co.length).co.length * 2 for o in petals])
        starts = sorted({sc.frame_start, *(m.frame for m in sc.timeline_markers if m.camera)})
        big = {}
        for a, b in zip(starts, [*(f - 1 for f in starts[1:]), sc.frame_end]):
            for f in range(a, b + 1, 2):
                sc.frame_set(f)
                M = np.array(sc.camera.matrix_world.inverted())
                P = np.array([(*o.matrix_world.translation, 1) for o in petals]) @ M.T
                size = width * np.array([0 if o.hide_render else o.scale[0] for o in petals])
                fx = sc.camera.data.lens / sc.camera.data.sensor_width
                z = np.maximum(-P[:, 2], .02)
                x, y, w = abs(P[:, 0]) / z * fx, abs(P[:, 1]) / z * fx, size / z * fx
                for i in np.flatnonzero((P[:, 2] < .05) & (w > limit) & (x < .5 + w) & (y < .29 + w)):
                    big.setdefault(petals[i].name, set()).add((a, b))
        for name, shots in big.items():
            o = bpy.data.objects[name]
            curve_ = next(c for c in _curves(o) if c.data_path == "hide_render")
            for a, b in shots:
                after = curve_.evaluate(b + 1) > .5
                for q in [q for q in curve_.keyframe_points if a <= q.co.x <= b]:
                    curve_.keyframe_points.remove(q)
                for f, hide in ((a, True), (b + 1, after)):
                    o.hide_render = hide
                    o.keyframe_insert("hide_render", frame=f)
        for o in others:
            o.hide_viewport = False
        return {k: sorted(v) for k, v in big.items()}

    def beams(self):
        for x, y, r0, r1, lean, p in ((2.6, 1.8, .30, 1.0, (.16, .10), .20), (-1.6, 3.4, .25, .8, (.14, .12), .16), (.9, -4.2, .35, 1.2, (.18, .06), .18)):
            J.shaft(self.kit, 1, x, y, r0, r1, 9, lean, p, "#c9b8ff")
