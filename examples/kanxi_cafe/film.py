"""कान्छीको क्याफे (Kanxi's Café): a New Year film in Nepali. Shot by shot as SCRIPT.md tells it.

    kinoforge run examples/kanxi_cafe/film.py stage     # build it and keep it as out/stage.blend, to render anywhere
    kinoforge run examples/kanxi_cafe/film.py remix     # text and sound on out/picture.mp4
    kinoforge run examples/kanxi_cafe/film.py           # everything on this computer
"""

import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

HERE = Path(globals().get("__file__", "examples/kanxi_cafe/film.py")).resolve().parent
sys.path.insert(0, str(HERE))
K = kf  # noqa: F821
K.project_new()

import cut  # noqa: E402
import said  # noqa: E402

from kinoforge.core.motion import ArmPose, arm_track, ease, rot, write_curves  # noqa: E402
from kinoforge.tools.animation import fcurves  # noqa: E402
from kinoforge.tools.performance import Rig, face_write, overlay, ramp, root_state  # noqa: E402

OUT = HERE / "out"
OUT.mkdir(exist_ok=True)
FPS, END = 24, 90 * 24
T = lambda t: int(round(t * FPS)) + 1  # noqa: E731  seconds in the script -> frame
K.scene_settings(width=1280, height=720, fps=FPS, engine_name="eevee", samples=10, view_transform="AgX")
S = bpy.context.scene
S.eevee.shadow_resolution_scale = .5
K.world_set(color="#204040", strength=1)
bg = next(n for n in S.world.node_tree.nodes if n.type == "BACKGROUND")
VO = said.record(K, OUT / "voices")
cut.lettering(OUT / "text")
marks, cuts, mood, gaze, keyed = {}, [], [], [], []
if "remix" in sys.argv:
    cut.finish(K, S, OUT, json.loads((OUT / "marks.json").read_text()), FPS, VO, sys.argv)
    raise SystemExit

import cafe as C  # noqa: E402
import romance  # noqa: E402
from cafe import O, curve  # noqa: E402

set_ = C.Cafe(K)
kit = set_.kit
love = romance.Romance(set_)
KANXI, HIM = "Kanxi", "Him"
K.character_stylized(name=KANXI, age="adult", build="slim", height=1.60, hair="long", hair_color="#1a100c", hair_length=.9, skin="#c98f68", eyes="#4a2a18", outfit="sweater",
                     colors={"top": "#c24a0e", "bottom": "#f3efe6", "accent": "#742606", "shoes": "#7a3f1d"}, fabrics={"top": "cable_knit", "bottom": "denim"}, extras=["scarf", "lashes", "loafers"], face={"cheeks": 1.1, "nose": .85, "lips": 1.1})
K.character_stylized(name=HIM, age="adult", build="average", height=1.72, hair="short", hair_color="#140d0a", skin="#b97f58", eyes="#3d2415", outfit="jacket",
                     colors={"top": "#121316", "inner": "#f5f3ee", "bottom": "#4a4d55", "accent": "#2a2c30", "shoes": "#3a1d10"}, fabrics={"top": "herringbone", "bottom": "wool_check"}, extras=["barrel", "loafers", "trimmed"], face={"jaw": .33})
for m in bpy.data.materials:  # so many small lamps make shiny hair sparkle from frame to frame
    if m.name.endswith("hair strands"):
        next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Roughness"].default_value = .75
RIG = {n: Rig(bpy.data.objects[n]) for n in (KANXI, HIM)}


def tree(o):
    return [o, *o.children_recursive]


# ---------------------------------------------------------------- directing

P = ArmPose
POSE = {
    "down": P((.15, .05, -.975), (0, .15, -1), (-1, 0, 0), "relaxed"),
    "study": P((-.26, .50, -.08), (-.45, .60, .65), (-.3, -.9, .25), "pinch"),
    "mouth": P((-.12, .42, .20), (-.72, -.22, .62), (-.2, -.95, .1), "pinch"),
    "keep": P((-.02, .56, -.36), (-.35, .85, .40), (-.3, -.7, .6), "pinch"),
    "pocket": P((.06, .02, -.82), (-.25, .25, -1), (-1, -.1, 0), "cup"),
    "collar": P((-.36, .30, .02), (-.75, .05, .65), (-.2, -1, 0), "pinch"),
    "show": P((.62, .50, -.12), (.55, .80, .10), (.1, -.1, 1), "open"),
    "me": P((-.44, .34, -.20), (-.90, .10, .25), (0, -1, .05), "flat"),
    "handle": P((-.30, .66, -.24), (-.2, .92, -.25), (-.1, -.2, -1), "grip"),
    "lifted": P((.10, .62, .30), (0, .90, .35), (-.4, -.1, -1), "grip"),
    "aside": P((.50, .55, .05), (.35, .85, .1), (-.4, -.1, -1), "grip"),
    "laugh": P((-.34, .32, .10), (-.70, .05, .72), (-.1, -1, .1), "flat"),
    "belly": P((-.38, .30, -.42), (-.95, .15, .05), (0, -1, 0), "flat"),
    "lap": P((-.14, .46, -.60), (-.50, .85, -.15), (-.1, -.1, -1), "relaxed"),
    "beside": P((.10, .20, -.80), (.1, .8, -.5), (-.2, -.1, -1), "relaxed"),
    "clasp": P((-.42, .34, -.34), (-.90, .35, .10), (0, -.7, -.7), "cup"),
}


