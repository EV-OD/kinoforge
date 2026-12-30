"""Plants, trees, rocks and growing vines, with real leaf and bark textures. Light enough to scatter by the thousand."""

from __future__ import annotations

import math
from typing import Literal

import bpy
import numpy as np

from ..core.figure import Part, ball, grid, smooth, tube, unit
from ..core.motion import write_curves
from ..core.registry import ToolError, tool
from ..core.util import link, update, vec3
from .character import build_mesh
from .surfaces import material_layer, material_maps

UP = np.array([0, 0, 1.0])
PLANT_MATS = {  # kind of map, repeat in metres or UV, light through, variety, colours
    "Plant heart leaf": ("heart_leaf", 1, .38, 1, ["#0c2f18", "#7fa23c"]), "Plant fern": ("fern", 1, .40, 1, ["#0d3015", "#86ab42"]),
    "Plant sprig": ("foliage", 1, .42, .8, ["#0f2f18", "#6f9a3a"]), "Plant leaf": ("leaf", 1, .40, 1, ["#14381a", "#93b04a"]),
    "Plant dry leaf": ("leaf", 1, .15, 1, ["#3a1c0c", "#b0793a"]),
}


def plant_material(name: str):
    """Shared plant materials, made on first use."""
    m = bpy.data.materials.get(name)
    if m:
        return m
    if name in PLANT_MATS:
        kind, tile, thin, vary, cols = PLANT_MATS[name]
        material_maps(name, kind=kind, tile=tile, projection="uv", translucent=thin, vary=vary, colors=cols, normal_strength=1.2, solid_shadows=True)
    elif name == "Plant bark":
        material_maps(name, kind="bark", tile=1, projection="uv", normal_strength=1.5, vary=.5)
        material_layer(name, "moss", where="up", amount=.42, softness=.30, tile=.7, relief=1)
    elif name == "Plant stone":
        material_maps(name, kind="stone", tile=1.1, normal_strength=1.2, colors=["#2c302e", "#8d9188"], vary=.4)
        material_layer(name, "moss", where="up", amount=.40, softness=.25, tile=.6, relief=1)
    elif name == "Plant vine":
        material_maps(name, kind="vine", tile=1, projection="uv", normal_strength=1.4)
    elif name == "Plant stem":
        material_maps(name, kind="vine", tile=1, projection="uv", colors=["#1c3012", "#6d9440"])
    elif name == "Plant grass":
        from .materials import ensure, principled

        m = ensure(name, {"color": "#3d6b26", "roughness": .55})
        nt, b = m.node_tree, principled(m)
        uv, sep, ramp, info, hs, mr, tr, mx = (nt.nodes.new(t) for t in ("ShaderNodeTexCoord", "ShaderNodeSeparateXYZ", "ShaderNodeValToRGB", "ShaderNodeObjectInfo", "ShaderNodeHueSaturation",
                                                                       "ShaderNodeMapRange", "ShaderNodeBsdfTranslucent", "ShaderNodeMixShader"))
        nt.links.new(uv.outputs["UV"], sep.inputs[0])
        nt.links.new(sep.outputs[1], ramp.inputs[0])
        e = ramp.color_ramp.elements
        e[0].color, e[1].color = (.012, .022, .006, 1), (.30, .36, .08, 1)
        e.new(.45).color = (.055, .13, .022, 1)
        mr.inputs[3].default_value, mr.inputs[4].default_value = .6, 1.4
        nt.links.new(info.outputs["Random"], mr.inputs[0])
        nt.links.new(mr.outputs[0], hs.inputs["Value"])
        nt.links.new(ramp.outputs[0], hs.inputs["Color"])
        nt.links.new(hs.outputs[0], b.inputs["Base Color"])
        nt.links.new(hs.outputs[0], tr.inputs[0])
        out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
        mx.inputs[0].default_value = .35
        nt.links.new(b.outputs[0], mx.inputs[1])
        nt.links.new(tr.outputs[0], mx.inputs[2])
        nt.links.new(mx.outputs[0], out.inputs[0])
    elif name == "Plant glow cap":
        from .materials import ensure

        ensure(name, {"color": "#1f6f68", "roughness": .35, "emission": "#4fe0d0", "emission_strength": .9, "subsurface": .3})
    elif name == "Plant pale stem":
        from .materials import ensure

        ensure(name, {"color": "#cfe6d8", "roughness": .6, "subsurface": .3})
    else:
        raise ToolError(f"No plant material '{name}'")
    return bpy.data.materials[name]


