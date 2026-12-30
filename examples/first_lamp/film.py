"""The First Lamp: Tara and Jugnu in a town where nobody wants to be first. Shot by shot as SCRIPT.md tells it.

    kinoforge voice_pack --action install --pack zonos3      # the voices, once
    kinoforge run examples/first_lamp/film.py rough          # a fast look at the whole film
    kinoforge run examples/first_lamp/film.py rough remix    # new sound on the picture already rendered
    kinoforge run examples/first_lamp/film.py                # the full picture
"""

import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

HERE = Path(globals().get("__file__", "examples/first_lamp/film.py")).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.append(str(HERE.parent / "heart_of_the_jungle"))

K = kf  # noqa: F821
K.project_new()

import lines  # noqa: E402
import town as W  # noqa: E402
from jungle import Firefly, curve  # noqa: E402
from town import DOOR_Y, box, burn  # noqa: E402

from kinoforge.core.figure import Part, tube  # noqa: E402
from kinoforge.core.motion import ArmPose, arm_track, ease, rot, write_curves  # noqa: E402
from kinoforge.tools.animation import fcurves  # noqa: E402
from kinoforge.tools.character import build_mesh  # noqa: E402
from kinoforge.tools.performance import Rig, face_write, overlay, ramp, root_state  # noqa: E402

OUT = HERE / "out"
OUT.mkdir(exist_ok=True)
FPS, END = 24, 108 * 24
T = lambda t: int(round(t * FPS)) + 1  # noqa: E731  seconds in the script -> frame
K.scene_settings(width=1280, height=720, fps=FPS, engine_name="eevee", samples=24, view_transform="AgX")
S = bpy.context.scene
K.world_set(color="#204040", strength=1)
bg = next(n for n in S.world.node_tree.nodes if n.type == "BACKGROUND")
VO = lines.record(K, OUT / "voices")
marks, cuts, mood, gaze, keyed, shut_eyes = {}, [], [], [], [], []
black = [(14.4, 17.2)]

# ---------------------------------------------------------------- the town and the cast

kit = W.TownKit(K)
town = W.Town(kit)
W.stars(kit)
CAST = {
    "Tara": dict(age="child", hair="pigtails", hair_color="#1d120e", skin="#b97a50", eyes="#5b3a1e", outfit="dress", colors={"top": "#e09422", "accent": "#8a1f30", "shoes": "#5a3422"},
                 extras=["scarf", "belt", "lashes"], face={"cheeks": 1.2, "mouth_width": .10}),
    "Baje": dict(age="elder", build="slim", hair="short", hair_color="#e6e2da", skin="#a86f4a", eyes="#4a3220", outfit="coat", colors={"top": "#5b4636", "accent": "#a8783a", "bottom": "#3a352f", "shoes": "#2a1c14"},
                 hair_volume=.5, extras=["beard", "glasses"], face={"wrinkles": .9, "nose": 1.25}),
    "Mother": dict(age="adult", build="average", hair="bun", hair_color="#17100d", skin="#b57a52", eyes="#4a2e1a", outfit="dress", colors={"top": "#8c2f4a", "accent": "#d6a24a", "shoes": "#3a2018"}, extras=["lashes"]),
    "Boy": dict(age="child", hair="short", hair_color="#1a110d", skin="#b0744a", eyes="#4a2e1a", outfit="sweater", colors={"top": "#3f7f6a", "bottom": "#3a3f52", "shoes": "#4a2f20"}, height=1.02),
}
RIG, POSED = {}, {}
for n, how in CAST.items():
    K.character_stylized(name=n, **how)
    RIG[n] = Rig(bpy.data.objects[n])
K.voice_cast(character="Tara", engine="zonos3", **lines.TARA)
K.voice_cast(character="Baje", engine="zonos3", **lines.BAJE)
# his cap: folded cloth, a little higher on one side, in the woven pattern old men wear here
S.frame_set(1)
pts = np.array([v.co for v in bpy.data.objects["Baje face"].data.vertices])
crown = pts[pts[:, 2] > pts[:, 2].max() - .10]
c_, hi, half = (crown.max(0) + crown.min(0)) / 2, float(pts[:, 2].max()), (crown.max(0) - crown.min(0)) / 2 * 1.04
rows_ = [(1.0, -.085), (1.03, -.05), (1.0, -.010), (.93, .016), (.60, .024), (.08, .020)]
cap = W.grid(np.stack([W.around(40, 1, 0) * (half[0] * q, half[1] * q, 0) + (c_[0], c_[1], hi + z) + W.around(40, 1, 0)[:, :1] * (0, 0, .016 if z > -.02 else 0) for q, z in rows_]), closed=True, caps=True)
K.material_maps(material="Cap cloth", kind="knit", tile=.05, colors=["#5e141c", "#b5642f"], normal_strength=1.2)
cap = build_mesh("Baje cap", cap, [bpy.data.materials["Cap cloth"]])
print("CAP", c_, hi, half)
cap.parent, cap.parent_type, cap.parent_bone = RIG["Baje"].arm, "BONE", "head"
hb = RIG["Baje"].arm.data.bones["head"]
cap.matrix_parent_inverse = (hb.matrix_local @ Matrix.Translation((0, hb.length, 0))).inverted()
bug = Firefly(kit, .025)
JUG = bug.root


def tree(o):
    return [o, *o.children_recursive]


# ---------------------------------------------------------------- directing

