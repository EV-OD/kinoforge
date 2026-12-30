"""A brick hill town: carved windows, tiled roofs, a street, a square, a great iron lamp and a tower.

Every light in it is its own object. One material reads the object's colour, and the colour's alpha is how bright it burns,
so a hundred windows cost one shader and can each be lit at their own moment.
"""

import math
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.append(str(Path(__file__).resolve().parent.parent / "heart_of_the_jungle"))
from jungle import Fog, Kit, curve, empty  # noqa: E402

from kinoforge.core.figure import Part, ball, grid, tube  # noqa: E402
from kinoforge.tools.character import build_mesh  # noqa: E402

S = bpy.context.scene
FLOOR, DOOR_Y = 2.25, 13.0
WALL, WOOD, ROOF, STONE, DARK = range(5)


def box(x0, x1, y0, y1, z0, z1, mat=0):
    v = np.array([(x, y, z) for z in (z0, z1) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))], float)
    return Part(v, [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)], mat)


def slab(a, b, c, d, thick, mat=0):
    """A roof plane from four corners."""
    q = np.array([a, b, c, d], float)
    n = np.cross(q[1] - q[0], q[3] - q[0])
    n /= np.linalg.norm(n)
    v = np.vstack([q - n * thick, q])
    return Part(v, [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)], mat)


def around(n, r, z, turn=0.0):
    a = np.arange(n) / n * math.tau + turn
    return np.stack([np.cos(a) * r, np.sin(a) * r, np.full(n, z)], -1)


def lathe(n, rows, mat=0, turn=0.0):
    """rows: [(radius, height)]"""
    return grid(np.stack([around(n, r, z, turn) for r, z in rows]), closed=True, caps=True, mat=mat)