# ---- shapes: the origin is where the plant meets the ground

# half the width of each picture from stalk to tip: cards are cut to it, so their shadows are leaf-shaped without a costly cut-out shadow
OUTLINE = {
    "leaf": (.24, .40, .48, .54, .55, .53, .53, .44, .39, .29, .20, .10), "heart": (.85, .94, .97, .94, .94, .85, .81, .67, .60, .46, .33, .18),
    "fern": (.32, .57, .73, .79, .84, .84, .80, .74, .61, .46, .30, .18), "sprig": (.32, .47, .50, .57, .62, .68, .76, .85, .94, .93, .67, .10),
}


def outline(shape, u):
    return np.ones(len(u)) if not shape else np.minimum(1, np.interp(np.ravel(u), (np.arange(12) + .5) / 12, OUTLINE[shape]) * 1.07)


def card(base, d, ln, w, droop=.5, fold=.25, rows=5, cols=3, mat=0, curl=0.0, up=UP, shape="leaf") -> Part:
    """A leaf picture on a small bent sheet: grows along d, hangs over, folded at the midrib."""
    d = unit(np.array(d, float))
    s = np.cross(d, np.asarray(up, float))
    s = unit(s) if np.linalg.norm(s) > 1e-3 else np.array([1.0, 0, 0])
    u = np.linspace(0, 1, rows)[:, None]
    mid = np.asarray(base, float) + d * ln * u - UP * ln * droop * u ** 2
    t = unit(np.gradient(mid, axis=0))
    nrm = unit(np.cross(s, t))
    k = np.linspace(-1, 1, cols)[None] * outline(shape, u)[:, None]
    v = mid[:, None] + (s * w)[None, None] * k[..., None] + nrm[:, None] * (abs(k)[..., None] * w * (fold - curl * u[:, :, None] ** 2))
    uv = np.stack(np.broadcast_arrays(k * .5 + .5, u), -1)
    return grid(v, uv, mat=mat)


def stem(pts, r, n=6, mat=1, turns=1) -> Part:
    t = tube(pts, r, n=n, caps=False, mat=mat)
    ln = np.linalg.norm(np.diff(np.asarray(pts, float), axis=0), axis=1).sum()
    t.uv = t.uv * (turns, max(1, round(ln / (np.mean(r) * 14))))
    t.wrap[:] = turns
    return t


def fern(r, n=11, ln=.9) -> Part:
    ps = []
    for i in range(n):
        a = i / n * math.tau + r.uniform(-.25, .25)
        d = np.array([math.cos(a), math.sin(a), 0])
        L = ln * r.uniform(.7, 1.15)
        q = np.linspace(0, 1, 9)[:, None]
        rise = r.uniform(.75, 1.1)
        c = d * L * q * .95 + UP * L * (rise * q - .85 * q ** 2.2)
        s = np.cross(d, UP)
        t = unit(np.gradient(c, axis=0))
        up = unit(np.cross(s, t))
        k = np.array([[-1, -.5, 0, .5, 1.0]]) * outline("fern", q)[:, None]
        w = L * .30
        v = c[:, None] + s[None, None] * (k * w)[..., None] - up[:, None] * ((k ** 2)[..., None] * w * .28)
        ps.append(grid(v, np.stack(np.broadcast_arrays(k * .5 + .5, q), -1)))
        ps.append(stem(c[:4], np.linspace(.007, .004, 4) * ln, 4))
    return Part.join(ps)


def broadleaf(r, n=8, ln=.62) -> Part:
    ps = []
    for i in range(n):
        a = i / n * math.tau + r.uniform(-.3, .3)
        e = r.uniform(.45, 1.15)
        d = np.array([math.cos(a) * math.cos(e), math.sin(a) * math.cos(e), math.sin(e)])
        h = ln * r.uniform(.8, 1.7)
        q = np.linspace(0, 1, 6)[:, None]
        c = d * h * q + UP * .15 * h * q * (1 - q)
        ps.append(stem(c, np.linspace(.016, .008, 6) * ln / .6))
        o = unit(np.array([d[0], d[1], .12 + r.uniform(-.15, .2)]))
        L = ln * r.uniform(.75, 1.15)
        ps.append(card(c[-1] - o * L * .10, o, L, L * .48, r.uniform(.4, .75), .20, 8, 5, curl=.25, shape="heart"))
    return Part.join(ps)