P = ArmPose
POSE = {
    "cup": P((-.27, .50, -.28), (-.60, .75, .10), (-.15, -.35, 1), "cup"),
    "open": P((-.25, .56, -.28), (-.42, .90, .05), (-.05, -.25, 1), "flat"),
    "down": P((.17, .08, -.92), (0, .15, -1), (-1, 0, 0), "relaxed"),
    "ready": P((-.10, .46, .02), (0, .75, .65), (-.6, -.3, .2), "fist"),
    "knock": P((-.10, .72, .08), (0, .95, .30), (-.6, -.3, .2), "fist"),
    "match": P((-.30, .62, .02), (-.45, .55, .70), (-.4, -.8, 0), "pinch"),
    "guard": P((-.22, .70, .02), (-.75, .35, .55), (-.5, -.85, .1), "cup"),
    "lift": P((.20, .62, .42), (-.05, .35, .93), (-.4, -.8, 0), "pinch"),
    "offer": P((-.24, .74, .10), (-.34, .90, .22), (-.05, -.35, 1), "cup"),
    "lap": P((-.10, .52, -.62), (-.45, .85, -.2), (-.1, -.1, -1), "relaxed"),
    "box": P((-.26, .62, -.32), (-.55, .80, .10), (-.05, -.3, 1), "cup"),
    "slide": P((-.30, .66, -.24), (-.70, .60, -.10), (-.5, -.5, -.5), "pinch"),
    "chest": P((-.34, .34, -.22), (-.85, .20, .35), (-.2, -1, .1), "open"),
    "lantern": P((-.05, .58, -.12), (0, .9, .2), (-1, 0, 0), "grip"),
}


def place(n, x, y, deg, t, z=0.0):
    o, f, r = bpy.data.objects[n], T(t), math.radians(deg)
    for c in fcurves(o):  # nothing planned earlier may pull them back after a cut
        if c.data_path in ("location", "rotation_euler"):
            for q in [q for q in c.keyframe_points if q.co.x >= f][::-1]:
                c.keyframe_points.remove(q, fast=True)
            c.update()
    prev = root_state(RIG[n], f - 1) if f > 1 else [(x, y, z), (0, 0, r)]
    write_curves(o, "location", [f - 1, f], np.array([prev[0], (x, y, z)], float))
    write_curves(o, "rotation_euler", [f - 1, f], np.array([prev[1], (0, 0, r)], float))
    o.location, o.rotation_euler = (x, y, z), (0, 0, r)


def stand(n, x, y, deg, a, b, energy=.5, z=0.0):
    place(n, x, y, deg, a, z)
    K.idle(character=n, start=T(a), end=T(b) + 4, energy=energy)


def go(n, x0, y0, x1, y1, a, speed, style="natural", **tweak):
    place(n, x0, y0, 0, a)
    return K.walk_to(character=n, to=[x1, y1], start=T(a), style=style, speed=speed, tweak=tweak or None)["end"]


def arms(n, keys, sides="LR", out=6, lead=5):
    fr = [(T(t), POSE[p]) for t, p in keys]
    for s in sides:
        overlay(RIG[n], fr[0][0], fr[-1][0] + out, arm_track(RIG[n], s, [(f + (s == "R"), p) for f, p in fr], seed=fr[0][0] % 97), fade_in=lead, fade_out=out)


def bend(n, a, b, keys):
    fn = ramp([(T(t), v) for t, v in keys])
    overlay(RIG[n], T(a), T(b), lambda f: {"spine": rot("x", fn(f) * .5), "chest": rot("x", fn(f) * .5)}, 3, 5, additive=True)


def knocks(n, times):
    ks = [(times[0] - .45, "ready")]
    for t in times:
        ks += [(t - .13, "ready"), (t, "knock")]
    arms(n, [*ks, (times[-1] + .22, "ready")], "R", out=12, lead=8)


def face(n, e, t, s=1.0, b=8):
    K.face_set(character=n, expression=e, strength=s, frame=T(t), blend=b)


def look(n, target, a, b):
    gaze.append((n, target, a, b))


def say(key, who, t, emotion, **more):
    K.speak(character=who, text=lines.LINES[key][0], audio=VO[key][0], start=T(t), emotion=emotion, **{"gestures": False, **more})
    marks[key] = T(t)


def cam(name, a, b, keys, lens, on=None, key=1.0, focus=None, fstop=2.8, breath=1.0, linear=False):
    """keys: [(seconds, position, target)]. on: whom the soft light favours."""
    n, ks = f"Cam {name}", [(T(t) if i else T(a), Vector(p), Vector(q)) for i, (t, p, q) in enumerate(keys)]
    K.camera_add(name=n, location=list(ks[0][1]), look_at=list(ks[0][2]), lens=lens, active=not cuts)
    c, loc, rots, last = bpy.data.objects[n], [], [], None
    fr = list(range(T(a), T(b) + 1))
    for f in fr:
        i = next((i for i in range(len(ks) - 1) if f <= ks[i + 1][0]), max(len(ks) - 2, 0))
        p0, p1 = ks[i], ks[min(i + 1, len(ks) - 1)]
        t = min(1, (f - p0[0]) / max(p1[0] - p0[0], 1))
        t = t if linear else ease(t)
        p, q = p0[1].lerp(p1[1], t), p0[2].lerp(p1[2], t)
        p = p + Vector((math.sin(f * .031) * .006, 0, math.sin(f * .043 + 1) * .005)) * breath
        e = (q - p).to_track_quat("-Z", "Y")
        last = e.to_euler("XYZ", last) if last else e.to_euler()
        loc.append(tuple(p))
        rots.append(tuple(last))
    write_curves(c, "location", fr, np.array(loc))
    write_curves(c, "rotation_euler", fr, np.array(rots))
    c.data.clip_start, c.data.clip_end = .05, 400
    if focus:
        K.camera_set(name=n, focus=focus, fstop=fstop)
    K.camera_cut(frame=T(a), camera=n)
    cuts.append(T(a))
    keyed.append((T(a), T(b), on, key, dict(zip(fr, loc))))
    marks[name] = T(a)


