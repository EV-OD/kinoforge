"""The places and things of the film: a lamp-lit forest path (set 0) and the café by the waterfall (set 1), local metres in both.

Set 1, seen from the path: the falls at y -9, their pool in front, a bench facing the water, a table for two, the café on the left.
"""

import math
import sys
from pathlib import Path

import bpy
import numpy as np

for d in ("heart_of_the_jungle", "first_lamp"):
    sys.path.append(str(Path(__file__).resolve().parent.parent / d))

import jungle as J  # noqa: E402
from jungle import O, curve  # noqa: E402
from town import TownKit, box, lathe, lit_object, slab  # noqa: E402

from kinoforge.core.figure import Part, ball, grid, smooth, tube  # noqa: E402
from kinoforge.core.util import color as rgba  # noqa: E402
from kinoforge.tools.character import build_mesh  # noqa: E402

S = bpy.context.scene
FALL_X, POOL, TABLE, BENCH, SEAT = 1.2, (1.2, -6.5, 3.6, 2.5), (-1.3, 1.0), (1.0, -2.80), .45
TOP = .80  # the table
CHOC = {"red": "#ff2a2a", "yellow": "#ffc61a", "blue": "#2a7bff", "green": "#35c94a", "orange": "#ff7a1a", "brown": "#7a4020"}


class Glade(J.Place):
    """A clearing with a basin for the pool."""

    def z(self, x, y):
        x, y = np.asarray(x, float), np.asarray(y, float)
        r = np.hypot((x - POOL[0]) / POOL[2], (y - POOL[1]) / POOL[3])
        q = smooth(1.35, .85, r)
        return super().z(x, y) * (1 - smooth(1.7, 1.1, r)) - .9 * q

    def grow(self):
        """Moss over the whole clearing, trodden earth only where one walks."""
        me = next(o.data for o in self.col.objects if o.data and o.data.name.startswith("Ground"))
        a, n = me.color_attributes[0], len(me.vertices)
        co, c = np.zeros(n * 3), np.zeros(len(a.data) * 4)
        me.vertices.foreach_get("co", co)
        a.data.foreach_get("color", c)
        co, c = co.reshape(-1, 3), c.reshape(-1, 4)
        if a.domain == "CORNER":
            v = np.zeros(len(me.loops), int)
            me.loops.foreach_get("vertex_index", v)
            co = co[v]
        x, y = co[:, 0], co[:, 1]
        walk = smooth(1.0, .45, abs(x + .13 * y - .1) + .15 * np.sin(y * 2.3)) * smooth(.4, 2.0, y) + smooth(1.5, .8, np.hypot(x - TABLE[0], y - TABLE[1])) + smooth(1.2, .7, np.hypot((x - 1) / 1.4, y + 2.9))
        c[:, 1], c[:, 2] = np.clip(walk, 0, 1) * .8, np.clip(.85 + .3 * J.noise2(x * 1.7, y * 1.7, 4) - walk, 0, 1)
        a.data.foreach_set("color", c.ravel())


def link(o):
    S.collection.objects.link(o)
    return o


def soft(kit, name, color, power, falloff=2.2):
    """Light without a surface: brightest through the middle, nothing at the edge."""
    m = kit.glow(name, color, power)
    nt = m.node_tree
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    em, tr, add, lw, inv, pw, mul, val = (nt.nodes.new(t) for t in ("ShaderNodeEmission", "ShaderNodeBsdfTransparent", "ShaderNodeAddShader", "ShaderNodeLayerWeight", "ShaderNodeMath", "ShaderNodeMath", "ShaderNodeMath", "ShaderNodeValue"))
    val.name, val.outputs[0].default_value = "power", power
    em.inputs[0].default_value, lw.inputs[0].default_value = rgba(color), .5
    inv.operation, pw.operation, mul.operation = "SUBTRACT", "POWER", "MULTIPLY"
    inv.inputs[0].default_value, pw.inputs[1].default_value = 1, falloff
    L = nt.links.new
    L(lw.outputs["Facing"], inv.inputs[1])
    L(inv.outputs[0], pw.inputs[0])
    L(pw.outputs[0], mul.inputs[0])
    L(val.outputs[0], mul.inputs[1])
    L(mul.outputs[0], em.inputs[1])
    L(em.outputs[0], add.inputs[0])
    L(tr.outputs[0], add.inputs[1])
    L(add.outputs[0], out.inputs[0])
    m.surface_render_method, m.use_backface_culling = "BLENDED", True
    m["nofog"] = 1
    return m


def power(m, keys):
    curve(m.node_tree, 'nodes["power"].outputs[0].default_value', keys, "LINEAR")