def bush(r, n=26, size=.55) -> Part:
    ps = []
    for _ in range(n):
        d = unit(r.normal(size=3) * (1, 1, .7) + (0, 0, .45))
        d[2] = abs(d[2])
        L = size * r.uniform(.7, 1.15)
        ps.append(card(d * size * .12, d, L * 1.35, L * .62, r.uniform(.1, .5), .16, 6, 3, up=unit(r.normal(size=3)), shape="sprig"))
    return Part.join(ps)


def grass(r, n=22, ln=.26) -> Part:
    ps = []
    for _ in range(n):
        a, b = r.uniform(0, math.tau, 2)
        rr, L = r.uniform(0, .11), ln * r.uniform(.45, 1.35)
        d = np.array([math.cos(a) * .45, math.sin(a) * .45, 1])
        c = card((math.cos(b) * rr, math.sin(b) * rr, -.02), d, L, L * .035 + .0025, r.uniform(.15, .55), .5, 5, 3, shape=None)
        v = c.v.reshape(5, 3, 3)
        mid = v[:, 1:2]
        c.v = (mid + (v - mid) * np.array([1, .95, .75, .45, .04])[:, None, None]).reshape(-1, 3)
        ps.append(c)
    return Part.join(ps)


def trunk(r, R=1.0, h=17, arms=5, cols=120, rows=72) -> Part:
    """A great tree: buttress roots, flutes, burls and a twist."""
    th = np.linspace(0, math.tau, cols, endpoint=False)[None]
    z = (np.linspace(0, 1, rows) ** 1.7 * h)[:, None]
    ph, q = r.uniform(0, 6), r.uniform(0, 6, 5)
    fl = np.exp(-z / 1.35)
    tw = th + z * .035 + .12 * np.sin(z * .9 + q[0])
    root = np.clip(np.cos(tw * arms + ph + .35 * np.sin(tw * 2)), 0, 1) ** 1.6
    rad = .62 + .30 * np.exp(-z / 5) + fl * (.24 + 1.55 * root)
    rad = rad + .050 * np.sin(tw * 9 + 1.3 * np.sin(z * .8 + q[1])) + .030 * np.sin(tw * 17 + q[2] + 2 * np.sin(z * .5)) + .05 * np.sin(tw * 3 + z * .5)
    rad = rad + .022 * np.sin(tw * 31 + 3 * np.sin(z * 1.7)) * np.sin(z * 5.1 + tw * 4) + .015 * np.sin(z * 13 + 5 * np.sin(tw * 5))
    for _ in range(7):  # burls
        a, y, w = r.uniform(0, math.tau), r.uniform(.6, 9), r.uniform(.12, .30)
        da = (th - a + math.pi) % math.tau - math.pi
        rad = rad + w * .55 * np.exp(-(da / w) ** 2 - ((z - y) / (w * 1.2)) ** 2)
    bend = np.sin(z * .22 + ph) * R * .35 * smooth(0, 6, z)
    v = np.stack(np.broadcast_arrays(np.cos(th) * rad * R + bend, np.sin(th) * rad * R, z - .25), -1)
    n = max(3, round(4.4 * R))
    p = grid(v, np.stack(np.broadcast_arrays(th / math.tau * n, z / 1.35), -1), closed=True)
    p.wrap[:] = n
    return p


def canopy(r, n=95, size=(3.6, 3.6, 1.5)) -> Part:
    ps = []
    for _ in range(n):
        d = unit(r.normal(size=3))
        d[2] = abs(d[2]) * .8 - .25
        p = d * size * r.uniform(.5, 1.0)
        L = r.uniform(1.1, 1.9)
        ps.append(card(p, unit(d + r.normal(size=3) * .5 - (0, 0, .5)), L, L * .5, r.uniform(.2, .55), .15, 6, 3, up=unit(r.normal(size=3) + UP), shape="sprig"))
    return Part.join(ps)


def liana(r, h=6.0) -> Part:
    q = np.linspace(0, 1, 26)
    c = np.stack([.22 * np.sin(q * 5 + r.uniform(0, 6)), .18 * np.sin(q * 4 + r.uniform(0, 6)), -h * q], -1)
    ps = [stem(c, .024 * (1 + .25 * np.sin(q * 41)), 7)]
    t = q * 60
    ps.append(stem(c + np.stack([np.cos(t), np.sin(t), 0 * t], -1) * .026, .010, 5))
    for j in range(1, 26):
        for _ in range(3):
            a = r.uniform(0, math.tau)
            L = r.uniform(.13, .26)
            ps.append(card(c[j], (math.cos(a), math.sin(a), -.2), L, L * .5, r.uniform(.4, .8), .2, 4, 3, curl=.2))
    return Part.join(ps)


