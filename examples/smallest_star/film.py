"""The Smallest Star: a one-minute storybook film made only with KinoForge tools and a little set-building Python.

    kinoforge run examples/smallest_star/film.py                 # build, cut and render film.mp4
    kinoforge run examples/smallest_star/film.py draft           # half size and rough, to judge timing and sound
    kinoforge run examples/smallest_star/film.py stills 60 300   # just look at some frames
"""

import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

from kinoforge.core.figure import Part, ball, frames, gauss, grid, smooth, tube, unit
from kinoforge.core.motion import ease, write_curves
from kinoforge.tools.character import build_mesh

HERE = Path(globals().get("__file__", "examples/smallest_star/film.py")).resolve().parent
sys.path.insert(0, str(HERE))
OUT = HERE / "out"
OUT.mkdir(exist_ok=True)
FPS = 24
rng = np.random.default_rng(7)

kf.project_new()  # noqa: F821
K = kf  # noqa: F821
K.scene_settings(width=1280, height=720, fps=FPS, engine_name="eevee", samples=32, view_transform="AgX")
S = bpy.context.scene


# ---------------------------------------------------------------- materials

def mat(name, color, rough=.8, **more):
    K.material_set(name=name, color=color, roughness=rough, more=more or None)
    return bpy.data.materials[name]


def glow(name, color, strength):
    K.material_set(name=name, color="#000000", emission=color, emission_strength=strength)
    return bpy.data.materials[name]


def pbr(name, kind, tile, colors=None, strength=1.0):
    K.material_maps(material=name, kind=kind, tile=tile, colors=colors, normal_strength=strength)
    return bpy.data.materials[name]


plaster = [mat(f"Plaster {i}", c, .9, bump=.25, bump_scale=9) for i, c in enumerate(("#d9b88a", "#c98f6b", "#b9b7a0", "#cfa3a0", "#a7b6b5"))]
roofs = [pbr(f"Roof {i}", "roof_tiles", 1.5, c) for i, c in enumerate((["#4a2230", "#a14a3c"], ["#25344a", "#4f7088"], ["#3c2a22", "#8a5c3c"]))]
wood = pbr("Beams", "wood", 1.1, ["#2c1a10", "#6e452a"])
stone = pbr("Stonework", "cobblestone", 1.3, ["#3a3a42", "#8d8a88"])
bark = pbr("Bark", "bark", 1.2)
leaves = [pbr(f"Leaves {i}", "grass", .7, c, 2.0) for i, c in enumerate((["#164038", "#5fa877"], ["#1f4a50", "#69b39d"], ["#3c4022", "#b0ae5c"]))]
iron = mat("Iron", "#1b1d24", .45, metallic=.8)
window = glow("Window light", "#ffb455", 5)
flame = glow("Lamp flame", "#ffc46b", 22)
grassm = mat("Grass blades", "#3f7a4a", .75, sheen=.3)
flower = [glow(f"Flower {i}", c, .35) for i, c in enumerate(("#f4e3ff", "#ffd27a", "#f59ab0"))]


# ---------------------------------------------------------------- the land

HILL = (1.6, 13.0)


def path_x(y):
    return .75 * np.sin(y * .33 + .4) * smooth(-16, -7, y) + .12 * np.maximum(0, y - 4)