def place(n, x, y, deg, t, z=0.0, k=1):
    o, f, r = bpy.data.objects[n], T(t), math.radians(deg)
    for c in fcurves(o):  # nothing planned earlier may pull them back after a cut
        if c.data_path in ("location", "rotation_euler"):
            for q in [q for q in c.keyframe_points if q.co.x >= f][::-1]:
                c.keyframe_points.remove(q, fast=True)
            c.update()
    at = O(k, x, y, z)
    prev = root_state(RIG[n], f - 1) if f > 1 else [at, (0, 0, r)]
    write_curves(o, "location", [f - 1, f], np.array([prev[0], at], float))
    write_curves(o, "rotation_euler", [f - 1, f], np.array([prev[1], (0, 0, r)], float))
    o.location, o.rotation_euler = at, (0, 0, r)


def stand(n, x, y, deg, a, b, energy=.5, z=0.0, k=1):
    place(n, x, y, deg, a, z, k)
    K.idle(character=n, start=T(a), end=T(b) + 4, energy=energy)


def go(n, x0, y0, x1, y1, a, speed, style="natural", k=1, **tweak):
    place(n, x0, y0, 0, a, 0, k)
    return K.walk_to(character=n, to=list(O(k, x1, y1)[:2]), start=T(a), style=style, speed=speed, tweak=tweak or None)["end"]


def arms(n, keys, sides="LR", out=6, lead=5):
    fr = [(T(t), POSE[p]) for t, p in keys]
    for s in sides:
        overlay(RIG[n], fr[0][0], fr[-1][0] + out, arm_track(RIG[n], s, [(f + (s == "R"), p) for f, p in fr], seed=fr[0][0] % 97), fade_in=lead, fade_out=out)


def body(n, a, b, keys, bones=("spine", "chest"), axis="x", lead=3, out=5):
    fn = ramp([(T(t), v) for t, v in keys])
    overlay(RIG[n], T(a), T(b), lambda f: {q: rot(axis, fn(f) / len(bones)) for q in bones}, lead, out, additive=True)


def laugh(n, a, b, amp=2.6):
    """Shoulders and chest shaking with it: quick at first, then running out."""
    f0, f1 = T(a), T(b)
    overlay(RIG[n], f0, f1, lambda f: {"chest": rot("x", amp * math.sin((f - f0) * 1.32) * (1 - .6 * (f - f0) / (f1 - f0))), "neck": rot("x", -.6 * amp * math.sin((f - f0) * 1.32 - .6))}, 4, 8, additive=True)


def face(n, e, t, s=1.0, b=8):
    K.face_set(character=n, expression=e, strength=s, frame=T(t), blend=b)


def look(n, target, a, b, k=1):
    gaze.append((n, list(O(k, *target)) if isinstance(target, tuple) else target, a, b))


def say(key, who, t, emotion, **more):
    marks[key] = T(t)
    if who:
        K.speak(character=who, text=said.LINES[key][0], audio=VO[key][0], start=T(t), emotion=emotion, gestures=False, **more)


def cam(name, k, a, b, keys, lens, on=None, key=1.0, focus=None, fstop=2.8, breath=1.0, linear=False):
    """keys: [(seconds, position, target)] in the set's own metres. on: whom the soft light favours."""
    n, ks = f"Cam {name}", [(T(t) if i else T(a), Vector(O(k, *p)), Vector(O(k, *q))) for i, (t, p, q) in enumerate(keys)]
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


def hand(n, side, f):
    """Where the grip is, in the world, at a frame."""
    S.frame_set(f)
    b = bpy.data.objects[n]
    return b.matrix_world @ b.pose.bones[f"middle.1.{side}"].head


def glow(o, keys):
    c = tuple(o.color)[:3]
    curve(o, "color", [(f, (*c, v)) for f, v in keys], "LINEAR")


red, yellow, blue = set_.buttons[:3]
z0 = lambda x, y: float(set_.path.z(x, y))  # noqa: E731