def litter(r, n=9, wide=.22) -> Part:
    """Fallen leaves, curled as they dried."""
    ps = []
    for _ in range(n):
        a, b = r.uniform(0, math.tau, 2)
        rr, L = wide * math.sqrt(r.uniform(0, 1)), r.uniform(.06, .12)
        ps.append(card((math.cos(b) * rr, math.sin(b) * rr, .006 + r.uniform(0, .012)), (math.cos(a), math.sin(a), r.uniform(.0, .35)), L, L * .5, r.uniform(0, .3), r.uniform(.1, .7), 5, 3))
    return Part.join(ps)


def boulder(r, size=1.0, n=56, m=38, flat=.8, rough=1.0) -> Part:
    b = ball((0, 0, 0), (1, 1, 1), n, m)
    d = unit(b.v)
    f = np.ones(len(d))
    for _ in range(16):  # chipped faces: cut by random planes
        p, h = unit(r.normal(size=3)), r.uniform(.72, .95)
        c = d @ p
        cut = np.where(c > .05, h / np.maximum(c, .05), 9)
        f = -np.log(np.exp(-f * 22) + np.exp(-np.minimum(cut, 9) * 22)) / 22  # worn, not knife-sharp, edges
    for k, amp in ((5, .030), (11, .018), (23, .008)):
        w = r.normal(size=(3, 3)) * k * .6
        f += amp * rough * np.sin(d @ w[0] + 2 * np.sin(d @ w[1])) * np.cos(d @ w[2])
    b.v = d * f[:, None] * size * (1, 1, flat)
    return b


def mushrooms(r) -> Part:
    ps = []
    for i in range(6):
        a, d, h = r.uniform(0, math.tau), .10 * i ** .6, r.uniform(.08, .24)
        x, y = math.cos(a) * d * 1.6, math.sin(a) * d * 1.6
        ps.append(tube([(x, y, -.03), (x * 1.1, y * 1.1, h * .6), (x * 1.15, y * 1.15, h)], [.018, .012, .010], n=8, mat=1))
        q = h * .38
        t = np.linspace(-.25, math.pi / 2, 8)[:, None]
        th = np.linspace(0, math.tau, 20, endpoint=False)[None]
        rr = np.cos(t) * q * (1 + .05 * np.sin(th * 5 + i))
        ps.append(grid(np.stack(np.broadcast_arrays(x * 1.15 + rr * np.cos(th), y * 1.15 + rr * np.sin(th), h - .012 + np.sin(t) * q * .75), -1), closed=True, caps=True))
    return Part.join(ps)


SHAPES = {
    "fern": (fern, ["Plant fern", "Plant stem"]), "broadleaf": (broadleaf, ["Plant heart leaf", "Plant stem"]), "bush": (bush, ["Plant sprig"]),
    "grass": (grass, ["Plant grass"]), "tree_trunk": (trunk, ["Plant bark"]), "canopy": (canopy, ["Plant sprig"]), "liana": (liana, ["Plant leaf", "Plant vine"]),
    "fallen_leaves": (litter, ["Plant dry leaf"]), "boulder": (boulder, ["Plant stone"]), "mushrooms": (mushrooms, ["Plant glow cap", "Plant pale stem"]),
}


def plant_mesh(kind: str, name: str, seed=0, **shape):
    fn, mats = SHAPES[kind]
    o = build_mesh(name, fn(np.random.default_rng(seed), **shape), [plant_material(m) for m in mats])
    me = o.data
    bpy.data.objects.remove(o)
    return me