def land(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    off = smooth(1.2, 4.5, abs(x - path_x(y)))
    h = off * (.30 * np.sin(x * .5 + 1) * np.cos(y * .43) + .18 * np.sin(x * 1.1 + y * .8))
    h = h + 3.1 * gauss((x - HILL[0]) / 5.6, (y - HILL[1]) / 5.2)
    return h + 5.5 * smooth(22, 60, np.hypot(x, y)) * (.6 + .4 * np.sin(np.arctan2(y, x) * 5 + 1))


n = 300
t = np.linspace(-1, 1, n)
warp = np.sign(t) * (abs(t) ** 1.9) * 70
X, Y = np.meshgrid(warp, warp)
V = np.stack([X, Y, land(X, Y)], -1)
ground = grid(V)
on_path = smooth(.95, .62, abs(X - path_x(Y)) + .10 * np.sin(Y * 3) + .06 * np.sin(X * 7 + Y * 5)) * (Y > -40) * (Y < 11)
tone = np.clip(.5 + .35 * np.sin(X * .7) * np.cos(Y * .6) + .25 * np.sin(X * 2.3 + Y * 1.7), 0, 1)
ground.tint = np.stack([on_path, tone, 0 * X, 1 + 0 * X], -1).reshape(-1, 4)
gm = pbr("Ground", "cobblestone", 1.5, ["#3a3530", "#9a8c7c"], 1.3)
land_o = build_mesh("Ground", ground, [gm])
nt = gm.node_tree
bsdf = next(x for x in nt.nodes if x.type == "BSDF_PRINCIPLED")
vc, sep, mixg, mixp = (nt.nodes.new(k) for k in ("ShaderNodeVertexColor", "ShaderNodeSeparateColor", "ShaderNodeMix", "ShaderNodeMix"))
vc.layer_name = "tint"
nt.links.new(vc.outputs[0], sep.inputs[0])
for m in (mixg, mixp):
    m.data_type = "RGBA"
mixg.inputs[6].default_value, mixg.inputs[7].default_value = (.012, .040, .026, 1), (.045, .105, .045, 1)
nt.links.new(sep.outputs[1], mixg.inputs[0])
stone_col = nt.nodes["map color"].outputs[0]
nt.links.new(sep.outputs[0], mixp.inputs[0])
nt.links.new(mixg.outputs[2], mixp.inputs[6])
nt.links.new(stone_col, mixp.inputs[7])
nt.links.new(mixp.outputs[2], bsdf.inputs["Base Color"])


def tufts(name, count, area, clear, size, material, avoid=()):
    """Curved blades baked into one mesh: thousands of tufts for one draw."""
    vs, fs, k = [], [], 0
    made = 0
    while made < count:
        x, y = rng.uniform(area[0], area[1]), rng.uniform(area[2], area[3])
        if abs(x - path_x(y)) < clear + rng.uniform(0, .25) or any(math.hypot(x - a, y - b) < r for a, b, r in avoid):
            continue
        made += 1
        z = float(land(x, y)) - .02
        for _ in range(rng.integers(5, 9)):
            a, ln, w = rng.uniform(0, math.tau), size * rng.uniform(.6, 1.35), size * .055
            d, s = np.array([math.cos(a), math.sin(a), 0]), np.array([-math.sin(a), math.cos(a), 0]) * w
            b = np.array([x, y, z]) + d * rng.uniform(0, .05)
            p1, p2 = b + d * ln * .16 + (0, 0, ln * .55), b + d * ln * .52 + (0, 0, ln * .95)
            vs += [b - s, b + s, p1 - s * .8, p1 + s * .8, p2]
            fs += [(k, k + 1, k + 3, k + 2), (k + 2, k + 3, k + 4)]
            k += 5
    return build_mesh(name, Part(np.array(vs), fs), [material])


houses = [(-3.6, -8.2, 28, 1.0, 0, 0), (3.5, -9.2, -24, 1.08, 1, 1), (-6.6, -12.6, 40, 1.15, 2, 2), (6.9, -13.4, -34, 1.2, 3, 0), (-2.5, -15.0, 14, 1.1, 4, 1),
          (2.6, -17.0, -10, 1.15, 0, 2), (-10.4, -8.0, 60, 1.1, 1, 0), (10.6, -8.4, -60, 1.1, 4, 1), (-6.8, -19, 20, 1.25, 3, 1), (7.4, -20, -20, 1.2, 2, 2)]
avoid = [(x, y, 2.4 * s) for x, y, _, s, _, _ in houses] + [(.95, -.05, .35)]
tufts("Meadow", 7500, (-9, 9, -11, 9), .85, .17, grassm, avoid)
tufts("Hill grass", 3800, (-3.5, 6.5, 9, 17), .0, .19, grassm, [(HILL[0], HILL[1], .55), (HILL[0] - .85, HILL[1] + .05, .5)])
fl = []
for _ in range(420):
    x, y = rng.uniform(-7, 7), rng.uniform(-9, 16)
    if abs(x - path_x(y)) < 1.0 or any(math.hypot(x - a, y - b) < r for a, b, r in avoid):
        continue
    z = float(land(x, y))
    h = rng.uniform(.10, .22)
    fl.append(ball((x, y, z + h), (.020, .020, .013), 7, 5, mat=int(rng.integers(3))))
build_mesh("Flowers", Part.join(fl), flower)


# ---------------------------------------------------------------- the village

def box(c, s, m=0, bevel=.0):
    x, y, z = (np.array(s) / 2)
    v = np.array([[sx * x, sy * y, sz * z] for sz in (-1, 1) for sy in (-1, 1) for sx in (-1, 1)]) + np.asarray(c)
    return Part(v, [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)], m)


def cottage(i, x, y, deg, s, wall, roof):
    w, d, h, rh = 2.6 * s, 2.3 * s, 1.55 * s, 1.75 * s
    ps = [box((0, 0, h / 2), (w, d, h), 0)]
    gable = np.array([[-w / 2, 0, h], [w / 2, 0, h]])
    for sx in (-1, 1):  # gable walls
        ps.append(Part(np.array([[sx * w / 2, -d / 2, h], [sx * w / 2, d / 2, h], [sx * w / 2, 0, h + rh * .93]]), [(0, 1, 2)], 0))
    del gable
    u = np.linspace(-1, 1, 13)
    for sy in (-1, 1):  # roofs that sag a little, as old ones do
        q = np.linspace(0, 1, 9)[:, None]
        yy = sy * (d / 2 + .34 * s) * q ** 1.0
        zz = h + rh * (1 - q) - .30 * s * q - .16 * s * np.sin(q * math.pi) + .10 * s * u[None] ** 2 * (1 - q * .5)
        top = np.stack(np.broadcast_arrays((w / 2 + .26 * s) * u[None], yy, zz), -1)
        low = top - (0, 0, .11 * s)
        ps.append(grid(np.concatenate([top, low[::-1]]), closed=False, mat=1))
        for e in (0, -1):
            ps.append(tube(top[:, e] - (0, 0, .05 * s), .075 * s, n=8, mat=2))
    ps.append(tube(np.stack([(w / 2 + .3 * s) * u, 0 * u, h + rh + .10 * s * u ** 2 + .02], -1), .085 * s, n=8, mat=1))
    for sx in (-1, 1):
        for sy in (-1, 1):
            ps.append(box((sx * w / 2, sy * d / 2, h / 2), (.13 * s, .13 * s, h), 2))
    for sy in (-1, 1):
        ps.append(box((0, sy * d / 2, h - .03), (w, .14 * s, .12 * s), 2))
    # front faces +y, towards the hill
    ps.append(box((-.55 * s, d / 2 + .02, .50 * s), (.62 * s, .08 * s, 1.0 * s), 2))
    ps.append(ball((-.34 * s, d / 2 + .08 * s, .5 * s), (.035 * s,) * 3, 10, 8, mat=4))
    wins = [(.55 * s, d / 2, .85 * s, 0), (0, d / 2 - .45 * s, h + .42 * s, 0)][:1]
    for wx, wy, wz, _ in wins:
        ps += [box((wx, wy + .01, wz), (.66 * s, .05 * s, .60 * s), 3), box((wx, wy + .045 * s, wz), (.05 * s, .04 * s, .6 * s), 2), box((wx, wy + .045 * s, wz), (.66 * s, .04 * s, .05 * s), 2),
               box((wx, wy + .05 * s, wz - .34 * s), (.84 * s, .16 * s, .07 * s), 2)]
        for e in (-1, 1):
            ps.append(box((wx + e * .37 * s, wy + .045 * s, wz), (.07 * s, .06 * s, .66 * s), 2))
    for sx in (-1, 1):
        ps += [box((sx * w / 2, 0, .85 * s), (.05 * s, .55 * s, .55 * s), 3), box((sx * (w / 2 + .03 * s), 0, .85 * s), (.04 * s, .05 * s, .55 * s), 2), box((sx * (w / 2 + .03 * s), 0, .85 * s), (.04 * s, .55 * s, .05 * s), 2),
               ball((sx * (w / 2 - .01), 0, h + .62 * s), (.04 * s, .20 * s, .20 * s), 16, 10, mat=3)]
    ps += [box((.62 * s, -.35 * s, h + rh * .82), (.36 * s, .36 * s, 1.15 * s), 4), box((.62 * s, -.35 * s, h + rh * .82 + .6 * s), (.46 * s, .46 * s, .12 * s), 4)]
    ps.append(box((0, 0, .09 * s), (w + .10 * s, d + .10 * s, .26 * s), 4))
    o = build_mesh(f"Cottage {i}", Part.join(ps), [plaster[wall], roofs[roof], wood, window, stone])
    o.data.polygons.foreach_set("use_smooth", [False] * len(o.data.polygons))
    o.location, o.rotation_euler.z = (x, y, float(land(x, y)) - .05), math.radians(deg)
    return o


