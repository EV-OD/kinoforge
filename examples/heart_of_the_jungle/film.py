"""Tara and the Heart of the Jungle: a two-minute adventure made only with KinoForge.

    kinoforge voice_pack --action install --pack zonos3               # the voices, once
    kinoforge run examples/heart_of_the_jungle/film.py                # build, cut and render
    kinoforge run examples/heart_of_the_jungle/film.py draft          # half size and rough, to judge timing and sound
    kinoforge run examples/heart_of_the_jungle/film.py draft remix    # new sound on the picture already rendered
    kinoforge run examples/heart_of_the_jungle/film.py rough          # a fast look at the whole film
    kinoforge run examples/heart_of_the_jungle/film.py stills hello 900   # just look at some frames
"""

import json
import math
import sys
import wave
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

HERE = Path(globals().get("__file__", "examples/heart_of_the_jungle/film.py")).resolve().parent
sys.path.insert(0, str(HERE))

K = kf  # noqa: F821
K.project_new()

import jungle as J  # noqa: E402
import lines  # noqa: E402
from jungle import O, build_mesh, creeper, curve, strength  # noqa: E402

from kinoforge.core.figure import Part, ball, smooth, tube  # noqa: E402
from kinoforge.core.motion import ease, rot, write_curves  # noqa: E402
from kinoforge.core.util import color as rgba  # noqa: E402
from kinoforge.tools.animation import fcurves  # noqa: E402
from kinoforge.tools.performance import Rig, do_jump, face_write, overlay, root_state  # noqa: E402

OUT = HERE / "out"
OUT.mkdir(exist_ok=True)
FPS = 24
K.scene_settings(width=1280, height=720, fps=FPS, engine_name="eevee", samples=24, view_transform="AgX")
S = bpy.context.scene
K.world_set(color="#204040", strength=1)
bg = next(n for n in S.world.node_tree.nodes if n.type == "BACKGROUND")
VO = lines.record(K, OUT / "voices")
sec = lambda s: int(round(s * FPS))  # noqa: E731
long = lambda k: sec(VO[k][1])  # noqa: E731
marks, cuts, mood, said, gaze, keyed = {}, [], [], [], [], []


# ---------------------------------------------------------------- places

kit = J.Kit(K)
sets = [J.Place(kit, 0, 1, meadow=1.0, keep=[(0, 9, 3), (-.9, -8.6, 1.1), (-.6, -6, .9), (-1.3, -5.6, 1.5), (-1.2, -7.4, 1.4), (.9, -7.6, 1.0)]),
        J.Place(kit, 1, 2, keep=[(x, y, .55) for x, y in ((-1.5, 2.2), (1.55, 1.0), (-1.55, -.6), (1.6, -2.2), (-1.6, -3.8), (1.5, -5.2))] + [(1.9, 1.9, 1.0)]),
        J.Place(kit, 2, 3, keep=[(1.5, -1.6, .9), (.9, -2.2, .9)]),
        J.Place(kit, 3, 4, chasm=(1.0, -4.6), path=1.3, keep=[(3.6, 4.6, 1.7), (2, 3, 1.4), (3.4, 1.2, 1.9), (2.0, 1.2, 1.2), (3.6, -5.4, 1.9), (2.0, -5.3, 1.2), (-.4, -6.9, 1.2), (.9, -5.9, 1.0)]),
        J.Place(kit, 4, 5, path=1.7, keep=[(0, -6, 4.2), (0, 5, 2), (-1.7, .6, 1.5), (2.3, 1.5, 1.4), (-1.6, -1.4, 1.2)]),
        J.Place(kit, 5, 6, path=2.0, keep=[(0, -7.5, 3.6), (0, 6, 2.6)])]

K.light_add(type="SUN", name="Canopy light", rotation=[28, 8, 30], energy=2.4, color="#bfe0ff")
SUN = bpy.data.objects["Canopy light"].data
SUN.angle = .06


def lit(k, name, at, to, energy, color, size=1.6):
    n = f"{name} {k}"
    K.light_add(type="AREA", name=n, location=list(O(k, *at)), look_at=list(O(k, *to)), energy=energy, size=size, color=color)
    extra[k].append(bpy.data.objects[n])


extra = {k: [] for k in range(6)}  # things that belong to a set but live in the scene
for k in range(6):
    extra[k].append(J.shaft(kit, k, *((1.6, -4.5), (-.3, -5), (.8, -3), (-.6, -7), (2.8, -3.5), (0, -4.0))[k], power=(.35, .3, .4, .35, .3, .5)[k]))
    lit(k, "Rim", (2.6, -5.0, 3.8), (0, 0, .7), 190, "#a6e6dc", 2.0)
    lit(k, "Back", (-2.8, 5.5, 3.6), (0, 0, .7), 130, "#9fc8ff", 2.0)
extra[0].append(J.shaft(kit, 0, -2.6, -7, .4, 1.1, power=.3))

# 1: the snapping plants
snap = [J.Snapper(kit, i, O(1, x, y), math.pi / 2 * (1 if x < 0 else -1), h, s) for i, (x, y, h, s) in enumerate(
    ((-1.45, 2.2, 1.65, 1.0), (1.5, 1.0, 1.45, 1.15), (-1.5, -.6, 1.75, 1.0), (1.55, -2.2, 1.6, 1.05), (-1.55, -3.8, 1.7, 1.0), (1.45, -5.2, 1.5, 1.0)))]
for p in snap:
    extra[1] += p.parts

# 3: the floating stones
STONES = [(0.05, .05), (-.12, -1.05), (.10, -2.15), (-.05, -3.25)]
r3 = np.random.default_rng(8)
stones = []
for i, (x, y) in enumerate(STONES):
    b = J.boulder(r3, .52, 64, 44, .95)
    b.v[:, 2] = np.minimum(b.v[:, 2], .10 + .012 * np.sin(b.v[:, 0] * 14) * np.sin(b.v[:, 1] * 12)) - .10
    low = np.clip(-b.v[:, 2] / .5, 0, 1)
    b.v[:, :2] *= (1 - .45 * low ** 1.4)[:, None]
    b.v[:, 2] *= 1.5
    o = build_mesh(f"Stone {i}", b, [kit.rock])
    o.location = O(3, x, y, -.02)
    stones.append(o)
    ring = build_mesh(f"Stone light {i}", tube([(math.cos(a) * .40, math.sin(a) * .40, -.30) for a in np.linspace(0, math.tau, 40)], .012, n=6), [kit.glow("Stone light", "#6fe6ff", 5)], o)
    extra[3] += [o, ring]