@tool("objects")
def plant_create(kind: Literal["fern", "broadleaf", "bush", "grass", "tree_trunk", "canopy", "liana", "fallen_leaves", "boulder", "mushrooms", "tree"],
                 name: str | None = None, location: list[float] | None = None, scale: float = 1, rotation: float = 0, seed: int = 0) -> dict:
    """Make a textured plant, tree, rock or patch of fallen leaves: leaf cards with real veins, light shining through, bark and moss. A few hundred polygons each, so duplicates and scatters stay fast.

    tree: a trunk with a leafy crown
    seed: another plant of the same kind
    rotation: degrees
    """
    n = name or kind
    if n in bpy.data.objects:
        raise ToolError(f"'{n}' already exists. Pick another name")
    main = "tree_trunk" if kind == "tree" else kind
    o = link(bpy.data.objects.new(n, plant_mesh(main, n, seed, **({"h": 9, "R": .5} if kind == "tree" else {}))))
    made = [o.name]
    if kind == "tree":
        r = np.random.default_rng(seed)
        crown = plant_mesh("canopy", f"{n} crown", seed)
        for i in range(5):
            a = i / 5 * math.tau
            c = link(bpy.data.objects.new(f"{n} crown {i}", crown))
            c.parent = o
            c.location = (math.cos(a) * 1.5 * (i > 0), math.sin(a) * 1.5 * (i > 0), 7.5 + r.uniform(-.8, 1.2))
            c.rotation_euler.z, c.scale = r.uniform(0, 6), (r.uniform(.6, .9),) * 3
            made.append(c.name)
    o.location, o.scale, o.rotation_euler.z = vec3(location), (scale,) * 3, math.radians(rotation)
    update()
    return {"object": o.name, "parts": made, "polygons": len(o.data.polygons)}


# ---- vines that grow

def growth_group(name: str):
    """Geometry that unfolds along the vine: every point waits, folded into its core, until the tip has passed it."""
    g = bpy.data.node_groups.new(name, "GeometryNodeTree")
    g.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    g.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    N, L = g.nodes.new, g.links.new
    i, o, grow, along, core, pos, sp, mix = (N(t) for t in ("NodeGroupInput", "NodeGroupOutput", "ShaderNodeValue", "GeometryNodeInputNamedAttribute", "GeometryNodeInputNamedAttribute",
                                                            "GeometryNodeInputPosition", "GeometryNodeSetPosition", "ShaderNodeMix"))
    grow.name = "grow"
    along.data_type, core.data_type, mix.data_type = "FLOAT", "FLOAT_VECTOR", "VECTOR"
    along.inputs[0].default_value, core.inputs[0].default_value = "along", "core"
    sub, mr = N("ShaderNodeMath"), N("ShaderNodeMapRange")
    sub.operation, mr.interpolation_type = "SUBTRACT", "SMOOTHSTEP"
    L(grow.outputs[0], sub.inputs[0])
    L(next(x for x in along.outputs if x.enabled), sub.inputs[1])
    L(sub.outputs[0], mr.inputs[0])
    mr.inputs[1].default_value, mr.inputs[2].default_value = 0, .10
    L(mr.outputs[0], mix.inputs[0])
    L(next(x for x in core.outputs if x.enabled), mix.inputs[4])
    L(pos.outputs[0], mix.inputs[5])
    L(i.outputs[0], sp.inputs[0])
    L(mix.outputs[1], sp.inputs["Position"])
    L(sp.outputs[0], o.inputs[0])
    return g


GROW = 'nodes["grow"].outputs[0].default_value'


def grow(o, keys, interpolation="BEZIER") -> None:
    """keys: [(frame, 0..1)]"""
    g = o.modifiers["Growth"].node_group
    write_curves(g, GROW, [k[0] for k in keys], np.array([float(k[1]) * 1.1 for k in keys]), interpolation)