def falling(name, speed, scale, strength, seed):
    """Water coming down: bright streaks that run along the sheet, open between them."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    N, L = nt.nodes.new, nt.links.new
    tc, mp, nz, ramp, sep = (N(t) for t in ("ShaderNodeTexCoord", "ShaderNodeMapping", "ShaderNodeTexNoise", "ShaderNodeMapRange", "ShaderNodeSeparateXYZ"))
    em, tr, mix, out, pp, edge, mul, tint = (N(t) for t in ("ShaderNodeEmission", "ShaderNodeBsdfTransparent", "ShaderNodeMixShader", "ShaderNodeOutputMaterial", "ShaderNodeMath", "ShaderNodeMath", "ShaderNodeMath", "ShaderNodeMix"))
    mp.inputs["Scale"].default_value = (scale, .9, 1)
    mp.inputs["Location"].default_value = (seed * 3.7, 0, seed)
    mp.inputs["Location"].driver_add("default_value", 1).driver.expression = f"frame * {speed}"
    nz.inputs["Detail"].default_value, nz.inputs["Roughness"].default_value, nz.inputs["Scale"].default_value = 4, .62, 1.6
    ramp.inputs[1].default_value, ramp.inputs[2].default_value = .40, .72
    L(tc.outputs["UV"], mp.inputs[0])
    L(mp.outputs[0], nz.inputs["Vector"])
    L(nz.outputs[0], ramp.inputs[0])
    L(tc.outputs["UV"], sep.inputs[0])
    pp.operation, edge.operation, mul.operation = "PINGPONG", "SMOOTH_MIN", "MULTIPLY"
    pp.inputs[1].default_value = .5
    L(sep.outputs[0], pp.inputs[0])  # soft at both sides
    e2 = N("ShaderNodeMapRange")
    e2.inputs[1].default_value, e2.inputs[2].default_value = 0, .22
    nt.nodes.remove(edge)
    L(pp.outputs[0], e2.inputs[0])
    L(ramp.outputs[0], mul.inputs[0])
    L(e2.outputs[0], mul.inputs[1])
    tint.data_type = "RGBA"
    tint.inputs[6].default_value, tint.inputs[7].default_value = rgba("#2f86b8"), rgba("#d8f4ff")
    L(ramp.outputs[0], tint.inputs[0])
    L(tint.outputs[2], em.inputs[0])
    em.inputs[1].default_value = strength
    L(mul.outputs[0], mix.inputs[0])
    L(tr.outputs[0], mix.inputs[1])
    L(em.outputs[0], mix.inputs[2])
    L(mix.outputs[0], out.inputs[0])
    m.surface_render_method = "BLENDED"
    m["nofog"] = 1
    return m


def water_top(kit):
    m = kit.mat("Pool water", "#0d3a48", .07, specular=.7)
    nt = m.node_tree
    b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    nz, bump, geo = (nt.nodes.new(t) for t in ("ShaderNodeTexNoise", "ShaderNodeBump", "ShaderNodeNewGeometry"))
    nz.noise_dimensions = "4D"
    nz.inputs["Scale"].default_value, nz.inputs["Detail"].default_value = 3.4, 3
    nz.inputs["W"].driver_add("default_value").driver.expression = "frame / 26"
    bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = .35, .06
    nt.links.new(geo.outputs["Position"], nz.inputs["Vector"])
    nt.links.new(nz.outputs[0], bump.inputs["Height"])
    nt.links.new(bump.outputs[0], b.inputs["Normal"])
    b.inputs["Emission Color"].default_value, b.inputs["Emission Strength"].default_value = rgba("#1a7f95"), .10
    return m


def pocket_lamp(kit):
    """A little lamp on a bent stick. Returns (stand mesh, glass mesh); both share an origin at the foot."""
    q = np.linspace(0, 1, 10)
    stick = tube(np.stack([.16 * q ** 3, 0 * q, .82 * np.sin(q * 1.72)], -1), np.linspace(.016, .009, 10), n=8)
    cx, z = .165, .80
    cap = lathe(12, [(.010, .02), (.045, -.02), (.050, -.03), (.004, -.031)], mat=1)
    foot = lathe(12, [(.004, -.170), (.046, -.170), (.046, -.155), (.004, -.154)], mat=1)
    for p in (cap, foot):
        p.v += (cx, 0, z - .03)
    glass = lathe(12, [(.026, -.155), (.041, -.12), (.041, -.07), (.030, -.032)])
    glass.v += (cx, 0, z - .03)
    return kit.proto("Trail lamp", Part.join([stick, cap, foot]), [kit.stem, kit.iron]), kit.proto("Trail glass", glass, [kit.light])


def chocolates(kit):
    me = {}
    for c, h in CHOC.items():
        m = kit.mat(f"Chocolate {c}", h, .16, coat=1, specular=.6)
        b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        b.inputs["Emission Color"].default_value = rgba(h)
        nt = m.node_tree  # each one glows as bright as its own colour's alpha says
        info, mul = nt.nodes.new("ShaderNodeObjectInfo"), nt.nodes.new("ShaderNodeMath")
        mul.operation, mul.inputs[1].default_value = "MULTIPLY", 2.2
        nt.links.new(info.outputs["Alpha"], mul.inputs[0])
        nt.links.new(mul.outputs[0], b.inputs["Emission Strength"])
        me[c] = kit.proto(f"Chocolate {c}", ball((0, 0, 0), (.021, .021, .0115), 28, 16), [m])
    return me


def chocolate(me, c, loc, tilt=(0, 0), glow=0.0):
    o = link(bpy.data.objects.new(f"Button {c}", me[c]))
    o.location, o.rotation_euler, o.color = loc, (*tilt, 0), (*rgba(CHOC[c])[:3], glow)
    return o


def burger(kit):
    r = np.random.default_rng(4)
    R = .165
    cols = [kit.mat("Bun", "#c9782e", .42, coat=.25, subsurface=.15), kit.mat("Bun inside", "#f0cf94", .8), kit.mat("Patty", "#3d1c10", .75), kit.mat("Cheese", "#ffae1f", .35, subsurface=.2),
            kit.mat("Lettuce", "#5fae2c", .5, subsurface=.2), kit.mat("Tomato", "#d42a1c", .22, coat=.6), kit.mat("Sesame", "#f6e4b8", .5)]
    ps = [lathe(48, [(R * .82, 0), (R * .98, .012), (R, .030), (R * .96, .044), (R * .4, .046)], 0)]

    def disc(rad, z0, z1, mat, rough=0.0, n=64):
        a = np.arange(n) / n * math.tau
        w = 1 + rough * (np.sin(a * 7 + z0 * 90) + .6 * np.sin(a * 17 + 1) + r.normal(0, .4, n))
        rows = [(rad * .93, z0), (rad, z0 + (z1 - z0) * .3), (rad, z0 + (z1 - z0) * .7), (rad * .93, z1)]
        return grid(np.stack([np.stack([np.cos(a) * q * w, np.sin(a) * q * w, np.full(n, z)], -1) for q, z in rows]), closed=True, caps=True, mat=mat)

    def leaf(z, rad):
        n = 120
        a = np.arange(n) / n * math.tau
        f = np.sin(a * 11) + .5 * np.sin(a * 23 + 2)
        rows = [np.stack([np.cos(a) * rad * q, np.sin(a) * rad * q, z + .012 * k * f - .020 * k ** 2], -1) for q, k in ((.70, 0), (.92, .3), (1.06, .75), (1.15, 1.05))]
        return grid(np.stack(rows), closed=True, mat=4)

    def cheese(z, turn):
        q = np.linspace(-1, 1, 15)
        X, Y = np.meshgrid(q, q)
        d = np.hypot(X, Y) * .145
        v = np.stack([X * .145, Y * .145, z - 3.2 * np.maximum(d - R * .93, 0)], -1)
        c, s = math.cos(turn), math.sin(turn)
        v[..., :2] = v[..., :2] @ np.array([[c, s], [-s, c]])
        return grid(v, mat=3)

    ps += [leaf(.060, R), disc(R * 1.02, .062, .102, 2, .008), cheese(.106, .3)]
    for x, y in ((.055, .03), (-.05, .05), (0, -.065)):
        t = disc(.088, .108, .122, 5, 0, 32)
        t.v[:, :2] += (x, y)
        ps.append(t)
    ps += [disc(R * 1.01, .122, .160, 2, .008), cheese(.164, 1.1), leaf(.176, R * .98)]
    dome = [(R * .4, .186), (R * .96, .186), (R * 1.02, .200)] + [(R * 1.02 * math.cos(t), .205 + .098 * math.sin(t)) for t in np.linspace(.12, 1.5, 12)]
    ps.append(lathe(48, dome, 0))
    for _ in range(90):  # sesame, thicker on top
        t, a = 1.5 - abs(r.normal(0, .55)), r.uniform(0, math.tau)
        if t < .35:
            continue
        c = np.array([R * 1.02 * math.cos(t) * math.cos(a), R * 1.02 * math.cos(t) * math.sin(a), .206 + .098 * math.sin(t)])
        s = ball((0, 0, 0), (.0062, .0034, .0024), 8, 5, 6)
        b, e = r.uniform(0, 6), math.pi / 2 - t
        s.v = s.v @ np.array([[math.cos(b), math.sin(b), 0], [-math.sin(b), math.cos(b), 0], [0, 0, 1]])
        s.v = s.v @ np.array([[math.cos(e), 0, -math.sin(e)], [0, 1, 0], [math.sin(e), 0, math.cos(e)]])
        s.v = s.v @ np.array([[math.cos(a), math.sin(a), 0], [-math.sin(a), math.cos(a), 0], [0, 0, 1]])
        s.v += c
        ps.append(s)
    return build_mesh("Burger", Part.join(ps), cols)


class Cafe:
    def __init__(self, K):
        kit = self.kit = J.Kit(K)
        t = TownKit(K)
        for n in ("light", "iron", "gold", "glass"):
            setattr(kit, n, getattr(t, n))
        M = bpy.data.materials
        self.wood, self.tiles, self.shutter = M["Town wood"], M["Town tiles"], M["Town shutter"]
        self.path = J.Place(kit, 0, 3, path=1.05, keep=[(1.7, -7.5, 1.7), (-1.2, 4.6, .9), (.4, 5.4, .8), (1.3, 1.0, 1.0)])
        self.glade = Glade(kit, 1, 8, path=3.0, keep=[(1.2, -8, 6.3), (-4.4, -1, 3.7), (0, 2, 3.5), (0, -2.5, 3.6), (0, 7, 1.6), (1.2, 10.5, 2.2)], dense=.9)
        self.glade.grow()
        self.choc = chocolates(kit)
        self.trail()
        self.falls()
        self.house()
        self.lights()
        self.bench()
        self.table()
        self.flowers()

    def static(self, name, part, mats, loc=(0, 0, 0), rot=0.0, k=1):
        o = self.glade.add(self.kit.proto(name, part, mats), loc, (0, 0, rot)) if k else self.path.add(self.kit.proto(name, part, mats), loc, (0, 0, rot))
        return o

    # ---------------------------------------------------------------- the path

    def trail(self):
        kit, r = self.kit, np.random.default_rng(6)
        z = lambda x, y: float(self.path.z(x, y))  # noqa: E731
        cols = ["red", "yellow", "blue", "green", "orange"]
        self.buttons = []
        for i, y in enumerate([6.05, 4.9, 3.9, *np.arange(3.0, -17, -.85)]):
            x = (0, .16, -.14)[i] if i < 3 else .22 * math.sin(i * 1.7) + r.normal(0, .05)
            self.buttons.append(chocolate(self.choc, cols[i % 5], O(0, x, y, z(x, y) + .022), (r.normal(0, .25), r.normal(0, .25))))
        stand, glass = pocket_lamp(kit)
        self.lamps = []
        for i, y in enumerate(np.arange(4.6, -14, -1.75)):
            s = 1 if i % 2 else -1
            x = s * r.uniform(1.02, 1.18)
            self.path.add(stand, (x, float(y), z(x, y) - .03), (0, 0, math.pi if s > 0 else 0))
            g = lit_object(f"Trail glass {i}", glass, O(0, x, float(y), z(x, y) - .03), math.pi if s > 0 else 0, (1, .55, .20))
            kit.K.light_add(type="POINT", name=f"Trail light {i}", location=list(O(0, x - s * .17, float(y), z(x, y) + .68)), energy=1, color="#ff9c48", size=.06)
            q = bpy.data.objects[f"Trail light {i}"]
            q.data.use_shadow = False
            self.lamps.append((g, q, float(y)))

    # ---------------------------------------------------------------- the falls

    def falls(self):
        kit, r = self.kit, np.random.default_rng(12)
        X, Z = np.meshgrid(np.linspace(-13, 15, 130), np.linspace(-1.2, 10.5, 60))
        d = X - FALL_X
        n = J.noise2(X * .9, Z * 1.3, 2) * .55 + J.noise2(X * 2.3, Z * 3.1, 5) * .20 + .32 * np.sin(Z * 2.6 + .6 * np.sin(X * .8))
        Y = -9.5 + .030 * np.minimum(abs(d), 9) ** 2 + n * smooth(.6, 1.8, abs(d)) - .55 * smooth(1.5, .4, abs(d)) - .10 * Z
        self.static("Cliff", grid(np.stack([X, Y, Z], -1)), [kit.rock])
        m = J.shapes(kit)
        at = lambda x, zz: -9.5 + .030 * min(abs(x - FALL_X), 9) ** 2 - .10 * zz  # noqa: E731
        for _ in range(64):  # broken rock all over the face
            x, zz = r.uniform(-9, 11), r.uniform(-.2, 8.5)
            if abs(x - FALL_X) < 1.75:
                continue
            s = r.uniform(.7, 1.9)
            self.glade.add(m["rock"][r.integers(4)], (x, at(x, zz) + .1, zz), (r.uniform(-1, 1), r.uniform(-1, 1), r.uniform(0, 6)), (s, s * .8, s * r.uniform(.5, .9)))
        for _ in range(90):  # and green on its ledges
            x, zz = r.uniform(-9, 11), r.uniform(.5, 8.8)
            if abs(x - FALL_X) < 1.25:
                continue
            self.glade.add(m[("fern", "bush", "grass", "broad")[r.integers(4)]][r.integers(3)], (x, at(x, zz) + r.uniform(.45, .9), zz), (r.uniform(-.7, -.2), r.normal(0, .3), r.uniform(0, 6)), r.uniform(.6, 1.25))
        for i in range(40):  # stones round the pool
            a = i / 40 * math.tau + r.normal(0, .05)
            x, y = POOL[0] + math.cos(a) * POOL[2] * r.uniform(1.0, 1.12), POOL[1] + math.sin(a) * POOL[3] * r.uniform(1.0, 1.12)
            if math.sin(a) > .75 and i % 2:
                continue
            s = r.uniform(.14, .42) * (1.5 if math.sin(a) < -.2 else 1)
            self.glade.add(m["rock"][r.integers(4)], (x, y, -.05), (0, 0, r.uniform(0, 6)), (s, s, s * .7))
        a = np.arange(72) / 72 * math.tau
        rim = np.stack([np.stack([POOL[0] + np.cos(a) * POOL[2] * q * 1.12, POOL[1] + np.sin(a) * POOL[3] * q * 1.12, 0 * a - .13], -1) for q in (.02, .35, .7, 1)])
        water = build_mesh("Pool", grid(rim[::-1], closed=True), [water_top(kit)])
        water.location = O(1)
        for i, (w, off, sp, sc, st) in enumerate(((1.02, 0, .034, 7, .55), (.86, .16, .043, 11, .75), (.62, .30, .052, 16, .85))):
            u, v = np.meshgrid(np.linspace(-1, 1, 24), np.linspace(0, 1, 40))
            z = 7.6 * (1 - v)
            y = -9.0 + off + .75 * np.sqrt(v) + .12 * np.cos(u * 2)
            x = FALL_X + u * w * (.78 + .34 * v) + .05 * np.sin(v * 9 + i)
            o = build_mesh(f"Fall {i}", grid(np.stack([x, y, z - .12], -1), uv=np.stack([(u + 1) / 2, 1 - v], -1)), [falling(f"Falling water {i}", sp, sc, st, i)])
            o.location, o.visible_shadow = O(1), False
        self.spray = []
        for i in range(9):
            q = soft(kit, f"Spray {i}", "#9fdcff", .16, 3.2)
            o = build_mesh(f"Spray {i}", ball((0, 0, 0), (1, 1, 1), 32, 20), [q])
            o.visible_shadow = False
            x, y, s, p = FALL_X + r.uniform(-1.5, 1.5), -8.0 + r.uniform(-.1, .8), r.uniform(.6, 1.15), r.uniform(0, 6)
            curve(o, "location", [(f, O(1, x + .25 * math.sin(f * .013 + p), y, .15 + s * .35 + .14 * math.sin(f * .021 + p))) for f in range(600, 2200, 24)])
            curve(o, "scale", [(f, (s * (1 + .18 * math.sin(f * .03 + p)),) * 3) for f in range(600, 2200, 24)])
            self.spray.append(q)
        K = kit.K  # the water carries its own light
        for n, at_, to, e, c, s in (("Fall light", (FALL_X, -7.2, .3), (FALL_X, -9, 3.5), 260, "#6fcbff", 1.6), ("Fall top", (FALL_X + 1.5, -6.5, 8.5), (FALL_X, -8.8, 3), 420, "#a8d8ff", 2.0),
                                    ("Cliff left", (-3.5, -5.0, 5.5), (-5, -9, 3), 170, "#5aa7c8", 2.5), ("Cliff right", (6, -5.0, 5.5), (6.5, -9, 3), 170, "#5aa7c8", 2.5)):
            K.light_add(type="AREA", name=n, location=list(O(1, *at_)), look_at=list(O(1, *to)), energy=e, size=s, color=c)
        font = bpy.data.fonts.load("/System/Library/Fonts/Kohinoor.ttc")
        self.year = {}
        for n, body, side in (("same", "२०२", "RIGHT"), ("six", "६", "LEFT"), ("seven", "७", "LEFT")):  # the year, written in the mist
            c = bpy.data.curves.new(f"Year {n}", "FONT")
            c.body, c.font, c.size, c.align_x, c.extrude, c.bevel_depth = body, font, 2.1, side, .012, .012
            o = link(bpy.data.objects.new(f"Year {n}", c))
            o.location, o.rotation_euler = O(1, FALL_X - .72, -7.0, 1.60), (math.pi / 2, 0, math.pi)
            g = kit.glow(f"Year {n}", "#ffdf9a", 1)
            nt = g.node_tree
            out = next(x for x in nt.nodes if x.type == "OUTPUT_MATERIAL")
            em, tr, mx, val = (nt.nodes.new(t) for t in ("ShaderNodeEmission", "ShaderNodeBsdfTransparent", "ShaderNodeMixShader", "ShaderNodeValue"))
            val.name, val.outputs[0].default_value = "power", 0
            em.inputs[0].default_value, em.inputs[1].default_value = rgba("#ff7c12"), 3.2
            for a_, b_ in ((val.outputs[0], mx.inputs[0]), (tr.outputs[0], mx.inputs[1]), (em.outputs[0], mx.inputs[2]), (mx.outputs[0], out.inputs[0])):
                nt.links.new(a_, b_)
            g.surface_render_method = "BLENDED"
            g["nofog"] = 1
            c.materials.append(g)
            o.visible_shadow = False
            self.year[n] = (o, g)

    # ---------------------------------------------------------------- the café

    def house(self):
        """Open to the glade (+x). Built round its own middle, floor at .18."""
        w, t, r = [self.wood, self.tiles, self.shutter], self.kit, np.random.default_rng(3)
        ps, D, W = [], 1.55, 2.0  # half depth (x), half width (y)
        for i in range(14):  # deck boards
            y = -W + (i + .5) * 2 * W / 14
            ps.append(box(-D, D + .45, y - .135, y + .135, .08, .18))
        ps.append(box(-D - .05, D + .40, -W - .05, W + .05, -.4, .08))
        for x in (-D + .06, D - .06):
            for y in (-W + .08, 0 if x < 0 else -W + .08, W - .08):
                ps.append(box(x - .055, x + .055, y - .055, y + .055, .18, 2.55))
        for x in (-D + .06, D - .06):
            ps.append(box(x - .06, x + .06, -W - .15, W + .15, 2.50, 2.64))
        for y in (-W + .08, W - .08):
            ps.append(box(-D - .1, D + .1, y - .05, y + .05, 2.50, 2.62))
        for i in range(12):  # plank walls at the back and up to the waist at the sides
            z = .18 + i * .195
            ps.append(box(-D - .02, -D + .02, -W, W, z, z + .185))
            if i < 4:
                for y in (-W + .02, W - .02):
                    ps.append(box(-D, D - .1, y - .018, y + .018, z, z + .185))
        E, H = D + .55, 3.75  # a gable running along y
        for sg in (-1, 1):
            a, b, c, d = (sg * E, -W - .4, 2.42), (sg * E, W + .4, 2.42), (0, W + .4, H), (0, -W - .4, H)
            ps.append(slab(*((a, b, c, d) if sg > 0 else (b, a, d, c)), .09, 1))
        for y in (-W + .06, W - .06):
            ps.append(Part(np.array([(-D, y, 2.6), (D, y, 2.6), (0, y, 3.66), (-D, y + .03, 2.6), (D, y + .03, 2.6), (0, y + .03, 3.66)]), [(0, 1, 2), (5, 4, 3), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)], 0))
        ps += [box(.10, .62, -1.35, 1.35, 1.08, 1.14), box(.18, .54, -1.30, 1.30, .18, 1.08, 2)]  # counter
        for z in (1.25, 1.65, 2.05):
            ps.append(box(-D + .02, -D + .30, -1.7, 1.7, z, z + .035))
        o = self.static("Cafe", Part.join(ps), w, (-4.3, -1.0, 0))
        o.data.polygons.foreach_set("use_smooth", [False] * len(o.data.polygons))
        cups = [t.mat(f"Cup {i}", c, .3, coat=.5) for i, c in enumerate(("#e9e2d0", "#c2543a", "#3f8a8c", "#e0a63a"))]
        qs = []
        for z in (1.285, 1.685, 2.085):
            y = -1.6
            while y < 1.6:
                h, rad = r.uniform(.07, .20), r.uniform(.03, .055)
                p = lathe(14, [(rad * .7, 0), (rad, h * .25), (rad, h * .75), (rad * r.uniform(.6, 1.05), h)], int(r.integers(4)))
                p.v += (-D + .16, y, z)
                qs.append(p)
                y += r.uniform(.13, .24)
        for y in (-1.0, -.86, .9):
            p = lathe(14, [(.03, 0), (.045, .03), (.045, .09), (.043, .092)], int(r.integers(4)))
            p.v += (.35, y, 1.14)
            qs.append(p)
        self.static("Cups", Part.join(qs), cups, (-4.3, -1.0, 0))
        # the sign
        sx = -4.3 + E + .02
        sign = self.static("Sign", Part.join([box(0, .05, -.95, .95, 2.02, 2.46), tube([(.025, -.7, 2.45), (.025, -.7, 2.62)], .008, n=6), tube([(.025, .7, 2.45), (.025, .7, 2.62)], .008, n=6)]), [self.wood], (sx, -1.0, 0))
        sign.data.polygons.foreach_set("use_smooth", [False] * len(sign.data.polygons))
        m = t.mat("Sign letters", "#ffe2a8", .6)
        nt = m.node_tree
        b, im = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), nt.nodes.new("ShaderNodeTexImage")
        im.image = bpy.data.images.load(str(Path(__file__).resolve().parent / "out" / "text" / "sign.png"))
        nt.links.new(im.outputs[1], b.inputs["Alpha"])
        b.inputs["Emission Color"].default_value, b.inputs["Emission Strength"].default_value = rgba("#ffcf7a"), 1.5
        m.surface_render_method = "BLENDED"
        iw, ih = im.image.size
        hh = min(.21, .90 * ih / iw)
        hw = hh * iw / ih
        v = np.array([[(0, -hw, 2.24 - hh), (0, hw, 2.24 - hh)], [(0, -hw, 2.24 + hh), (0, hw, 2.24 + hh)]])
        self.static("Sign text", grid(v, uv=np.array([[(0, 0), (1, 0)], [(0, 1), (1, 1)]], float)), [m], (sx + .056, -1.0, 0))
        K = t.K
        for i, (x, y, z, e) in enumerate(((-4.5, -2.0, 2.3, 26), (-4.5, 0, 2.3, 26), (-3.2, -1.0, 2.2, 20))):
            K.light_add(type="POINT", name=f"Cafe light {i}", location=list(O(1, x, y, z)), energy=e, color="#ffa04a", size=.12)
            bpy.data.objects[f"Cafe light {i}"].data.use_shadow = i == 1
        K.light_add(type="AREA", name="Sign light", location=list(O(1, sx + .9, -1.0, 3.0)), look_at=list(O(1, sx, -1.0, 2.2)), energy=9, size=.6, color="#ffd09a")
        m = J.shapes(t)  # it has stood here a while: leaves on the roof, pots at its feet
        for _ in range(26):
            y, u = r.uniform(-2.2, 2.2), r.uniform(0, 1)
            sg = 1 if r.random() < .7 else -1
            self.glade.add(m[("fern", "grass", "bush")[r.integers(3)]][r.integers(3)], (-4.3 + sg * E * u, -1 + y, H - (H - 2.42) * u - .03), (0, sg * .5, r.uniform(0, 6)), r.uniform(.25, .55))
        for _ in range(5):
            self.glade.add(m["liana"][r.integers(3)], (-4.3 + E, -1 + r.choice([-1, 1]) * r.uniform(1.5, 2.3), 2.6), (0, 0, r.uniform(0, 6)), r.uniform(.22, .4))

    # ---------------------------------------------------------------- a hundred small lights

    def lights(self):
        kit = self.kit
        bulb, wire = kit.glow("String bulbs", "#ffb45a", 7), kit.iron
        eave = (-2.2, 2.55)
        posts = [(3.3, 3.6, 3.1), (3.7, -1.3, 3.0), (-1.9, 4.7, 3.1), (-2.4, -4.1, 2.9)]
        for i, (x, y, h) in enumerate(posts):
            self.static(f"Light post {i}", tube([(0, 0, -.2), (.03, .02, h * .5), (0, 0, h)], [.045, .038, .03], n=10), [kit.bark], (x, y, 0))
        ends = [((eave[0], .9, eave[1]), posts[0]), ((eave[0], -1.0, eave[1]), posts[1]), ((eave[0], .9, eave[1]), posts[2]), (posts[2], posts[0]), (posts[0], posts[1]), ((eave[0], -2.9, eave[1]), posts[3]), (posts[3], posts[1])]
        bs, ws = [], []
        self.bulbs = []
        for a, b in ends:
            a, b = np.array(a, float), np.array(b, float)
            q = np.linspace(0, 1, 30)[:, None]
            L = np.linalg.norm(b - a)
            p = a + (b - a) * q - np.array([0, 0, 1]) * .085 * L * 4 * q * (1 - q)
            ws.append(tube(p, .0045, n=5))
            n = int(L / .36)
            for i in range(1, n):
                t = i / n
                c = a + (b - a) * t - np.array([0, 0, 1]) * (.085 * L * 4 * t * (1 - t) + .05)
                bs.append(ball(c, (.024, .024, .030), 10, 8))
                self.bulbs.append(c)
        self.static("Wires", Part.join(ws), [wire])
        o = build_mesh("Bulbs", Part.join(bs), [bulb])
        o.location, o.visible_shadow = O(1), False
        for i, (x, y, z, e) in enumerate(((.6, 2.6, 2.4, 42), (.8, -1.2, 2.3, 34), (-1.4, 1.6, 2.5, 26), (3.0, .8, 2.4, 26))):
            kit.K.light_add(type="POINT", name=f"Glade light {i}", location=list(O(1, x, y, z)), energy=e, color="#ffb066", size=.35)
            bpy.data.objects[f"Glade light {i}"].data.use_shadow = i == 0

    def bench(self):
        x, y = BENCH
        ps = [box(-.82, .82, -.19, .19, SEAT - .07, SEAT), box(-.62, -.48, -.16, .16, -.1, SEAT - .07), box(.48, .62, -.16, .16, -.1, SEAT - .07)]
        o = self.static("Bench", Part.join(ps), [self.wood], (x, y, 0))
        o.data.polygons.foreach_set("use_smooth", [False] * len(o.data.polygons))

    def table(self):
        kit, (x, y) = self.kit, TABLE
        cloth = kit.mat("Table cloth", "#efe3cc", .85)
        a = np.arange(96) / 96 * math.tau
        rows = [(.02, TOP), (.30, TOP), (.44, TOP), (.462, TOP - .012), (.475, TOP - .10), (.49, TOP - .24)]
        g = grid(np.stack([np.stack([np.cos(a) * (q + .020 * np.sin(a * 11) * max(0, i - 2) / 3), np.sin(a) * (q + .020 * np.sin(a * 11) * max(0, i - 2) / 3), np.full(96, z)], -1) for i, (q, z) in enumerate(rows)])[::-1], closed=True)
        self.static("Cloth", g, [cloth], (x, y, 0))
        self.static("Table leg", Part.join([lathe(16, [(.05, 0), (.04, .4), (.05, TOP - .02)]), lathe(20, [(.24, 0), (.22, .04), (.05, .06)])]), [self.wood], (x, y, 0))
        for sg in (-1, 1):  # two chairs, one each side
            c = Part.join([box(-.20, .20, -.20, .20, .42, .46), *(box(i * .17 - .02, i * .17 + .02, j * .17 - .02, j * .17 + .02, 0, .42) for i in (-1, 1) for j in (-1, 1)),
                           *(box(.16, .20, j * .17 - .02, j * .17 + .02, .46, .92) for j in (-1, 1)), box(.165, .195, -.19, .19, .74, .90), box(.165, .195, -.19, .19, .56, .64)])
            o = self.static(f"Chair {sg}", c, [self.wood], (x + sg * .82, y, 0), 0 if sg > 0 else math.pi)
            o.data.polygons.foreach_set("use_smooth", [False] * len(o.data.polygons))
        china, silver = kit.mat("China", "#f3f1ea", .18, coat=.8), kit.mat("Silver", "#d9dde2", .16, metallic=1)
        plate = lathe(56, [(.12, .004), (.15, 0), (.235, .018), (.240, .022), (.15, .008), (.02, .008)])
        self.static("Plate", plate, [china], (x, y, TOP))
        self.burger = burger(kit)
        self.burger.location = O(1, x, y, TOP + .009)
        prof = [(.232 * math.cos(t), .02 + .355 * math.sin(t)) for t in np.linspace(0, 1.45, 18)]
        dome = Part.join([lathe(56, [(.245, .008), (.246, .016), *prof]), lathe(28, [(.011, .370), (.011, .403), (.018, .409), (.027, .419), (.031, .435), (.027, .451), (.016, .461), (.003, .464)])])
        self.dome = build_mesh("Silver cover", dome, [silver])
        self.dome.location = O(1, x, y, TOP)
        r = np.random.default_rng(2)
        self.ring = []
        cs = list(CHOC)
        for i in range(34):
            a, q = i / 34 * math.tau + r.normal(0, .04), r.uniform(.285, .36)
            self.ring.append(chocolate(self.choc, cs[i % 6], O(1, x + math.cos(a) * q, y + math.sin(a) * q, TOP + .012), (r.normal(0, .08), r.normal(0, .08)), .10))
        # the sparkler
        sx, sy, sz = x + .03, y + .02, TOP + .205
        self.static("Sparkler wire", tube([(sx, sy, sz - .03), (sx + .015, sy, sz + .15)], .0022, n=6), [kit.iron])
        self.tip = (sx + .015, sy, sz + .15)
        hot = kit.glow("Spark", "#ffd27a", 22)
        self.sparks = []
        for k in range(4):
            q = []
            for _ in range(46):
                d = r.normal(size=3)
                d /= np.linalg.norm(d)
                a, b = r.uniform(.004, .05), r.uniform(.03, .15)
                q.append(tube([d * a, d * (a + b) + (0, 0, -.12 * b)], [.0013, .0004], n=4, caps=False))
            q.append(ball((0, 0, 0), (.008,) * 3, 10, 8))
            o = build_mesh(f"Sparks {k}", Part.join(q), [hot])
            o.location, o.visible_shadow = O(1, *self.tip), False
            self.sparks.append(o)
        kit.K.light_add(type="POINT", name="Spark light", location=list(O(1, *self.tip)), energy=0, color="#ffcf86", size=.05)
        self.spark_light = bpy.data.objects["Spark light"]
        self.spark_light.data.use_shadow = False

    def name_in_lights(self):
        """Her real name over the waterfall, written by fireflies: scattered points that a shape key gathers into letters."""
        im = bpy.data.images.load(str(Path(__file__).resolve().parent / "out" / "text" / "smriti.png"))
        w, h = im.size
        a = np.array(im.pixels[:]).reshape(h, w, 4)[..., 3]
        r = np.random.default_rng(27)
        ys, xs = np.nonzero(a > .6)
        kept, near = [], h * .021
        for i in r.permutation(len(xs)):  # evenly spread, so every stroke stays readable
            q = np.array([xs[i], ys[i]], float)
            if not kept or ((np.array(kept) - q) ** 2).sum(1).min() > near ** 2:
                kept.append(q)
        high, out, glow = 1.42, [], self.kit.glow("Name lights", "#ff8a24", 6)
        p = np.array([(-(x - w / 2) / h * high, 0, y / h * high) for x, y in kept])
        for i in range(3):
            of = p[i::3]
            balls = [ball((0, 0, 0), (s, s, s), 8, 6) for s in r.uniform(.013, .020, len(of))]
            word = np.concatenate([b.v + q for b, q in zip(balls, of)])
            for b in balls:
                b.v = b.v * .15 + (r.uniform(-3.6, 3.6), r.uniform(-.4, 1.6), r.uniform(-1.9, 1.4))
            o = build_mesh(f"Name lights {i}", Part.join(balls), [glow])
            o.shape_key_add(name="Basis")
            o.shape_key_add(name="Word").data.foreach_set("co", word.ravel())
            o.location, o.visible_shadow = O(1, FALL_X, -6.9, 2.70), False
            out.append(o)
        return out

    def flowers(self):
        kit, r = self.kit, np.random.default_rng(31)
        heart, protos = kit.glow("Flower heart", "#fff0b0", 2), []
        for i, c in enumerate(("#ff7aa8", "#ffd1e2", "#ffb347", "#c9a2ff", "#ffffff")):
            m = kit.mat(f"Petal {i}", c, .5, subsurface=.3)
            b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
            b.inputs["Emission Color"].default_value, b.inputs["Emission Strength"].default_value = b.inputs["Base Color"].default_value, .10
            protos.append(kit.proto(f"Flower {i}", J.flower(r, 6 + i % 3), [m, heart]))
        g, m = self.glade, J.shapes(kit)
        clear = lambda x, y: math.hypot(x - TABLE[0], y - TABLE[1]) > 1.5 and math.hypot((x - 1) / 1.5, (y + 3) / .8) > 1 and not (abs(x + y * .15) < .8 and y > 1.5) and not (-6.2 < x < -1.9 and -3.3 < y < 1.3)  # noqa: E731
        wet = lambda x, y: math.hypot((x - POOL[0]) / POOL[2], (y - POOL[1]) / POOL[3]) < 1.12  # noqa: E731
        n = 0
        while n < 760:  # grass and flowers make the clearing soft
            x, y = r.uniform(-4.5, 5), r.uniform(-7, 9)
            if wet(x, y) or not clear(x, y):
                continue
            n += 1
            if n % 3:
                g.add(m["grass"][r.integers(5)], (x, y, float(g.z(x, y))), (0, 0, r.uniform(0, 6)), r.uniform(.35, .85))
            else:
                h = r.uniform(.07, .24)
                g.add(protos[r.integers(5)], (x, y, float(g.z(x, y)) + h), (r.normal(0, .35), r.normal(0, .35), r.uniform(0, 6)), r.uniform(.45, 1.0))
        for i in range(34):  # pots along the front of the café
            y = -3.0 + 4.0 * i / 33
            g.add(protos[r.integers(5)], (-2.22 + r.normal(0, .07), y, .20 + r.uniform(0, .16)), (r.normal(0, .4), r.normal(.4, .3), r.uniform(0, 6)), r.uniform(.5, .9))