# ================================================================ the last hour of 2026
place(HIM, 30, 30, 180, 0)
K.idle(character=HIM, start=1, end=T(41), energy=.4)
go(KANXI, .02, 9.35, .02, 6.62, 0, .95, k=0)
cam("ground", 0, 0, 3.5, [(0, (.17, 5.60, .085), (.03, 6.2, .11)), (3.5, (.15, 5.62, .085), (.03, 6.2, .13))], 38, KANXI, .8, "Button red", 5, breath=.3)
K.light_add(type="AREA", name="Red light", location=list(O(0, -.30, 5.95, .42)), look_at=list(O(0, .02, 6.05, .02)), energy=1.3, size=.16, color="#ffc9a8")
curve(bpy.data.objects["Red light"].data, "energy", [(1, 1.3), (T(4.2), 1.3), (T(5.2), .2), (T(10), 0)], "LINEAR")
stand(KANXI, .02, 6.52, 0, 3.5, 10, .3, k=0)
K.body_action(character=KANXI, action="pick_up", start=T(3.6), target="Button red")
arms(KANXI, [(5.2, "study"), (6.6, "study"), (7.4, "study"), (10, "study")], "R", out=1, lead=9)
face(KANXI, "wonder", 3.5, .4, 1)
face(KANXI, "thinking", 5.3, .5)
face(KANXI, "happy", 6.1, .7, 10)
cam("pick", 0, 3.5, 7, [(3.5, (.62, 4.70, .62), (.02, 6.35, .72)), (4.5, (.62, 4.70, .62), (.02, 6.35, .66)), (6.0, (.50, 4.95, 1.28), (.0, 6.45, 1.26)), (7, (.47, 5.0, 1.30), (0, 6.45, 1.28))], 42, KANXI, 1.5, "Kanxi face", 4)
cam("trail", 0, 7, 10, [(7, (.52, 7.75, 1.72), (-.05, 2.6, .55)), (10, (.44, 7.45, 1.66), (-.05, 1.8, .60))], 32, KANXI, 1.2)
look(KANXI, "Button red", 3.6, 6.9)
look(KANXI, (.16, 4.9, 0), 7.3, 8.1, 0)
look(KANXI, (0, -2, .6), 8.3, 10, 0)
say("a", None, 7.3, "tender")

go(KANXI, 0, 6.2, .05, .6, 10, 1.0, k=0, arm=16)
keys = [(float(t), (.34, root_state(RIG[KANXI], T(t))[0][1] - 2.55, 1.22), (.0, root_state(RIG[KANXI], T(t))[0][1], 1.12)) for t in np.linspace(10, 15.5, 12)]
cam("follow", 0, 10, 15.5, keys, 34, KANXI, 1.0, "Kanxi face", 4, linear=True)
face(KANXI, "wonder", 10, .5, 1)
face(KANXI, "tender", 12.6, .6, 14)
look(KANXI, (1.1, 3.0, .7), 10.4, 11.8, 0)
look(KANXI, (-1.1, 0, .7), 12.2, 13.6, 0)
say("b", None, 10.75, "tender")

go(KANXI, .05, .4, 0, -4.4, 15.5, .98, k=0, arm=16)
face(KANXI, "wonder", 15.5, .6, 1)
cam("small", 0, 15.5, 20, [(15.5, (.85, -8.9, 2.55), (-.05, -.6, 1.35)), (20, (.80, -8.5, 2.15), (-.05, -1.4, 1.35))], 27, KANXI, .6)

SX, SY = 0, -3.05
stand(KANXI, SX, SY, 0, 20, 24, .5, k=0)
arms(KANXI, [(20, "study"), (20.35, "study"), (20.85, "mouth"), (21.15, "mouth"), (21.7, "down"), (23.9, "down")], "R", out=1, lead=0)
arms(KANXI, [(20, "keep"), (22.3, "keep"), (22.95, "pocket"), (23.9, "pocket")], "L", out=1, lead=0)
face(KANXI, "happy", 20, .5, 1)
face(KANXI, "surprised", 20.7, .35, 4)
face(KANXI, "happy", 21.1, .9, 5)
face(KANXI, "mischief", 22.0, .9, 6)
chew = np.zeros(T(22.0) - T(21.1))
chew[:] = .10 * np.clip(np.sin(np.arange(len(chew)) * .95), 0, 1)
cam("eat", 0, 20, 24, [(20, (.42, -4.75, 1.34), (.0, SY, 1.25)), (24, (.36, -4.6, 1.34), (.0, SY, 1.25))], 44, KANXI, 1.05, "Kanxi face", 3.2)
look(KANXI, (-2.4, -4.2, 1.3), 21.9, 22.4, 0)
look(KANXI, (2.4, -4.2, 1.3), 22.5, 23.1, 0)
look(KANXI, (.2, -9, 1.0), 23.2, 24, 0)

go(KANXI, 0, -4.2, .02, -9.6, 24, 1.25, style="happy", k=0)
face(KANXI, "wonder", 24, .8, 1)
keys = [(float(t), (.62, root_state(RIG[KANXI], T(t))[0][1] + 2.7, 1.50), (.0, root_state(RIG[KANXI], T(t))[0][1] - 1.5, 1.15)) for t in np.linspace(24, 28, 9)]
cam("near", 0, 24, 28, keys, 34, KANXI, .5, linear=True)
K.light_add(type="AREA", name="Beyond", location=list(O(0, .3, -16, 2.6)), look_at=list(O(0, 0, -6, .8)), energy=260, size=3.0, color="#7fd4ff")
K.light_add(type="AREA", name="Beyond warm", location=list(O(0, -2.2, -14.5, 1.8)), look_at=list(O(0, 0, -6, .8)), energy=160, size=1.6, color="#ffb066")
gleam = C.soft(kit, "Gleam", "#8fdcff", .0, 5)
g = C.build_mesh("Gleam", C.ball((0, 0, 0), (4.2, 4.2, 4.2), 48, 32), [gleam])
g.location, g.visible_shadow = O(0, .2, -20, 2.4), False
C.power(gleam, [(1, 0), (T(20), .0), (T(24) - 1, .0), (T(24), .09), (T(28), .20)])