abyss = build_mesh("Abyss glow", J.grid(np.array([[(-30, 3, -9.5), (30, 3, -9.5)], [(-30, -7, -9.5), (30, -7, -9.5)]], float)), [kit.glow("Abyss", "#2f9fb0", .8)])
abyss.location = O(3)
extra[3].append(abyss)
K.light_add(type="AREA", name="Abyss light", location=list(O(3, 0, -1.8, -7)), look_at=list(O(3, 0, -1.8, 0)), energy=420, size=5, color="#4fd0e6")
extra[3].append(bpy.data.objects["Abyss light"])

# 4: the guardian
GY = -7.2
G = J.guardian(kit, 4, GY)
extra[4] += G["all"]
lit(4, "Face", (3.6, .5, 1.0), (0, GY, 3.6), 520, "#ffcf9a", 2.0)
lit(4, "Moss", (-5.0, -3.0, 8.5), (0, GY, 4), 620, "#9fe0ff", 2.5)
K.light_add(type="AREA", name="Mouth light", location=list(O(4, 0, GY - 1.0, 1.4)), look_at=list(O(4, 0, 0, .6)), energy=0, size=1.6, color="#ff5a86")
MOUTH = bpy.data.objects["Mouth light"]
extra[4].append(MOUTH)

# 5: the heart
AY = -4.0
r5 = np.random.default_rng(21)
tree = build_mesh("Heart tree", J.trunk(r5, 2.3, 24, 7, 220, 130), [kit.bark])
tree.location = O(5, 0, AY - 5.2, -.2)
ps = []
for i in range(9):  # roots that rise and hold the gem like a hand
    a = i / 9 * math.tau
    c, s_ = math.cos(a), math.sin(a)
    q = np.linspace(0, 1, 12)
    rr = 1.25 * (1 - q) ** 1.6 + .10 + .10 * np.sin(q * 3.1)
    tw = a + q * 1.5
    ps.append(tube(np.stack([np.cos(tw) * rr, np.sin(tw) * rr, -.12 + .92 * q ** 1.3], -1), np.linspace(.11, .028, 12), n=10))
altar = build_mesh("Altar", Part.join(ps), [kit.bark])
altar.location = O(5, 0, AY)
gem_m = []
for i, c in enumerate(("#7d0a2a", "#b80f3c", "#e8244f", "#ff6a86")):  # facets catch the light differently
    m = kit.mat(f"Heart gem {i}", c, .04, coat=1, specular=.8)
    next(x for x in m.node_tree.nodes if x.type == "BSDF_PRINCIPLED").inputs["Emission Color"].default_value = rgba(("#c0103a", "#e01c4c", "#ff2f60", "#ff7f98")[i])
    gem_m.append(m)
stone_ = J.gem_shape(.078)
stone_.mat = [int(x) for x in r5.choice(4, len(stone_.f), p=(.3, .35, .22, .13))]
gem = build_mesh("Heart gem", stone_, gem_m)
gem.data.polygons.foreach_set("use_smooth", [False] * len(gem.data.polygons))
K.light_add(type="POINT", name="Gem light", location=[0, 0, 0], energy=30, size=.15, color="#ff5a86")
GL = bpy.data.objects["Gem light"]
GL.parent = gem
GL.location = (0, 0, .05)
gem.visible_shadow = False
extra[5] += [tree, altar, gem, GL]
vein_m = kit.glow("Vein light", "#ffb53a", 2.4)
veins = []
for i in range(13):  # light that will climb the great tree
    a = math.radians(-78 + 156 * i / 12)
    z = np.linspace(0, 1, 26)
    pts = []
    for t in z:
        h = 13 * t ** 1.25
        R = 2.3 * (.72 + .30 * math.exp(-h / 5) + .75 * math.exp(-h / 1.35))
        b = a + .16 * math.sin(h * .9 + i * 2) + .05 * math.sin(h * 2.7 + i)
        g_ = 1 - smooth(0, .10, t)
        x, y = math.sin(b) * R, math.cos(b) * R
        pts.append((x * (1 - g_), y * (1 - g_) + 5.2 * g_, h * (1 - g_) + .03))
    v = creeper(f"Vein {i}", pts, .022 + .009 * (i % 3), [(1, 0)], vein_m, tail=.5)
    v.location = O(5, 0, AY - 5.2, 0)
    veins.append(v)
    extra[5].append(v)