def mist(t, dens, low, high):
    if mood:
        mood.append((T(t) - 1, *mood[-1][1:]))
    mood.append((T(t), dens, low, high))


moon, base, pulses, spots = [], [], [], []


def night(t, v):
    if moon:
        moon.append((T(t) - 1, moon[-1][1]))
    moon.append((T(t), v))


def shine(t, v):
    base.append((T(t), v))


def blinks(times, v=2.2, width=.09):
    pulses.extend((T(t), v, width * FPS) for t in times)


def by_head(side=.30, ahead=.12, up=1.08, n="Tara", wild=1.0):
    def at(f):
        p, e = root_state(RIG[n], f)
        c, s = math.cos(e[2]), math.sin(e[2])
        wob = Vector((math.sin(f * .13) * .05 + math.sin(f * .31) * .015, math.cos(f * .11) * .04, math.sin(f * .17) * .035 + math.sin(f * .43) * .012)) * wild
        return Vector((p[0] + side * c + ahead * s, p[1] + side * s - ahead * c, p[2] + up)) + wob
    return at


def path(keys):
    """Jugnu along points: [(seconds, xyz)]"""
    def at(f):
        t = (f - 1) / FPS
        i = next((i for i in range(len(keys) - 1) if t <= keys[i + 1][0]), len(keys) - 2)
        (a, p), (b, q) = keys[i], keys[i + 1]
        w = float(np.clip((t - a) / (b - a), 0, 1))
        return Vector(p).lerp(Vector(q), ease(w)) + Vector((math.sin(f * .23), math.cos(f * .19), math.sin(f * .31))) * .012
    return at


DUSK, INK = ("#2b3f68", "#101d40"), ("#010102", "#010102")
SEAT = (0, 1.02)  # where Baje's feet are when he sits on the step
sit_face = Vector((0, SEAT[1] - .12, 1.14))

# ================================================================ 1. three matches
stand("Tara", 0, 40, 0, 0, 16, .2)
place("Baje", *SEAT, 180, 0)
K.body_action(character="Baje", action="sit", start=1, seat_height=.45)
K.idle(character="Baje", start=T(1.4), end=T(81.1), energy=.35)
mist(0, .0, *INK)
night(0, 0)
arms("Baje", [(0, "match"), (4.6, "match"), (5.6, "match"), (6.8, "lift"), (7.5, "lift"), (7.9, "match")], "R", out=1, lead=0)
arms("Baje", [(0, "guard"), (5.8, "guard"), (6.8, "box"), (7.9, "box")], "L", out=1, lead=0)
face("Baje", "neutral", 0, .5, 1)
face("Baje", "sad", 3.0, .6)
face("Baje", "neutral", 3.9, .6)
face("Baje", "sad", 4.8, .6)
face("Baje", "wonder", 5.8, .6)
face("Baje", "sad", 7.4, .8, 5)
cam("matches", 0, 8, [(0, (.42, 2.55, 1.13), (0, .95, 1.10)), (5.4, (.42, 2.55, 1.13), (0, .95, 1.10)), (7.0, (.42, 2.55, 1.13), (0, .95, 1.17)), (8, (.42, 2.55, 1.13), (0, .95, 1.17))], 60, "Baje", 0, "Baje face", 4, breath=.4)
shine(0, 0)
LIT = [(1.5, 3.0), (3.9, 4.8), (5.7, 7.4)]
wick = build_mesh("Match", tube([(0, 0, -.02), (0, 0, .032)], .0016, n=6), [kit.mat("Match wood", "#c9a06a", .8)])
flame_m = kit.glow("Match flame", "#ffb040", 26)
flame = build_mesh("Flame", tube([(0, 0, .030), (0, 0, .040), (0, 0, .052), (0, 0, .066)], [.004, .0066, .0045, .001], n=12), [flame_m])
flame.visible_shadow = False
K.light_add(type="POINT", name="Match light", location=[0, 0, 0], energy=1, color="#ff9a3c", size=.03)
ML = bpy.data.objects["Match light"]
fr_, tip = list(range(1, T(8) + 1, 2)), []
for f in fr_:
    S.frame_set(f)
    B = bpy.data.objects["Baje"]
    tip.append(tuple(B.matrix_world @ B.pose.bones["index.3.R"].tail))
for o, up in ((wick, 0), (flame, 0), (ML, .075)):
    write_curves(o, "location", fr_, np.array(tip) + (0, .02 if o is ML else 0, up))
fire = np.zeros(T(8.2) + 1)
for a, b in LIT:
    for f in range(T(a), T(b)):
        q = (f - T(a)) / 5
        fire[f] = (min(1, q) + 1.1 * math.exp(-((q - .8) / .5) ** 2)) * (.88 + .12 * math.sin(f * 1.9) * math.sin(f * .7)) * min(1, (T(b) - f) / 3)
curve(flame, "scale", [(f, (v ** .5, v ** .5, v)) for f, v in enumerate(fire) if f], "LINEAR")
curve(ML.data, "energy", [(f, 2.6 * v) for f, v in enumerate(fire) if f], "LINEAR")