# ================================================================ the café
go(KANXI, 0, 7.4, -.05, 3.9, 28, .72, k=1)
face(KANXI, "wonder", 28, .8, 1)
m = C.J.shapes(kit)
leaves = []
for i, (x, y, z, s, t0, lean) in enumerate(((-.62, 9.15, .10, 1.7, 28.5, 1), (.66, 9.05, .05, 1.75, 28.8, -1), (-.30, 9.35, -.05, 1.5, 28.7, 1), (.34, 9.4, .0, 1.55, 28.6, -1), (-1.0, 9.0, .3, 1.8, 28.9, 1), (1.05, 8.95, .3, 1.8, 29.0, -1))):
    o = C.link(bpy.data.objects.new(f"Curtain {i}", m["broad"][i % 4]))
    o.location, o.scale = O(1, x, y, z), (s,) * 3
    r0 = (0, .30 * lean, i * 1.1)
    away = (.25, -.95 * lean, i * 1.1 - .5 * lean)
    curve(o, "rotation_euler", [(1, r0), (T(t0), r0), (T(t0 + .9), tuple(a * 1.08 for a in away)), (T(t0 + 1.4), away)])
    curve(o, "location", [(1, tuple(o.location)), (T(t0), tuple(o.location)), (T(t0 + 1.3), O(1, x - .95 * lean, y, z - .35))])
    leaves.append(o)
K.light_add(type="AREA", name="Leaf light", location=list(O(1, .5, 11.4, 2.8)), look_at=list(O(1, 0, 9, 1.1)), energy=46, size=1.6, color="#ffe0b0")
leaves.append(bpy.data.objects["Leaf light"])
cam("leaves", 1, 28, 31, [(28, (.02, 10.5, 1.42), (.75, -8, 2.2)), (31, (.05, 9.7, 1.52), (.75, -8, 2.3))], 34, KANXI, .8)
cam("wide", 1, 31, 36, [(31, (.6, 9.0, 1.7), (-.35, -5, 1.9)), (36, (1.1, 8.6, 3.5), (-.45, -5, 1.7))], 23, KANXI, .9)

stand(KANXI, -.1, 4.0, 0, 36, 45, .5)
face(KANXI, "wonder", 36, .7, 1)
face(KANXI, "tender", 38.2, .9, 16)
arms(KANXI, [(36, "down"), (36.8, "down"), (37.9, "clasp"), (45, "clasp")], out=1, lead=0)
cam("breath", 1, 36, 40, [(36, (.30, 2.10, 1.36), (-.1, 4.0, 1.33)), (40, (.16, 2.45, 1.36), (-.1, 4.0, 1.34))], 48, KANXI, 1.0, "Kanxi face", 3)
say("p", KANXI, 37.1, "tender")
look(KANXI, (1.2, -9, 5), 36, 37.6)
look(KANXI, (-4, -1, 2.2), 37.8, 40)

TX, TY = C.TABLE
HY = TY - .72
stand(HIM, TX, HY, 180, 40, 60, .5)
arms(HIM, [(40, "down"), (41.6, "down"), (42.3, "collar"), (43.4, "collar"), (44.2, "down"), (45, "down")], out=1, lead=0)
face(HIM, "thinking", 40, .5, 1)
face(HIM, "neutral", 43.5, .5)
cam("sign", 1, 40, 45, [(40, (-.2, .55, 1.95), (-2.9, -.8, 2.12)), (41.2, (-.1, .7, 1.95), (-2.8, -.7, 2.08)), (43.2, (.55, 2.95, 1.50), (TX - .15, HY, 1.25)), (45, (.50, 2.85, 1.48), (TX - .15, HY, 1.26))], 32, HIM, .8)
look(HIM, (1.5, -8, 3), 40, 41.4)
look(HIM, (TX, TY, TOP := C.TOP), 41.6, 43.3)