bloom = [kit.mat(f"Petals {i}", c, .5, subsurface=.3) for i, c in enumerate(("#ffb347", "#ff5f8a", "#ffe9a8", "#ff8f5c"))]
for m in bloom:
    b = next(x for x in m.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
    b.inputs["Emission Color"].default_value = b.inputs["Base Color"].default_value
    b.inputs["Emission Strength"].default_value = .55
seed_m = kit.glow("Flower heart", "#fff0b0", 4)
fm = [kit.proto(f"Flower {i}", J.flower(r5, 6 + i % 3), [m, seed_m]) for i, m in enumerate(bloom)]
flowers = []
while len(flowers) < 190:
    x, y = r5.normal(0, 3.2), r5.uniform(-9, 6)
    if abs(x) < 1.15 + (y > 2) * .5 or math.hypot(x, y - AY) < 1.3:
        continue
    o = bpy.data.objects.new(f"Flower {len(flowers)}", fm[len(flowers) % 4])
    S.collection.objects.link(o)
    s = r5.uniform(.9, 2.0)
    o.location = O(5, x, y, float(sets[5].z(x, y)) + r5.uniform(.08, .34))
    o.rotation_euler = (r5.normal(-.25, .3), r5.normal(0, .3), r5.uniform(0, 6))
    flowers.append((o, s, math.hypot(x, y - AY)))
    extra[5].append(o)
spark_m = kit.glow("Fireflies", "#ffd36b", 9)
sparks = []
for i in range(26):
    c = np.array([r5.choice([-1, 1]) * r5.uniform(.9, 5.5), r5.uniform(-9.5, -1.0), r5.uniform(.5, 5)])
    o = build_mesh(f"Sparks {i}", Part.join([ball(r5.normal(0, 1.0, 3), (r5.uniform(.010, .026),) * 3, 8, 6) for _ in range(9)]), [spark_m])
    o.visible_shadow = False
    sparks.append((o, c))
    extra[5].append(o)


# ---------------------------------------------------------------- the cast

K.character_stylized(name="Tara", age="child", hair="pigtails", hair_color="#1d120e", skin="#b97a50", eyes="#5b3a1e", outfit="dress",
                     colors={"top": "#e09422", "accent": "#8a1f30", "shoes": "#5a3422"}, extras=["scarf", "belt", "lashes"], face={"cheeks": 1.2, "mouth_width": .10})
TARA = bpy.data.objects["Tara"]
RIG = Rig(TARA)
K.voice_cast(character="Tara", engine="zonos3", **lines.TARA)
bug = J.Firefly(kit)
glowing = []  # Jugnu's light over the film


def place(k, x, y, deg, frame):
    r = math.radians(deg)
    p = O(k, x, y, 0)
    for c in fcurves(TARA):  # nothing planned earlier may pull her back after a cut
        if c.data_path in ("location", "rotation_euler"):
            for q in [q for q in c.keyframe_points if q.co.x >= frame][::-1]:
                c.keyframe_points.remove(q, fast=True)
            c.update()
    prev = root_state(RIG, frame - 1) if frame > 1 else [p, (0, 0, r)]
    write_curves(TARA, "location", [frame - 1, frame], np.array([prev[0], p]))
    write_curves(TARA, "rotation_euler", [frame - 1, frame], np.array([prev[1], (0, 0, r)]))
    TARA.location, TARA.rotation_euler = p, (0, 0, r)


def shot(name, k, start, keys, lens, focus=None, fstop=2.8, shake=None, breath=1.0):
    """keys: [(frame, position, target)] inside set k, eased. shake: [(frame, metres)]"""
    n = f"Cam {name}"
    keys = [(int(f), O(k, *p), O(k, *q)) for f, p, q in keys]
    K.camera_add(name=n, location=list(keys[0][1]), look_at=list(keys[0][2]), lens=lens, active=start == 1)
    c = bpy.data.objects[n]
    fr = list(range(keys[0][0], keys[-1][0] + 1))
    loc, rots, last = [], [], None
    for f in fr:
        i = next((i for i in range(len(keys) - 1) if f <= keys[i + 1][0]), max(len(keys) - 2, 0))
        a, b = keys[i], keys[min(i + 1, len(keys) - 1)]
        t = (f - a[0]) / max(b[0] - a[0], 1)
        t = ease(t) if len(keys) == 2 else t
        p, q = Vector(a[1]).lerp(Vector(b[1]), t), Vector(a[2]).lerp(Vector(b[2]), t)
        p += Vector((math.sin(f * .031) * .006, 0, math.sin(f * .043 + 1) * .005)) * breath
        if shake:
            w = float(np.interp(f, [s[0] for s in shake], [s[1] for s in shake]))
            q += Vector((math.sin(f * 2.1) + .6 * math.sin(f * 3.7), 0, math.sin(f * 2.7 + 1) + .5 * math.sin(f * 4.3))) * w
        e = (q - p).to_track_quat("-Z", "Y")
        last = e.to_euler("XYZ", last) if last else e.to_euler()
        loc.append(tuple(p))
        rots.append(tuple(last))
    write_curves(c, "location", fr, np.array(loc))
    write_curves(c, "rotation_euler", fr, np.array(rots))
    c.data.clip_start, c.data.clip_end = .05, 300
    if focus:
        K.camera_set(name=n, focus=focus, fstop=fstop)
    K.camera_cut(frame=int(start), camera=n)
    cuts.append((int(start), k))
    keyed.append((int(start), k, keys[0][1], keys[-1][1], focus == "Tara face" or name == "run"))
    marks[name] = int(start)


def say(key, at, emotion, **more):
    said.append((key, at))
    text = lines.LINES[key][0]
    r = K.speak(character="Tara", text=text, audio=VO[key][0], start=at, emotion=emotion, **{"gestures": False, **more})
    marks[key] = at
    return max(r["end"], at + long(key))


def mist(f, dens, low, high):
    if mood:
        mood.append((f - 1, *mood[-1][1:]))
    mood.append((f, dens, low, high))


face = lambda e, f, s=1.0, b=8: K.face_set(character="Tara", expression=e, strength=s, frame=f, blend=b)  # noqa: E731
fly = []  # Jugnu: (from frame, function(frame) -> world position)


def head(f, side=.34, ahead=.10, up=1.10):
    """A spot beside Tara's head, wherever she is."""
    p, e = root_state(RIG, f)
    c, s = math.cos(e[2]), math.sin(e[2])
    return Vector((p[0] + side * c + ahead * s, p[1] + side * s - ahead * c, p[2] + up))


def flutter(p, f, a=1.0):
    return p + Vector((math.sin(f * .13) * .05 + math.sin(f * .31) * .015, math.cos(f * .11) * .04, math.sin(f * .17) * .035 + math.sin(f * .43) * .012)) * a


# ================================================================ 1. the edge of the jungle
A = 1
mist(A, .040, "#15323a", "#6d8f9c")
place(0, 0, 1.6, 0, 1)
K.idle(character="Tara", start=1, end=sec(28), energy=.5)
n1 = sec(4.6)
n2 = n1 + long("n1") + 14
B = n2 + long("n2") + 12
marks["n1"], marks["n2"] = n1, n2
shot("edge", 0, A, [(A, (.9, 11.5, 1.9), (0, -2, 3.6)), (B, (.35, 6.2, 1.25), (0, -2, 1.75))], 27)

# ---- hold on, Jugnu
gaze.append(("Jugnu", 1, B + sec(6.2)))
face("sad", B - 6, .9)
t1 = say("t1", B + 16, "sad", intensity=.95)
C = t1 + 6
shot("hello", 0, B, [(B, (.30, .28, 1.10), (0, 1.6, .86)), (C, (.22, .42, 1.06), (0, 1.6, .88))], 48, "Tara face", 2.8)
t2 = say("t2", C + 22, "determined")
gaze.append((list(O(0, 0, -8, 1.9)), C + 6, t2 + 20))
D = t2 + 16
K.gesture(character="Tara", name="cradle", start=1, hold=(D - 20) / FPS)
shot("promise", 0, C, [(C, (-.62, .55, .78), (0, 1.55, .93)), (D, (-.52, .72, .80), (0, 1.55, .95))], 55, "Tara face", 2.8)
fly += [(1, None), (D, lambda f: flutter(head(f), f))]
glowing += [(1, .55), (B, .5), (B + 40, .22), (B + 52, .6), (t1, .16), (C + 20, .35), (D, .45)]

# ---- in she goes
K.gesture(character="Tara", name="beat", start=D, hold=.1)
place(0, 0, .6, 0, D)
w = K.walk_to(character="Tara", to=list(O(0, 0, -7.0)[:2]), start=D, style="confident")
face("determined", D + 1, .6, 1)
E_ = D + sec(4.6)
shot("inside", 0, D, [(D, (-.85, -8.4, .62), (.1, 0, 1.05)), (E_, (-.55, -7.6, .72), (0, -3, .95))], 32, "Tara face", 5)

# ================================================================ 2. the plants that snap
mist(E_, .060, "#14281f", "#4d7a56")
place(1, 0, 4.6, 0, E_)
w = K.walk_to(character="Tara", to=list(O(1, 0, 1.55)[:2]), start=E_, style="sneaky", speed=.62)
still = w["end"]
face("afraid", E_ + 1, .7, 1)
t3 = say("t3", E_ + 30, "afraid", strength=.6)
F = E_ + sec(5.0)
shot("sneak", 1, E_, [(E_, (.35, 1.0, .80), (0, 4.4, .98)), (F, (.28, -.55, .86), (0, 2.2, .98))], 34, "Tara face", 5)
gaze.append(("Snapper 1 head", t3 - 10, still))

bite = still + 16  # it lunges
K.idle(character="Tara", start=still, end=bite + 30, energy=.5)
shot("lunge", 1, F, [(F, (2.15, 2.75, 1.20), (.15, 1.35, 1.05)), (bite - 4, (2.0, 2.65, 1.18), (.2, 1.35, 1.08)), (bite + 20, (1.95, 2.6, 1.18), (.15, 1.35, 1.05))], 30, shake=[(bite - 1, 0), (bite, .05), (bite + 10, 0)])
face("surprised", bite + 1, 1.15, 2)
K.gesture(character="Tara", name="gasp", start=bite - 3, hold=.35)
overlay(RIG, bite - 2, bite + 26, lambda f: {"spine": rot("x", -13), "head": rot("x", -8)}, 3, 14, additive=True)
run = bite + 20
place(1, 0, 1.5, 0, run)
w = K.walk_to(character="Tara", to=list(O(1, 0, -7.6)[:2]), start=run, style="run", speed=2.9)
H = run + sec(3.3)
face("afraid", run + 1, 1.1, 1)
shot("run", 1, run, [(run, (.25, -2.0, .62), (0, 1.5, .95)), (run + sec(1.2), (.25, -3.9, .60), (0, -.6, .92)), (H, (.2, -8.9, .60), (0, -5.0, .88))], 25, shake=[(run, .012), (H, .016)])


def lean(p, f, wind):
    z = p.root.rotation_euler.z
    curve(p.root, "rotation_euler", [(1, (0, 0, z)), (f - wind - 6, (0, 0, z)), (f - wind + 2, (math.radians(-9), 0, z)), (f, (math.radians(21), 0, z)), (f + 9, (math.radians(17), 0, z)), (f + 24, (0, 0, z))])


for i, p in enumerate(snap):
    y = p.root.location.y
    near = next((f for f in range(run, H + 40) if root_state(RIG, f)[0][1] < y + .10), H + 60)
    her = lambda f: tuple(head(f, 0, 0, 1.0))  # noqa: E731
    if i == 1:
        p.aim([(E_, her(E_), 14), (F - 20, her(F - 20), 12), (bite - 7, her(bite - 7), 24), (bite, O(1, 0, 1.38), -14), (bite + 14, O(1, 0, 1.45), 6), (bite + 40, O(1, 0, -4), 8)])
        p.bite([(E_, 10), (F, 24), (bite - 6, 40), (bite, 2), (bite + 12, 2), (bite + 22, 32), (near + 60, 28)])
        lean(p, bite, 7)
    else:
        n = near + 3 + 2 * (i % 2)
        aim = [(E_, her(E_), 10 + 4 * i), (max(E_ + 2, n - 30), her(max(E_ + 2, n - 30)), 16), (n - 6, her(n - 3), 26), (n, tuple(Vector(her(n)) + Vector((0, .5, 0))), -8), (n + 20, O(1, 0, -8), 10)]
        p.aim(aim)
        p.bite([(E_, 14), (n - 8, 26), (n - 4, 42), (n, 2), (n + 9, 2), (n + 18, 30)])
        marks[f"snap{i}"] = n
        lean(p, n, 6)
marks["bite"], marks["running"] = bite, run
fly += [(E_, lambda f: flutter(head(f, .36, .05, 1.12), f)), (run, lambda f: flutter(head(f, .40, .30, 1.18), f, 1.4))]
glowing += [(E_ - 1, .45), (E_, .4), (H, .4)]

# ================================================================ 3. the vines
mist(H, .060, "#122b2a", "#3f7f6a")
place(2, 0, 3.0, 0, H)
w = K.walk_to(character="Tara", to=list(O(2, 0, -.6)[:2]), start=H, style="tired", speed=.95)
stop = w["end"]
K.idle(character="Tara", start=stop, end=stop + sec(20), energy=.5)
face("happy", H + 1, .35, 1)
I_ = stop - 6
shot("breath", 2, H, [(H, (-.30, -3.0, .95), (0, 1.5, .95)), (I_, (-.22, -2.6, .92), (0, 0, .88))], 40, "Tara face", 4)
vine_m = [J.plant_material("Plant vine"), J.plant_material("Plant leaf")]
curl = [(I_ - 8, 0), (I_ + 40, .52)]
grab = I_ + 44
Jt = grab + 4
free0 = Jt + sec(5.2) + sec(5.4)
vines = []
for i in range(4):
    a0 = [2.4, .4, 4.0, 5.3][i]
    sg = 1 if i % 2 else -1
    far = np.array([math.cos(a0), math.sin(a0)]) * 2.6
    pts = []
    for t in np.linspace(0, 1, 30):  # creeping over the ground
        p = far * (1 - t) + np.array([math.cos(a0), math.sin(a0)]) * .16 * t
        pts.append((p[0] + .10 * math.sin(t * 9 + i), p[1] + .10 * math.cos(t * 8 + i), .03 + .02 * math.sin(t * 14)))
    top = (.60, .72, .52, .66)[i]
    for t in np.linspace(.04, 1, 110):  # round and round her
        z = top * t
        R = float(np.interp(z, [0, .12, .22, .34, .56, .62, .75], [.14, .15, .222, .218, .114, .124, .140])) + .010
        b = a0 + sg * t * math.tau * (1.7 + .25 * i)
        pts.append((math.cos(b) * R, -.6 + .6 + math.sin(b) * R, z + .02))
    v = J.vine(f"Creeper {i}", pts, (.021, .016, .024, .014)[i], vine_m, leaves=(34, 26, 30, 22)[i], cords=3, tail=.45, thorns=26, seed=i, leaf=.115)
    J.N.grow(v, [(1, 0), (I_ - 14 + i * 4, 0), (I_ + 8 + i * 3, .26), (I_ + 44 + i * 3, .62), (grab + 40 + i * 5, 1)])
    v.location = O(2, 0, -.6)
    vines.append(v)
    extra[2].append(v)
shot("ankles", 2, I_, [(I_, (.85, -1.95, .20), (0, -.6, .10)), (Jt, (.70, -1.80, .20), (0, -.6, .17))], 46)
face("surprised", Jt - 6, .9, 6)


def struggle(f):
    t = (f - Jt) / FPS
    a = math.sin(t * 7.2) * (1 + .4 * math.sin(t * 2.3))
    return {"spine": rot("y", 9 * a), "chest": rot("y", 11 * a) @ rot("x", 7 * math.sin(t * 5.1)), "head": rot("y", -8 * a) @ rot("x", 8 * math.sin(t * 4.1))}


Lt = Jt + long("t4") + 14
overlay(RIG, Jt - 14, Lt + 6, struggle, 8, 14, additive=True)
K.gesture(character="Tara", name="shrug", start=Jt - 4, hold=1.0)
K.gesture(character="Tara", name="stop", start=Jt + 52, side="L", hold=.8)
t4 = say("t4", Jt + 6, "afraid", intensity=1.2, strength=1.0)
shot("caught", 2, Jt, [(Jt, (-.55, -2.55, .85), (0, -.6, .70)), (Lt, (-.40, -2.15, .92), (0, -.6, .76))], 38, "Tara face", 4, shake=[(Jt, .006), (Lt, .004)])
# ---- be still
calm = Lt + sec(2.4)
gaze.append(("Jugnu", Lt + 2, Lt + 40))
face("sad", Lt + 1, .5, 1)
K.body_action(character="Tara", action="sigh", start=Lt + 34)
face("tender", calm, 1.0, 14)
marks["eyes_shut"] = Lt + 40
t5 = say("t5", calm + 4, "tender", intensity=.9)
free0 = t5 - 10
for i, v in enumerate(vines):
    J.N.grow(v, [(free0 - 1, 1), (free0, 1), (free0 + 60 + i * 6, .30), (free0 + 96, 0)])
M_ = t5 + sec(2.3)
shot("still", 2, Lt, [(Lt, (.42, -1.75, .98), (0, -.6, .90)), (M_, (.30, -1.70, .92), (0, -.6, .84))], 50, "Tara face", 2.8)
face("happy", t5 + 14, .85, 12)
gaze.append((list(O(2, .5, -1.6, .2)), t5 + 4, M_))
fly += [(H, lambda f: flutter(head(f, .34, .05, 1.10), f)),
        (Lt, lambda f: flutter(Vector(O(2, .42, -.80, 1.02)).lerp(Vector(O(2, .44, -.82, .95)), ease((f - Lt) / 60)), f, .5))]
glowing += [(Lt, .4), (Lt + 40, .55), (M_ - 1, .4)]
marks["grab"], marks["free"] = grab, free0

# ================================================================ 4. the falling stones
mist(M_, .042, "#1d5f70", "#5f9aa8")
place(3, .05, 1.75, 0, M_)
K.idle(character="Tara", start=M_, end=M_ + sec(6), energy=.6)
face("afraid", M_ + 1, .9, 1)
gaze.append((list(O(3, 0, -1.2, -3)), M_, M_ + 50))
N_ = M_ + sec(2.6)
shot("chasm", 3, M_, [(M_, (3.5, 5.2, 3.2), (-.5, -2.4, -.7)), (N_, (3.0, 4.7, 2.7), (-.4, -2.2, -.5))], 27)
t6 = say("t6", N_ + 6, "afraid")
gaze.append((list(O(3, 0, -6, 1.0)), N_ + 40, t6 + 200))
P0 = t6 + 2
shot("edge2", 3, N_, [(N_, (.55, .35, .74), (.05, 1.7, .92)), (P0, (.40, .55, .84), (.05, 1.7, .94))], 45, "Tara face", 2.8)
hops = [(.05, 1.12), *STONES, (.0, -5.05)]
place(3, *hops[0], 0, P0)
f = P0 + 6
fell, path = [], []
for i in range(5):
    a, b = hops[i], hops[i + 1]
    high = .40 if i < 4 else .52
    leg = RIG.length("thigh.L") + RIG.length("shin.L")
    end = do_jump(RIG, f, high)
    off = f + .47 * FPS
    air = 2 * math.sqrt(2 * high * leg / .8 / 9.81) * FPS
    fr = [f, off, off + air, end]
    write_curves(TARA, "location", fr, np.array([O(3, *a), O(3, *a), O(3, *b), O(3, *b)]))
    fell.append((off, off + air))
    f = int(off + air + .13 * FPS)
Q = end
land_f = int(fell[-1][1])
for i, o in enumerate(stones):
    x, y, z = o.location
    on, leave = fell[i][1], fell[i + 1][0]
    go = leave + 1
    pts = [(1, z), (on, z), (on + 2, z - .05), (on + 6, z - .02), (go, z - .03)] + [(go + t * FPS, z - 4.9 * t * t) for t in np.linspace(.1, 1.5, 9)]
    curve(o, "location", [(f_, (x, y, v)) for f_, v in pts], "LINEAR")
    s = (-1) ** i
    curve(o, "rotation_euler", [(on - 1, (0, 0, i)), (on + 3, (.04 * s, .03, i)), (go, (-.03, .02 * s, i)), (go + 36, (1.4 * s, .9, i + .5))], "LINEAR")
marks["hops"] = [round(b) for _, b in fell]
face("determined", P0 + 2, 1.0, 2)
track = [(P0, (4.3, 1.3, 1.05), (.1, .9, .55))]
for i, (_, b) in enumerate(fell):
    y = hops[i + 1][1]
    track.append((int(b), (4.3 - .1 * i, y + .35, 1.0), (.05, y + .10, .50)))
Q0 = land_f + 6
track.append((max(Q0, track[-1][0] + 1), track[-1][1], track[-1][2]))
shot("jumps", 3, P0, track, 30, shake=[(P0, .0), (P0 + 30, .008), (Q0, .008)])
place(3, 0, -5.05, 0, Q0)
R0 = Q0 + sec(2.4)
K.idle(character="Tara", start=Q0, end=R0 + 8, energy=1.0)
K.body_action(character="Tara", action="sigh", start=Q0 + 4)
K.gesture(character="Tara", name="heart", start=Q0 + 2, hold=1.0)
face("surprised", Q0 + 1, .7, 1)
face("happy", Q0 + 34, .9, 14)
shot("landed", 3, Q0, [(Q0, (-.35, -6.75, .82), (0, -5.0, .88)), (R0, (-.28, -6.65, .86), (0, -5.0, .90))], 46, "Tara face", 3.2)
gaze.append(("Jugnu", Q0 + 24, R0))
fly += [(M_, lambda f: flutter(head(f, .34, .10, 1.10), f)), (P0, lambda f: flutter(Vector(O(3, .45, float(np.interp(f, [P0, Q0], [.6, -5.2])), 1.35)), f, 1.3)), (Q0, lambda f: flutter(head(f, .27, .22, 1.02), f, .7))]
glowing += [(M_, .38), (R0 - 1, .30)]

# ================================================================ 5. the guardian
mist(R0, .036, "#2a2a26", "#75837a")
place(4, 0, 4.2, 0, R0)
w = K.walk_to(character="Tara", to=list(O(4, 0, 1.8)[:2]), start=R0, style="natural")
wake = w["end"] - 4
K.idle(character="Tara", start=w["end"], end=wake + sec(26), energy=.5)
face("surprised", wake + 8, 1.0, 5)
gaze.append(("Guardian eye 1", wake + 14, wake + sec(24)))
up = wake + sec(3.0)
T0 = up + sec(.7)
rise = [(1, -8.2), (wake, -8.2)] + [(wake + (up - wake) * t, -8.2 * (1 - ease(t)) + .05 * math.sin(t * 60)) for t in np.linspace(.03, 1, 36)] + [(up + 1, 0)]
curve(G["root"], "location", [(f_, O(4, 0, GY, v)) for f_, v in rise], "LINEAR")
shot("wakes", 4, R0, [(R0, (.75, 6.4, .95), (0, -4, 1.9)), (wake, (.65, 5.9, .85), (0, -4, 2.0)), (T0, (.55, 5.3, .60), (0, -6, 3.0))], 25, shake=[(wake - 6, 0), (wake + 6, .06), (up - 10, .07), (up + 8, .0)])
overlay(RIG, wake + 4, T0, lambda f: {"spine": rot("x", -9), "head": rot("x", -5)}, 8, 10, additive=True)
g1 = T0 + 10
U = g1 + long("g1") + 12
shot("asks", 4, T0, [(T0, (2.6, 2.0, 1.05), (.1, GY, 3.0)), (U, (2.1, 1.2, 1.15), (.1, GY, 3.05))], 30, shake=[(g1, .008), (U, .006)])
# ---- it isn't for me
K.gesture(character="Tara", name="cradle", start=U - 16, hold=long("t7") / FPS + 2.6)
face("afraid", U + 1, .8, 1)
t7 = say("t7", U + 20, "tender", intensity=1.0)
V_ = t7 + 14
gaze.append(("Jugnu", U + 20 + int(long("t7") * .5), t7 + 2))
shot("friend", 4, U, [(U, (.42, .25, 1.12), (0, 1.8, .86)), (V_, (.32, .40, 1.10), (0, 1.8, .88))], 47, "Tara face", 2.8)
g2 = V_ + 12
W = g2 + long("g2") + 4
shot("true", 4, V_, [(V_, (-1.9, .9, 1.2), (0, GY, 3.1)), (W, (-1.5, .3, 1.3), (0, GY, 3.1))], 32)
op = W + 6
X_ = W + sec(5.2)
shot("doorway", 4, W, [(W, (1.05, 4.7, 1.25), (0, -5.5, 2.2)), (X_, (.55, 3.2, 1.15), (0, -5.5, 1.75))], 26, shake=[(op, .02), (op + 34, .02), (op + 40, 0)])
place(4, 0, .4, 0, W)
K.idle(character="Tara", start=W, end=op + 34, energy=.4)
K.walk_to(character="Tara", to=list(O(4, 0, GY + .4)[:2]), start=op + 34, style="confident", speed=1.5)
marks |= dict(wake=wake, up=up, g1=g1, g2=g2, open=op)


def loud(key, at):
    """How open a stone mouth is while it speaks."""
    with wave.open(VO[key][0]) as w_:
        x = np.frombuffer(w_.readframes(w_.getnframes()), "<i2").astype(float).reshape(-1, w_.getnchannels()).mean(1)
        n = w_.getframerate() // FPS
    e = np.sqrt([(x[i * n:(i + 1) * n] ** 2).mean() + 1 for i in range(len(x) // n)])
    e = np.convolve(np.pad(e / e.max(), 2, "edge"), [.1, .2, .4, .2, .1], "valid")
    return [(at + i, -.42 * v ** .8) for i, v in enumerate(e)]


jaw = [(1, 0)] + loud("g1", g1) + [(g1 + long("g1") + 4, 0)] + loud("g2", g2) + [(g2 + long("g2") + 3, 0), (op, 0)] + [(op + 34 * t, -2.45 * ease(t)) for t in np.linspace(.05, 1, 16)]
curve(G["jaw"], "location", [(f_, (0, 0, v)) for f_, v in jaw], "LINEAR")
warm = g2 - 10
curve(*strength(G["eye"]), [(1, 0), (up - 14, 0), (up - 4, 4.5), (up + 6, 2.2), (warm, 2.2), (warm + 14, 1.5), (X_, 1.5)])
for e in G["eyes"]:
    bl = [up - 4, g1 + 60, warm + 4, g2 + 70]
    curve(e, "scale", [(1, (1, 1, .06)), (up - 14, (1, 1, .06)), (up - 4, (1, 1, .85))] + [q for b_ in bl[1:] for q in ((b_ - 3, (1, 1, .85)), (b_, (1, 1, .05)), (b_ + 4, (1, 1, .85)))], "LINEAR")
for o, sg in zip(G["brows"], (-1, 1)):
    x, y, z = o.location
    curve(o, "rotation_euler", [(1, (0, sg * -.10, 0)), (up, (0, sg * -.10, 0)), (g1, (0, sg * -.40, 0)), (warm - 4, (0, sg * -.40, 0)), (warm + 16, (0, sg * .30, 0))])
    curve(o, "location", [(1, (x, y, z)), (g1, (x, y, z - .12)), (warm - 4, (x, y, z - .12)), (warm + 16, (x, y, z + .16))])
curve(bpy.data.objects["Face 4"].data, "energy", [(1, 40), (wake, 40), (up, 520)])
curve(MOUTH.data, "energy", [(1, 0), (op, 0), (op + 36, 420), (X_, 520)])
throat = kit.glow("Way through", "#ff4a7a", 0)
nt = throat.node_tree  # bright deep inside, dark at the lips
tc, mp, ln, rp = (nt.nodes.new(t) for t in ("ShaderNodeTexCoord", "ShaderNodeMapping", "ShaderNodeVectorMath", "ShaderNodeValToRGB"))
ln.operation = "LENGTH"
mp.inputs["Location"].default_value, mp.inputs["Scale"].default_value = (0, 0, -.86), (.92, 0, .95)
nt.links.new(tc.outputs["Object"], mp.inputs[0])
nt.links.new(mp.outputs[0], ln.inputs[0])
nt.links.new(ln.outputs["Value"], rp.inputs[0])
rp.color_ramp.elements[0].color, rp.color_ramp.elements[1].color = rgba("#ffd9c4"), rgba("#2a0410")
q_ = rp.color_ramp.elements.new(.38)
q_.color = rgba("#ff4f78")
nt.links.new(rp.outputs[0], next(x for x in nt.nodes if x.type == "BSDF_PRINCIPLED").inputs["Emission Color"])
curve(*strength(throat), [(1, 0), (op, 0), (op + 36, 1.3)])
G["back"].data.materials[0] = throat
fly += [(R0, lambda f: flutter(head(f, .34, .05, 1.10), f)), (U, None), (V_, lambda f: flutter(head(f, .32, .15, 1.10), f))]
glowing += [(R0, .28), (U, .22), (U + 40, .16), (V_, .14), (X_ - 1, .10)]

# ================================================================ 6. the heart of the jungle
mist(X_, .040, "#241a30", "#4a5a78")
place(5, 0, 4.6, 0, X_)
w = K.walk_to(character="Tara", to=list(O(5, 0, AY + 1.95)[:2]), start=X_, style="natural", speed=1.15)
face("wonder", X_ + 1, .9, 1)
Y = X_ + sec(5.0)
shot("grove", 5, X_, [(X_, (1.1, 7.2, 1.7), (0, AY, 1.6)), (Y, (.75, 4.3, 1.25), (0, AY, 1.45))], 27)
place(5, 0, AY + 1.95, 0, Y)
t8a = Y + 18
Z0 = t8a + long("t8") + 24
K.idle(character="Tara", start=Y, end=Z0 + sec(30), energy=.4)
gaze.append(("Heart gem", Y, Z0 + sec(3.6)))
face("wonder", Y + 1, 1.0, 1)
t8 = say("t8", t8a, "wonder", intensity=.85)
shot("found", 5, Y, [(Y, (.50, AY + .35, .92), (0, AY + 1.9, .92)), (Z0, (.38, AY + .55, .94), (0, AY + 1.9, .93))], 52, "Tara face", 2.8)
# ---- the gem comes to her hands
K.gesture(character="Tara", name="cradle", start=Z0 + 4, hold=30)
take = Z0 + 44
glide = Z0 + 56
touch = take + sec(1.7)
face("wonder", Z0 + 1, .8, 1)
AA = touch + 10
shot("gift", 5, Z0, [(Z0, (-1.55, AY + .55, 1.02), (0, AY + 1.35, .82)), (AA, (-1.05, AY + .85, .98), (0, AY + 1.62, .80))], 42, "Tara face", 4)
S.frame_set(take)
palm = sum((TARA.matrix_world @ TARA.pose.bones[f"middle.1.{s}"].head for s in "LR"), Vector()) / 2 + Vector((0, 0, .085))
high = Vector(O(5, 0, AY, 1.22))
curve(gem, "location", [(f_, tuple(high + Vector((0, 0, .04 * math.sin(f_ * .09))))) for f_ in range(X_ - 2, Z0 + 12, 5)] +
      [(Z0 + 12 + (take - Z0 - 12) * t, tuple(high.lerp(palm, ease(t)) + Vector((0, 0, .16 * math.sin(math.pi * t))))) for t in np.linspace(0, 1, 9)[1:]] + [(touch + sec(30), tuple(palm))], "LINEAR")
curve(gem, "rotation_euler", [(X_, (0, 0, 0)), (touch + sec(30), (0, 0, 11))], "LINEAR")
burst = touch + 4
# ---- the jungle wakes
BB = AA + sec(6.6)
n3 = AA + 46
shot("wakeup", 5, AA, [(AA, (.8, AY + 5.4, 1.15), (0, AY - 2, 1.45)), (BB, (1.3, AY + 7.8, 1.9), (0, AY - 3, 2.5))], 25, shake=[(AA, .03), (AA + 16, 0)])
face("joy", AA + 1, .9, 1)
gaze.append((list(O(5, 0, AY - 4, 5)), AA, BB))
t9a = BB + 12
CC = t9a + long("t9") + 30
t9 = say("t9", t9a, "joy", intensity=1.1)
gaze.append(("Jugnu", BB, CC))
face("joy", t9 + 6, 1.0, 5)
shot("shining", 5, BB, [(BB, (.30, AY + .42, 1.02), (0, AY + 1.9, .92)), (CC, (.24, AY + .55, 1.00), (0, AY + 1.9, .93))], 45, "Tara face", 2.8)
END = CC + sec(7.6)
face("happy", CC + 1, .9, 1)
gaze.append((list(O(5, 0, AY - 3, 4)), CC, END))
shot("last", 5, CC, [(CC, (-.5, AY + 4.6, 1.15), (0, AY - 2, 1.5)), (END, (0, AY + 9.0, 2.5), (0, AY - 3, 2.9))], 25)
marks |= dict(take=take, touch=touch, burst=burst, n3=n3, END=END)

for o, s, d in flowers:  # a ring of blossom running out from the gem
    a = burst + 12 + d * 5.5
    curve(o, "scale", [(1, (0, 0, 0)), (a, (0, 0, 0)), (a + 9, (s * 1.18,) * 3), (a + 15, (s,) * 3)], "LINEAR")
for i, v in enumerate(veins):
    curve(v.data, "bevel_factor_end", [(1, 0), (burst + 4 + abs(i - 6), 0), (burst + 90 + 5 * abs(i - 6), .75), (END, 1)])
for i, (o, c) in enumerate(sparks):
    a = burst + 20 + i * 3
    pts = [(1, O(5, *c)), (a, O(5, *c))]
    for f_ in range(a + 8, END + 8, 8):
        t = (f_ - a) / FPS
        pts.append((f_, O(5, c[0] + .5 * math.sin(t * .7 + i), c[1] + .4 * math.cos(t * .6 + i * 2), c[2] + .10 * t + .2 * math.sin(t * .9 + i))))
    curve(o, "location", pts, "LINEAR")
    curve(o, "scale", [(1, (0, 0, 0)), (a, (0, 0, 0)), (a + 14, (1, 1, 1))], "LINEAR")
    o.hide_render = False
for m, v in zip(gem_m, (.25, .45, .9, 1.7)):
    curve(*strength(m), [(f_, v * q) for f_, q in ((X_ - 1, 1.2), (Z0, 1.0), (take, .7), (touch, .8), (burst + 2, 7), (burst + 26, .9), (END, .9))])
curve(gem, "scale", [(X_ - 1, (2.4,) * 3), (Z0 + 12, (2.4,) * 3), (take, (1, 1, 1))])
curve(GL.data, "energy", [(X_ - 1, 40), (Z0, 55), (take, 2.6), (touch, 2.6), (burst + 2, 60), (burst + 26, 2.2), (END, 2.2)])
mist(AA, .040, "#241a30", "#4a5a78")
mood += [(AA + 60, .028, "#1f4a2c", "#c3b86c"), (END, .025, "#265632", "#d6c878")]
curve(SUN, "energy", [(X_, 2.2), (burst, 2.2), (AA + 60, 5.0), (END, 5.0)])
curve(SUN, "color", [(X_, rgba("#bfd0ff")[:3]), (burst, rgba("#bfd0ff")[:3]), (AA + 60, rgba("#ffdf9f")[:3])])
beam = bpy.data.materials["Beam 5 0.0 -4.0"].node_tree
curve(beam, 'nodes["power"].outputs[0].default_value', [(X_, .5), (burst, .5), (AA + 50, .9), (END, .9)])
curve(beam, 'nodes["beam"].inputs[0].default_value', [(X_, rgba("#ff9fb8")), (burst, rgba("#ff9fb8")), (AA + 50, rgba("#ffe0a0"))])
fly += [(X_, lambda f: flutter(head(f, .32, .15, 1.05), f, .8)),
        (Z0, lambda f: flutter(head(f, .32, .15, 1.05), f, .8).lerp(palm + Vector((0, -.01, .115)), ease((f - take) / (touch - take)))),
        (AA, lambda f: palm + Vector((.4 * math.sin(f * .12), .4 * math.cos(f * .12) - .2, .5 + .012 * (f - AA)))),
        (BB, lambda f: flutter(Vector(O(5, .22, AY + 1.36, 1.00)), f, .6)),
        (CC, lambda f: palm + Vector((.55 * math.sin(f * .10), .55 * math.cos(f * .10) - .2, .45 + .006 * (f - CC))))]
glowing += [(X_, .10), (take, .10), (touch, .06), (burst + 2, 5), (AA + 10, 2.6), (BB, 1.5), (END, 2.4)]


# ---------------------------------------------------------------- Jugnu's whole flight

R_ = bug.root
hands = [(1, D), (U, V_)]
pos, turn = [], []
for i, (a, fn) in enumerate(fly):
    b = fly[i + 1][0] if i + 1 < len(fly) else END + 1
    for f in range(a, b):
        if fn is None:
            continue
        p = fn(f)
        pos.append((f, tuple(p)))
for a, b in hands:  # sitting in her palms
    K.hold_object(character="Tara", object="Jugnu", start=a, end=b - 1, hand="both", blend=0)
S.frame_set(B)
fr = [p[0] for p in pos]
write_curves(R_, "location", fr, np.array([p[1] for p in pos]))
look = []
for f in range(1, END + 1, 2):
    p, e = root_state(RIG, f)
    held = any(a <= f < b for a, b in hands)
    facing = e[2] + (math.pi * .75 if held else math.pi if Lt <= f < M_ else .25)
    look.append((f, (math.radians(-35 if held else 8 * math.sin(f * .2)), 0, facing)))
curve(R_, "rotation_euler", look, "LINEAR")
R_.delta_location = (0, 0, 0)
lift = [(1, .055)]
for a, b in hands:
    lift += [(a, .055), (b - 1, .055), (b, 0)]
curve(bug.body, "location", [(f, (0, 0, v)) for f, v in sorted(dict(lift).items())], "LINEAR")
for w_, s in zip(bug.wings, (-1, 1)):
    curve(w_, "location", [(f, (s * .0054, .0036, .018 + v)) for f, v in sorted(dict(lift).items())], "LINEAR")
bug.power(glowing)

# everything has its path now, so eyes can follow it
for target, a, b in gaze:
    K.look_at(character="Tara", target=target, start=int(a), end=int(b))

# a soft light that travels with her, on the camera's side but off to one side of the lens
K.light_add(type="AREA", name="Key", location=[0, 0, 2], energy=1, size=1.1, color="#ffe3c8")
KEY = bpy.data.objects["Key"]
rows = []
for i, (a, _, c0, c1, on) in enumerate(keyed):
    b = keyed[i + 1][0] if i + 1 < len(keyed) else END + 1
    for f in sorted({*range(a, b, 4), b - 1}):
        p = Vector(root_state(RIG, f)[0]) + Vector((0, 0, .88))
        d = Vector(c0).lerp(Vector(c1), (f - a) / max(b - a, 1)) - p
        d = rot("z", 38 if d.x < 0 else -38) @ Vector((d.x, d.y, 0)).normalized()
        at = p + d * 1.25 + Vector((0, 0, .75))
        rows.append((f, tuple(at), tuple((p - at).to_track_quat("-Z", "Y").to_euler()), (15 if on else 5) * (.55 if a >= Z0 else 1)))
write_curves(KEY, "location", [q[0] for q in rows], np.array([q[1] for q in rows]))
curve(KEY.data, "energy", [(q[0], q[3]) for q in rows], "LINEAR")
KEY.rotation_mode = "XYZ"
prev, eu = None, []
for q in rows:
    e = Vector(q[2])
    if prev is not None:
        e.z = prev + (e.z - prev + math.pi) % math.tau - math.pi
    prev = e.z
    eu.append(tuple(e))
write_curves(KEY, "rotation_euler", [q[0] for q in rows], np.array(eu))

# ---------------------------------------------------------------- what is on screen when

for k, p in enumerate(sets):
    spans = [(c, cuts[i + 1][0] if i + 1 < len(cuts) else END + 1) for i, (c, s) in enumerate(cuts) if s == k]
    a, b = spans[0][0], spans[-1][1]
    for o in [p.empty, *extra[k]]:
        if o.name.startswith("Vein "):
            a2 = burst
        elif o.name.startswith(("Flower ", "Sparks ")):
            a2 = burst
        else:
            a2 = a
        for f, v in ((0, True), (a2, False), (b, True)):
            o.hide_render = v
            o.keyframe_insert("hide_render", frame=f)
kit.fog.keys(mood, bg)
for m in bpy.data.materials:
    if not m.name.startswith(("Beam", "Vein", "Fireflies", "Jugnu", "Way")):
        kit.fog.wrap(m)

# blinks: chosen for the whole film, never on a cut
blink = np.zeros(END + 2)
r = np.random.default_rng(4)
shutters = [c for c, _ in cuts]
f = 20
while f < END - 10:
    if all(not (c - 7 <= f <= c + 9) for c in shutters) and not marks["eyes_shut"] - 8 < f < calm + 30:
        for i, v in enumerate((.55, 1, 1, .7, .35, .1)):
            blink[f + i] = v
    f += int(r.uniform(1.9, 4.6) * FPS)
a = marks["eyes_shut"]
blink[a: calm + 22] = 1
blink[a - 5: a] = np.linspace(.1, .9, 5)
blink[calm + 22: calm + 30] = np.linspace(.9, 0, 8)
face_write(TARA, 1, {f"blink.{s}": blink[1:END + 1] for s in "LR"}, 0)

K.spring_bones(character="Tara", start=1, end=END)

K.comp_effect(effect="bloom", amount=.62, size=.6)
K.comp_effect(effect="vignette", amount=.28)
K.tone_map(transform="AgX", look="Medium High Contrast", exposure=.95, temperature=6500)
S.render.use_motion_blur = False
S.frame_start, S.frame_end = 1, END
print(json.dumps(marks))
print("seconds", round(END / FPS, 1))

if "stage" in sys.argv:  # keep the built scene, to look at frames without building it again
    K.project_save(path=str(OUT / "stage.blend"))
elif "stills" in sys.argv:
    for x in sys.argv[sys.argv.index("stills") + 1:]:
        n, _, plus = x.partition("+")
        fr = (marks[n] if n in marks else int(n)) + int(plus or 0)
        K.render_still(path=str(OUT / f"still_{x}.png"), frame=fr, scale=.5, samples=12)
else:
    import cut

    cut.finish(K, S, OUT, marks, FPS, VO, sys.argv)