def vine(name, pts, radius, mats, leaves=26, cords=3, tail=.55, thorns=0, seed=0, leaf=.10, n=16):
    """Twisted cords with knots, leaves and curling tendrils, ready to grow."""
    from ..core.figure import frames, resample

    r = np.random.default_rng(seed)
    pts = np.asarray(pts, float)
    ln = np.linalg.norm(np.diff(pts, axis=0), axis=1).sum()
    m = int(np.clip(ln / (radius * 1.1), 40, 420))
    c = resample(pts[None], m)[0]
    for _ in range(3):
        c[1:-1] = (c[:-2] + 2 * c[1:-1] + c[2:]) / 4
    q = np.linspace(0, 1, m)
    t, s, u = frames(c)
    thick = radius * (1 - tail * q ** 1.5) * np.minimum(1, (1 - q) * 14 + .12)
    ps, along, core = [], [], []

    def add(p, a, k):
        ps.append(p)
        along.append(np.broadcast_to(a, len(p.v)).astype(float))
        core.append(np.broadcast_to(k, (len(p.v), 3)))

    turn = ln / radius * .085
    for k in range(cords):
        a = q * turn + k / cords * math.tau + .5 * np.sin(q * 17 + k)
        off = .50 if cords > 1 else 0
        mid = c + (s * np.cos(a)[:, None] + u * np.sin(a)[:, None]) * (thick * off)[:, None]
        knot = 1 + .16 * np.sin(q * ln / radius * .55 + k * 2) + .30 * np.exp(-(((q * ln / (radius * 11) + k * .33) % 1 - .5) / .07) ** 2)
        p = tube(mid, thick * (.66 if cords > 1 else 1) * knot, n=n if cords == 1 else 10, caps=False)
        p.uv = np.stack([p.uv[:, 0], p.uv[:, 1] * max(1, ln / (radius * 9))], -1)
        p.wrap[:] = 1
        w = len(p.v) // m
        add(p, np.repeat(q, w), np.repeat(c, w, 0))
    for _ in range(leaves):
        j = int(r.uniform(.03, .97) * (m - 1))
        a = r.uniform(0, math.tau)
        d = unit(s[j] * math.cos(a) + u[j] * math.sin(a) + t[j] * .5 + (0, 0, .25))
        L = leaf * r.uniform(.6, 1.25) * (1 - .4 * q[j])
        st = c[j] + d * thick[j]
        sk = tube(np.stack([c[j], st, st + d * L * .35]), np.array([.12, .09, .05]) * radius, n=5, caps=False)
        add(sk, q[j], c[j])
        add(card(st + d * L * .3, unit(d + (0, 0, .2)), L, L * .5, r.uniform(.3, .7), .22, 6, 5, mat=1, curl=.25), q[j] + .02, c[j])
    for _ in range(int(leaves * .35)):  # tendrils
        j = int(r.uniform(.1, .95) * (m - 1))
        a, k = r.uniform(0, math.tau), np.linspace(0, 1, 18)[:, None]
        d = unit(s[j] * math.cos(a) + u[j] * math.sin(a))
        e = unit(np.cross(d, t[j]))
        rr = radius * 1.6 * (1 - k * .8)
        p = c[j] + d * (thick[j] + leaf * .9 * k) + e * np.sin(k * 11) * rr + t[j] * np.cos(k * 11) * rr
        add(tube(p, radius * .10 * np.linspace(1, .25, 18), n=5), q[j] + .03, c[j])
    for _ in range(thorns):
        j = int(r.uniform(.02, .98) * (m - 1))
        a = r.uniform(0, math.tau)
        d = unit(s[j] * math.cos(a) + u[j] * math.sin(a))
        add(tube([c[j] + d * thick[j] * .6, c[j] + d * thick[j] * 1.5 + t[j] * radius * .2, c[j] + d * thick[j] * 2.1 + t[j] * radius * .7], [radius * .30, radius * .16, radius * .02], n=6), q[j], c[j])
    o = build_mesh(name, Part.join(ps), mats)
    o.data.attributes.new("along", "FLOAT", "POINT").data.foreach_set("value", np.concatenate(along).astype(np.float32))
    o.data.attributes.new("core", "FLOAT_VECTOR", "POINT").data.foreach_set("vector", np.concatenate(core).astype(np.float32).ravel())
    g = o.modifiers.new("Growth", "NODES")
    g.node_group = growth_group(f"{name} growth")
    g.node_group.nodes["grow"].outputs[0].default_value = 1.1
    return o


@tool("objects")
def vine_create(name: str, points: list[list[float]], radius: float = .02, leaves: int = 26, thorns: int = 0, grow_start: int | None = None,
                grow_end: int | None = None, seed: int = 0) -> dict:
    """Make a living vine along a path: twisted fibrous cords, knots, veined leaves, tendrils. It can grow, with the leaves unfolding as the tip passes.

    points: at least 3 [x,y,z] along the path, e.g. a spiral round a pillar or a body
    grow_start: frame the tip starts to creep; omit for a full-grown vine
    grow_end: frame it is fully grown
    """
    if len(points) < 3:
        raise ToolError("Give at least 3 points")
    if name in bpy.data.objects:
        raise ToolError(f"'{name}' already exists. Pick another name")
    o = vine(name, points, radius, [plant_material("Plant vine"), plant_material("Plant leaf")], leaves=leaves, thorns=thorns, seed=seed, leaf=radius * 5)
    if grow_start is not None:
        grow(o, [(grow_start, 0), (grow_end or grow_start + 72, 1)])
    update()
    return {"object": o.name, "polygons": len(o.data.polygons), "grows": [grow_start, grow_end or grow_start + 72] if grow_start is not None else None}