stand(KANXI, TX + .10, TY + .86, 0, 45, 60, .5)
arms(KANXI, [(45, "clasp"), (51.8, "clasp"), (52.3, "laugh"), (54, "laugh"), (56.6, "laugh"), (59, "laugh"), (60, "belly")], "L", out=1, lead=0)
arms(KANXI, [(45, "clasp"), (52, "clasp"), (56.5, "belly"), (60, "belly")], "R", out=1, lead=0)
face(KANXI, "tender", 45, .7, 1)
look(KANXI, HIM, 45, 51.4)
look(HIM, KANXI, 45.1, 46.9)
face(HIM, "happy", 45.1, .8, 6)
cam("proud", 1, 45, 51, [(45, (-.72, 2.55, 1.40), (TX, HY, 1.33)), (51, (-.80, 2.35, 1.40), (TX, HY, 1.33))], 46, HIM, 1.0, "Him face", 3.2, breath=.6)
say("c", HIM, 45.5, "happy")
arms(HIM, [(45, "down"), (46.4, "down"), (47.0, "show"), (48.6, "show"), (49.3, "down"), (51, "down")], "L", out=1, lead=0)
arms(HIM, [(45, "down"), (49.4, "down"), (49.9, "me"), (50.7, "me"), (51.2, "handle"), (51.5, "handle"), (52.3, "lifted"), (53.0, "lifted"), (54.2, "aside"), (60, "aside")], "R", out=1, lead=0)
look(HIM, (1.2, -8, 2.5), 47.9, 49.1)
look(HIM, KANXI, 49.3, 51)
look(HIM, (TX, TY, 1.2), 51.1, 52.4)
look(HIM, (TX + .42, TY + .80, 1.34), 52.6, 60)
arms(HIM, [(51, "down"), (57.8, "down"), (58.5, "belly"), (60, "belly")], "L", out=1, lead=0)

cam("cover", 1, 51, 54, [(51, (1.35, 1.75, 1.46), (TX, TY, 1.13)), (54, (1.10, 1.70, 1.42), (TX, TY, 1.13))], 33, KANXI, .9)
OPEN = 51.55
face(HIM, "mischief", 51, .8, 4)
face(HIM, "joy", 52.2, .7, 8)
face(KANXI, "surprised", 51.9, .9, 4)
say("q", KANXI, 52.15, "joy")
look(KANXI, (TX + .20, TY, 1.05), 51.5, 56)
cam("burger", 1, 54, 56.5, [(54, (-.62, 1.92, 1.22), (TX, TY, .99)), (56.5, (-.72, 1.74, 1.13), (TX, TY, 1.00))], 45, None, focus="Burger", fstop=4)
face(KANXI, "joy", 55.4, 1.0, 10)
look(KANXI, HIM, 56.6, 57.9)
look(KANXI, (TX, TY, 1.05), 58.0, 58.8)
look(KANXI, (TX + .42, HY + .1, 1.44), 58.9, 60)
for n, a in ((KANXI, 56.3), (HIM, 57.7)):
    laugh(n, a, 60)
body(KANXI, 56.3, 60, [(56.3, 0), (57.0, -7), (58.0, 7), (59, 2), (60, 2)], out=1)
face(HIM, "joy", 57.6, 1.0)
cam("laugh", 1, 56.5, 58.6, [(56.5, (-2.02, -.02, 1.42), (TX + .06, TY + .86, 1.31)), (58.6, (-1.98, .10, 1.42), (TX + .10, TY + .86, 1.30))], 46, KANXI, 1.0, "Kanxi face", 3.2)
cam("both", 1, 58.6, 60, [(58.6, (.85, 1.62, 1.42), (TX, TY + .05, 1.22)), (60, (.78, 1.60, 1.42), (TX, TY + .05, 1.22))], 34, HIM, .9)

# ================================================================ the bench
BX, BY = C.BENCH
FEET, HX, GX = BY - .40, BX - .23, BX + .23
for n, x, d in ((HIM, HX, 0), (KANXI, GX, .25)):
    place(n, x, FEET, 0, 60)
    K.body_action(character=n, action="sit", start=T(60) + int(d * FPS), seat_height=C.SEAT)
    K.idle(character=n, start=T(61.9), end=END + 4, energy=.35)
arms(HIM, [(60, "down"), (61.4, "lap"), (90.2, "lap")], out=1, lead=0)
arms(KANXI, [(60, "down"), (61.7, "lap"), (90.2, "lap")], out=1, lead=0)
face(HIM, "happy", 60, .5, 1)
face(KANXI, "happy", 60, .7, 1)
face(KANXI, "tender", 63, .7, 14)
MID = (BX, BY - .1)
TURN = ("hips", "spine", "chest")  # they half turn to each other, so the eyes do not have to do it alone
body(HIM, 62.5, 90.2, [(62.5, 0), (64.0, 18), (84.0, 18), (85.6, 8), (90, 8)], TURN[1:], "y", 6, 1)
body(KANXI, 66.0, 85.4, [(66.0, 0), (68.9, 0), (70.2, -16), (75.0, -16), (75.6, -6), (80, -6), (80.9, -14), (84.3, -12), (85.4, 0)], TURN[1:], "y", 6, 1)
cam("bench", 1, 60, 66, [(60, (1.75, -6.1, 1.35), (BX - .05, BY, 1.0)), (66, (1.55, -5.6, 1.30), (BX - .05, BY, 1.02))], 38, KANXI, .9, "Kanxi face", 5)
FALLS = (1.2, -9, 2.6)
HERS, HIS = (GX - .02, BY - .50, 1.10), (HX + .02, BY - .50, 1.20)  # looking at each other, cheated towards the lens so the eyes stay in view
look(HIM, FALLS, 61.8, 63.2)
look(KANXI, FALLS, 61.9, 68.6)
look(HIM, HERS, 63.4, 79.6)
face(HIM, "tender", 63.8, .8, 14)