# ================================================================ 2. a hundred lamps
arms("Baje", [(8, "lap"), (32, "lap")], out=1, lead=0)
bend("Baje", 8, 32.5, [(8, 9), (31, 9), (32.4, 0)])
mist(8, .010, *DUSK)
night(8, 1.0)
cam("town", 8, 14.4, [(8, (.35, 8.4, 5.6), (0, -1.5, 2.2)), (14.4, (.15, 7.9, 3.9), (0, -1.5, 2.0))], 24)
cam("title", 14.4, 17.2, [(14.4, (0, 7, 4), (0, 0, 2))], 24)

# ================================================================ 3. home
go("Tara", 0, 27.6, .15, 22.2, 16.2, .95, arm=20)
face("Tara", "happy", 16.4, .5, 1)
face("Tara", "afraid", 20.4, .5, 16)
keys = []
for t in np.linspace(17.2, 22, 12):
    y = root_state(RIG["Tara"], T(t))[0][1]
    keys.append((float(t), (.45, y - 2.7, .82), (.06, y, .90)))
cam("home", 17.2, 22, keys, 32, "Tara", 1.0, "Tara face", 4, linear=True)
look("Tara", [2, 20.5, 1.9], 18.7, 19.9)
look("Tara", [-2, 18.5, 1.9], 20.1, 21.5)
spots.append((T(16), by_head()))
shine(17.2, .9)

# ---- knock
DX = 1.50
stand("Tara", DX, DOOR_Y, 90, 22, 27, .4)
knocks("Tara", (23.2, 23.5, 23.8))
bend("Tara", 23.9, 26.6, [(23.9, 0), (24.5, 7), (25.3, 7), (26.3, -2)])
face("Tara", "wonder", 22, .4, 1)
face("Tara", "sad", 25.3, .7, 14)
cam("knock", 22, 27, [(22, (-.35, 10.75, .80), (1.55, 13, .62)), (27, (-.18, 10.98, .80), (1.55, 13, .62))], 36, "Tara", 1.1, "Tara face", 4)
leaf, slit, hall, _, _ = town.doors[town.home]
burn(slit, [(1, 1.6), (T(25.0) - 1, 1.6), (T(25.0) + 1, 0), (T(90), 0)])
K.light_add(type="AREA", name="Slit light", location=[1.72, DOOR_Y, .12], energy=1, size=.5, color="#ff9a40", rotation=[0, 90, 0])
curve(bpy.data.objects["Slit light"].data, "energy", [(1, 3), (T(25.0) - 1, 3), (T(25.0) + 1, 0)], "LINEAR")
look("Tara", [2, DOOR_Y, .9], 22.1, 24.9)
look("Tara", [1.95, DOOR_Y, .12], 25.1, 26.9)

# ---- the shutter
stand("Tara", .35, 13.3, 0, 27, 31, .4)
K.gesture(character="Tara", name="wave", start=T(27.9), side="R", hold=.5)
face("Tara", "happy", 27, .35, 1)
face("Tara", "sad", 29.7, .8, 10)
opp = min(town.windows, key=lambda w: (Vector(w[3]) - Vector((-2, 12.6, 3.5))).length)
cam("shutter", 27, 31, [(27, (1.0, 9.5, 5.2), (-.55, 13.0, 1.55)), (31, (1.0, 9.6, 5.1), (-.55, 13.0, 1.55))], 30, "Tara", .8, breath=.5)
look("Tara", list(opp[3]), 27, 31)

# ---- the square
go("Tara", -.45, 6.4, -.12, 2.35, 31, .84, arm=9)
face("Tara", "afraid", 31, .4, 1)
cam("square", 31, 35.6, [(31, (.75, 8.6, 1.35), (-.05, 1.0, 1.55)), (35.6, (.85, 6.0, 1.30), (-.05, 1.0, 1.55))], 28, "Tara", .7)
look("Tara", [0, 0, 3.4], 31, 33.4)
look("Tara", "Baje", 33.5, 35.6)
look("Baje", "Tara", 33.4, 47.4)
face("Baje", "surprised", 33.5, .3)