for i, c in enumerate(houses):
    cottage(i, *c)
    if i < 6:
        a = math.radians(c[2] + 90)
        K.light_add(type="POINT", name=f"Window {i}", location=[c[0] + math.cos(a) * 1.7 * c[3], c[1] + math.sin(a) * 1.7 * c[3], 1.0], energy=22, color="#ffab55", size=.3)


def lamp(i, x, y):
    z = float(land(x, y))
    ps = [tube([(0, 0, 0), (0, 0, .25), (0, 0, 2.05)], [.075, .04, .032], n=12, mat=0), ball((0, 0, .06), (.13, .13, .08), 14, 8, mat=0), ball((0, 0, 2.34), (.075, .075, .10), 16, 10, mat=1)]
    for a in range(4):
        q = math.radians(45 + 90 * a)
        c, s = math.cos(q), math.sin(q)
        ps.append(tube([(c * .10, s * .10, 2.08), (c * .15, s * .15, 2.55)], .012, n=6, mat=0))
    ps += [tube([(0, 0, 2.05), (0, 0, 2.09)], [.12, .15], n=8, mat=0), tube([(0, 0, 2.55), (0, 0, 2.66), (0, 0, 2.74)], [.20, .10, .025], n=8, mat=0)]
    o = build_mesh(f"Street lamp {i}", Part.join(ps), [iron, flame])
    o.location = (x, y, z)
    K.light_add(type="POINT", name=f"Lamp {i}", location=[x, y, z + 2.33], energy=75, color="#ffb765", size=.12)


for i, (x, y) in enumerate([(-1.55, -1.9), (1.75, -4.6), (-1.75, -7.2), (1.3, -11.2)]):
    lamp(i, x, y)


def tree(i, x, y, s, m):
    z = float(land(x, y))
    ps = [tube([(0, 0, -.1), (.05, .02, .6 * s), (-.04, 0, 1.3 * s), (.03, .02, 2.0 * s)], np.array([.24, .15, .12, .08]) * s, n=14, mat=0)]
    for a in range(5):
        q = a / 5 * math.tau
        ps.append(tube([(0, 0, .12), (math.cos(q) * .25 * s, math.sin(q) * .25 * s, .02), (math.cos(q) * .45 * s, math.sin(q) * .45 * s, -.08)], np.array([.10, .07, .02]) * s, n=8, mat=0))
    r = np.random.default_rng(i)
    for k in range(9):
        a, e = r.uniform(0, math.tau), r.uniform(-.2, .9)
        c = np.array([math.cos(a) * .72 * (1 - e * .4), math.sin(a) * .72 * (1 - e * .4), 2.1 + e * .95]) * s if k else np.array([0, 0, 2.5]) * s
        b = ball((0, 0, 0), (1, 1, 1), 40, 26, mat=1)
        d = unit(b.v)
        f = 1 + .10 * np.sin(d[:, 0] * 9 + k) * np.sin(d[:, 1] * 8 + 2 * k) * np.sin(d[:, 2] * 9) + .05 * np.sin(d @ np.array([21, 17, 19]) + k)
        b.v = c + d * (f * r.uniform(.55, .82) * s)[:, None] * (1, 1, .86)
        ps.append(b)
    o = build_mesh(f"Tree {i}", Part.join(ps), [bark, leaves[m]])
    o.location, o.rotation_euler.z = (x, y, z), i * 1.3


for i, t_ in enumerate([(-6.6, -4.4, 1.15, 0), (6.6, -4.4, 1.25, 1), (-7.4, 1.6, 1.5, 1), (9.2, 1.6, 1.4, 0), (-8.6, -5.6, 1.5, 2), (8.4, -5.0, 1.4, 1), (-4.8, 6.4, 1.6, 0),
                        (7.4, 7.6, 1.7, 1), (-9.5, 3.2, 1.8, 1), (10.4, 3.4, 1.9, 0), (-3.4, 12.4, 1.25, 2), (6.9, 14.4, 1.35, 1), (-12.5, -13, 1.9, 0), (13, -15, 2.0, 1), (0, -23, 2.1, 0), (-14, -2, 2.1, 0), (15, -2, 2.1, 1)]):
    tree(i, *t_)