cam("best", 1, 66, 71.5, [(66, (1.42, -4.55, 1.17), (HX + .02, BY - .1, 1.14)), (71.5, (1.34, -4.38, 1.17), (HX + .02, BY - .1, 1.14))], 58, HIM, 1.0, "Him face", 3, breath=.5)
say("d", HIM, 66.2, "tender", intensity=.9)
look(KANXI, HIS, 68.9, 74.0)
cam("hears", 1, 71.5, 75, [(71.5, (.52, -4.50, 1.13), (GX, BY - .1, 1.09)), (75, (.60, -4.32, 1.13), (GX, BY - .1, 1.09))], 58, KANXI, 1.0, "Kanxi face", 3, breath=.4)
face(KANXI, "wonder", 71.5, .45, 1)
say("r", KANXI, 72.7, "tender")
face(KANXI, "tender", 72.4, 1.0, 20)
face(KANXI, "happy", 73.9, .8, 16)
cam("year", 1, 75, 80, [(75, (BX + .05, 1.15, 1.42), (1.15, -8, 1.75)), (80, (BX + .05, .60, 1.46), (1.15, -8, 1.95))], 30, None)
look(KANXI, FALLS, 75, 80.6)
look(HIM, FALLS, 79.7, 80.2)
NEW = 77.6
cam("ask", 1, 80, 85.5, [(80, (1.42, -5.15, 1.22), (BX - .03, BY, 1.03)), (85.5, (1.30, -4.85, 1.20), (BX - .05, BY, 1.02))], 46, KANXI, .95, "Kanxi face", 4.5, breath=.6)
face(HIM, "tender", 80, .8, 1)
face(KANXI, "happy", 80, .7, 1)
look(HIM, HERS, 80.4, 84.2)
look(KANXI, HIS, 80.9, 84.7)
say("e", HIM, 80.2, "tender")
say("s", KANXI, 83.25, "happy")
K.body_action(character=KANXI, action="nod", start=T(83.2))
face(KANXI, "tender", 84.6, 1.0, 10)
LEAN = [(84.3, 0), (85.5, 1), (90, 1)]
SIDE = 1
body(KANXI, 84.3, 90.2, [(t, SIDE * 17 * v) for t, v in LEAN], ("spine", "chest"), "z", 6, 1)
body(KANXI, 84.3, 90.2, [(t, SIDE * 20 * v) for t, v in LEAN], ("neck", "head"), "z", 6, 1)
body(HIM, 84.5, 90.2, [(84.5, 0), (85.6, SIDE * 10), (90, SIDE * 10)], ("neck", "head"), "z", 6, 1)
face(HIM, "happy", 84.6, .7, 16)
say("f", None, 86.3, "tender")
cam("last", 1, 85.5, 90, [(85.5, (BX - .1, .75, 1.55), (.85, -7, 1.7)), (90, (.45, 3.65, 1.80), (.55, -7, 1.75))], 28, None)
face(KANXI, "tender", 85.6, 1, 4)

# ---------------------------------------------------------------- things they touch

def pinch(n, side, f):
    """The point between thumb and first finger."""
    S.frame_set(f)
    b = bpy.data.objects[n]
    return b.matrix_world @ ((b.pose.bones[f"index.3.{side}"].tail + b.pose.bones[f"thumb.3.{side}"].tail) / 2)


def carry(o, n, side, a, b, blend=.15):
    lay, fr = Vector(o.location), list(range(T(a), T(b) + 1))
    pos = [tuple(lay.lerp(pinch(n, side, f), min(1, (f - fr[0] + 1) / max(1, blend * FPS)))) for f in fr]
    write_curves(o, "location", [fr[0] - 1, *fr], np.array([tuple(lay), *pos]))


carry(red, KANXI, "R", 4.6, 21.1)
carry(blue, KANXI, "L", 20, 23.4, .01)
for o in set_.buttons[1:]:  # bigger on the ground, so the trail can be read from far away
    curve(o, "scale", [(1, (1.7,) * 3), (T(20) - 1, (1.7,) * 3), (T(20), (1 if o is blue else 1.7,) * 3)], "CONSTANT")
glow(red, [(1, .10), (T(4.4), .10), (T(5.2), .07), (T(21), .07)])
for i, o in enumerate(set_.buttons[1:]):
    f = T((7.45, 8.0)[i] if i < 2 else 8.45 + .13 * (i - 2))
    after = [(T(20) - 1, .75), (T(20), .07)] if o is blue else [(END, .75)]
    glow(o, [(1, 0), (f - 1, 0), (f + 3, 1.4), (f + 12, .75), *after])
hide = lambda o, f: [(setattr(o, "hide_render", v), o.keyframe_insert("hide_render", frame=q)) for q, v in ((1, False), (f, True))]  # noqa: E731
hide(red, T(21.05))
hide(blue, T(23.0))