# ================================================================ 4. somebody else
TX, TY = -.05, 2.30
stand("Tara", TX, TY, 0, 35.6, 47.4, .4)
arms("Baje", [(35.6, "lap"), (51.0, "lap")], out=2, lead=0)
spots.append((T(35.6), by_head(-.17, -.02, 1.02, wild=.25)))
shine(35.6, .55)
face("Tara", "afraid", 35.6, .5, 1)
cam("why", 35.6, 40, [(35.6, (.66, .30, 1.30), (.02, TY, .93)), (40, (.60, .40, 1.27), (.02, TY, .93))], 45, "Tara", 1.0, "Tara face", 3.2)
look("Tara", "Baje", 35.6, 36.1)
look("Tara", [0, 0, 3.4], 36.2, 37.4)
look("Tara", "Baje", 37.6, 47.4)
say("t1", "Tara", 36.6, "sad", intensity=.9)
cam("waiting", 40, 47.4, [(40, (.62, 2.42, 1.20), tuple(sit_face)), (47.4, (.58, 2.34, 1.19), tuple(sit_face))], 55, "Baje", 1.0, "Baje face", 3.2, breath=.5)
face("Baje", "neutral", 40, .6, 1)
say("b1", "Baje", 41.0, "tender", intensity=.9)
stand("Tara", TX, TY, 0, 47.4, 56, .4)
cam("you go first", 47.4, 51.4, [(47.4, (.42, 1.12, .99), (TX, TY, .96)), (51.4, (.38, 1.18, .99), (TX, TY, .96))], 58, "Tara", 1.0, "Tara face", 3.2, breath=.5)
face("Tara", "afraid", 47.4, .7, 1)
say("t2", "Tara", 48.6, "determined")
K.body_action(character="Tara", action="nod", start=T(50.2))
look("Tara", "Baje", 47.4, 56.4)
look("Baje", "Tara", 47.5, 51.9)
# ---- empty
arms("Baje", [(51.4, "box"), (55.6, "box"), (56.6, "lap"), (80, "lap")], "L", out=2, lead=0)
arms("Baje", [(51.4, "slide"), (52.5, "slide"), (53.2, "lap"), (80, "lap")], "R", out=2, lead=0)
bm = [kit.mat("Matchbox", "#a8322a", .8), kit.mat("Matchbox paper", "#d8c9a0", .9), kit.mat("Matchbox dark", "#17110d", .9)]
sleeve = Part.join([box(-.018, .018, -.027, .027, .013, .0145, 0), box(-.018, .018, -.027, .027, 0, .0015, 0), box(-.0185, -.017, -.027, .027, 0, .0145, 2), box(.017, .0185, -.027, .027, 0, .0145, 2), box(-.010, .010, -.018, .018, .0145, .0148, 1)])
mbox = build_mesh("Matchbox", sleeve, bm)
tray = build_mesh("Matchbox tray", Part.join([box(-.016, .016, -.026, .026, .002, .0035, 1), box(-.016, -.0145, -.026, .026, .002, .012, 1), box(.0145, .016, -.026, .026, .002, .012, 1), box(-.016, .016, -.026, -.0245, .002, .012, 1), box(-.016, .016, .0245, .026, .002, .012, 1)]), bm, mbox)
for o in (mbox, tray):
    o.data.polygons.foreach_set("use_smooth", [False] * len(o.data.polygons))
mbox.scale = (1.5,) * 3
curve(tray, "location", [(1, (0, 0, 0)), (T(51.8), (0, 0, 0)), (T(52.3), (0, .034, 0))])
K.hold_object(character="Baje", object="Matchbox", start=T(51.4), end=T(56.2), hand="L", offset=[0, .01, .02], blend=0)
S.frame_set(T(52.2))
HANDS = sum((bpy.data.objects["Baje"].matrix_world @ bpy.data.objects["Baje"].pose.bones[f"middle.1.{s}"].head for s in "LR"), Vector()) / 2
cam("empty", 51.4, 56, [(51.4, (.50, 2.20, 1.32), tuple(HANDS + Vector((0, 0, .02)))), (52.5, (.50, 2.20, 1.32), tuple(HANDS + Vector((0, 0, .02)))), (53.3, (.55, 2.32, 1.22), tuple(sit_face)), (56, (.55, 2.30, 1.21), tuple(sit_face))], 55, "Baje", .9, breath=.5)
look("Baje", "Matchbox", 52.0, 53.0)
look("Baje", "Tara", 53.1, 62)
say("b2", "Baje", 53.2, "sad", intensity=.7, strength=.5)
face("Baje", "happy", 55.2, .5, 10)
# ---- you don't have to
stand("Tara", TX, TY, 0, 56, 67, .3)
arms("Tara", [(56, "down"), (56.2, "down"), (57.0, "offer"), (62.4, "offer"), (64, "down")], out=8, lead=1)
cam("open hands", 56, 62, [(56, (.20, 1.02, 1.06), (TX, TY - .06, .90)), (62, (.18, 1.10, 1.06), (TX, TY - .06, .91))], 52, "Tara", .8, "Tara face", 3.5, breath=.5)
face("Tara", "wonder", 56, .4, 1)
face("Tara", "sad", 58.6, .6, 12)
look("Tara", "Jugnu", 56.5, 67)
say("t3", "Tara", 59.2, "tender", intensity=.7)
shine(56, .30)
blinks((57.8, 58.1, 58.4), 1.0)
shine(61.6, .32)

# ================================================================ 5. one light
SEATED = (0, .02, 3.27)
S.frame_set(T(61))
PALM = sum((bpy.data.objects["Tara"].matrix_world @ bpy.data.objects["Tara"].pose.bones[f"middle.1.{s}"].head for s in "LR"), Vector()) / 2 + Vector((0, 0, .05))
spots.append((T(56), by_head(-.17, -.02, 1.02, wild=.25)))
spots.append((T(61.6), path([(61.6, tuple(PALM)), (62.3, (.10, 1.75, 1.25)), (63.4, (.22, .55, 2.35)), (64.2, (.04, .55, 3.30)), (64.9, SEATED), (108, SEATED)])))
cam("up", 62, 67, [(62, (.85, 2.9, 1.35), (.02, 1.85, 1.12)), (62.4, (.85, 2.8, 1.5), (.10, 1.65, 1.35)), (63.4, (.82, 2.0, 2.3), (.20, .55, 2.34)), (64.2, (.70, 1.7, 3.2), (.05, .4, 3.26)), (65, (.60, 1.45, 3.45), (0, 0, 3.40)), (67, (.54, 1.34, 3.44), (0, 0, 3.41))], 35, None, 0)
shine(64.9, .6)
shine(65.5, .45)
shine(66.1, 2.6)
shine(80.6, 2.6)
cam("too small", 67, 70.6, [(67, (.2, 10.4, 11.6), (0, -5, 2.6))], 24, breath=0)
# ---- three taps
UP = .45
stand("Tara", .47, -.03, -90, 70.6, 75.6, .3, UP)
knocks("Tara", (71.4, 71.8, 72.2))
face("Tara", "determined", 70.6, .6, 1)
face("Tara", "wonder", 72.8, .5, 12)
cam("three taps", 70.6, 75.4, [(70.6, (-.62, -1.36, 1.52), (.20, 0, 1.33)), (75.4, (-.58, -1.30, 1.52), (.22, 0, 1.34))], 46, "Tara", 1.0, "Tara face", 4, breath=.4)
look("Tara", [0, 0, 1.33], 70.6, 72.5)
look("Tara", [-3, -7, 4.5], 72.8, 75.4)
look("Baje", "Tara", 67, 75.4)
# ---- I'm here
first = min(town.windows, key=lambda w: (Vector(w[3]) - Vector((4.6, -7.4, 5.8))).length)
A = Vector(first[3])
cam("i am here", 75.4, 80.6, [(75.4, (.9, 2.1, 1.75), (A.x - .2, A.y, A.z - 1.1)), (80.6, (.9, 2.0, 1.76), (A.x - .2, A.y, A.z - 1.0))], 35, breath=.2)