STUMP = (.95, -.05)
sp = [tube([(0, 0, -.05), (0, 0, .10), (0, 0, .392)], [.24, .19, .175], n=36, caps=False, mat=0), ball((0, 0, .385), (.174, .174, .016), 36, 14, mat=1)]
st = build_mesh("Stump", Part.join(sp), [bark, mat("Cut wood", "#c79a63", .8, bump=.3, bump_scale=30)])
st.location = (*STUMP, float(land(*STUMP)))

# distant mountains
u = np.linspace(-math.pi, math.pi, 220)
for i, (r, h, c) in enumerate(((95, 19, "#27355c"), (75, 11, "#1b2848"))):
    H = h * (.55 + .30 * np.sin(u * 7 + i * 2) + .16 * np.sin(u * 17 + i) + .08 * np.sin(u * 41))
    m = np.stack([np.stack([np.sin(u) * r, np.cos(u) * r, 0 * u - 3], -1), np.stack([np.sin(u) * r, np.cos(u) * r, H], -1)])
    build_mesh(f"Mountains {i}", grid(m), [glow(f"Mountain haze {i}", c, .55)])


# ---------------------------------------------------------------- the sky

w = S.world or bpy.data.worlds.new("Night")
S.world = w
K.world_set(color="#1b2750", strength=.6)
wt = w.node_tree
bg = next(x for x in wt.nodes if x.type == "BACKGROUND")
tc, sepx, ramp = wt.nodes.new("ShaderNodeTexCoord"), wt.nodes.new("ShaderNodeSeparateXYZ"), wt.nodes.new("ShaderNodeValToRGB")
wt.links.new(tc.outputs["Generated"], sepx.inputs[0])
wt.links.new(sepx.outputs[2], ramp.inputs[0])
wt.links.new(ramp.outputs[0], bg.inputs[0])
e = ramp.color_ramp.elements
e[0].position, e[0].color = 0, (.115, .125, .270, 1)
e[1].position, e[1].color = 1, (.006, .010, .040, 1)
for p, c in ((.10, (.080, .100, .240, 1)), (.34, (.022, .035, .115, 1))):
    x = e.new(p)
    x.color = c
bg.inputs[1].default_value = .95


def dome(name, count, r, size, material, zmin=.10, seed=0):
    q = np.random.default_rng(seed)
    ps = []
    while len(ps) < count:
        d = unit(q.normal(size=3))
        if d[2] < zmin:
            continue
        s = size * (.45 + q.pareto(2.6) * .55)
        ps.append(ball(d * r, (min(s, size * 2.4),) * 3, 6, 4))
    return build_mesh(name, Part.join(ps), [material])


few = glow("Stars", "#dfe8ff", 3.0)
dome("First stars", 170, 88, .085, few, seed=1)
many = glow("New stars", "#fff0cf", 0)
late = dome("New stars", 1900, 86, .125, many, zmin=.05, seed=2)
moon = build_mesh("Moon", ball((0, 0, 0), (4.6, 4.6, 4.6), 48, 32), [glow("Moonlight", "#fff1d0", 2.2)])
moon.location = (-27, -70, 33)
K.light_add(type="SUN", name="Moon light", rotation=[52, 0, 158], energy=1.15, color="#9db8ff")
K.light_add(type="SUN", name="Sky fill", rotation=[40, 0, -20], energy=.38, color="#7f93d8")
for x in ("Sky fill",):
    bpy.data.objects[x].data.use_shadow = False


# ---------------------------------------------------------------- Pip, the smallest star