# the cover goes with his hand; the table sits where his hand can reach it
S.frame_set(T(OPEN))
grip, rest = hand(HIM, "R", T(OPEN)), Vector(O(1, TX, TY, C.TOP))
fr, pos = list(range(T(OPEN), T(60) + 1)), []
gap = rest - grip
for f in fr:
    pos.append(tuple(hand(HIM, "R", f) + gap * (1 - .9 * ease(min(1, (f - fr[0]) / 14))) + Vector((0, 0, -.40)) * ease(min(1, (f - fr[0]) / 14)) * .98))
pos[-1] = O(1, -3.95, -.55, 1.14)  # by the time they sit it is on the counter
write_curves(set_.dome, "location", [1, *fr], np.array([tuple(rest), *pos]))
print("GRIP", tuple(round(v, 3) for v in gap))

# lamps that wake as she passes
passing = []
for a, b in ((0, 15.5), (15.5, 24), (24, 28)):
    passing += [(f, root_state(RIG[KANXI], f)[0][1]) for f in range(T(a), T(b), 2)]
marks["lamps"] = []
for g, q, y in set_.lamps:
    f = next((f for f, at in passing if f > T(10) and at < y + .9), T(24.0))
    marks["lamps"].append(f)
    glow(g, [(1, 0), (f, 0), (f + 3, 2.4), (f + 9, 1.4), (END, 1.4)])
    curve(q.data, "energy", [(1, 0), (f, 0), (f + 3, 8), (f + 9, 5.5), (END, 5.5)], "LINEAR")