class TownKit(Kit):
    """Stone, brick, wood and light."""

    def __init__(self, K):
        self.K, self.fog, self.rng = K, Fog(), np.random.default_rng(5)
        K.material_maps(material="Town brick", kind="brick", tile=1.15, colors=["#4a2418", "#b0633f"], normal_strength=1.4, vary=.35)
        K.material_maps(material="Town wood", kind="wood", tile=.8, colors=["#1c0f09", "#6b4128"], normal_strength=1.5)
        K.material_maps(material="Town tiles", kind="roof_tiles", tile=1.3, colors=["#2b1a18", "#8a4a35"], normal_strength=1.8, vary=.3)
        K.material_maps(material="Town cobbles", kind="cobblestone", tile=1.5, colors=["#23262c", "#8d9096"], normal_strength=1.8)
        K.material_maps(material="Town stone", kind="stone", tile=1.4, colors=["#33343a", "#9a9a98"], normal_strength=1.2)
        K.material_maps(material="Town shutter", kind="wood", tile=.5, colors=["#16302f", "#4f7f78"], normal_strength=1.4, vary=.8)
        M = bpy.data.materials
        c = next(n for n in M["Town cobbles"].node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        c.inputs["Coat Weight"].default_value, c.inputs["Coat Roughness"].default_value = .45, .22  # it rained this afternoon
        self.house = [M["Town brick"], M["Town wood"], M["Town tiles"], M["Town stone"], self.mat("Town dark", "#07080b", .9)]
        self.iron = self.mat("Lamp iron", "#1b1d22", .42, metallic=.9)
        self.gold = self.mat("Old gold", "#c08a35", .35, metallic=1)
        self.glass = self.mat("Lamp glass", "#cfe0e8", .08, alpha=.16)
        self.light = self.glow("Window light", "#ffffff", 1)
        nt = self.light.node_tree
        b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
        info, mul, tc, sep, ramp, mix = (nt.nodes.new(t) for t in ("ShaderNodeObjectInfo", "ShaderNodeMath", "ShaderNodeTexCoord", "ShaderNodeSeparateXYZ", "ShaderNodeMapRange", "ShaderNodeMath"))
        mul.operation = mix.operation = "MULTIPLY"
        ramp.inputs[1].default_value, ramp.inputs[2].default_value, ramp.inputs[3].default_value, ramp.inputs[4].default_value = 0, 1, 1.35, .5
        nt.links.new(tc.outputs["Generated"], sep.inputs[0])
        nt.links.new(sep.outputs[2], ramp.inputs[0])
        nt.links.new(info.outputs["Alpha"], mul.inputs[0])
        mul.inputs[1].default_value = 1.35
        nt.links.new(mul.outputs[0], mix.inputs[0])
        nt.links.new(ramp.outputs[0], mix.inputs[1])  # brighter near the lamp on the sill
        nt.links.new(info.outputs["Color"], b.inputs["Emission Color"])
        nt.links.new(mix.outputs[0], b.inputs["Emission Strength"])
        self.flags = [self.mat(f"Flag {i}", c, .9) for i, c in enumerate(("#c8372d", "#e8c23a", "#2f6fae", "#3d8f55", "#e8e2d2"))]


def lit_object(name, mesh, loc=(0, 0, 0), rot=0.0, color=(1, .56, .20)):
    o = bpy.data.objects.new(name, mesh)
    S.collection.objects.link(o)
    o.location, o.rotation_euler.z, o.color = loc, rot, (*color, 0)
    o.visible_shadow = False
    return o


def burn(o, keys):
    """keys: [(frame, brightness)]"""
    c = tuple(o.color)[:3]
    curve(o, "color", [(f, (*c, v)) for f, v in keys], "LINEAR")


WIN = (.33, .50)  # half width, half height


def window(x, z, frame=True):
    """A carved window: deep sill, horned lintel, lattice."""
    w, h = WIN
    ps = [box(x - w - .10, x + w + .10, -.09, 0, z - h - .10, z - h, WOOD), box(x - w - .22, x + w + .22, -.12, 0, z + h, z + h + .11, WOOD),
          box(x - w - .10, x - w, -.08, 0, z - h, z + h, WOOD), box(x + w, x + w + .10, -.08, 0, z - h, z + h, WOOD), box(x - w - .16, x + w + .16, -.15, 0, z - h - .16, z - h - .10, WOOD)]
    for i in range(1, 4):
        ps.append(box(x - w + i * w / 2 - .011, x - w + i * w / 2 + .011, -.048, -.026, z - h, z + h, WOOD))
    for i in range(1, 5):
        ps.append(box(x - w, x + w, -.046, -.028, z - h + i * h / 2.5 - .011, z - h + i * h / 2.5 + .011, WOOD))
    return ps


def house(r, w, floors, d=4.2, door=True, middle=False):
    """Front on y = 0, looking along -y. Returns (solid part, windows [(x, z)], door x or None)."""
    H = FLOOR * floors
    ps = [box(-w / 2, w / 2, 0, d, 0, H, WALL), box(-w / 2 - .04, w / 2 + .04, -.05, d, 0, .32, STONE)]
    wins, n = [], 3 if middle else max(1, int(w / 1.35))
    xs = (np.arange(n) - (n - 1) / 2) * (w / n)
    dx = float(xs[1 if middle else r.integers(n)]) if door else None
    for k in range(floors):
        z = FLOOR * k + 1.28
        if k:
            z0 = FLOOR * k
            ps.append(box(-w / 2 - .03, w / 2 + .03, -.10, .02, z0 - .07, z0 + .07, WOOD))
            for q in np.arange(-w / 2 + .12, w / 2 - .05, .24):  # the ends of the floor beams
                ps.append(box(q, q + .09, -.17, 0, z0 - .05, z0 + .05, WOOD))
        for x in xs:
            if k == 0 and door and x == dx:
                continue
            ps += window(float(x), z)
            wins.append((float(x), z))
    if door:
        ps += [box(dx - .60, dx - .47, -.13, 0, .10, 2.02, WOOD), box(dx + .47, dx + .60, -.13, 0, .10, 2.02, WOOD), box(dx - .74, dx + .74, -.18, 0, 2.0, 2.16, WOOD),
               box(dx - .62, dx + .62, -.34, 0, 0, .10, STONE)]
    # a deep roof on struts
    e, up = .85, 1.0 + .16 * d
    a, b = -w / 2 - .25, w / 2 + .25
    ps += [slab((a, -e, H - .15), (b, -e, H - .15), (b, d / 2, H + up), (a, d / 2, H + up), .11, ROOF), slab((b, d + e, H - .15), (a, d + e, H - .15), (a, d / 2, H + up), (b, d / 2, H + up), .11, ROOF),
           box(a, b, d / 2 - .10, d / 2 + .10, H + up - .06, H + up + .10, ROOF)]
    for x in (-w / 2, w / 2):
        ps.append(Part(np.array([(x, 0, H), (x, d, H), (x, d / 2, H + up - .05)], float), [(0, 1, 2), (2, 1, 0)], WALL))
    for x in np.linspace(-w / 2 + .2, w / 2 - .2, max(2, int(w / .9))):
        ps.append(tube([(x, 0, H - .85), (x, -e * .80, H - .16)], .035, n=6, mat=WOOD))
    ps.append(box(a, b, -e - .02, -e + .06, H - .27, H - .12, WOOD))
    return Part.join(ps), wins, dx


class Town:
    def __init__(self, kit):
        self.kit = kit
        r = self.r = np.random.default_rng(9)
        w, h = WIN
        self.pane = kit.proto("Pane", box(-w, w, -.022, -.005, -h, h), [kit.light])
        bars = [box(0, w * .98, -.02, 0, -h, h)] + [box(.02, w * .94, -.034, -.02, q - .035, q + .035) for q in (-h * .72, 0, h * .72)]
        M = bpy.data.materials["Town shutter"]
        self.leaf = [kit.proto("Shutter L", Part.join(bars), [M], True)]
        q = Part.join(bars)
        q.v[:, 0] *= -1
        q.f = [f[::-1] for f in q.f]
        self.leaf.append(kit.proto("Shutter R", q, [M], True))
        self.windows = []  # (pane, left leaf, right leaf, world xyz)
        self.far = []  # (panes of a whole house, world xyz)
        self.lamps = []  # (glass, world xyz)
        self.doors = {}
        self.ground()
        # ---- the street: two walls of houses, and the corners where it meets the square
        for sg in (-1, 1):
            y = 9.75
            self.add(sg * 4.05, 5.5, 0, 4.1, 3 + (sg < 0))
            while y < 42:
                mine = sg > 0 and y < DOOR_Y  # the door Tara knocks on is in the middle of its house
                wd = 2 * (DOOR_Y - y) if mine and y > 10 else 1.3 if mine else float(r.uniform(3.1, 4.3))
                at = y + wd / 2
                self.add(sg * (2.0 + r.uniform(0, .10) * (not mine)), at, sg * -90, wd, 3 if mine else int(r.integers(3, 5)), centre=mine and wd > 2)
                y = at + wd / 2 + .04
        for sg in (-1, 1):  # the sides of the square, and the row behind the lamp
            for y in (3.4, -.5, -4.4):
                self.add(sg * (6.2 + r.uniform(0, .2)), y, sg * -90, 3.8, int(r.integers(3, 5)))
            for x in (3.9, 7.9):
                self.add(sg * x, -7.4, 180, 3.8, int(r.integers(2, 5)))
        # ---- the hill: a few houses, many times
        self.protos = []
        for i in range(7):
            p, wins, _ = house(r, float(r.uniform(3.2, 5)), 2 + i % 3, door=False)
            glow = Part.join([box(x - w, x + w, -.03, -.01, z - h, z + h) for x, z in wins])
            self.protos.append((kit.proto(f"Hill house {i}", p, kit.house, True), kit.proto(f"Hill panes {i}", glow, [kit.light])))
        spots = []
        for _ in range(4000):
            x, y = r.uniform(-58, 58), r.uniform(-62, 46)
            if abs(x) < 12.5 and y > -12.5 or abs(x) < 5.5 or any(abs(x - a) < 5.2 and abs(y - b) < 5.6 for a, b in spots):
                continue
            spots.append((x, y))
        for i, (x, y) in enumerate(spots):
            a, z = math.atan2(-6 - y, -x) + math.pi / 2 + r.normal(0, .25), float(self.z(x, y)) - .2
            for me, panes in ((self.protos[i % 7][0], False), (self.protos[i % 7][1], True)):
                if panes:
                    self.far.append((lit_object(f"Hill light {i}", me, (x, y, z), a, self.warm()), (x, y, z)))
                else:
                    o = bpy.data.objects.new(f"Hill house {i}", me)
                    S.collection.objects.link(o)
                    o.location, o.rotation_euler.z = (x, y, z), a
        self.tower(0, -19)
        self.great_lamp()
        self.street_lamps()
        self.strings()
        self.clutter()

    def warm(self):
        r = self.r
        return (1, r.uniform(.34, .50), r.uniform(.05, .15))

    def z(self, x, y):
        x, y = np.asarray(x, float), np.asarray(y, float)
        return .42 * np.maximum(abs(x) - 11, 0) + .30 * np.maximum(-y - 24, 0) + .012 * np.sin(x * 1.7) * np.sin(y * 1.3) - .03 * np.exp(-((abs(x) - 1.35) / .16) ** 2) * (y > 5)

    def ground(self):
        t = np.linspace(-1, 1, 260)
        q = np.sign(t) * abs(t) ** 1.8 * 75
        X, Y = np.meshgrid(q, q)
        o = build_mesh("Cobbles", grid(np.stack([X, Y, self.z(X, Y)], -1)), [bpy.data.materials["Town cobbles"]])
        o.visible_shadow = False

    def add(self, x, y, deg, w, floors, centre=False):
        p, wins, dx = house(self.r, w, floors, middle=centre)
        n = len([o for o in S.objects if o.name.startswith("House ")])
        if centre:
            self.home = n
        o = build_mesh(f"House {n}", p, self.kit.house)
        o.data.polygons.foreach_set("use_smooth", [False] * len(o.data.polygons))
        a = math.radians(deg)
        o.location, o.rotation_euler.z = (x, y, 0), a
        c, s = math.cos(a), math.sin(a)
        at = lambda u, v, z: (x + u * c - v * s, y + u * s + v * c, z)  # noqa: E731
        w_ = WIN[0]
        for u, z in wins:
            i = len(self.windows)
            pane = lit_object(f"Window {i}", self.pane, at(u, 0, z), a, self.warm())
            leaves = []
            for me, sg in zip(self.leaf, (-1, 1)):
                q = bpy.data.objects.new(f"Shutter {i} {sg}", me)
                S.collection.objects.link(q)
                q.location, q.rotation_euler.z = at(u + sg * w_, -.085, z), a
                leaves.append(q)
            self.windows.append((pane, *leaves, at(u, 0, z), a))
        # its door
        slit = lit_object(f"Slit {n}", self.kit.proto(f"Slit {n}", box(-.44, .44, -.10, -.06, .10, .135), [self.kit.light]), at(dx, 0, 0), a, (1, .50, .16))
        hall = lit_object(f"Hall {n}", self.kit.proto(f"Hall {n}", box(-.47, .47, -.03, -.01, .10, 2.0), [self.kit.light]), at(dx, 0, 0), a, (1, .50, .18))
        planks = [box(.015 + i * .186, .015 + (i + 1) * .186 - .008, -.045, 0, .14, 1.98) for i in range(5)] + [box(.02, .92, -.07, -.045, q, q + .10) for q in (.45, 1.5)] + [ball((.80, -.09, 1.0), (.035,) * 3, 10, 8)]
        leaf = build_mesh(f"Door {n}", Part.join(planks), [bpy.data.materials["Town wood"]])
        leaf.location, leaf.rotation_euler.z = at(dx - .47, -.06, 0), a
        self.doors[n] = (leaf, slit, hall, at(dx, 0, 0), a)

    def tower(self, x, y):
        ps = [box(-3.6, 3.6, -3.6, 3.6, 0, .5, STONE), box(-3.0, 3.0, -3.0, 3.0, .5, 1.0, STONE)]
        z, self.tower_lights = 1.0, []
        for k, (b, h, e) in enumerate(((2.0, 3.0, 3.5), (1.45, 2.1, 2.7), (.95, 1.7, 1.9))):
            ps.append(box(-b, b, -b, b, z, z + h, WALL))
            for q in (-b, b):
                ps += [box(q - .09, q + .09, -b - .06, b + .06, z, z + h, WOOD), box(-b - .06, b + .06, q - .09, q + .09, z + h - .2, z + h, WOOD)]
            top = z + h + e * .42
            for i in range(4):
                a, b2 = math.tau * i / 4 + math.pi / 4, math.tau * (i + 1) / 4 + math.pi / 4
                R, q = e * math.sqrt(2), b * .55 * math.sqrt(2)
                ps.append(slab((math.cos(a) * R, math.sin(a) * R, z + h - .1), (math.cos(b2) * R, math.sin(b2) * R, z + h - .1), (math.cos(b2) * q, math.sin(b2) * q, top), (math.cos(a) * q, math.sin(a) * q, top), .12, ROOF))
                for u in np.linspace(-.8, .8, 4):
                    p0 = np.array([u * b, -b, z + h - .8])
                    p1 = np.array([u * e * .9, -e * .86, z + h - .14])
                    c, s = math.cos(math.tau * i / 4), math.sin(math.tau * i / 4)
                    rot = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
                    ps.append(tube([rot @ p0, rot @ p1], .05, n=6, mat=WOOD))
            ps += [box(-.55 * b, .55 * b, b, b + .08, z + .2, z + h * .72, WOOD)]
            g = lit_object(f"Tower light {k}", self.kit.proto(f"Tower light {k}", box(-.42 * b, .42 * b, b + .08, b + .10, z + .3, z + h * .66), [self.kit.light]), (x, y, 0), 0, (1, .52, .18))
            self.tower_lights.append(g)
            z = top - .1
        o = build_mesh("Tower", Part.join(ps), self.kit.house)
        o.data.polygons.foreach_set("use_smooth", [False] * len(o.data.polygons))
        o.location = (x, y, 0)
        f = build_mesh("Tower crown", lathe(20, [(.42, 0), (.46, .15), (.20, .35), (.30, .62), (.16, .85), (.05, 1.05), (.015, 1.7)]), [self.kit.gold])
        f.location = (x, y, z - .05)

    def great_lamp(self):
        k = self.kit
        base = build_mesh("Lamp step", lathe(8, [(.86, 0), (.86, .40), (.82, .45)], turn=math.pi / 8), [bpy.data.materials["Town stone"]])
        base.data.polygons.foreach_set("use_smooth", [False] * len(base.data.polygons))
        post = lathe(20, [(.22, .44), (.22, .52), (.13, .62), (.10, .95), (.125, 1.0), (.10, 1.05), (.070, 1.2), (.055, 2.5), (.085, 2.56), (.085, 2.62), (.05, 2.70), (.05, 2.92), (.17, 3.02), (.24, 3.06), (.24, 3.10)])
        ps = [post]
        A = around(6, .245, 0)
        for a in A:  # six ribs of the lantern, a domed roof, a finial
            ps.append(tube([(a[0], a[1], 3.08), (a[0] * 1.32, a[1] * 1.32, 3.74)], .013, n=6))
        ps += [lathe(6, [(.40, 3.73), (.41, 3.77), (.24, 3.92), (.10, 4.02), (.09, 4.10), (.02, 4.14)]), tube([(0, 0, 4.12), (0, 0, 4.32)], [.02, .005], n=8), ball((0, 0, 4.17), (.04,) * 3, 12, 8)]
        for sg in (-1, 1):  # two curls to lean a ladder on
            q = np.linspace(0, 1, 16)
            ps.append(tube(np.stack([sg * (.06 + .34 * np.sin(q * 2.6)), 0 * q, 2.30 + .26 * q + .05 * np.sin(q * 9)], -1), .017, n=6))
        build_mesh("Great lamp", Part.join(ps), [k.iron])
        g = build_mesh("Great lamp glass", Part.join([slab((*(A[i, :2] * .97), 3.10), (*(A[(i + 1) % 6, :2] * .97), 3.10), (*(A[(i + 1) % 6, :2] * 1.28), 3.73), (*(A[i, :2] * 1.28), 3.73), .004) for i in range(6) if i != 1]), [k.glass])
        g.visible_shadow = False

    def street_lamps(self):
        k = self.kit
        cage = [lathe(6, [(.13, -.06), (.05, .03), (.015, .07)]), lathe(6, [(.075, -.42), (.075, -.39)])] + [tube([(p[0], p[1], -.40), (p[0] * 1.5, p[1] * 1.5, -.06)], .007, n=5) for p in around(6, .072, 0)]
        for p in cage:
            p.v[:, 1] -= .46  # it hangs from the end of the arm
        body = Part.join([tube([(0, 0, 0), (0, -.18, .10), (0, -.42, .06), (0, -.46, -.02)], .016, n=6), box(-.05, .05, -.03, 0, -.10, .14), *cage])
        me = k.proto("Wall lamp", body, [k.iron])
        glass = k.proto("Wall lamp light", lathe(6, [(.066, -.385), (.10, -.07)]), [k.light])
        for i, y in enumerate(np.arange(7.5, 41, 4.8)):
            sg = 1 if i % 2 else -1
            for loc, a in (((sg * 1.98, float(y), 2.95), sg * -90),):
                self.hang(me, glass, loc, a)
        for x, y, a in ((6.15, 1.4, -90), (-6.15, 1.4, 90), (6.15, -2.5, -90), (-6.15, -2.5, 90), (2.3, 5.45, 0), (-2.3, 5.45, 0), (2.2, -7.35, 180), (-2.2, -7.35, 180)):
            self.hang(me, glass, (x, y, 2.95), a)

    def hang(self, me, glass, loc, deg):
        a = math.radians(deg)
        o = bpy.data.objects.new(f"Wall lamp {len(self.lamps)}", me)
        S.collection.objects.link(o)
        o.location, o.rotation_euler.z = loc, a
        out = (loc[0] + .46 * math.sin(a), loc[1] - .46 * math.cos(a), loc[2])
        self.lamps.append((lit_object(f"Lamp light {len(self.lamps)}", glass, out, a, (1, .60, .22)), out))

    def strings(self):
        r = self.r
        for i, (a, b) in enumerate((((-2, 8.6, 5.2), (2, 9.8, 5.6)), ((-2, 14.6, 5.4), (2, 13.6, 5.0)), ((-2, 19, 5.0), (2, 20.5, 5.7)), ((-2, 26, 5.6), (2, 25, 5.2)), ((-2, 32, 5.2), (2, 33, 5.6)),
                                    ((-6.2, 3.2, 6.2), (-.1, 0, 4.0)), ((6.2, 3.0, 6.0), (.1, 0, 4.0)), ((-6.2, -4, 6.3), (-.1, 0, 4.0)), ((6.2, -4.4, 6.0), (.1, 0, 4.0)))):
            a, b = np.array(a, float), np.array(b, float)
            ln = np.linalg.norm(b - a)
            q = np.linspace(0, 1, 40)[:, None]
            c = a + (b - a) * q + np.array([0, 0, -1]) * (.10 * ln * 4 * q * (1 - q))
            mid = (a + b) / 2
            ps = [tube(c - mid, .006, n=5, mat=4)]
            d = (b - a) / ln
            for j, t in enumerate(np.arange(.04, .97, .30 / ln)):
                p = np.array([np.interp(t, q[:, 0], c[:, m]) for m in range(3)]) - mid
                tilt = np.array([-d[1], d[0], 0]) * r.uniform(-.09, .09)
                v = np.array([p, p + d * .21, p + d * .21 + tilt + (0, 0, -.27), p + tilt * 1.3 + (0, 0, -.27)])
                ps.append(Part(v, [(0, 1, 2, 3)], j % 5))
            o = build_mesh(f"Flags {i}", Part.join(ps), self.kit.flags)
            o.location, o.visible_shadow = mid, False
            e = o.driver_add("rotation_euler", 0 if abs(d[0]) > .5 else 1).driver
            e.expression = f"{.05 + .02 * (i % 3)} * sin(frame * .045 + {i}) + .03 * sin(frame * .13 + {i * 2})"

    def clutter(self):
        r, k = self.r, self.kit
        wood, stone = bpy.data.materials["Town wood"], bpy.data.materials["Town stone"]
        clay = k.mat("Clay", "#8a4a2c", .8)
        crate = k.proto("Crate", Part.join([box(-.24, .24, -.2, .2, 0, .36)] + [box(-.26, .26, -.22, -.2, z, z + .09) for z in (.01, .135, .26)] + [box(-.26, -.19, -.235, -.2, 0, .36), box(.19, .26, -.235, -.2, 0, .36)]), [wood], True)
        jar = k.proto("Jar", lathe(20, [(.10, 0), (.19, .12), (.20, .26), (.11, .42), (.10, .46), (.13, .49), (.12, .50)]), [clay])
        block = k.proto("Bench", Part.join([box(-.7, .7, -.18, .18, .36, .43), box(-.6, -.48, -.15, .15, 0, .36), box(.48, .6, -.15, .15, 0, .36)]), [stone], True)
        for i, y in enumerate(np.arange(7, 40, 1.35)):
            sg = r.choice([-1, 1])
            if abs(y - DOOR_Y) < 2.4 and sg > 0 or r.random() < .25:
                continue
            o = bpy.data.objects.new(f"Clutter {i}", (crate, jar, jar)[r.integers(3)])
            S.collection.objects.link(o)
            o.location, o.rotation_euler.z, s = (sg * 1.68, y, 0), sg * -math.pi / 2 + r.normal(0, .2), r.uniform(.8, 1.25)
            o.scale = (s,) * 3
        for x, y, a in ((-4.6, 3.6, .4), (4.7, -3.4, 2), (-4.4, -4.8, -.5)):
            o = bpy.data.objects.new("Bench", block)
            S.collection.objects.link(o)
            o.location, o.rotation_euler.z = (x, y, 0), a


def stars(kit, n=420):
    r = np.random.default_rng(3)
    d = r.normal(size=(n, 3))
    d[:, 2] = abs(d[:, 2]) * .8 + .12
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    o = build_mesh("Stars", Part.join([ball(p * 190, (r.uniform(.10, .30),) * 3, 6, 4) for p in d]), [kit.glow("Stars", "#dfe8ff", 2.2)])
    o.visible_shadow = False
    return o


def paper_lanterns(kit, n, first, last, fps):
    """Lanterns let go from the courtyards. They rise and drift with the same wind."""
    me = kit.proto("Paper lantern", lathe(14, [(.13, 0), (.19, .10), (.21, .26), (.17, .40), (.06, .46)]), [kit.light])
    r = np.random.default_rng(17)
    for i in range(n):
        x, y = r.uniform(-20, 20), r.uniform(-34, 1)
        t0 = first + int(r.exponential(1.3) * fps) + (0 if i < 10 else int(1.0 * fps))
        o = lit_object(f"Sky lantern {i}", me, (x, y, 0), r.uniform(0, 6), (1, r.uniform(.40, .52), r.uniform(.08, .16)))
        z0, v = 3.0 + .42 * max(abs(x) - 11, 0) + .3 * max(-y - 24, 0), r.uniform(1.3, 2.6)
        fr = np.arange(t0, max(last, t0 + 13) + 12, 12)
        t = (fr - t0) / fps
        curve(o, "location", [(int(f), (x + .25 * u + .3 * math.sin(u * .8 + i), y + .1 * u, z0 + v * u)) for f, u in zip(fr, t)], "LINEAR")
        curve(o, "scale", [(1, (0, 0, 0)), (t0, (0, 0, 0)), (t0 + 8, (r.uniform(.9, 1.5),) * 3)], "LINEAR")
        burn(o, [(1, .8), (last, .8)])


__all__ = ["DOOR_Y", "Town", "TownKit", "burn", "empty", "paper_lanterns", "stars"]