# ================================================================ 6. a hundred lamps
stand("Tara", .47, -.05, 30, 80.6, 95, .7, UP)
face("Tara", "wonder", 80.6, .9, 1)
cam("somebody", 80.6, 84.2, [(80.6, (1.28, -1.30, 1.50), (.40, 0, 1.36)), (84.2, (1.20, -1.18, 1.50), (.40, 0, 1.37))], 48, "Tara", 1.3, "Tara face", 4, breath=.6)
look("Tara", tuple(A), 80.6, 83.3)
look("Tara", "Baje", 83.4, 85)
say("t4", "Tara", 81.4, "joy", intensity=1.1)
K.body_action(character="Baje", action="stand_up", start=T(81.1), seat_height=.45)
keys = [(84.2, (0, 5.2, 2.3), (0, 19, 2.7)), (86.4, (.2, 11, 2.2), (0, 25, 2.7)), (88.8, (-.2, 19.5, 2.5), (0, 33, 3.0)), (91, (0, 26.5, 3.0), (0, 40, 3.6))]
cam("house after house", 84.2, 91, keys, 24, linear=True)
CY = lambda y: float(np.interp(y, [5, 11, 19.5, 26.5, 42], [84.2, 86.4, 88.8, 91, 92.4]))  # noqa: E731  when the lens passes y
# ---- the door
place("Mother", 1.58, 13.16, -90, 88)
K.idle(character="Mother", start=T(88), end=T(95.2), energy=.5)
place("Boy", 1.34, 12.62, -75, 88)
K.idle(character="Boy", start=T(88), end=T(95.2), energy=.8)
arms("Mother", [(88, "lantern"), (95.2, "lantern")], "R", out=1, lead=0)
arms("Mother", [(88, "chest"), (95.2, "chest")], "L", out=1, lead=0)
K.gesture(character="Boy", name="wave", start=T(92.9), side="L", hold=.6)
for n in ("Mother", "Boy"):
    face(n, "wonder", 90.9, .7, 1)
    face(n, "happy", 92.8, .9, 14)
look("Mother", [-2, 20, 2.6], 91, 92.6)
look("Mother", [-2, 9, 2.4], 92.7, 95)
look("Boy", [-2, 9.5, 3.4], 91, 92.6)
look("Boy", [-2, 11.6, 1.4], 92.7, 95)
hand_l = build_mesh("Hand lantern", Part.join([W.lathe(8, [(.050, 0), (.055, .012)]), W.lathe(8, [(.055, .115), (.062, .125), (.022, .150), (.012, .165)]), *[tube([(p[0], p[1], .01), (p[0], p[1], .12)], .0028, n=5) for p in W.around(4, .048, 0)],
                                               tube([(-.05, 0, .12), (-.035, 0, .20), (0, 0, .225), (.035, 0, .20), (.05, 0, .12)], .003, n=5)]), [kit.iron])
hand_g = build_mesh("Hand lantern light", W.lathe(12, [(.018, .02), (.030, .045), (.020, .085), (.004, .105)]), [kit.glow("Lantern flame", "#ffb050", 9)], hand_l)
hand_g.visible_shadow = False
K.light_add(type="POINT", name="Hand lantern glow", location=[0, 0, 0], energy=7, color="#ffa550", size=.04)
HL = bpy.data.objects["Hand lantern glow"]
HL.parent, HL.location = hand_l, (0, 0, .07)
S.frame_set(T(92))
hm = bpy.data.objects["Mother"].matrix_world @ bpy.data.objects["Mother"].pose.bones["middle.1.R"].head
hand_l.location = hm - Vector((0, 0, .235))
cam("the door", 91, 95, [(91, (-1.75, 12.0, 1.18), (1.6, 12.95, 1.06)), (95, (-1.55, 12.1, 1.18), (1.6, 12.95, 1.06))], 34, "Mother", 1.0, breath=.6)
curve(leaf, "rotation_euler", [(1, (0, 0, leaf.rotation_euler.z)), (T(89), (0, 0, leaf.rotation_euler.z)), (T(89.6), (0, 0, leaf.rotation_euler.z - 1.75))])
burn(hall, [(1, 0), (T(89), 0), (T(89.3), .75), (END, .75)])
# ---- there you all are
stand("Baje", 0, 1.25, 180, 95, 99.4, .5)
stand("Tara", -.75, 1.6, 180, 95, 99.4, .5)
face("Baje", "wonder", 95, .7, 1)
arms("Baje", [(95, "down"), (96.2, "down"), (97.4, "chest"), (99.6, "chest")], "R", out=1, lead=0)
cam("there you all are", 95, 99.4, [(95, (.52, 2.95, 1.50), (0, 1.25, 1.44)), (99.4, (.46, 2.80, 1.50), (0, 1.25, 1.45))], 52, "Baje", 1.1, "Baje face", 3.5, breath=.5)
say("b3", "Baje", 96.0, "tender", intensity=.8, strength=.8)
face("Baje", "happy", 98.2, .9, 10)
look("Baje", [3, 9, 4.5], 95, 96.9)
look("Baje", [-2.5, 9, 5], 97.0, 99.4)
# ---- it only takes one
stand("Baje", .36, 1.45, 0, 99.4, 108.2, .4)
stand("Tara", -.32, 1.55, 0, 99.4, 108.2, .5)
cam("it only takes one", 99.4, 108, [(99.4, (.15, 4.3, 1.45), (0, .4, 1.75)), (101, (.15, 4.6, 1.8), (0, 0, 2.0)), (105.6, (0, 9.0, 10.8), (0, -6, 5.4)), (108, (0, 9.6, 11.8), (0, -6.5, 6.0))], 19, "Tara", .8)
look("Tara", [0, -8, 8], 99.4, 108)
look("Baje", [1, -8, 8], 99.4, 108)
W.paper_lanterns(kit, 130, T(100.4), END, FPS)