# the sparkler: a different burst every other frame
SP = (OPEN + .25, 75)
q = np.random.default_rng(5)
for k, o in enumerate(set_.sparks):
    rows = [(1, (0, 0, 0))]
    for f in range(T(SP[0]), T(SP[1]), 2):
        on = (f // 2) % len(set_.sparks) == k
        rows.append((f, (q.uniform(.75, 1.15) * min(1, (f - T(SP[0])) / 8 + .2),) * 3 if on else (0, 0, 0)))
    curve(o, "scale", rows, "CONSTANT")
    curve(o, "rotation_euler", [(f, (0, 0, q.uniform(0, 6))) for f, _ in rows], "CONSTANT")
curve(set_.spark_light.data, "energy", [(1, 0), (T(SP[0]), 0), *[(f, q.uniform(2.6, 4.2)) for f in range(T(SP[0]) + 2, T(75), 2)], (T(75) + 1, 0)], "LINEAR")

# the year in the mist
for n, ks in (("same", [(1, 0), (T(75.3), 0), (T(76.4), .85), (T(83), .85), (T(84), .85), (END, .8)]), ("six", [(1, 0), (T(75.3), 0), (T(76.4), .85), (T(NEW) - 4, .85), (T(NEW) + 5, 0)]),
              ("seven", [(1, 0), (T(NEW), 0), (T(NEW) + 9, 1), (END, 1)])):
    o, m_ = set_.year[n]
    C.power(m_, ks)
at = Vector(set_.year["seven"][0].location)
curve(set_.year["seven"][0], "location", [(1, tuple(at + Vector((0, 0, -.5)))), (T(NEW), tuple(at + Vector((0, 0, -.5)))), (T(NEW) + 14, tuple(at))])
curve(set_.year["six"][0], "location", [(1, tuple(at)), (T(NEW) - 6, tuple(at)), (T(NEW) + 8, tuple(at + Vector((0, 0, .6))))])
K.light_add(type="AREA", name="Year light", location=list(O(1, 1.0, -6.6, 2.2)), look_at=list(O(1, *MID, .9)), energy=0, size=1.8, color="#ffd48a")
curve(bpy.data.objects["Year light"].data, "energy", [(1, 0), (T(75.3), 0), (T(76.4), 40), (T(NEW), 40), (T(NEW) + 8, 130), (T(80) - 1, 90), (T(80), 45), (END, 55)], "LINEAR")

# fireflies: a few that wander, and many that rise at midnight
spark_m = kit.glow("Fireflies", "#ffd36b", 9)
r = np.random.default_rng(14)
for i in range(44):
    k, late = (0 if i < 9 else 1), i >= 18
    c = np.array([r.choice([-1, 1]) * r.uniform(.9, 4.5), r.uniform(-13, 5) if k == 0 else r.uniform(-7.5, 3), r.uniform(.4, 2.2)])
    o = C.build_mesh(f"Fireflies {i}", C.Part.join([C.ball(r.normal(0, .9, 3), (r.uniform(.008, .018),) * 3, 8, 6) for _ in range(8)]), [spark_m])
    o.visible_shadow = False
    p, v, t0 = r.uniform(0, 6), r.uniform(.25, .6), T(NEW + r.uniform(0, 2.2))
    a, b = (1, T(28)) if k == 0 else (T(28), END)
    fs = range(t0 if late else a, b + 12, 12)
    curve(o, "location", [(f, O(k, c[0] + .4 * math.sin(f * .021 + p), c[1] + .3 * math.cos(f * .017 + p), c[2] + .2 * math.sin(f * .03 + p) + (v * (f - t0) / FPS if late else 0))) for f in fs])
    if late:
        curve(o, "scale", [(1, (0, 0, 0)), (t0, (0, 0, 0)), (t0 + 14, (1, 1, 1))], "LINEAR")
    else:
        curve(o, "scale", [(f, (.75 + .45 * math.sin(f * .07 + p),) * 3) for f in range(a, b, 8)])

love.falling([(0, 1, T(28) - 1, 90), (1, T(28), END, 230)])

# ---------------------------------------------------------------- light and air

NIGHT, GLADE = ("#2b3f5c", "#1a1b42"), ("#4a4a74", "#231f4e")
mood += [(1, .045, *NIGHT), (T(28) - 1, .045, *NIGHT), (T(28), .018, *GLADE), (T(75), .018, *GLADE), (T(80), .020, "#5a5080", "#2a2458"), (END, .020, "#5a5080", "#2a2458")]
K.light_add(type="SUN", name="Moon", location=[0, 0, 30], energy=2.4, color="#8fb4ff", rotation=[32, 12, -28])
bpy.data.objects["Moon"].data.angle = math.radians(5)
for n, target, a, b in gaze:
    K.look_at(character=n, target=target, start=T(a), end=T(b) - (T(b) in cuts))
K.light_add(type="AREA", name="Key", location=[0, 0, 2], energy=1, size=1.1, color="#ffdcb8")
KEY = bpy.data.objects["Key"]
rows, turn = [], None
for a, b, on, strong, lens_at in keyed:  # a soft light that travels with whoever the shot is about
    for f in sorted({*range(a, b, 4), b - 1}):
        seated = f >= T(60)
        p = Vector(root_state(RIG[on or KANXI], f)[0]) + Vector((0, 0, 1.0 if seated else 1.25))
        d = Vector(lens_at[f]) - p
        d = rot("z", 40 if d.x < 0 else -40) @ Vector((d.x, d.y, 0)).normalized()
        at = p + d * 1.45 + Vector((0, 0, .75))
        e = (p - at).to_track_quat("-Z", "Y").to_euler()
        if turn is not None:
            e.z = turn + (e.z - turn + math.pi) % math.tau - math.pi
        turn = e.z
        rows.append((f, tuple(at), tuple(e), 11 * strong if on else 0))
write_curves(KEY, "location", [q[0] for q in rows], np.array([q[1] for q in rows]))
write_curves(KEY, "rotation_euler", [q[0] for q in rows], np.array([q[2] for q in rows]))
curve(KEY.data, "energy", [(q[0], q[3]) for q in rows], "CONSTANT")


def only(objects, spans):
    for o in objects:
        for f, v in [(0, True)] + [q for a, b in spans for q in ((T(a), False), (T(b), True))]:
            o.hide_render = v
            o.keyframe_insert("hide_render", frame=f)


only(tree(bpy.data.objects[HIM]), [(31, 91)])
only(leaves, [(28, 31)])
only([g_ for g_ in (bpy.data.objects["Gleam"], bpy.data.objects["Beyond"], bpy.data.objects["Beyond warm"])], [(23.9, 28)])
only([set_.path.empty, *set_.buttons[3:], yellow, *[x for q_ in set_.lamps for x in q_[:2]]], [(0, 28)])
only([set_.glade.empty], [(28, 91)])
kit.fog.keys(mood, bg)
for m in bpy.data.materials:
    if not (m.get("nofog") or m.name.startswith(("Spark", "Fireflies", "String bulbs", "Candle flame", "Beam", "Kanxi eye", "Him eye"))):
        kit.fog.wrap(m)

for j, n in enumerate((KANXI, HIM)):  # blinks: chosen for the whole film, never on a cut
    blink, q, f = np.zeros(END + 60), np.random.default_rng(4 + j), 20 + 11 * j
    while f < END - 10:
        if all(not (c - 7 <= f <= c + 9) for c in cuts):
            blink[f: f + 6] = (.55, 1, 1, .7, .35, .1)
        f += int(q.uniform(1.9, 4.6) * FPS)
    if n == KANXI:  # eyes closed, resting on his shoulder
        blink[T(84.95): T(85.5)] = np.minimum(1, np.arange(T(85.5) - T(84.95)) / 8)
    face_write(bpy.data.objects[n], 1, {f"blink.{s}": blink[1:END + 1] for s in "LR"}, 0)
face_write(bpy.data.objects[KANXI], T(21.1), {"jaw_open": chew}, 2)
K.spring_bones(character=KANXI, start=1, end=END)

K.comp_effect(effect="bloom", amount=.62, size=.6)
K.comp_effect(effect="vignette", amount=.28)
K.tone_map(transform="AgX", look="Medium High Contrast", exposure=.95, temperature=6500)
S.render.use_motion_blur = False
S.frame_start, S.frame_end = 1, END
print("petals kept off the lens:", love.clear_lens())
marks["END"], marks["open"], marks["new"] = END, T(OPEN), T(NEW)
(OUT / "marks.json").write_text(json.dumps(marks))
if "stage" in sys.argv:
    bpy.ops.file.pack_all()
    K.project_save(path=str(OUT / "stage.blend"))
else:
    cut.finish(K, S, OUT, marks, FPS, VO, sys.argv)