R = .115
th = np.linspace(0, math.tau, 80, endpoint=False)
ph = np.linspace(-math.pi / 2 + .02, math.pi / 2 - .02, 30)[:, None]
rad = R * (1 + .30 * np.cos(5 * (th - math.pi / 2)) + .035 * np.cos(10 * (th - math.pi / 2)))
body = np.stack(np.broadcast_arrays(np.cos(ph) ** .85 * rad * np.cos(th), .50 * R * np.sin(ph) * (1 + .25 * np.cos(ph)), np.cos(ph) ** .85 * rad * np.sin(th)), -1)
pip_m = mat("Pip", "#ffcf5e", .45, subsurface=.3)
pb = next(x for x in pip_m.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
pb.inputs["Emission Color"].default_value = (1, .48, .10, 1)
ink = mat("Pip eyes", "#120a08", .12, coat=1)
shine = glow("Pip eye shine", "#ffffff", 3)
rosy = mat("Pip cheeks", "#ff7a5c", .6)
pip = bpy.data.objects.new("Pip", None)
S.collection.objects.link(pip)
pip.empty_display_size = .1
bodyo = build_mesh("Pip body", grid(body, closed=True, caps=True), [pip_m], pip)
yf = -.50 * R
eyes = build_mesh("Pip eyes", Part.join([ball((sx * .036, 0, 0), (.0165, .009, .023), 20, 14) for sx in (-1, 1)] + [ball((sx * .036 + .006, -.0085, .008), (.0055, .003, .0065), 10, 8, mat=1) for sx in (-1, 1)]), [ink, shine], pip)
eyes.location = (0, yf * 1.17, .012)
u_ = np.linspace(-1, 1, 12)
mouth = build_mesh("Pip mouth", tube(np.stack([u_ * .016, 0 * u_, .010 * u_ ** 2], -1), .0032, n=6), [ink], pip)
mouth.location = (0, yf * 1.24, -.026)
build_mesh("Pip cheeks", Part.join([ball((sx * .062, yf * 1.02, -.012), (.013, .005, .009), 12, 8) for sx in (-1, 1)]), [rosy], pip)
K.light_add(type="POINT", name="Pip light", location=[0, 0, 0], energy=6, color="#ffb347", size=.12)
pl = bpy.data.objects["Pip light"]
pl.parent = pip
pl.location = (0, -.16, .05)
bodyo.visible_shadow = eyes.visible_shadow = mouth.visible_shadow = False


def curve(id_, path, pts, interp="BEZIER"):
    f = [p[0] for p in pts]
    write_curves(id_, path, f, np.array([p[1] for p in pts], float), interp)


# ---------------------------------------------------------------- the cast

K.character_stylized(name="Mira", age="child", hair="bob", hair_color="#5a2d18", skin="#e9b592", eyes="#4d86a8", outfit="dress",
                     colors={"top": "#b23a34", "accent": "#edc266", "shoes": "#5a3422"}, extras=["scarf", "freckles"], face={"cheeks": 1.25, "mouth_width": .10, "eye_open": .90})
K.character_stylized(name="Tomas", age="elder", build="round", hair="short", hair_color="#dcd8d0", skin="#dba27e", eyes="#51708c", outfit="coat",
                     colors={"top": "#33506b", "bottom": "#4a4038", "accent": "#d09a45", "shoes": "#2e2019"}, extras=["beard", "glasses"], face={"nose": 1.5})
MIRA, TOMAS = bpy.data.objects["Mira"], bpy.data.objects["Tomas"]
for o in S.objects:  # soft rim so faces never sink into the night
    if o.type == "LIGHT" and o.name.startswith("Lamp"):
        o.data.use_shadow = o.name in ("Lamp 0", "Lamp 1")

lan = [tube([(0, 0, -.02), (0, 0, -.10)], .004, n=6, mat=0), tube([(0, 0, -.10), (0, 0, -.13), (0, 0, -.15)], [.02, .06, .065], n=10, mat=0), ball((0, 0, -.215), (.035, .035, .05), 14, 10, mat=1),
       tube([(0, 0, -.285), (0, 0, -.30)], [.065, .06], n=10, mat=0)]
lan += [tube([(math.cos(a) * .058, math.sin(a) * .058, -.15), (math.cos(a) * .058, math.sin(a) * .058, -.285)], .005, n=5, mat=0) for a in np.linspace(0, math.tau, 6, endpoint=False)]
lantern = build_mesh("Lantern", Part.join(lan), [iron, flame])
K.light_add(type="POINT", name="Lantern light", location=[0, 0, -.2], energy=9, color="#ffb765", size=.08)
bpy.data.objects["Lantern light"].parent = lantern


def place(o, x, y, deg, frame):
    z = float(land(x, y))
    r = math.radians(deg)
    prev = [tuple(o.location), tuple(o.rotation_euler)]
    from kinoforge.tools.performance import Rig, root_state

    if frame > 1:
        prev = root_state(Rig(o), frame - 1)
    write_curves(o, "location", [frame - 1, frame], np.array([prev[0], (x, y, z)]))
    write_curves(o, "rotation_euler", [frame - 1, frame], np.array([prev[1], (0, 0, r)]))
    o.location, o.rotation_euler = (x, y, z), (0, 0, r)


def camera(name, start, keys, lens, focus=None, fstop=2.8):
    """keys: [(frame, position, target)], eased."""
    K.camera_add(name=name, location=keys[0][1], look_at=keys[0][2], lens=lens, active=start == 1)
    c = bpy.data.objects[name]
    f0, f1 = keys[0][0], keys[-1][0]
    fr = list(range(int(f0), int(f1) + 1))
    loc, rot_, last = [], [], None
    for f in fr:
        i = next((i for i in range(len(keys) - 1) if f <= keys[i + 1][0]), len(keys) - 2) if len(keys) > 1 else 0
        a, b = keys[i], keys[min(i + 1, len(keys) - 1)]
        k = ease((f - a[0]) / max(b[0] - a[0], 1))
        p, q = Vector(a[1]).lerp(Vector(b[1]), k), Vector(a[2]).lerp(Vector(b[2]), k)
        p += Vector((math.sin(f * .031) * .006, 0, math.sin(f * .043 + 1) * .005))  # a breath of handheld life
        eu = (q - p).to_track_quat("-Z", "Y").to_euler("XYZ", last) if last else (q - p).to_track_quat("-Z", "Y").to_euler()
        last = eu
        loc.append(tuple(p))
        rot_.append(tuple(eu))
    write_curves(c, "location", fr, np.array(loc))
    write_curves(c, "rotation_euler", fr, np.array(rot_))
    c.data.clip_end = 400
    if focus:
        K.camera_set(name=name, focus=focus, fstop=fstop)
    K.camera_cut(frame=int(start), camera=name)


CG = {"M": dict(voice="Samantha", pitch=1.20, speed=.94), "T": dict(voice="Daniel", pitch=.84, speed=.90)}
sec = lambda s: int(round(s * FPS))  # noqa: E731
gz = float(land(.5, -1.1))
marks = {}

# ---- 1. the village at night, and something falls
A = 1
f = sec(6.6)
marks["fall"] = 74
place(MIRA, .1, -30, 180, 1)
place(TOMAS, 3, -30, 180, 1)
camera("Cam village", A, [(A, (4.2, 9.5, 5.6), (-1.5, -9, 2.6)), (f, (1.4, 5.4, 3.0), (-.6, -9, 2.2))], 32)
fall0, fall1 = Vector((7, -40, 12.5)), Vector((STUMP[0], STUMP[1], .55))
pts = []
for i in range(marks["fall"], marks["fall"] + 34):
    k = (i - marks["fall"]) / 33
    p = fall0.lerp(fall1, k ** 1.25) + Vector((0, 0, 1.2 * math.sin(math.pi * k)))
    pts.append((i, tuple(p)))
pip.location = pts[0][1]
curve(pip, "location", [(1, (60, -80, 60)), (marks["fall"] - 1, (60, -80, 60)), *pts], "LINEAR")
curve(pip, "rotation_euler", [(marks["fall"], (0, 0, 0)), (marks["fall"] + 33, (0, 14, 0)), (marks["fall"] + 34, (0, 0, 0))], "LINEAR")
# the trail: a ribbon of sparks left on the fall line
trail = []  # far from the lens, so the sparks are large
q = np.random.default_rng(3)
for _ in range(170):
    k = q.random()
    p = np.array(fall0.lerp(fall1, k ** 1.25)) + (0, 0, 1.2 * math.sin(math.pi * k)) + q.normal(0, .05 + .16 * (1 - k), 3)
    trail.append((k, ball((0, 0, 0), (q.uniform(.03, .11) * (1.75 - 1.6 * k),) * 3, 6, 4), p))
trail.sort(key=lambda a: a[0])
tm = glow("Trail", "#ffd98a", 9)
for g in range(10):  # ten pieces switch on along the way and fade by shrinking
    part = trail[g * 17: (g + 1) * 17]
    c = np.mean([a[2] for a in part], 0)
    for _, b, p in part:
        b.v = b.v + p - c
    o = build_mesh(f"Trail {g}", Part.join([b for _, b, _ in part]), [tm])
    o.location = c
    s0 = marks["fall"] + int(33 * np.mean([a[0] for a in part]))
    curve(o, "scale", [(1, (0, 0, 0)), (s0, (0, 0, 0)), (s0 + 2, (1, 1, 1)), (s0 + 26, (.0, .0, .0))], "LINEAR")
    curve(o, "location", [(s0, tuple(c)), (s0 + 26, tuple(c - (0, 0, .5)))], "LINEAR")

# ---- 2. Mira finds it
B = f
place(MIRA, float(path_x(-5.9)), -5.9, 180, B)
r = K.walk_to(character="Mira", to=[[float(path_x(-3.6)), -3.6], [.50, -1.10]], start=B, style="happy")
arrive = r["end"]
K.idle(character="Mira", start=arrive, end=arrive + sec(1.3), energy=.6)
rest = (STUMP[0], STUMP[1], float(land(*STUMP)) + .40 + R * .98)
face_mira = math.atan2(-1.1 - STUMP[1], .5 - STUMP[0]) + math.pi / 2
K.face_set(character="Mira", expression="happy", strength=.7, frame=B)
notice = arrive - sec(1.6)
K.face_set(character="Mira", expression="wonder", frame=notice + 12, blend=10)
camera("Cam path", B, [(B, (-1.35, .9, 1.15), (.1, -5.4, .72)), (arrive + sec(1.2), (-.55, 1.35, .92), (.55, -1.1, .74))], 40)

# ---- 3. hello
C = arrive + sec(1.2)
marks["hello"] = C + 8
K.idle(character="Mira", start=C - 2, end=C + sec(6), energy=.5)
r = K.speak(character="Mira", text="Oh! Hello, little star. Are you lost?", start=marks["hello"], emotion="tender", intensity=.95, gestures=False, **CG["M"])
K.gesture(character="Mira", name="wave", start=marks["hello"] + 12, side="R", hold=.1)
C2 = r["end"] - 2
camera("Cam Mira", C, [(C, (1.18, .72, .96), (.50, -1.10, .90)), (C2, (1.06, .42, .95), (.50, -1.10, .91))], 62, "Mira face", 2.4)
# ---- Pip answers: a small sad nod
D = C2 + sec(3.0)
marks["pip"] = C2 + 10
hd = face_mira
camera("Cam Pip", C2, [(C2, (.36, -1.12, .93), (*STUMP, .50)), (D, (.45, -.98, .86), (*STUMP, .505))], 58, "Pip", 2.8)

# ---- 4. grandfather knows
marks["tomas"] = D + sec(1.9)
place(TOMAS, -1.7, -3.4, 200, D - sec(1.0))
r = K.walk_to(character="Tomas", to=[-.42, -1.42], start=D - sec(1.0), style="old", speed=.92)
t_in = r["end"]
K.turn_to(character="Tomas", target=[STUMP[0] - .2, 1.6, 0], start=t_in)
marks["tomas"] = t_in + 12
K.idle(character="Tomas", start=t_in + sec(.62), end=t_in + sec(9), energy=.6)
K.hold_object(character="Tomas", object="Lantern", start=1, hand="L")
r = K.speak(character="Tomas", text="Ah. The smallest stars only fly, when somebody believes in them.", start=marks["tomas"], emotion="tender", **CG["T"])
E_ = r["end"] + 8
K.idle(character="Mira", start=C2 - 4, end=E_ + 4, energy=.6)
K.face_set(character="Mira", expression="wonder", strength=.8, frame=D + 20)
K.face_blink(character="Mira", start=C2, end=E_, every=2.6)
K.look_at(character="Mira", target="Tomas", start=D + sec(.7), end=marks["tomas"] + sec(3.4))
K.look_at(character="Tomas", target="Mira", start=t_in - sec(1), end=marks["tomas"] + sec(1.5))
K.look_at(character="Tomas", target="Pip", start=marks["tomas"] + sec(1.5) + 1, end=E_)
camera("Cam two", D, [(D, (1.15, 2.05, 1.18), (.10, -1.3, .82)), (E_, (.92, 1.75, 1.18), (.06, -1.3, .89))], 42, "Tomas face", 4)

# ---- 5. I believe in you
G = E_
place(MIRA, .50, -1.10, 180 - 10, G)
K.idle(character="Mira", start=G, end=G + sec(6.5), energy=.4, )
K.gesture(character="Mira", name="cradle", start=G - 16, hold=8.0)
marks["believe"] = G + sec(1.1)
r = K.speak(character="Mira", text="I believe in you.", start=marks["believe"], emotion="tender", gestures=False, intensity=.9, **CG["M"])
H_ = r["end"] + sec(1.5)
K.look_at(character="Mira", target="Pip", start=G, end=H_ + 2)
K.hold_object(character="Mira", object="Pip", start=G, end=H_, hand="both", blend=0)
camera("Cam believe", G, [(G, (.70, .62, 1.02), (.50, -1.12, .86)), (H_, (.62, .34, 1.00), (.50, -1.12, .88))], 58, "Mira face", 3.2)

# ---- 6. the hilltop
hx, hy = HILL
hzz = float(land(hx, hy))
place(MIRA, hx, hy, 0, H_)
place(TOMAS, hx - .85, hy + .10, 8, H_)
I0 = H_ + sec(7.2)
J = I0 + sec(4.4)
END = J + sec(8.6)
for nme in ("Mira", "Tomas"):
    K.idle(character=nme, start=H_, end=END, energy=.7)
rel = H_ + sec(2.0)
K.gesture(character="Mira", name="cradle", start=H_ - 16, hold=1.6)
K.gesture(character="Mira", name="cheer", start=rel - 16, hold=1.9)
K.face_set(character="Mira", expression="wonder", frame=H_ + 1, blend=1)
K.face_set(character="Mira", expression="joy", frame=rel + 40, blend=16)
K.face_set(character="Tomas", expression="happy", frame=rel + 40, blend=20)
for nme in ("Mira", "Tomas"):
    K.face_blink(character=nme, start=H_ + 6, end=END, every=3.2, seed=len(nme))
S.frame_set(rel)
hands = sum((MIRA.matrix_world @ MIRA.pose.bones[f"middle.1.{s}"].head for s in "LR"), Vector()) / 2
rise = []
for i in range(0, I0 - rel + 1, 2):
    k = i / (I0 - rel)
    a = k * 7
    spin = .34 * math.sin(math.pi * min(1, k * 1.3))
    rise.append((rel + i, (hands.x + math.sin(a) * spin, hands.y + (1 - math.cos(a)) * .3 - k * 3, hands.z + .03 + 15 * k ** 2.3 + .5 * ease(k * 4))))
# Pip's whole journey after landing
sit = marks["fall"] + 34
bob = [(sit, rest)]
for i in range(sit + 6, G, 6):
    bob.append((i, (rest[0], rest[1], rest[2] + .004 * math.sin(i * .21))))
curve(pip, "location", bob + [(H_ - 1, rest), (H_, tuple(hands)), (rel - 1, tuple(hands))] + rise + [(I0 + 1, (hands.x, hands.y - 14, hands.z + 25)), (END, (hands.x, hands.y - 14, hands.z + 25))], "LINEAR")
K.hold_object(character="Mira", object="Pip", start=H_, end=rel, hand="both", blend=0)
p0 = marks["pip"]
z_ = math.degrees(hd)
R_ = math.radians
curve(pip, "rotation_euler", [(sit, (0, 0, hd)), (p0, (0, 0, hd)), (p0 + 10, (R_(-16), 0, hd)), (p0 + 22, (R_(12), R_(6), hd)), (p0 + 34, (R_(-14), R_(8), hd)), (p0 + 50, (R_(10), R_(5), hd)), (D, (R_(4), 0, hd)), (G - 1, (0, 0, hd)),
                               (G, (R_(-35), 0, math.pi)), (marks["believe"] + 26, (R_(-35), 0, math.pi)), (marks["believe"] + 36, (R_(-42), R_(12), math.pi)), (marks["believe"] + 48, (R_(-38), R_(-10), math.pi)), (H_ - 1, (R_(-36), 0, math.pi)),
                               (H_, (R_(-20), 0, 0)), (rel, (R_(-10), 0, 0)), (rel + 60, (R_(40), R_(14), R_(360))), (I0, (R_(68), R_(-8), R_(360)))])
sq = [(1, (4, 4, 4)), (marks["fall"], (4, 4, 4)), (sit - 1, (1, 1, 1)), (sit, (1.25, 1.25, .7)), (sit + 5, (.92, .92, 1.1)), (sit + 10, (1, 1, 1)), (p0 + 50, (1, 1, 1)), (p0 + 58, (1.04, 1.04, .93)), (D, (.98, .98, .96)), (marks["believe"] + 26, (1, 1, 1)),
      (marks["believe"] + 34, (1.22, 1.22, 1.22)), (marks["believe"] + 42, (1.08, 1.08, 1.08)), (rel, (1.1, 1.1, 1.1)), (I0, (1.5, 1.5, 1.5))]
curve(pip, "scale", sq)
blinks = [p0 - 2, p0 + 40, p0 + 62, marks["believe"] - 14, marks["believe"] + 20, H_ + 14, rel + 12, sit + 30, sit + 80]
curve(eyes, "scale", sorted([(1, (1, 1, 1))] + [x for b in blinks for x in ((b - 2, (1, 1, 1)), (b, (1.1, 1, .08)), (b + 3, (1, 1, 1)))]), "LINEAR")
em = "nodes[\"" + pb.name + "\"].inputs[" + str(list(pb.inputs).index(pb.inputs["Emission Strength"])) + "].default_value"
power = [(1, 25), (sit - 3, 25), (sit, 6), (sit + 20, 1.1), (p0 + 50, 1.1), (D, .55), (marks["believe"] + 10, .6), (marks["believe"] + 34, 1.35), (H_ - 1, 1.35), (H_, 1.9), (rel, 2.4), (I0 - 10, 10), (I0, 60)]
curve(pip_m.node_tree, em, power)
curve(pl.data, "energy", [(a, 5.0 * b if a < H_ else 7.0 * b) for a, b in [(1, 7), (sit, 4), (sit + 20, 1.1), (D, .6), (marks["believe"] + 10, .7), (marks["believe"] + 34, .95), (H_ - 1, .95), (H_, 1.6), (rel, 2.2), (I0 - 10, 8), (I0, 40)]])
for nme in ("Mira", "Tomas"):
    K.look_at(character=nme, target="Pip", start=H_ + 4 + 8 * (nme == "Tomas"), end=END)
fly = [(H_, (hx + 1.05, hy - 3.3, hzz + .62), (hx - .28, hy, hzz + .92)), (rel, (hx + .85, hy - 3.2, hzz + .52), (hx - .22, hy, hzz + 1.08))]
for i, (f_, _p) in enumerate(rise[1:]):
    k = ease(min(1, (f_ - rel) / 46))  # the eye catches up with the star, then stays a touch behind it
    lag = Vector(rise[max(0, i - 3)][1])
    fly.append((f_, (hx + .85, hy - 3.2 - .8 * k, hzz + .52 - .1 * k), tuple(Vector((hx - .22, hy, hzz + 1.08)).lerp(lag - Vector((0, 0, .5)), k * .97))))
camera("Cam hill", H_, fly, 34)

# soft keys, like a gaffer following the scene
K.light_add(type="AREA", name="Key path", location=[1.9, 1.7, 2.3], look_at=[.1, -1.6, .8], energy=42, size=1.6, color="#ffcf9a")
K.light_add(type="AREA", name="Key walk", location=[-1.9, -1.2, 2.4], look_at=[.1, -4.6, .7], energy=48, size=1.4, color="#ffd2a2")
K.light_add(type="AREA", name="Key hill", location=[hx + 1.9, hy - 2.6, hzz + 2.2], look_at=[hx - .3, hy, hzz + .9], energy=26, size=1.6, color="#ffd9b0")
K.light_add(type="AREA", name="Rim hill", location=[hx - 2.2, hy + 2.2, hzz + 2.4], look_at=[hx - .3, hy, hzz + .9], energy=45, size=1.2, color="#9db8ff")
for nme, a, b in (("Key path", C, H_), ("Key walk", B, C), ("Key hill", H_, J), ("Rim hill", H_, END + 1)):
    o = bpy.data.objects[nme]
    for f_, v_ in ((1, a > 1), (a, False), (b, True)):
        o.hide_render = v_
        o.keyframe_insert("hide_render", frame=f_)

# ---- 7. every star comes out
curve(many.node_tree, "nodes[\"" + next(x for x in many.node_tree.nodes if x.type == "BSDF_PRINCIPLED").name + "\"].inputs[" + em.split("inputs[")[1], [(1, 0), (I0 - 2, 0), (I0 + 16, 9), (I0 + 60, 4.2), (END, 4.6)])
for f_, v_ in ((1, True), (I0 - 3, False)):  # unlit stars would show as black specks
    late.hide_render = v_
    late.keyframe_insert("hide_render", frame=f_)
sf = bpy.data.objects["Sky fill"].data
curve(sf, "energy", [(1, .38), (I0 - 2, .38), (I0 + 12, 1.6), (I0 + 60, .85), (END, .85)])
curve(sf, "color", [(1, (.50, .58, .85)), (I0 - 2, (.50, .58, .85)), (I0 + 12, (1, .82, .55)), (END, (.86, .78, .72))])
camera("Cam faces", I0, [(I0, (hx + .10, hy - 2.05, hzz + .92), (hx - .36, hy, hzz + 1.12)), (J, (hx - .05, hy - 1.85, hzz + .95), (hx - .36, hy, hzz + 1.17))], 44, "Mira face", 5)
camera("Cam last", J, [(J, (hx - .35, hy + 3.3, hzz + 1.55), (hx - .42, hy - 9, hzz + 1.3)), (END, (hx - .35, hy + 5.0, hzz + 1.9), (hx - .42, hy - 9, hzz + 3.3))], 30)
S.frame_start, S.frame_end = 1, END
S.render.use_motion_blur = False
K.comp_effect(effect="bloom", amount=.55, size=.55)
K.comp_effect(effect="vignette", amount=.32)
K.tone_map(transform="AgX", look="Medium High Contrast", exposure=.55, temperature=6300)
marks |= dict(B=B, notice=notice, C=C, C2=C2, D=D, E=E_, G=G, H=H_, rel=rel, I=I0, J=J, END=END, sit=sit)
print(json.dumps(marks), "seconds:", round(END / FPS, 1))
K.project_save(path=str(OUT / "smallest_star.blend"))

if len(sys.argv) > 1 and sys.argv[1] == "stills":
    for x in sys.argv[2:]:
        K.render_still(path=str(OUT / f"still_{x}.png"), frame=marks[x] if x in marks else int(x), scale=.5)
else:
    import score

    music = score.compose(OUT / "score.wav", marks, FPS)
    K.video_setup(width=1280, height=720, fps=FPS)
    K.video_add_scene(scene=S.name, start=0, name="Film")
    draft = "draft" in sys.argv
    tag = "_draft" if draft else ""
    if "norender" not in sys.argv:
        print(K.video_bake_scene(name="Film", path=str(OUT / f"picture{tag}.mp4"), samples=6 if draft else 20, quality="draft" if draft else "master"))
    K.video_add_audio(path=str(music), start=0, volume=.62, name="Score")
    K.video_add_text(text="The Smallest Star", start=1.0, duration=3.4, style="title", color="#fff1cf", fade=.8)
    K.video_add_text(text="The End", start=(END / FPS) - 4.4, duration=4.0, style="title", color="#fff1cf", fade=.9)
    K.video_fade(name="Film", fade_in=1.0, fade_out=1.2)
    K.project_save(path=str(OUT / "smallest_star.blend"))
    if "norender" not in sys.argv:
        print(K.render_video(path=str(OUT / f"the_smallest_star{tag}.mp4"), source="edit", quality="draft" if draft else "good", wait=True))
_ = frames