# ---------------------------------------------------------------- the town's own lights

r = np.random.default_rng(21)
swing = lambda w, sg, v: (0, 0, w[4] + sg * 2.65 * v)  # noqa: E731
for i, w in enumerate(town.windows):
    pane, left, right, (x, y, z), a = w
    if w is first:
        opened = T(76.9)
        on = [(1, 0), (T(77.6) - 1, 0), (T(77.6), 1.3), (T(77.85), 1.3), (T(77.9), 0), (T(78.0) - 1, 0), (T(78.0), 1.3), (T(78.25), 1.3), (T(78.3), 0), (T(78.4) - 1, 0), (T(78.4), 1.3), (END, 1)]
    else:
        late = r.uniform(0, .7)
        t = 80.9 + r.uniform(0, 3.0) if y < 5 else CY(y - 9 - 4 * r.random()) + .25 + late * .8  # the square first, then ahead of the lens down the street
        opened = T(max(t, 84.35 if y > 5 else 0))
        v = r.uniform(.65, 1.15)
        on = [(1, 0), (opened + 1, 0), (opened + 6, v), (END, v)]
    if w is opp:
        for o, sg in ((left, -1), (right, 1)):
            curve(o, "rotation_euler", [(1, swing(w, sg, .8)), (T(29.4), swing(w, sg, .8)), (T(30.0), swing(w, sg, 0)), (opened, swing(w, sg, 0)), (opened + 9, swing(w, sg, 1))], "LINEAR")
        burn(pane, [(1, .8), (T(29.6), .8), (T(29.95), 0), *on[1:]])
        continue
    burn(pane, on)
    ks = [(opened, 0), (opened + 6, 1.05), (opened + 9, .96), (opened + 13, 1)]
    for o, sg in ((left, -1), (right, 1)):
        curve(o, "rotation_euler", [(f, swing(w, sg, v * (1 + .1 * math.sin(i * 7 + sg)))) for f, v in ks], "LINEAR")
for o, (x, y, _) in town.far:
    f = T(84.5 + math.hypot(x, y + 5) * .10 + r.uniform(0, 4))
    burn(o, [(1, 0), (f, 0), (f + 8, 1), (END, 1)])
glows = []
for i, (o, (x, y, z)) in enumerate(town.lamps):
    f = T(max(CY(y - 7) + .3, 84.6)) if y > 6 else T(82.2 + .22 * i % 2.4)
    burn(o, [(1, 0), (f, 0), (f + 2, 1.5), (f + 5, .7), (f + 9, 1.2), (END, 1.2)])
    glows.append((f, x, y, z - .3, 26 if y > 6 else 34))
for i, o in enumerate(town.tower_lights):
    f = T(83.2 + i * .5)
    burn(o, [(1, 0), (f, 0), (f + 10, .9), (END, .9)])
for i, (f, x, y, z, e) in enumerate(glows):  # the warm pools under the lamps
    K.light_add(type="POINT", name=f"Pool {i}", location=[x * .82, y, z], energy=1, color="#ff9c48", size=.25)
    q = bpy.data.objects[f"Pool {i}"].data
    q.use_shadow = False
    curve(q, "energy", [(1, 0), (f, 0), (f + 2, e * 1.3), (f + 6, e), (END, e)], "LINEAR")
K.light_add(type="POINT", name="Great lamp glow", location=[0, .05, 3.35], energy=1, color="#ffb04c", size=.12)
GLOW = bpy.data.objects["Great lamp glow"].data
GLOW.use_shadow = False
curve(GLOW, "energy", [(1, 0), (T(65.5), 0), (T(66.1), 30), (T(80.6), 30), (T(84), 70), (END, 90)], "LINEAR")

# dusk, then a town that lights itself
mist(17.2, .010, *DUSK)
mood += [(T(80.6), .010, *DUSK), (T(86), .012, "#4a4660", "#141f42"), (END, .012, "#5c4c5c", "#16203f")]
night(17.2, 1.0)
moon += [(T(80.6), 1.0), (T(86), .8), (END, .8)]
K.light_add(type="SUN", name="Moon", location=[0, 0, 30], energy=1, color="#8fb0ff", rotation=[38, 16, -24])
MOON = bpy.data.objects["Moon"].data
MOON.angle = math.radians(6)
curve(MOON, "energy", [(f, 2.6 * v) for f, v in sorted(dict(moon).items())], "LINEAR")

