"""Tara and the Heart of the Jungle: a three-minute adventure, shot by shot as SCRIPT.md tells it made only with KinoForge.

    kinoforge voice_pack --action install --pack zonos3               # the voices, once
    kinoforge run examples/heart_of_the_jungle/film.py                # build, cut and render
    kinoforge run examples/heart_of_the_jungle/film.py draft          # half size and rough, to judge timing and sound
    kinoforge run examples/heart_of_the_jungle/film.py draft remix    # new sound on the picture already rendered
    kinoforge run examples/heart_of_the_jungle/film.py rough          # a fast look at the whole film
    kinoforge run examples/heart_of_the_jungle/film.py stills caught+20 900   # just look at some frames
"""

import json
import math
import sys
import wave
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

HERE = Path(globals().get("__file__", "examples/heart_of_the_jungle/film.py")).resolve().parent
sys.path.insert(0, str(HERE))

K = kf  # noqa: F821
K.project_new()

import firefly  # noqa: E402
import jungle as J  # noqa: E402
import lines  # noqa: E402
from jungle import O, build_mesh, creeper, curve, strength  # noqa: E402

from kinoforge.core.figure import Part, ball, tube  # noqa: E402
from kinoforge.core.motion import ArmPose, arm_track, ease, rot, write_curves  # noqa: E402
from kinoforge.core.util import color as rgba  # noqa: E402
from kinoforge.tools.animation import fcurves  # noqa: E402
from kinoforge.tools.performance import Rig, body_shift, do_jump, face_write, overlay, ramp, root_state  # noqa: E402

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
sets = [J.Place(kit, 0, 1, meadow=1.0, keep=[(0, 9, 3), (.7, .6, .6), (-.9, -8.6, 1.1), (-.6, -6, .9), (-1.3, -5.6, 1.5), (-1.2, -7.4, 1.4), (.9, -7.6, 1.0)]),
        J.Place(kit, 1, 2, keep=[(x, y, .55) for x, y in ((-1.5, 1.0), (1.55, -1.4), (-1.55, -3.5), (1.6, -5.6), (-1.6, -7.4), (1.6, .9), (-.8, 2.55), (1.0, -10.2))] + [(1.9, 1.9, 1.0), (0, -12.6, 1.1)]),
        J.Place(kit, 2, 3, keep=[(1.5, -1.6, .9), (.9, -2.2, .9), (-1.0, -2.35, .8)]),
        J.Place(kit, 3, 4, chasm=(1.0, -4.6), path=1.3, keep=[(3.6, 4.6, 1.7), (2, 3, 1.4), (3.4, 1.2, 1.9), (2.0, 1.2, 1.2), (3.6, -5.4, 1.9), (2.0, -5.3, 1.2), (-.4, -6.9, 1.2), (.9, -5.9, 1.0)]),
        J.Place(kit, 4, 5, path=1.7, keep=[(0, -6, 4.2), (0, 5, 2), (-1.7, .6, 1.5), (2.3, 1.5, 1.4), (-1.6, -1.4, 1.2), (-4.7, -2.0, 1.7), (-2.6, -3.4, 1.7)]),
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
snap = [J.Snapper(kit, i, O(1, x, y), a, h, s) for i, (x, y, h, s, a) in enumerate(
    ((-1.45, 1.0, 1.65, 1.0, math.pi / 2), (1.5, -1.4, 1.45, 1.15, -math.pi / 2), (-1.5, -3.5, 1.75, 1.0, math.pi / 2), (1.55, -5.6, 1.6, 1.05, -math.pi / 2),
     (-1.55, -7.4, 1.7, 1.0, math.pi / 2), (1.6, .9, 1.5, 1.0, -math.pi / 2), (-.78, 2.55, 1.25, 1.1, .67), (1.0, -10.2, 1.25, 1.5, -math.pi / 2)))]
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
    ring = build_mesh(f"Stone light {i}", tube([(math.cos(a) * .40, math.sin(a) * .40, -.30) for a in np.linspace(0, math.tau, 40)], .012, n=6), [kit.glow("Stone light", "#6fe6ff", 1.1)], o)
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
bark_ = BVHTree.FromPolygons([v.co[:] for v in tree.data.vertices], [q.vertices[:] for q in tree.data.polygons])
for i in range(17):  # light that will climb the great tree
    a = math.radians(-80 + 160 * i / 16)
    pts = []
    for h in np.concatenate([np.linspace(.05, 2, 14), np.linspace(2.2, 13, 40)]):
        b = a + .16 * math.sin(h * .9 + i * 2) + .06 * math.sin(h * 2.7 + i) + .025 * math.sin(h * 7 + i * 3)
        d = Vector((math.sin(b), math.cos(b), 0))
        hit = bark_.ray_cast(d * 9 + Vector((0, 0, h + .2)), -d)[0]
        R = Vector((hit.x, hit.y)).length + .012 if hit else 2.0
        pts.append((d.x * R, d.y * R, h))
    foot = pts[0]
    root_ = [(foot[0] * t, 5.2 - (5.2 - foot[1]) * t + .15 * math.sin(t * 7 + i) * (1 - t), .06 + .30 * (1 - t) ** 8) for t in np.linspace(0, .97, 14)]
    v = creeper(f"Vein {i}", root_ + pts, .017 + .010 * (i % 3), [(1, 0)], vein_m, tail=.5)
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
bug = firefly.Firefly(kit, firefly.PALM_FEET)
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


def shot(name, k, start, keys, lens, focus=None, fstop=2.8, shake=None, breath=1.0, key=1.0):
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
    keyed.append((int(start), k, keys[0][1], keys[-1][1], focus, key))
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


T = lambda t: int(round(t * FPS)) + 1  # noqa: E731  seconds in the script -> frame
END = 186 * FPS
shut_eyes = []
black = []  # (from, to) seconds of pure dark, laid over the picture in the edit

# ---------------------------------------------------------------- what her arms do

P = ArmPose
POSE = {
    "shut": lambda: P((-.285, .47, -.27), (-.55, .74, .30), (-.80, -.25, .45), "grip"),
    "cup": lambda: P((-.27, .50, -.28), (-.60, .75, .10), (-.15, -.35, 1), "cup"),
    "open": lambda: P((-.25, .56, -.28), (-.42, .90, .05), (-.05, -.25, 1), "flat"),
    "raise": lambda: P((-.25, .66, .10), (-.30, .92, .25), (-.05, -.35, 1), "flat"),
    "low": lambda: P((-.05, .42, -.58), (-.2, .95, -.1), (-.1, -.2, 1), "open"),
    "lay": lambda: P((-.27, .84, -.44), (-.40, .90, -.12), (-.15, -.2, 1), "cup"),
    "laid": lambda: P((-.02, .82, -.42), (-.10, .98, -.12), (-.35, -.1, .9), "open"),
    "wide": lambda: P((.86, .12, .02), (1, .1, .05), (0, .15, -1), "open", (.2, -.6, -.8)),
    "down": lambda: P((.17, .08, -.92), (0, .15, -1), (-1, 0, 0), "relaxed"),
    "near": lambda: P((-.36, .30, -.16), (-.75, .25, .55), (-.2, -1, .1), "cup", (.7, .1, -.7)),
    "rock": lambda: P((-.02, .80, .06), (-.05, .30, 1), (0, 1, .05), "flat"),
    "reach": lambda: P((.02, .88, .10), (0, 1, .10), (0, .1, -1), "open"),
}
# With Jugnu her hands are not mirror images. He sits in the right one, which stays flat under him. The left one
# lies along its back to carry it, or arches over him as a roof. Measured: they touch, and never pass through each other.
BED = dict(index=(4, 12, 9, 6), middle=(9, 15, 10, 1), ring=(14, 18, 12, -2), pinky=(20, 22, 13, -6), thumb=(-2, 14, 14, -8))
UNDER = dict(index=(5, 9, 7, 3), middle=(5, 9, 7, 0), ring=(6, 10, 8, -2), pinky=(8, 12, 9, -5), thumb=(-2, 8, 8, -4))
ROOF = dict(index=(9, 13, 9, 2), middle=(11, 14, 10, 0), ring=(13, 15, 10, -1), pinky=(16, 16, 11, -3), thumb=(0, 10, 10, 0))
UPR, UPL = (0, -.16, 1), (0, -.10, 1)
HOLD = {
    "shut": (lambda: P((-.20, .44, -.31), (-.95, .30, .04), UPR, BED), lambda: P((-.03, .49, -.095), (-.97, -.18, -.04), (-.12, .10, -1), ROOF, (.95, -.1, -.25))),
    "cup": (lambda: P((-.20, .44, -.31), (-.95, .30, .04), UPR, BED), lambda: P((-.10, .45, -.395), (-.95, .22, -.03), UPL, UNDER)),
    "low": (lambda: P((-.20, .46, -.42), (-.90, .40, .04), UPR, BED), lambda: P((-.10, .47, -.510), (-.95, .30, -.03), UPL, UNDER)),
    "open": (lambda: P((-.20, .56, -.24), (-.80, .60, .02), UPR, BED), lambda: P((-.12, .58, -.305), (-.85, .50, -.03), UPL, UNDER)),
    "raise": (lambda: P((-.20, .62, .02), (-.80, .60, .02), UPR, BED), lambda: P((-.12, .64, -.045), (-.85, .50, -.03), UPL, UNDER)),
    "lay": (lambda: P((-.20, .80, -.44), (-.60, .80, -.08), UPR, BED), lambda: P((-.12, .82, -.510), (-.70, .70, -.10), UPL, UNDER)),
}
ASIDE = lambda: P((.34, .58, -.25), (-.90, .40, 0), (-.2, -1, .05), UNDER, (.9, -.2, -.5))  # the way from roof to floor goes round him


def arms(keys, sides="LR", out=6, lead=5):
    """keys: [(seconds, pose)] held to the last key, over whatever the body is doing."""
    fr = [(T(t), n) for t, n in keys]
    for s in sides:
        ks = []
        for i, (f, n) in enumerate(fr):
            if s == "L" and i and (fr[i - 1][1] == "shut") != (n == "shut") and {fr[i - 1][1], n} <= HOLD.keys():
                ks.append(((fr[i - 1][0] + f) / 2, ASIDE()))
            ks.append((f, HOLD[n]["RL".index(s)]() if n in HOLD else POSE[n]()))
        overlay(RIG, fr[0][0], fr[-1][0] + out, arm_track(RIG, s, ks, seed=fr[0][0] % 97), fade_in=lead, fade_out=out)


def palms(t):
    """Where he sits in her palm, measured from her feet's set."""
    S.frame_set(T(t))
    q = TARA.matrix_world @ TARA.pose.bones["hand.R"].matrix @ firefly.SEAT @ Vector((0, 0, .015))
    k = min(range(6), key=lambda k: abs(q.x - O(k)[0]))
    return np.array(q - Vector(O(k)))


def tap(times):
    """Her thumb, on his side: are you there?"""
    fs = [T(t) for t in times]

    def fn(f):
        v = sum(math.exp(-((f - q) / 1.6) ** 2) for q in fs)
        return {"thumb.1.R": rot("x", 7 * v), "thumb.2.R": rot("x", 12 * v), "thumb.3.R": rot("x", 6 * v)}
    overlay(RIG, fs[0] - 8, fs[-1] + 8, fn, 3, 4, additive=True)


def bend(a, b, keys, z=None):
    """keys: [(seconds, spine degrees)]: folds forward (+) or back (-)."""
    fn = ramp([(T(t), v) for t, v in keys])
    overlay(RIG, T(a), T(b), lambda f: {"spine": rot("x", fn(f) * .5), "chest": rot("x", fn(f) * .5)}, 3, 5, additive=True)


def sink(a, b, zs, leans):
    """Bends the knees: zs [(seconds, metres)], leans [(seconds, degrees)], feet planted."""
    z, le = ramp([(T(t), v) for t, v in zs]), ramp([(T(t), v) for t, v in leans])
    body_shift(RIG, T(a), T(b), lambda f: (0, -z(f) * .25, z(f)), le)


def stand(k, x, y, a, b, energy=.5, deg=0):
    place(k, x, y, deg, T(a))
    K.idle(character="Tara", start=T(a), end=T(b) + 4, energy=energy)


def go(k, x0, y0, y1, a, style, speed, x1=None, **tweak):
    place(k, x0, y0, 0, T(a))
    w = K.walk_to(character="Tara", to=list(O(k, x0 if x1 is None else x1, y1)[:2]), start=T(a), style=style, speed=speed, tweak=tweak or None)
    return w["end"]


def cam(name, k, a, b, keys, lens, focus=None, fstop=2.8, key=1.0, zoom=None, **more):
    """keys: [(seconds, position, target)]"""
    shot(name, k, T(a), [(T(t) if i else T(a), p, q) for i, (t, p, q) in enumerate(keys)], lens, focus, fstop, key=key, **more)
    if zoom:
        curve(bpy.data.objects[f"Cam {name}"].data, "lens", [(T(t), v) for t, v in zoom])


# ---- Jugnu's light: a slow base and the blinks he answers with
base, pulses = [], []


def shine(t, v):
    base.append((T(t), v))


def blinks(times, v=2.0, width=.13):
    pulses.extend((T(t), v, width * FPS) for t in times)


spots = []  # where he is when nobody holds him: (from, fn(frame))
sun, lamps = [], {k: [] for k in range(6)}  # daylight, and the fill lights of each set


def day(t, s, k=None, f=None):
    for q, v in ((sun, s), (lamps.get(k, []), f)):
        if q:
            q.append((T(t) - 1, q[-1][1]))
        q.append((T(t), v))


# ================================================================ 1. the lights go out
swarm_m = kit.glow("Swarm", "#ffc861", 14)
dot = build_mesh("Swarm light", ball((0, 0, 0), (.017,) * 3, 8, 6), [swarm_m])
rs = np.random.default_rng(12)


def swarm(k, n, area, on_off, first, last, sizes=(.6, 1.5)):
    """Fireflies that drift. on_off(x, y, z, i) -> [(frame, 0..1)]"""
    out = []
    for i in range(n):
        c = np.array([rs.uniform(*area[0]) * abs(rs.uniform(.25, 1)) ** .6, rs.uniform(*area[1]), rs.uniform(*area[2]) ** 1.0])
        o = bpy.data.objects.new(f"Swarm {k} {i}", dot.data)
        S.collection.objects.link(o)
        o.visible_shadow = False
        a, b, w1, w2 = rs.uniform(0, 6, 2).tolist() + rs.uniform(.5, 1.3, 2).tolist()
        fr = np.arange(first - 2, last + 10, 7)
        t = (fr - first) / FPS
        p = np.stack([O(k)[0] + c[0] + .35 * np.sin(t * w1 + a), c[1] + .3 * np.cos(t * w2 + b), c[2] + .22 * np.sin(t * (w1 + .4) + b)], -1)
        write_curves(o, "location", fr.tolist(), p)
        s = rs.uniform(*sizes)
        curve(o, "scale", [(f, (max(v, 0) * s,) * 3) for f, v in on_off(*c, i)], "LINEAR")
        extra[k].append(o)
        out.append((o, c))
    return out


CY = lambda t: float(np.interp(t, [6.0, 9.2], [-12.5, 2.2]))  # noqa: E731  the lens in shot 2, flying back


def goes_out(x, y, z, i):
    if y < -17.6 and i % 9 == 0:
        t = (3.8, 4.6, 5.2, 5.25)[(i // 9) % 4]
    else:
        t = float(np.interp(y, [-21, -14.5, -8, -7.5], [5.9, 7.0, 8.0, 8.38])) + rs.uniform(-.25, .1) * (y < -7.5)
    f = T(t)
    return [(1, 1), (f - 3, 1), (f - 1, 1.5), (f + 1, 0)]


swarm(0, 460, ((-6, 6), (-23, 1.6), (.25, 5.2)), goes_out, 1, T(9.4))
for i, (x, y) in enumerate(((-1.6, -3), (1.8, -9), (-1.2, -15))):  # the swarm lights the trees it drifts among
    K.light_add(type="POINT", name=f"Swarm glow {i}", location=list(O(0, x, y, 1.6)), energy=90, size=.8, color="#ffb84f")
    o = bpy.data.objects[f"Swarm glow {i}"]
    o.data.use_shadow = False
    e = T((8.4, 7.4, 6.6)[i])
    curve(o.data, "energy", [(1, 90), (e - 14, 90), (e, 0)])
    extra[0].append(o)
mist(1, .040, "#1c3134", "#3f5a63")
mood.append((T(6), .040, "#15272a", "#2c4048"))
mood.append((T(8.5), .06, "#020304", "#030506"))
day(0, 1.1, 0, .5)
sun.append((T(6), .8))
sun.append((T(8.5), .0))
lamps[0] += [(T(6), .4), (T(8.5), .0)]
black += [(0, 1.5), (8.7, 9.2)]
place(0, 0, 1.6, 0, 1)
K.idle(character="Tara", start=1, end=T(33.6), energy=.45)
cam("alive", 0, 0, 6, [(0, (.75, .9, .40), (-.1, -9, 2.9)), (6, (.62, .3, .42), (-.1, -9, 2.7))], 24, key=0)
cam("dark comes", 0, 6, 9.2, [(6, (.05, CY(6), 1.2), (0, CY(6) - 8, 1.35)), (9.2, (.05, CY(9.2) - .9, 1.2), (0, CY(9.2) - 8.9, 1.35))], 28, key=0, shake=[(T(6), .02), (T(9), .03)])
# ---- the last one
HANDS0 = Vector(O(0, 0, 1.36, .655))


def last_one(f):
    t = (f - 1) / FPS
    z = float(np.interp(t, [9.2, 9.95, 10.12, 10.45, 10.95, 11.1, 11.55], [1.30, 1.24, 1.14, 1.20, 1.15, 1.04, 1.03]))
    if t > 11.55:
        z = 1.03 - min(.5 * 9.81 * (t - 11.55) ** 2 * .35, .24)
    if t > 12.4:
        z = float(np.interp(t, [12.4, 12.85], [1.05, HANDS0.z + .03]))
    x = .05 * math.sin(t * 5.1) + .02 * math.sin(t * 13)
    return Vector((HANDS0.x + x * (t < 11.6), HANDS0.y - .02, z))


spots.append((1, lambda f: Vector(O(0, 0, 9, 1.2))))
spots.append((T(9.2), last_one))
stand(0, 0, 4.6, 9.2, 12.5)
place(0, 0, 1.6, 0, T(12.6))
K.idle(character="Tara", start=T(12.6), end=T(33.6), energy=.45)
arms([(12.6, "low"), (12.65, "low"), (12.85, "cup"), (13.5, "cup"), (16.2, "cup"), (17.0, "shut"), (17.4, "shut")], out=3, lead=0)
cam("last one", 0, 9.2, 12.6, [(9.2, (.28, .62, 1.28), (0, 1.34, 1.23)), (10.9, (.26, .60, 1.16), (0, 1.34, 1.13)), (12.6, (.25, .60, 1.02), (0, 1.34, 1.01))], 82, "Jugnu", 2.0, key=.12)
HP = palms(14)
cam("caught", 0, 12.6, 17.4, [(12.6, HP + (.16, -.50, .17), HP + (-.01, 0, .01)), (17.4, HP + (.15, -.48, .17), HP + (-.01, 0, .01))], 58, "Jugnu", 2.4, key=.35, breath=.2)
tap((14.4, 14.7, 15.0))
bend(12.6, 17.4, [(12.6, 0), (12.9, 9), (14.0, 5), (16.6, 6), (17.4, 6)])
shine(0, .5)
shine(9.2, .9)
blinks((9.5, 10.0, 10.5, 11.0), .8)
shine(11.5, .7)
shine(12.0, .25)
shine(13.0, .7)
shine(14.4, .55)
blinks((15.8, 16.1, 16.4), 2.4, .09)
shine(17.0, .3)
face("sad", T(12.6), .6, 1)
# ---- title
cam("title", 0, 17.4, 20.6, [(17.4, (.2, .72, .86), (0, 1.38, .66)), (20.6, (.2, .72, .86), (0, 1.38, .66))], 58, key=0)
black.append((17.4, 20.6))

# ================================================================ 2. the promise
mist(T(20.6), .046, "#15323a", "#6d8f9c")
day(20.6, 2.4, 0, 1.0)
arms([(20.6, "shut"), (33.6, "shut")], out=2, lead=0)
cam("edge", 0, 20.6, 27, [(20.6, (.9, 11.5, 1.9), (0, -2, 3.4)), (27, (.35, 6.2, 1.25), (0, -2, 1.75))], 27)
bend(24.3, 26.9, [(24.3, 0), (24.9, -7), (25.6, 7), (26.9, 2)])
cam("hold on", 0, 27, 33.4, [(27, (.32, .20, 1.10), (0, 1.6, .86)), (33.4, (.22, .40, 1.05), (0, 1.6, .89))], 50, "Tara face", 2.8)
arms([(27, "cup"), (30.4, "cup"), (31.1, "shut"), (33.4, "shut")], out=1, lead=0)
face("sad", T(27), .95, 1)
gaze.append(("Jugnu", T(20.6), T(31.4)))
say("t1", T(27.9), "sad", intensity=.9)
face("determined", T(30.5), .8, 10)
say("t2", T(30.7), "determined", intensity=.8)
gaze.append((list(O(0, .1, -8, 2.2)), T(31.5), T(33.4)))
shine(20.6, .35)
shine(27, .45)
blinks((29.75,), 1.3)
shine(30.4, .40)
shine(31.1, .10)

# ================================================================ 3. the plants that snap
mist(T(33.4), .050, "#12262a", "#4c6a72")
day(33.4, 1.6, 0, .7)
go(0, 0, -1.2, -4.1, 33.4, "sneaky", .60, crouch=.03, lean=-2, human=1.4, lift=.16)
arms([(33.4, "shut"), (38.4, "shut")], out=1, lead=0)
face("determined", T(33.4), .5, 1)
face("afraid", T(36.3), .8, 3)
face("determined", T(37.4), .6, 8)
overlay(RIG, T(36.1), T(37.3), lambda f: {"head": rot("y", -16) @ rot("x", -6)}, 3, 12, additive=True)
cam("in", 0, 33.4, 38.4, [(33.4, (-.80, -5.9, .46), (.05, -1.0, .92)), (38.4, (-.62, -6.5, .52), (0, -3.6, .88))], 30, "Tara face", 4.5)
shine(33.4, .25)
# ---- between two blinks
mist(T(38.4), .075, "#081310", "#0f211b")
day(38.4, .16, 1, .10)
go(1, 0, 4.5, 2.45, 38.4, "sneaky", .42, lift=.30)
arms([(38.4, "cup"), (43.4, "cup")], out=1, lead=0)
CAM9 = lambda t: 4.5 - .42 * (t - 38.4) + 1.55  # noqa: E731
cam("between blinks", 1, 38.4, 43.4, [(38.4, (.38, CAM9(38.4), 1.12), (0, 1.2, .95)), (43.4, (.32, CAM9(43.4) + .1, 1.12), (0, .2, 1.0))], 34, key=.10)
shine(38.4, .12)
blinks((39.0, 41.4), 9, .17)
bpy.data.objects["Rim 1"].data.use_shadow = False
flash = [(T(38.3), .10)] + [q for t in (39.0, 41.4) for q in ((T(t) - 5, .10), (T(t), .85), (T(t) + 3, .75), (T(t) + 9, .10))]
lamps[1] += flash
# ---- the drop
stand(1, 0, 1.6, 43.4, 52.8)
arms([(43.4, "cup"), (45.9, "cup"), (46.35, "shut"), (52.9, "shut")], out=1, lead=0)
face("afraid", T(43.4), .45, 1)
face("surprised", T(45.2), .7, 4)
cam("drop", 1, 43.4, 47.6, [(43.4, (.30, .42, 1.02), (.0, 1.62, .90)), (47.6, (.28, .46, 1.02), (.0, 1.62, .91))], 52, "Tara face", 2.8, key=.30)
gaze.append((list(O(1, .14, 1.5, .80)), T(44.5), T(45.3)))
gaze.append((list(O(1, .62, .55, 1.0)), T(45.4), T(47.6)))
S.frame_set(T(44.2))
sh = TARA.matrix_world @ TARA.pose.bones["upper_arm.L"].head
goo = build_mesh("Syrup", ball((0, 0, 0), (.011, .011, .015), 16, 12), [kit.mat("Syrup", "#c9d86a", .08, coat=1, subsurface=.4)])
curve(goo, "location", [(1, O(1, 0, 0, -5)), (T(43.75), O(1, 0, 0, -5))] + [(T(43.76 + .24 * q), (sh.x, sh.y, sh.z + .035 + .9 * (1 - q ** 2))) for q in np.linspace(0, 1, 6)] +
      [(T(46.8), (sh.x + .012, sh.y - .02, sh.z + .01)), (T(47.5), (sh.x + .012, sh.y - .02, sh.z))], "LINEAR")
curve(goo, "scale", [(1, (1, 1, 1.8)), (T(43.98), (1, 1, 1.8)), (T(44.05), (1.7, 1.7, .5)), (T(44.3), (1.4, 1.4, .8))])
extra[1].append(goo)
shine(43.4, .35)
blinks((43.8,), 1.2)
shine(46.1, .35)
shine(46.4, .0)
lamps[1] += [(T(43.4), .22), (T(46.3), .22), (T(46.6), .10)]
# ---- shh
cam("shh", 1, 47.6, 50.8, [(47.6, (.09, .70, .97), (.0, 1.6, .965)), (50.8, (.09, .74, .97), (.0, 1.6, .965))], 78, "Tara face", 11, key=.24, breath=.15)
face("afraid", T(47.6), 1.0, 1)
gaze.append((list(O(1, .22, .5, 1.0)), T(47.7), T(50.8)))
say("t3", T(48.4), "afraid", strength=.5)
# ---- snap
mist(T(50.8), .060, "#10231a", "#2f5a40")
day(50.8, 1.3, 1, .85)
cam("snap", 1, 50.8, 52.8, [(50.8, (2.15, 2.75, 1.20), (.15, 1.45, 1.02)), (51.5, (2.05, 2.66, 1.18), (.2, 1.45, 1.0)), (52.8, (1.98, 2.62, 1.18), (.15, 1.40, .95))], 28, key=.9, shake=[(T(51.45), 0), (T(51.5), .06), (T(52), 0)])
sink(50.9, 52.9, [(50.9, -.006), (51.2, -.01), (51.42, -.20), (52.3, -.19), (52.8, -.08)], [(50.9, 0), (51.42, 46), (52.3, 40), (52.8, 20)])
arms([(50.9, "shut"), (52.9, "shut")], out=1, lead=0)
face("surprised", T(51.3), 1.2, 2)
shine(50.8, .10)
# ---- run
RUN = lambda t: 1.6 - 2.25 * max(0, t - 52.95)  # noqa: E731
go(1, 0, 1.6, -11.2, 52.8, "run", 2.25, lean=17, human=1.5)
arms([(52.8, "shut"), (58.3, "shut")], out=1, lead=0)
face("afraid", T(52.8), 1.1, 1)
overlay(RIG, T(55.0), T(55.9), lambda f: {"head": rot("y", 48), "neck": rot("y", 22), "chest": rot("y", 14)}, 5, 6, additive=True)
overlay(RIG, T(55.3), T(56.0), lambda f: {"spine": rot("x", 20), "chest": rot("x", 14), "head": rot("x", -6)}, 3, 6, additive=True)
sink(57.35, 58.25, [(57.35, -.02), (57.6, -.21), (58.2, -.23)], [(57.35, 10), (57.6, -18), (58.2, -12)])
cam("run", 1, 52.8, 58.2, [(52.8, (.25, -1.7, .62), (0, 1.5, .92)), (54.4, (.22, RUN(54.4) - 3.0, .60), (0, RUN(54.4), .90)), (56.4, (.12, RUN(56.4) - 2.9, .58), (0, RUN(56.4), .88)), (58.2, (-.32, -13.4, .50), (0, -10.6, .72))], 25, "Tara face", 6, key=.8, shake=[(T(52.8), .012), (T(58.2), .018)])
shine(52.8, .25)
# ---- the scarf
place(1, -.05, -11.7, 0, T(58.2))
K.idle(character="Tara", start=T(58.2), end=T(62.2), energy=.5)
sink(58.2, 62.1, [(58.2, -.22), (58.4, -.20), (58.6, -.16), (59.9, -.17), (60.1, -.23), (60.6, -.12), (62, -.05)], [(58.2, 20), (58.45, -14), (59.8, -10), (60.1, 44), (60.7, 38), (62, 10)])
arms([(58.2, "shut"), (62.2, "shut")], out=1, lead=0)
r0 = root_state(RIG, T(58.2))[0]
write_curves(TARA, "location", [T(58.2), T(58.36), T(58.5), T(59.9), T(60.2), T(60.6), T(61.2), T(62)], np.array([[r0[0] + dx, r0[1] + dy, r0[2]] for dx, dy in ((0, .5), (0, .02), (0, .14), (0, .12), (-.05, -.18), (-.25, -.38), (-.95, -.75), (-1.9, -1.2))]))
cam("scarf", 1, 58.2, 62, [(58.2, (.34, -13.05, .42), (0, -11.6, .66)), (62, (.36, -13.0, .42), (.02, -11.5, .66))], 40, "Tara face", 3.2, key=.8, shake=[(T(58.38), 0), (T(58.42), .04), (T(58.8), 0)])
face("surprised", T(58.42), .9, 2)
face("determined", T(59.6), 1.1, 6)
gaze.append(("Snapper 7 head", T(58.6), T(59.15)))
gaze.append(("Jugnu", T(59.2), T(59.7)))
wool_m = bpy.data.materials.get("Tara accent") or kit.mat("Wool", "#8a1f30", .95)
wool = build_mesh("Wool", Part.join([tube([(q * .02, 0, 0), (q * .02 + .01 * math.sin(q * 3), -.05, -.03), (q * .024, -.07 - .01 * abs(q), -.10 - .012 * (q % 3))], .0055, n=6) for q in range(-3, 4)]), [wool_m], snap[7].head)
wool.location = (0, -.98 * snap[7].size, -.02)
curve(wool, "scale", [(1, (0, 0, 0)), (T(60.02), (0, 0, 0)), (T(60.06), (1.3, 1.3, 1.3))], "LINEAR")
extra[1].append(wool)

# ---- the heads: asleep, then closer every time he blinks


def her(t, up=1.0):
    return tuple(head(T(t), 0, 0, up))


def lean(p, f, wind):
    z = p.root.rotation_euler.z
    curve(p.root, "rotation_euler", [(1, (0, 0, z)), (f - wind - 6, (0, 0, z)), (f - wind + 2, (math.radians(-9), 0, z)), (f, (math.radians(21), 0, z)), (f + 9, (math.radians(17), 0, z)), (f + 24, (0, 0, z))])


bites = {0: 53.6, 1: 54.5, 2: 55.4, 3: 56.3, 7: 57.75, 6: 51.5}
for i, p in enumerate(snap):
    x, y = p.root.location.x, p.root.location.y
    away = (x * 2 - O(1)[0], y - 3, .2)
    if i == 6:
        up_ = p.root.location.z
        curve(p.root, "location", [(1, (x, y, 1.35)), (T(43.5), (x, y, 1.35)), (T(46.6), (x, y, .10)), (T(53), (x, y, .10))])
        p.aim([(T(43.4), her(43.5), 34), (T(47), her(47), 14), (T(51.05), her(51), -26), (T(51.5), O(1, 0, 1.45, 1.0), 16), (T(52), O(1, 0, 1.4, 1.0), 10), (T(54), O(1, 0, -3), 0)])
        p.bite([(T(43.4), 3), (T(46.4), 5), (T(49.9), 6), (T(50.7), 26), (T(51.25), 46), (T(51.5), 2), (T(52.1), 2), (T(52.6), 24)])
        lean(p, T(51.5), 8)
        for o in p.parts:
            o["late"] = T(43.4)
        continue
    aim = [(T(38.4), away, 38), (T(39.4), away, 38), (T(41.1), her(41.2), 12), (T(43.4), her(43.4), 10), (T(51.9), her(51.9), 18)]
    if i in bites:
        n = bites[i]
        aim += [(T(max(52.3, n - .6)), her(max(52.3, n - .1)), 20), (T(n - .22), her(n - .05), 26), (T(n), tuple(Vector(her(n)) + Vector((0, .42 if i != 7 else .1, .05 if i != 7 else .32))), -8), (T(n + .9), O(1, 0, -13), 8)]
        p.bite([(T(38.4), 2), (T(41.1), 3), (T(43.4), 8), (T(52.0), 16), (T(n - .32), 26), (T(n - .15), 44), (T(n), 2), (T(n + .35), 2), (T(n + .8), 28)] if i != 7 else
               [(T(52), 4), (T(56.6), 8), (T(57.2), 48), (T(57.6), 48), (T(57.75), 6), (T(58.2), 26), (T(58.4), 2), (T(60.2), 2), (T(60.9), 9), (T(61.2), 3), (T(61.6), 8), (T(62), 3)])
        if i == 7:
            aim = [(T(38.4), away, 30), (T(56.4), her(56.8), 6), (T(57.4), her(57.5), 4), (T(57.8), her(57.9), -2), (T(58.4), O(1, 0, -11.9, .8), 26), (T(62), O(1, 0, -12.0, .7), 24)]
        lean(p, T(n), 6)
    else:
        p.bite([(T(38.4), 2), (T(43.4), 9), (T(52), 18), (T(53), 34), (T(56), 20)])
    p.aim(aim)

# ================================================================ 4. the vines
mist(T(62), .056, "#122b2a", "#3f7f6a")
day(62, 2.0, 2, .8)
go(2, 0, .95, -.60, 62, "tired", .52, lean=18, human=1.4)
K.idle(character="Tara", start=T(65.4), end=T(95.6), energy=.5)
arms([(62, "shut"), (64.0, "shut"), (64.5, "cup"), (65.9, "cup"), (66.6, "shut"), (71.0, "shut")], out=1, lead=0)
bend(62.2, 67.0, [(62.2, 0), (64.0, 22), (65.0, 24), (65.6, 13), (67, 10)])
face("sad", T(62), .7, 1)
face("happy", T(65.2), .5, 8)
gaze.append(("Jugnu", T(63.6), T(66.6)))
cam("breath", 2, 62, 66.6, [(62, (-.34, -2.9, .82), (0, .3, .78)), (66.6, (-.26, -2.35, .80), (0, -.55, .70))], 40, "Tara face", 4)
shine(62, .16)
shine(64.4, .22)
blinks((65.0,), 1.3)
shine(66.4, .12)
creeper_m = J.plant_material("Plant vine").copy()
creeper_m.name = "Creeper skin"
cb = next(x for x in creeper_m.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
cb.inputs["Emission Color"].default_value = rgba("#b8ff7a")
curve(*strength(creeper_m), [(1, 0)] + [q for t in (89.8, 90.1, 90.4) for q in ((T(t) - 3, 0), (T(t), .08), (T(t) + 4, .01))] + [(T(91.2), .05), (T(94), 0)])
vine_m = [creeper_m, J.plant_material("Plant leaf")]
# frame -> how far each has come; each jump answers one of her pulls 0.4 s later
GROW = [
    [(0, 0), (64.6, 0), (65.8, .10), (67.0, .27), (68.0, .44), (68.6, .45), (70.0, .55), (70.6, .565), (71.8, .60), (72.4, .72), (73.4, .74), (74.0, .86), (75.0, .87), (75.5, 1)],
    [(0, 0), (68.8, 0), (70.0, .20), (70.9, .45), (71.8, .50), (72.5, .60), (73.4, .62), (74.2, .85), (75.0, .86), (75.6, 1)],
    [(0, 0), (71.0, 0), (72.0, .30), (72.8, .50), (73.4, .55), (74.3, .72), (75.0, .74), (75.8, 1)],
    [(0, 0), (72.4, 0), (73.4, .30), (75.0, .60), (76.2, .75), (77.0, .90), (78.6, 1)],
]
GONE = [94.4, 93.8, 93.2, 95.0]


def outline(t):
    """How far her clothes and arms reach, by height and direction, at one moment."""
    S.frame_set(T(t))
    dg, at, pts = bpy.context.evaluated_depsgraph_get(), np.array(TARA.matrix_world.translation), []
    for o in S.objects:
        if o.type == "MESH" and o.name.startswith("Tara ") and not any(w in o.name for w in ("hair", "eye", "face", "lash", "brow", "scarf")):
            e = o.evaluated_get(dg)
            v = np.empty(len(e.data.vertices) * 3)
            e.data.vertices.foreach_get("co", v)
            M = np.array(e.matrix_world)
            pts.append(v.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3] - at)
    v = np.concatenate(pts)
    g = np.full((40, 48), .05)
    a, b = np.floor(v[:, 2] / .02).astype(int), np.floor(np.arctan2(v[:, 1], v[:, 0]) % math.tau / math.tau * 48).astype(int) % 48
    ok = (a >= 0) & (a < 40)
    np.maximum.at(g, (a[ok], b[ok]), np.hypot(v[ok, 0], v[ok, 1]))
    g = np.max([np.roll(np.roll(g, p, 1), q, 0) for p in (-2, -1, 0, 1, 2) for q in (-1, 0, 1)], 0)
    return np.mean([np.roll(g, p, 1) for p in (-2, -1, 0, 1, 2)], 0)


BODY = outline(76)
vines = []
for i in range(4):
    a0 = [3.55, .4, 2.4, 5.3][i]
    sg = 1 if i % 2 else -1
    far = np.array([math.cos(a0), math.sin(a0)]) * 2.3
    near, thick = np.array([math.cos(a0), math.sin(a0)]) * .15, (.019, .016, .016, .010)[i]
    pts = []
    for t in np.linspace(0, 1, 30):  # over the ground
        p = far * (1 - t) + near * t
        pts.append((p[0] + .10 * math.sin(t * 9 + i) * (1 - t), p[1] + .10 * math.cos(t * 8 + i) * (1 - t), .03 + .02 * math.sin(t * 14)))
    top, last_r = (.50, .58, .70, .68)[i], None
    for t in np.linspace(.01, 1, 130):  # round and round her, pressed to the cloth
        z = .03 + (top - .03) * t
        b = a0 + sg * t * math.tau * (2.0 + .25 * i)
        r_ = max(.075, BODY[min(int(z / .02), 39), int(b % math.tau / math.tau * 48) % 48]) + thick * .9
        last_r = r_ if last_r is None else last_r + (r_ - last_r) * .45
        pts.append((math.cos(b) * last_r, math.sin(b) * last_r, z))
    seg = np.linalg.norm(np.diff(np.array(pts), axis=0), axis=1)
    shoe = seg[:30].sum() / seg.sum()  # GROW counts .45 as the moment it touches her
    fit = lambda g, shoe=shoe: g / .45 * shoe if g < .45 else shoe + (g - .45) / .55 * (1 - shoe)  # noqa: E731
    v = J.vine(f"Creeper {i}", pts, thick, vine_m, leaves=(34, 28, 28, 20)[i], cords=3, tail=.45, thorns=20, seed=i, leaf=.10)
    J.N.grow(v, [(max(1, T(t)), fit(g)) for t, g in GROW[i]] + [(T(91.0) + i, 1), (T(GONE[i] - 1.4), .62), (T(GONE[i]), 0)])
    v.location = O(2, 0, -.6)
    vines.append(v)
    extra[2].append(v)
cam("first vine", 2, 66.6, 71, [(66.6, (.85, -1.95, .22), (.05, -.6, .10)), (71, (.70, -1.85, .20), (-.05, -.6, .13))], 46)
# ---- the more she pulls: one pull with the foot, one with the hips, one with the shoulders


def pull(t0, amp, bones):
    f0 = T(t0)

    def fn(f):
        t = (f - f0) / FPS
        w = math.sin(min(t / .35, 1) * math.pi / 2) * math.exp(-max(0, t - .45) * 5)
        jerk = -.5 * math.exp(-((t - .5) / .10) ** 2)  # yanked back when the vine answers
        out = {}
        for b, ax, k in bones:
            q = rot(ax, amp * k * (w + jerk))
            out[b] = out[b] @ q if b in out else q
        return out
    overlay(RIG, f0, f0 + 26, fn, 2, 6, additive=True)


pull(71.4, 14, (("spine", "y", 1), ("chest", "y", .6), ("head", "x", 1.2), ("spine", "x", 0)))
pull(73.0, 20, (("spine", "y", -1), ("chest", "y", -1), ("head", "y", .7)))
pull(74.6, 26, (("chest", "y", 1), ("spine", "x", .5), ("head", "x", -.8)))
pull(75.9, 16, (("chest", "y", -1), ("head", "y", .6)))
pull(77.2, 18, (("spine", "x", .8), ("chest", "y", 1), ("head", "x", -.7)))
pull(78.4, 24, (("spine", "x", -.7), ("chest", "x", -.6), ("head", "x", -.9)))
arms([(71.0, "shut"), (85.0, "shut")], out=1, lead=0)
face("surprised", T(70.7), .9, 4)
face("afraid", T(72.6), 1.1, 10)
cam("pulls", 2, 71, 77, [(71, (-1.05, -2.35, .88), (0, -.6, .55)), (74, (-.20, -2.62, .86), (0, -.6, .58)), (77, (.75, -2.40, .84), (0, -.6, .62))], 38, "Tara face", 5, shake=[(T(71), .004), (T(77), .010)])
cam("let me go", 2, 77, 81, [(77, (.32, -1.78, 1.28), (0, -.6, .84)), (81, (.24, -1.66, 1.22), (0, -.6, .86))], 50, "Tara face", 3.2, shake=[(T(77), .010), (T(79.8), .008), (T(80.1), 0)])
say("t4", T(77.0), "afraid", intensity=1.25, strength=1.0)
shut_eyes.append((78.5, 79.95))
face("surprised", T(80.3), .6, 5)
gaze.append(("Jugnu", T(80.0), T(82.4)))
shine(77.2, .18)
shine(79.6, .03)
# ---- she stops
cam("she stops", 2, 81, 87.4, [(81, (.34, -1.70, .98), (0, -.6, .84)), (87.4, (.26, -1.60, .95), (0, -.6, .82))], 50, "Tara face", 3.0, key=.9)
face("sad", T(81.2), .7, 8)
K.body_action(character="Tara", action="sigh", start=T(81.5))
say("t5", T(83.6), "sad", intensity=.7)
face("tender", T(85.9), .8, 12)
gaze.append((list(O(2, .1, -.85, .66)), T(82.5), T(83.6)))
gaze.append(("Jugnu", T(84.8), T(87.4)))
arms([(84.6, "shut"), (85.0, "shut"), (86.3, "cup"), (95.4, "cup")], out=1, lead=0)
shine(84.9, .05)
shine(86.4, .75)
shine(92, .55)
# ---- three taps
hp = Vector(palms(88))
cam("three taps", 2, 87.4, 92, [(87.4, (hp.x + .20, hp.y - .56, hp.z + .20), (hp.x, hp.y, hp.z - .03)), (92, (hp.x + .17, hp.y - .54, hp.z + .19), (hp.x, hp.y + .02, hp.z - .04))], 58, "Jugnu", 2.4, key=.7, breath=.3)
tap((87.8, 88.1, 88.4))
cam("unwound", 2, 92, 95.4, [(92, (-.35, -2.2, .92), (0, -.6, .70)), (95.4, (-.55, -2.9, .92), (0, -.6, .66))], 35, "Tara face", 5)
face("wonder", T(92), .8, 1)
face("happy", T(94.2), .7, 10)
gaze.append((list(O(2, .5, -1.5, .1)), T(92.1), T(94.0)))
gaze.append(("Jugnu", T(94.2), T(95.4)))

# ================================================================ 5. the chasm
mist(T(95.4), .042, "#1d5f70", "#5f9aa8")
day(95.4, 2.2, 3, 1.0)
go(3, .05, 2.75, 1.50, 95.4, "natural", .85)
K.idle(character="Tara", start=T(97.2), end=T(110), energy=.6)
arms([(95.4, "cup"), (96.7, "cup"), (97.0, "shut"), (104.7, "shut")], "R", out=1, lead=0)
arms([(96.6, "down"), (97.0, "shut"), (104.7, "shut")], "L", out=1, lead=4)
bend(96.5, 98.4, [(96.5, 0), (96.9, 16), (97.3, -16), (98.4, 0)])
face("happy", T(95.4), .5, 1)
face("surprised", T(96.9), 1.0, 3)
cam("gap", 3, 95.4, 99.8, [(95.4, (3.4, 4.9, 2.7), (.1, 1.0, .2)), (97.2, (3.4, 4.7, 2.9), (0, .4, .0)), (99.8, (3.2, 4.0, 3.2), (-.3, -2.2, -1.1))], 27)
peb = build_mesh("Pebble falls", J.boulder(np.random.default_rng(4), .035, 16, 10), [kit.rock])
curve(peb, "location", [(1, O(3, .16, 1.12, .02)), (T(99.4), O(3, .16, 1.12, .02)), (T(99.7), O(3, .17, .88, .02))] + [(T(99.7 + t), O(3, .18, .80, .02 - 4.9 * t * t)) for t in np.linspace(.05, 1.5, 8)], "LINEAR")
extra[3].append(peb)
cam("look down", 3, 99.8, 104.6, [(99.8, (.44, .42, .66), (.04, 1.5, .90)), (104.6, (.36, .52, .74), (.04, 1.5, .92))], 45, "Tara face", 2.8)
place(3, .05, 1.5, 0, T(99.8))
face("afraid", T(99.8), .8, 1)
gaze.append((list(O(3, .4, .4, .1)), T(99.8), T(101.5)))
say("t6", T(101.8), "afraid", intensity=.8)
gaze.append((list(O(3, 0, -6, 1.1)), T(101.6), T(103.1)))
gaze.append((list(O(3, .05, .2, -2.5)), T(103.15), T(104.1)))
face("surprised", T(103.5), .9, 4)
shut_eyes.append((104.15, 104.6))
shine(95.4, .40)
shine(97.0, .14)
# ---- arms: he rides on her shoulder now
hops = [(.05, 1.12), *STONES, (.0, -5.05)]
place(3, .05, 1.16, 0, T(104.6))
cam("arms", 3, 104.6, 109, [(104.6, (1.75, -.35, .98), (.02, 1.05, .74)), (109, (1.62, -.42, .96), (.02, 1.05, .76))], 38, "Tara face", 4.5)
arms([(104.6, "shut"), (105.9, "shut"), (106.6, "cup"), (107.3, "near"), (107.9, "near"), (108.6, "wide"), (109.3, "wide")], out=5, lead=0)
bend(104.6, 106.2, [(104.6, 0), (105.0, 13), (105.35, -9), (106.2, 0)])
face("afraid", T(104.7), .6, 2)
face("determined", T(107.8), .9, 14)
gaze.append((list(O(3, .05, 0, 0)), T(104.7), T(105.9)))
gaze.append(("Jugnu", T(106.0), T(107.7)))
gaze.append((list(O(3, 0, -4, .5)), T(107.8), T(109)))
# ---- four stones
leg = RIG.length("thigh.L") + RIG.length("shin.L")
air = lambda h: 2 * math.sqrt(2 * h * leg / .8 / 9.81)  # noqa: E731
lands, high = [109.9, 111.3, 112.6, 113.9, 115.5], [.24, .30, .34, .34, .50]
for i in range(5):
    a, b, up_ = hops[i], hops[i + 1], air(high[i])
    f = T(lands[i] - up_ - .47)
    do_jump(RIG, f, high[i])
    write_curves(TARA, "location", [f, f + .47 * FPS, f + (.47 + up_) * FPS, f + (.47 + up_) * FPS + 12], np.array([O(3, *a), O(3, *a), O(3, *b), O(3, *b)]))
for i, o in enumerate(stones):
    x, y, z = o.location
    on = T(lands[i])
    s = (-1) ** i
    bob = [(f, z + .025 * math.sin(f * .055 + i * 1.7)) for f in range(T(95), on, 9)]
    pts = [(1, z)] + bob + [(on, z), (on + 3, z - .085), (on + 9, z - .05), (on + 16, z - .06)]
    turn_ = [(1, (0, 0, i)), (on - 1, (0, 0, i)), (on + 3, (.05 * s, .04, i)), (on + 12, (0, 0, i))]
    if i == 0:
        turn_ = [(1, (0, 0, i)), (T(105.0), (0, 0, i)), (T(105.2), (.12, .05, i)), (T(105.9), (0, 0, i))] + turn_[1:]
    if i == 3:
        go_ = T(114.5)
        pts += [(go_, z - .06)] + [(go_ + t * FPS, z - .06 - 4.9 * t * t) for t in np.linspace(.1, 1.5, 9)]
        turn_ += [(go_, (.02, .02, i)), (go_ + 36, (1.4, .9, i + .5))]
    curve(o, "location", [(f, (x, y, v)) for f, v in pts], "LINEAR")
    curve(o, "rotation_euler", turn_, "LINEAR")
track = [(109, (4.2, 1.2, .95), (.1, .8, .55))] + [(t, (4.2 - .08 * i, hops[i + 1][1] + .35, .92), (.05, hops[i + 1][1] + .10, .48)) for i, t in enumerate(lands[:4])] + [(115.0, (3.9, -3.6, .92), (.05, -3.9, .60))]
cam("four stones", 3, 109, 115, track, 30, shake=[(T(109), 0), (T(113.9), .006), (T(114.4), .02), (T(115), .01)])
face("happy", T(112.7), .5, 6)
face("surprised", T(114.4), 1.1, 3)
# ---- the edge: hands first, then knees
cam("far edge", 3, 115, 120, [(115, (.55, -8.1, 1.12), (.02, -4.6, 1.06)), (115.45, (.50, -7.2, 1.08), (.02, -5.1, .97)), (115.9, (.46, -6.72, .98), (.02, -5.2, .74)), (117.5, (.45, -6.68, .97), (.02, -5.2, .75)), (120, (.42, -6.6, 1.02), (.02, -5.1, .87))], 54, "Tara face", 4, shake=[(T(115.45), 0), (T(115.5), .05), (T(115.9), 0)])
K.idle(character="Tara", start=T(115.7), end=T(120.2), energy=.8)
write_curves(TARA, "location", [T(115.55), T(120.2)], np.array([O(3, 0, -5.05)] * 2))
sink(115.5, 120.1, [(115.5, -.06), (115.8, -.13), (117.4, -.12), (118.6, -.09), (120, -.05)], [(115.5, 26), (115.8, 50), (117.0, 44), (118.0, 24), (120, 12)])
arms([(114.9, "reach"), (115.7, "reach"), (116.9, "reach"), (117.7, "near"), (120.1, "near")], out=1, lead=5)
face("afraid", T(115.6), 1.0, 3)
face("sad", T(117.8), .9, 6)
face("happy", T(119.3), 1.1, 6)
gaze.append((list(O(3, .34, -5.80, .62)), T(117.7), T(120)))  # towards him, but not so far down that the scarf hides her mouth
shine(104.6, .25)
shine(106.5, .40)
shine(115.3, .22)
shine(115.6, 0)
shine(118.9, 0)
blinks((119.2,), 1.6, .2)
shine(119.8, .10)

# ================================================================ 6. the guardian
mist(T(120), .036, "#262722", "#65736b")
day(120, 1.9, 4, .9)
go(4, 0, -1.7, -4.05, 120, "tired", .80, human=1.8, width=1.1, sway=2.0)
K.idle(character="Tara", start=T(123.2), end=T(124.6), energy=.4)
arms([(120, "near"), (124.6, "near")], "L", out=1, lead=0)
arms([(121.9, "down"), (122.4, "rock"), (123.5, "rock"), (124.0, "raise"), (124.5, "raise")], "R", out=1, lead=4)
bend(122.2, 124.4, [(122.2, 0), (122.6, 12), (123.4, 10), (124.4, -10)])
gaze.append((list(O(4, 0, -6, 2.2)), T(124.0), T(124.4)))
face("sad", T(120), .5, 1)
cam("hill", 4, 120, 124.4, [(120, (.75, 1.6, .98), (0, -3.6, .95)), (124.4, (.62, -1.7, .95), (0, -5.2, 1.05))], 25, key=1.3)
SLEEP = -3.25
rise = [(1, SLEEP)] + [(T(t), SLEEP + .035 * math.sin((t - 122.9) * 2.6)) for t in np.arange(122.9, 125.9, .25)] + [(T(126 + 2.6 * q), SLEEP * (1 - ease(q)) + .05 * math.sin(q * 60)) for q in np.linspace(.03, 1, 36)] + [(T(128.65), 0)]
curve(G["root"], "location", [(f_, O(4, 0, GY, v)) for f_, v in rise], "LINEAR")
stand(4, 0, -1.9, 124.4, 148.6)
arms([(124.4, "near"), (136.0, "near")], "L", out=1, lead=0)
arms([(124.4, "raise"), (125.4, "raise"), (126.4, "near"), (136.0, "near")], "R", out=1, lead=0)
face("surprised", T(124.6), 1.0, 1)
face("afraid", T(127.5), 1.0, 12)
bend(125.4, 131.4, [(125.4, 0), (126.4, -15), (129, -12), (131.4, -5)])
gaze.append(("Guardian eye 1", T(124.5), T(135.6)))
cam("it wakes", 4, 124.4, 130, [(124.4, (.75, .35, .58), (0, -5.6, 1.5)), (126.2, (.78, .6, .58), (0, -6, 1.9)), (130, (.85, 1.5, .55), (0, -6.4, 3.2))], 25, key=.9, shake=[(T(125.9), 0), (T(126.3), .06), (T(128.4), .07), (T(128.8), .0)])
cam("takers", 4, 130, 135.6, [(130, (1.35, -.95, .98), (.1, GY, 3.75)), (135.6, (1.25, -1.05, 1.0), (.1, GY, 3.45))], 25, key=.8, shake=[(T(130.6), .008), (T(134.2), .004), (T(134.6), 0)])
g1, g2 = T(130.6), T(143.0)
marks["g1"], marks["g2"] = g1, g2
nod = [(1, 0), (T(130.2), 0), (T(131.4), -5), (T(142.4), -4), (T(144.0), -8), (T(146.4), -8), (T(147.4), -4)]
curve(G["root"], "rotation_euler", [(f_, (math.radians(v), 0, 0)) for f_, v in nod])
# ---- open hands
K.light_add(type="AREA", name="Amber", location=list(O(4, .9, -4.2, 1.9)), look_at=list(O(4, 0, -1.9, .9)), energy=26, size=1.2, color="#ff9a3a")
extra[4].append(bpy.data.objects["Amber"])
curve(bpy.data.objects["Amber"].data, "energy", [(1, 0), (T(135.5), 0)] + [(T(t), 24 + 12 * math.sin((t - 135) * 2.2)) for t in np.arange(135.6, 148.4, .4)])
arms([(135.6, "near"), (136.2, "near"), (136.6, "cup"), (137.1, "cup"), (138.0, "open"), (138.7, "raise"), (148.5, "raise")], out=1, lead=0)
overlay(RIG, T(138.4), T(142.0), lambda f: {f"upper_arm.{s}": rot("x", .7 * math.sin(f * 1.9 + (s == "L"))) for s in "LR"}, 10, 6, additive=True)
face("afraid", T(135.6), .7, 1)
face("determined", T(136.8), .6, 8)
say("t7", T(137.4), "sad", intensity=1.0)
face("sad", T(141.3), .9, 8)
gaze.append(("Jugnu", T(136.3), T(137.4)))
gaze.append(("Guardian eye 1", T(137.5), T(140.2)))
gaze.append(("Jugnu", T(140.3), T(142)))
cam("open hands", 4, 135.6, 142, [(135.6, (.46, -3.42, 1.08), (0, -1.95, .86)), (142, (.36, -3.24, 1.06), (0, -1.95, .88))], 45, "Tara face", 3.2)
# ---- three knocks
S.frame_set(T(139))
cam("three knocks", 4, 142, 148.4, [(142, (-5.0, -2.2, 1.25), (0, -4.3, 1.95)), (148.4, (-4.5, -1.7, 1.2), (0, -4.6, 1.7))], 28, shake=[(T(146.15), 0)] + [q for t in (146.2, 146.6, 147.0) for q in ((T(t), .05), (T(t) + 5, .0))] + [(T(147.4), .02), (T(148.4), .02)])
fg = Part.join([J.boulder(np.random.default_rng(60 + i), s, 40, 26, 1.5) for i, s in enumerate((.34, .30, .26))])
n_ = len(fg.v) // 3
for i, (dy, dz) in enumerate(((0, .32), (-.22, .95), (-.75, 1.45))):
    fg.v[i * n_:(i + 1) * n_] += (0, dy, dz)
finger = build_mesh("Guardian finger", fg, [kit.rock])
curve(finger, "location", [(1, O(4, -1.55, -3.9, -3)), (T(144.6), O(4, -1.55, -3.9, -3)), (T(145.7), O(4, -1.55, -3.9, .55))] + [q for t in (146.2, 146.6, 147.0) for q in ((T(t) - 4, O(4, -1.55, -3.9, .50)), (T(t), O(4, -1.55, -3.9, .02)), (T(t) + 2, O(4, -1.55, -3.9, .05)))] + [(T(148.4), O(4, -1.55, -3.9, -.05))], "LINEAR")
extra[4].append(finger)
face("wonder", T(146.3), .9, 5)
gaze.append(("Guardian eye 1", T(142), T(146.1)))
gaze.append(("Guardian finger", T(146.2), T(148.4)))


def loud(key, at):
    """How open a stone mouth is while it speaks."""
    with wave.open(VO[key][0]) as w_:
        x = np.frombuffer(w_.readframes(w_.getnframes()), "<i2").astype(float).reshape(-1, w_.getnchannels()).mean(1)
        n = w_.getframerate() // FPS
    e = np.sqrt([(x[i * n:(i + 1) * n] ** 2).mean() + 1 for i in range(len(x) // n)])
    e = np.convolve(np.pad(e / e.max(), 2, "edge"), [.1, .2, .4, .2, .1], "valid")
    return [(at + 2 + i, -.42 * v ** .8) for i, v in enumerate(e)]  # stone is a little late


op = T(147.4)
jaw = [(1, 0)] + loud("g1", g1) + [(g1 + long("g1") + 6, 0)] + loud("g2", g2) + [(g2 + long("g2") + 6, 0), (op, 0)] + [(op + 24 * t, -2.1 * ease(t)) for t in np.linspace(.05, 1, 14)]
curve(G["jaw"], "location", [(f_, (0, 0, v)) for f_, v in jaw], "LINEAR")
warm = T(141.6)
curve(*strength(G["eye"]), [(1, 0), (T(124.7), 0), (T(125.2), .35), (T(125.6), 1.5), (T(127), .75), (warm, .75), (warm + 14, .6), (T(148.4), .6)])
for e in G["eyes"]:
    curve(e, "scale", [(1, (1, 1, .06)), (T(124.8), (1, 1, .08)), (T(125.6), (1, 1, .85))] + [q for b_ in (T(132.9), warm + 4, T(145.2)) for q in ((b_ - 3, (1, 1, .85)), (b_, (1, 1, .05)), (b_ + 5, (1, 1, .85)))], "LINEAR")
for o, sg in zip(G["brows"], (-1, 1)):
    x, y, z = o.location
    curve(o, "rotation_euler", [(1, (0, sg * -.10, 0)), (T(128), (0, sg * -.10, 0)), (g1, (0, sg * -.40, 0)), (warm - 4, (0, sg * -.40, 0)), (warm + 16, (0, sg * .30, 0))])
    curve(o, "location", [(1, (x, y, z)), (g1, (x, y, z - .12)), (warm - 4, (x, y, z - .12)), (warm + 16, (x, y, z + .16))])
curve(bpy.data.objects["Face 4"].data, "energy", [(1, 60), (T(125.6), 90), (T(128.6), 520)])
curve(MOUTH.data, "energy", [(1, 0), (op, 0), (T(148.4), 20)])
throat = kit.glow("Way through", "#8aa0c8", 0)
nt = throat.node_tree  # faint light deep inside, black at the lips
tc, mp, ln, rp = (nt.nodes.new(t) for t in ("ShaderNodeTexCoord", "ShaderNodeMapping", "ShaderNodeVectorMath", "ShaderNodeValToRGB"))
ln.operation = "LENGTH"
mp.inputs["Location"].default_value, mp.inputs["Scale"].default_value = (0, 0, -.86), (.92, 0, .95)
nt.links.new(tc.outputs["Object"], mp.inputs[0])
nt.links.new(mp.outputs[0], ln.inputs[0])
nt.links.new(ln.outputs["Value"], rp.inputs[0])
rp.color_ramp.elements[0].color, rp.color_ramp.elements[1].color = rgba("#6f86bc"), rgba("#010103")
q_ = rp.color_ramp.elements.new(.30)
q_.color = rgba("#28324e")
nt.links.new(rp.outputs[0], next(x for x in nt.nodes if x.type == "BSDF_PRINCIPLED").inputs["Emission Color"])
curve(*strength(throat), [(1, 0), (op, 0), (T(148.4), .8)])
G["back"].data.materials[0] = throat
shine(120, .10)
shine(135.6, .10)
blinks((141.5,), 1.7, .28)
shine(146, .07)
shine(148.4, .05)

# ================================================================ 7. the heart, asleep
ALT = .46  # how high the gem lies
altar.scale.z = .47
mist(T(148.4), .044, "#1b1c26", "#3c475c")
day(148.4, 1.9, 5, .9)
go(5, 0, AY + 6.6, AY + 2.7, 148.4, "natural", .82, head=-10, arm=8)
K.idle(character="Tara", start=T(153.4), end=T(153.9), energy=.3)
arms([(148.4, "cup"), (153.9, "cup")], out=1, lead=0)
face("wonder", T(148.4), .8, 1)
cam("grove", 5, 148.4, 153.8, [(148.4, (1.0, 6.4, 1.7), (0, AY, 1.5)), (153.8, (.65, AY + 5.0, 1.25), (0, AY, .95))], 27, key=1.2)
shine(148.4, .05)
# ---- nobody answers
stand(5, 0, AY + 1.6, 153.8, 159.5, .3)
arms([(153.8, "cup"), (159.5, "cup")], out=1, lead=0)
hq = Vector(palms(155))
cam("nobody answers", 5, 153.8, 159.4, [(153.8, (.20, hq.y - .70, hq.z + .24), (0, hq.y, hq.z)), (157.2, (.20, hq.y - .72, hq.z + .24), (0, hq.y, hq.z)), (158.0, (.26, hq.y - 1.0, .98), (0, AY + 1.6, .87)), (159.4, (.26, hq.y - 1.0, .98), (0, AY + 1.6, .87))], 50, "Tara face", 4.5, key=.7, breath=.4)
tap((154.2, 154.5, 154.8))
tap((156.6, 156.9, 157.2))
face("afraid", T(153.8), .3, 1)
face("sad", T(157.4), 1.0, 16)
gaze.append(("Jugnu", T(153.8), T(159.4)))
say("t8", T(158.15), "sad", intensity=.7, strength=1.0)
shine(153.8, .05)
shine(155.4, .02)
shine(157, 0)
# ---- let go
stand(5, 0, AY + .50, 159.4, 167.2, .3)
arms([(159.4, "cup"), (159.8, "cup"), (160.6, "shut"), (161.0, "shut"), (161.4, "cup"), (162.0, "lay"), (163.0, "lay"), (164.5, "laid"), (165.4, "laid"), (166.3, "open"), (167.1, "open")], out=1, lead=0)
bend(161.2, 166.4, [(161.2, 0), (162.0, 15), (164.6, 13), (166.2, 0)])
r1 = root_state(RIG, T(165))[0]
write_curves(TARA, "location", [T(165.2), T(165.9), T(166.5), T(167.2)], np.array([[r1[0], r1[1] + d, r1[2]] for d in (0, .10, .24, .26)]))
cam("let go", 5, 159.4, 167, [(159.4, (-1.72, AY + .66, .98), (0, AY + .36, .68)), (167, (-1.42, AY + .60, .95), (0, AY + .40, .68))], 42, "Tara face", 4.0, key=.9)
face("sad", T(159.4), .9, 1)
say("t9", T(164.5), "tender", intensity=.6)
face("sad", T(166.4), .8, 8)
gaze.append(("Jugnu", T(159.4), T(160.8)))
gaze.append(("Heart gem", T(160.9), T(167)))
black.append((167.0, 169.4))
cam("dark", 5, 167, 169.4, [(167, (-1.38, AY + .62, 1.02), (0, AY + .42, .76)), (169.4, (-1.38, AY + .62, 1.02), (0, AY + .42, .76))], 42, key=0)

# ================================================================ 8. the lights come home
GEM = Vector(O(5, 0, AY, ALT))
TOP = GEM + Vector((0, .02, .108))
gem.location = GEM
gem.scale = (1.9,) * 3
burst = T(173.2)
mist(T(169.4), .05, "#050508", "#0a0c12")
day(169.4, .05, 5, .02)
cam("i am here", 5, 169.4, 173.2, [(169.4, (.42, AY + 1.10, .80), (0, AY, ALT + .07)), (173.2, (.40, AY + 1.06, .80), (0, AY, ALT + .07))], 80, "Heart gem", 4.0, key=.05, breath=.15)
beat = [(T(169.3), 0), (T(169.5), .06)] + [q for t, v in ((170.0, .30), (170.5, .55), (171.0, .9)) for q in ((T(t) - 4, .04), (T(t), v), (T(t) + 7, .10))] + [(T(172.3), .35), (T(172.6), 3.2), (burst + 4, 7), (burst + 30, 1.1)]
beat += [(f_, 1.0 + .5 * math.sin((f_ - burst) / FPS * math.tau / 1.2)) for f_ in range(burst + 34, END + 6, 5)]
for m, v in zip(gem_m, (.25, .45, .9, 1.7)):
    curve(*strength(m), [(1, 0)] + [(f_, v * q) for f_, q in beat])
    pb_ = next(x for x in m.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
    live_ = np.array(pb_.inputs["Base Color"].default_value)
    grey = np.array([*(np.array([.10, .105, .115]) * (.6 + v * .5)), 1])
    curve(m.node_tree, f'nodes["{pb_.name}"].inputs[{list(pb_.inputs).index(pb_.inputs["Base Color"])}].default_value', [(1, grey), (T(169.5), grey), (T(172.6), live_)])
curve(GL.data, "energy", [(1, 0)] + [(f_, 14 * min(q, 4)) for f_, q in beat])
shine(162, 0)
shine(169.4, 0)
blinks((171.6, 171.9, 172.2), 3.0, .08)
pulses[-1] = (*pulses[-1][:1], 5.0, pulses[-1][2])
shine(172.2, .5)
shine(172.8, 2.0)
# ---- the veins
stand(5, 0, AY + 1.6, 169.4, 186.4, .4)
arms([(169.4, "open"), (186.2, "open")], out=1, lead=0)
mist(T(173.2), .034, "#1a1a26", "#3f4a62")
mood += [(T(177.0), .034, "#1a1a26", "#3f4a62"), (T(178.7), .028, "#1f4a2c", "#a8a063"), (END, .025, "#265632", "#d6c878")]
day(173.2, .8, 5, .5)
sun += [(T(176.8), 1.2), (T(178.7), 3.6), (END, 4.6)]
lamps[5] += [(T(177), 1.0)]
curve(SUN, "color", [(1, rgba("#bfe0ff")[:3]), (T(176.8), rgba("#bfd0ff")[:3]), (T(178.7), rgba("#ffdf9f")[:3])])
VR = lambda t: float(np.interp(t, [173.2, 174.2, 175.6, 176.6, 178.8], [.0, .27, .68, .85, 1]))  # noqa: E731
for i, v in enumerate(veins):
    d_ = abs(i - 8) * .045
    curve(v.data, "bevel_factor_end", [(1, 0)] + [(T(t + d_), VR(t)) for t in (173.2, 173.8, 174.2, 174.6, 175.1, 175.6, 176.1, 176.6, 178.8)])
curve(*strength(vein_m), [(1, 2.4), (T(177), 2.6)] + [(f_, 2.3 + .7 * math.sin((f_ - burst) / FPS * math.tau / 1.2)) for f_ in range(T(177.2), END + 6, 5)])
cam("the veins", 5, 173.2, 178.8, [(173.2, (.95, AY + 1.55, .42), (0, AY - .4, .45)), (174.2, (.90, AY + 1.25, .60), (0, AY - 3.0, 1.6)), (175.6, (.75, AY + .95, 1.5), (0, AY - 4.4, 6.0)), (176.8, (.6, AY + .8, 2.0), (0, AY - 4.4, 10.5)), (178.8, (.45, AY + .7, 2.2), (0, AY - 3.2, 13.5))], 25, key=.6, shake=[(T(173.2), .03), (T(174), 0)])
for o, s, d in flowers:  # a ring of blossom running out from the gem
    a = burst + 22 + d * 7
    curve(o, "scale", [(1, (0, 0, 0)), (a, (0, 0, 0)), (a + 9, (s * 1.18,) * 3), (a + 15, (s,) * 3)], "LINEAR")
for i, (o, c) in enumerate(sparks):  # sparks off the fire
    a = T(177.4) + i * 2
    c = c * (1, 1, 1) + (0, 0, 2.0)
    pts = [(1, O(5, *c)), (a, O(5, *c))]
    for f_ in range(a + 8, END + 8, 8):
        t = (f_ - a) / FPS
        pts.append((f_, O(5, c[0] + .5 * math.sin(t * .7 + i), c[1] + .4 * math.cos(t * .6 + i * 2), max(.5, c[2] - .22 * t + .2 * math.sin(t * .9 + i)))))
    curve(o, "location", pts, "LINEAR")
    curve(o, "scale", [(1, (0, 0, 0)), (a, (0, 0, 0)), (a + 14, (1, 1, 1))], "LINEAR")
for o, _c in swarm(5, 170, ((-7, 7), (AY - 8, AY + 1.0), (4.5, 12.5)), lambda x, y, z, i: [(1, 0), (T(175.7 + (z - 4.5) * .22) + i % 9, 0), (T(175.7 + (z - 4.5) * .22) + i % 9 + 7, 1.5), (END, 1.2)], T(173.2), T(179), (.9, 2.0)):
    o.name = "Bud " + o.name  # the crown lights up, twig by twig
# ---- one by one


def comes_home(x, y, z, i):
    t = float(np.interp(y, [AY + .5, AY + 3, AY + 9, 16], [182.0, 182.7, 183.6, 184.4])) + rs.uniform(-.1, .35)
    f = T(t)
    return [(1, 0), (f, 0), (f + 2, 1.6), (f + 6, 1)]


swarm(5, 420, ((-6, 6), (AY + .3, 16), (.3, 4.6)), comes_home, T(178.8), END)
cam("one by one", 5, 178.8, 186, [(178.8, (.34, AY + .46, 1.00), (.02, AY + 1.6, .87)), (181.4, (.28, AY + .50, 1.00), (.02, AY + 1.6, .89)), (182.4, (.28, AY - .1, 1.45), (.02, AY + 2.2, .95)), (184, (.25, AY - 1.4, 2.9), (0, AY + 3.6, .9)), (186, (.2, AY - 2.5, 4.3), (0, AY + 5.0, .7))], 45, "Tara face", 3.2, zoom=[(178.8, 45), (181.4, 45), (183.8, 27), (186, 24)])
face("wonder", T(178.8), .8, 1)
face("joy", T(179.9), .9, 6)
say("t10", T(180.55), "joy", intensity=1.0)
face("joy", T(181.7), .9, 5)
shut_eyes.append((180.2, 180.9))
arms([(178.8, "open"), (179.1, "open"), (179.3, "cup"), (179.8, "open"), (181.6, "open"), (182.6, "raise"), (183.6, "raise"), (184.6, "wide"), (186.3, "wide")], out=1, lead=0)
gaze.append((list(O(5, .1, AY - 3, 4)), T(173.3), T(178.8)))
gaze.append(("Jugnu", T(178.9), T(182.6)))
gaze.append((list(O(5, .6, AY - 1, 2.4)), T(182.7), END))
shine(178.8, .8)
shine(179.65, .22)  # so near her face, a little light is plenty
shine(180.5, .25)
shine(181.4, .8)
shine(182.2, 2.2)
for t in (179.8, 180.0, 180.2):
    blinks((t,), .3, .07)
S.frame_set(T(179.5))
PALM = TARA.matrix_world @ TARA.pose.bones["hand.R"].matrix @ firefly.SEAT.translation
S.frame_set(T(180.0))
NOSE = sum((TARA.matrix_world @ TARA.pose.bones[f"eye.{s}"].head for s in "LR"), Vector()) / 2 + Vector((0, -.085, -.068))


def homecoming(f):
    t = (f - 1) / FPS
    if t < 179.25:
        q = (t - 178.8) / .45
        return Vector((PALM.x + .25 * (1 - q), PALM.y - .1 * (1 - q), PALM.z + .75 * (1 - q ** 2)))
    if t < 179.6:
        return PALM + Vector((0, 0, .02 * math.sin((t - 179.25) * 9)))
    if t < 180.5:
        q = ease((t - 179.6) / .16)
        bump = max(math.exp(-((t - b_) / .045) ** 2) for b_ in (179.8, 180.0, 180.2))
        return PALM.lerp(NOSE + Vector((0, -.045, 0)), q) + Vector((0, .022 * bump, 0))
    if t < 181.4:
        q = ease((t - 180.5) / .5)
        return flutter((NOSE + Vector((0, -.045, 0))).lerp(NOSE + Vector((.21, -.06, .06)), q), f, .5 * q)
    q = t - 181.4
    return flutter(NOSE + Vector((.21 + .35 * math.sin(q * 1.6), -.06 + .3 * (1 - math.cos(q * 1.5)), .06 + .42 * q)), f, .5 + q * .2)


spots += [(T(161.0), lambda f: TOP), (T(173.2), lambda f: TOP + Vector((.3 * math.sin(f * .1), -.2, .3 + .02 * (f - burst)))), (T(178.8), homecoming)]

marks |= dict(END=END, burst=burst)


# ---------------------------------------------------------------- Jugnu's whole flight

R_ = bug.root
spots.sort(key=lambda q: q[0])
pos = []
for i, (a, fn) in enumerate(spots):
    b = spots[i + 1][0] if i + 1 < len(spots) else END + 2
    pos += [(f, tuple(fn(f))) for f in range(a, b) if not any(T(p) + 12 < f < T(q) - 12 for p, q in ((12.9, 107), (107, 137), (137, 162)))]
write_curves(R_, "location", [p[0] for p in pos], np.array([p[1] for p in pos]))
SHOULDER = firefly.perch(TARA, .094, -.004, ("Tara top", "Tara scarf"))
# the shoulder comes second, so it takes over from the palm without ever letting him go
for name, bone, at, spans in (("in her palm", "hand.R", firefly.SEAT, ((12.75, 12.87, 162.0, 162.4), (179.15, 179.27, 179.55, 179.68))), ("on her shoulder", "shoulder.L", SHOULDER, ((107.0, 107.7, 136.6, 137.1),))):
    e = J.empty(f"Jugnu {name}", (0, 0, 0), TARA, .02)
    e.parent_type, e.parent_bone = "BONE", bone
    e.matrix_parent_inverse = Matrix.Translation((0, -RIG.length(bone), 0))  # a bone's children hang from its tip
    e.matrix_basis = at
    c = R_.constraints.new("COPY_TRANSFORMS")
    c.name, c.target = name, e
    pts = [(1, 0)] + [(T(t), v) for q in spans for t, v in zip(q, (0, 1, 1, 0))]
    curve(R_, f'constraints["{name}"].influence', pts, "LINEAR")
in_hand = lambda f: T(12.86) <= f < T(107.3) or T(136.9) <= f < T(162)  # noqa: E731
HOPS = ((107.0, 107.65), (136.6, 137.05), (162.0, 162.35))  # palm to shoulder, back again, and onto the gem
rests = lambda f: (T(11.6) <= f < T(173.2) and not any(T(a) <= f < T(b) for a, b in HOPS)) or T(179.25) < f < T(179.6)  # noqa: E731
look = []
for f in range(1, END + 1, 2):
    p, e = root_state(RIG, f)
    facing = math.pi if f >= T(178.8) else 0 if f < T(12.6) else e[2] + .3
    look.append((f, (math.radians(8 * math.sin(f * .2) * (not rests(f))), 0, facing)))
curve(R_, "rotation_euler", look, "LINEAR")
bug.act(range(1, END + 1), [float(not rests(f)) if not T(9.9) < f < T(10.2) else .2 for f in range(1, END + 1)])
base.sort(key=lambda q: q[0])
fr = np.arange(1, END + 1)
power = np.interp(fr, [q[0] for q in base], [q[1] for q in base])
for f, v, w_ in pulses:
    power += v * np.exp(-((fr - f) / w_) ** 2)
bug.power(list(zip(fr.tolist(), power.tolist())))

# daylight, and the lamps that stand in for the sky in each set
sun = sorted(dict(sun).items())
curve(SUN, "energy", sun, "LINEAR")
for k, keys in lamps.items():
    for n, e in (("Rim", 190), ("Back", 130)):
        curve(bpy.data.objects[f"{n} {k}"].data, "energy", [(f, e * v) for f, v in sorted(dict(keys).items())], "LINEAR")
for m in bpy.data.materials:
    if m.name.startswith("Beam"):
        n = m.node_tree.nodes["power"].outputs[0]
        p = n.default_value
        curve(m.node_tree, 'nodes["power"].outputs[0].default_value', [(f, p * min(1, v / 1.8) ** 1.5) for f, v in sun], "LINEAR")

# everything has its path now, so eyes can follow it
for target, a, b in gaze:
    b = int(b) - any(int(b) == c for c, _ in cuts)  # on the cut itself she is already in the next shot
    K.look_at(character="Tara", target=target, start=int(a), end=b)

# a soft light that travels with her, on the camera's side but off to one side of the lens
K.light_add(type="AREA", name="Key", location=[0, 0, 2], energy=1, size=1.1, color="#ffe3c8")
KEY = bpy.data.objects["Key"]
rows = []
for i, (a, _, c0, c1, on, strong) in enumerate(keyed):
    b = keyed[i + 1][0] if i + 1 < len(keyed) else END + 1
    face_ = on == "Tara face"
    for f in sorted({*range(a, b, 6 if face_ else 4), b - 1}):
        if face_:  # close on her: the light stays level with her face, or its lower half falls into shadow when she bends
            S.frame_set(f)
            p = (TARA.matrix_world @ TARA.pose.bones["head"].matrix).translation + Vector((0, 0, .05))
        else:
            p = Vector(root_state(RIG, f)[0]) + Vector((0, 0, .88))
        d = Vector(c0).lerp(Vector(c1), (f - a) / max(b - a, 1)) - p
        d = rot("z", 38 if d.x < 0 else -38) @ Vector((d.x, d.y, 0)).normalized()
        at = p + d * (1.15 if face_ else 1.25) + Vector((0, 0, .23 if face_ else .75))
        rows.append((f, tuple(at), tuple((p - at).to_track_quat("-Z", "Y").to_euler()), (19 if face_ else 15 if on else 5) * strong))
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
        elif o.name.startswith(("Flower ", "Sparks ", "Bud ")):
            a2 = burst
        else:
            a2 = o.get("late", a)
        for f, v in ((0, True), (a2, False), (b, True)):
            o.hide_render = v
            o.keyframe_insert("hide_render", frame=f)
for i in range(len(STONES)):  # seen from the far edge, a ring is only a stray white hook
    o = bpy.data.objects[f"Stone light {i}"]
    o.hide_render = True
    o.keyframe_insert("hide_render", frame=T(115))
kit.fog.keys(mood, bg)
for m in bpy.data.materials:
    if not m.name.startswith(("Beam", "Vein", "Fireflies", "Jugnu", "Way", "Swarm")):
        kit.fog.wrap(m)

# blinks: chosen for the whole film, never on a cut
blink = np.zeros(END + 60)
r = np.random.default_rng(4)
shutters = [c for c, _ in cuts]
f = 20
while f < END - 10:
    if all(not (c - 7 <= f <= c + 9) for c in shutters) and not any(T(p) - 14 < f < T(q) + 14 for p, q in [*shut_eyes, (47.4, 50.8), (77, 80.6), (157, 159.4)]):
        for i, v in enumerate((.55, 1, 1, .7, .35, .1)):
            blink[f + i] = v
    f += int(r.uniform(1.9, 4.6) * FPS)
for p, q in shut_eyes:
    p, q = T(p), T(q)
    blink[p: q] = 1
    blink[p - 4: p] = np.linspace(.2, .9, 4)
    blink[q: q + 6] = np.linspace(.9, 0, 6)
face_write(TARA, 1, {f"blink.{s}": blink[1:END + 1] for s in "LR"}, 0)

K.spring_bones(character="Tara", start=1, end=END)

K.comp_effect(effect="bloom", amount=.62, size=.6)
K.comp_effect(effect="vignette", amount=.28)
K.tone_map(transform="AgX", look="Medium High Contrast", exposure=.95, temperature=6500)
b = bpy.data.objects["Beam 5 0.0 -4.0"]  # the last camera move would back out through this sunbeam
b.hide_render = True
b.keyframe_insert("hide_render", frame=T(178.8))
S.render.use_motion_blur = False
S.eevee.shadow_resolution_scale = .5  # with 10 samples: nearly twice as fast, only a faint grain in dark cloth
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

    cut.finish(K, S, OUT, marks, black, FPS, VO, sys.argv)