# ---------------------------------------------------------------- Jugnu's whole flight

spots.sort(key=lambda q: q[0])
HELD = (T(57.0), T(61.7))
pos = []
for i, (a, fn) in enumerate(spots):
    b = spots[i + 1][0] if i + 1 < len(spots) else END + 2
    pos += [(f, tuple(fn(f))) for f in range(a, b)]
write_curves(JUG, "location", [p[0] for p in pos], np.array([p[1] for p in pos]))
K.hold_object(character="Tara", object="Jugnu", start=HELD[0], end=HELD[1], hand="both", blend=.4)
rests = lambda f: HELD[0] + 8 < f < HELD[1] or f > T(64.9)  # noqa: E731
curve(JUG, "rotation_euler", [(f, (0, 0, math.pi if f > T(61.7) else root_state(RIG["Tara"], f)[1][2] + (math.pi if HELD[0] < f else .3))) for f in range(1, END + 1, 3)], "LINEAR")
curve(JUG, '["flap"]', [(f, float(not rests(f))) for f in range(1, END + 1, 2)], "CONSTANT")
lift = [(1, 0), (HELD[0], 0), (HELD[0] + 8, .042), (HELD[1] - 6, .042), (HELD[1], 0)]
curve(bug.body, "location", [(f, (0, 0, v)) for f, v in lift], "LINEAR")
for w_, s in zip(bug.wings, (-1, 1)):
    curve(w_, "location", [(f, (s * .0038, .0025, .0125 + v)) for f, v in lift], "LINEAR")
base.sort(key=lambda q: q[0])
fr = np.arange(1, END + 1)
power = np.interp(fr, [q[0] for q in base], [q[1] for q in base])
for f, v, w_ in pulses:
    power += v * np.exp(-((fr - f) / w_) ** 2)
bug.power(list(zip(fr.tolist(), power.tolist())))

for n, target, a, b in gaze:  # everything has its path now, so eyes can follow it
    K.look_at(character=n, target=list(target) if isinstance(target, tuple) else target, start=T(a), end=T(b))

# a soft light that travels with whoever the shot is about, off to one side of the lens
K.light_add(type="AREA", name="Key", location=[0, 0, 2], energy=1, size=1.1, color="#ffdcb8")
KEY = bpy.data.objects["Key"]
rows, turn = [], None
for a, b, on, strong, lens_at in keyed:
    for f in sorted({*range(a, b, 4), b - 1}):
        p = Vector(root_state(RIG[on or "Tara"], f)[0]) + Vector((0, 0, .95 if on in ("Tara", "Boy", None) else 1.15))
        d = Vector(lens_at[f]) - p
        d = rot("z", 40 if d.x < 0 else -40) @ Vector((d.x, d.y, 0)).normalized()
        at = p + d * 1.3 + Vector((0, 0, .7))
        e = (p - at).to_track_quat("-Z", "Y").to_euler()
        if turn is not None:
            e.z = turn + (e.z - turn + math.pi) % math.tau - math.pi
        turn = e.z
        rows.append((f, tuple(at), tuple(e), 9 * strong if on else 0))
write_curves(KEY, "location", [q[0] for q in rows], np.array([q[1] for q in rows]))
write_curves(KEY, "rotation_euler", [q[0] for q in rows], np.array([q[2] for q in rows]))
curve(KEY.data, "energy", [(q[0], q[3]) for q in rows], "CONSTANT")

# ---------------------------------------------------------------- who is on screen when


def only(objects, spans):
    for o in objects:
        for f, v in [(0, True)] + [q for a, b in spans for q in ((T(a), False), (T(b), True))]:
            o.hide_render = v
            o.keyframe_insert("hide_render", frame=f)


only(tree(bpy.data.objects["Tara"]), [(17.2, 109)])
only(tree(JUG), [(17.2, 109)])
only([o for n in ("Mother", "Boy") for o in tree(bpy.data.objects[n])] + tree(hand_l), [(91, 95)])
only([wick, flame, ML], [(1.45, 8)])
only(tree(mbox), [(51.4, 56)])
kit.fog.keys(mood, bg)
for m in bpy.data.materials:
    if not m.name.startswith(("Jugnu", "Match flame", "Stars", "Lantern")):
        kit.fog.wrap(m)

# blinks: chosen for the whole film, never on a cut
for j, n in enumerate(CAST):
    blink, q, f = np.zeros(END + 60), np.random.default_rng(4 + j), 20 + 11 * j
    while f < END - 10:
        if all(not (c - 7 <= f <= c + 9) for c in cuts):
            blink[f: f + 6] = (.55, 1, 1, .7, .35, .1)
        f += int(q.uniform(1.9, 4.6) * FPS)
    face_write(bpy.data.objects[n], 1, {f"blink.{s}": blink[1:END + 1] for s in "LR"}, 0)
K.spring_bones(character="Tara", start=1, end=END)

K.comp_effect(effect="bloom", amount=.62, size=.6)
K.comp_effect(effect="vignette", amount=.28)
K.tone_map(transform="AgX", look="Medium High Contrast", exposure=.95, temperature=6500)
S.render.use_motion_blur = False
S.frame_start, S.frame_end = 1, END
marks["END"] = END
print(json.dumps(marks))

if "stage" in sys.argv:  # keep the built scene, to look at frames without building it again
    K.project_save(path=str(OUT / "stage.blend"))
else:
    import cut

    cut.finish(K, S, OUT, marks, black, FPS, VO, sys.argv)
