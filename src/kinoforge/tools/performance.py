"""Voice and text to acting: lip sync, speech gestures, walking, hands, gaze, and stage directions in plain words."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
from pathlib import Path
from typing import Literal

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

from ..core import motion as mo
from ..core import speech as sp
from ..core import voices as vo
from ..core.motion import FWD, HANDS, IDENT, ArmPose, Rig, arm_track, ease, overlay, rot, write_curves
from ..core.paths import HOME
from ..core.registry import ToolError, tool
from ..core.util import existing, obj, out_path, update, vec3
from .animation import fcurves, key
from .character import EXPRESSIONS, face_keys, face_rig, spread

Style = Literal["natural", "happy", "sad", "tired", "sneaky", "confident", "old", "run"]


def fps() -> float:
    r = bpy.context.scene.render
    return r.fps / r.fps_base


def rigged(name: str) -> Rig:
    a = obj(name, "ARMATURE")
    if "index.1.L" not in a.data.bones or "toe.L" not in a.data.bones:
        raise ToolError(f"'{name}' has no finger and toe bones. Create it with character_stylized")
    return Rig(a)


def world_point(target) -> Vector:
    """Object name, 'name:bone' or [x,y,z]."""
    if isinstance(target, str):
        n, _, b = target.partition(":")
        o = obj(n)
        if o.type == "ARMATURE":
            return o.matrix_world @ o.pose.bones[b or "head"].head.lerp(o.pose.bones[b or "head"].tail, .5)
        return o.matrix_world.translation.copy()
    return Vector(vec3(target))


def at_frame(f):
    s = bpy.context.scene
    now = s.frame_current
    s.frame_set(int(f))
    return now


def note_range(end: int):
    s = bpy.context.scene
    if s.frame_end < end:
        s.frame_end = int(end)


# ---- voice

@tool("performance", mutates=False, main=False)
def voice_say(text: str, path: str | None = None, voice: str | None = None, speed: float = 1, pitch: float = 1, engine: str | None = None,
              language: str | None = None, emotion: str = "neutral", style: dict | None = None, size: float = 1) -> dict:
    """Synthesize speech to a WAV. Uses the best installed voice pack that knows the voice or language (see voice_list, voice_pack).

    text: cues in brackets direct the line, *stars* stress a word: '[whispers] I *believe* in you.'
    voice: a name from voice_list, e.g. Savannah, ne_NP-chitwan-medium
    language: e.g. en, ne, hi, fr-FR
    speed: 1 = normal
    pitch: 1 = unchanged, 1.1 = higher, same person
    engine: zonos3, piper, system, or a plugin's
    emotion: neutral, happy, joy, sad, angry, afraid, surprised, tender, calm, proud, confused, disgusted, embarrassed, relieved
    style: -1 to 1 each: age, gender, tone, melody; 0 to 1 each: whisper, shout, lively, chatty, soft, raspy, deep, authority, hesitant; accent: british...; strength: of the emotion; seed: another take
    size: speaker's size: 0.85 a small child or creature, 1.15 a giant
    """
    text, cue = vo.cues(text)
    if not text:
        raise ToolError("There are no words to say")
    st = {"emotion": VOICE_MOOD.get(emotion, emotion), **(style or {}), **cue}
    speed *= st.pop("speed", 1)
    if st["emotion"] not in vo.EMOTIONS:
        raise ToolError(f"No voice emotion '{emotion}'. Available: {', '.join(vo.EMOTIONS)}")
    if bad := set(st) - {*vo.STYLE, "emotion", "strength", "seed", "spans"}:
        raise ToolError(f"Unknown style: {', '.join(sorted(bad))}. Available: {', '.join(vo.STYLE)}, strength, seed")
    for k, v in (("speed", speed), ("pitch", pitch), ("size", size)):
        if not .4 <= v <= 2.5:
            raise ToolError(f"{k} must be between 0.4 and 2.5")
    e = vo.pick(engine, voice, language)
    tag = hashlib.sha1(json.dumps([text, voice, speed, pitch, size, e["name"], language, st, os.environ.get("KINOFORGE_TTS")], sort_keys=True).encode()).hexdigest()[:12]
    out = out_path(path or str(HOME / "voices" / f"{tag}.wav"), ".wav")
    side = Path(out + ".json")
    if path or not (Path(out).exists() and side.exists()):
        said = e["say"](text, out, voice, language, speed, st)
        if not Path(out).exists():
            raise ToolError(f"{e['label']} made no sound file")
        finish(out, pitch, size, -20 - 7 * st.get("whisper", 0) - 3 * st.get("soft", 0) + 5 * st.get("shout", 0))
        said = said if isinstance(said, dict) else {}
        used = (said.get("voice") or voice or "").partition("#")[0]
        v = next((v for v in e["voices"]() if v["name"].lower() == used.lower()), {})
        apple = e["name"] == "system" and shutil.which("say")
        side.write_text(json.dumps({"text": text, "engine": e["name"], "voice": used or None, "language": said.get("language") or language or v.get("language"),
                                    "publish": v.get("publish", False if apple else None), "license": v.get("license") or e["license"], "ipa": said.get("ipa") or None}, ensure_ascii=False))
    m = json.loads(side.read_text())
    ignored = [k for k in st if k not in ("strength", "seed", "spans") and st[k] and st[k] != "neutral" and k not in e["controls"]]
    return {"path": out, "seconds": round(wav_seconds(out), 2), "engine": e["name"], "voice": m["voice"], "publish": m["publish"], **({"ignored": ignored} if ignored else {})}


# the face knows a few moods that a voice does not
VOICE_MOOD = {"thinking": "neutral", "determined": "proud", "wonder": "surprised", "mischief": "happy", "sleepy": "calm"}


def finish(path: str, pitch: float, size: float, level: float):
    """Pitch keeps the speaker the same person (formants stay); size moves the formants too, as a smaller or bigger body does. Neither
    changes the length. Every engine and take ends at the same speech level (dB), so lines cut together."""
    import aud

    s = aud.Sound(path)
    sr = s.specs[0]
    if abs(size - 1) > .01:
        s = s.timeStretchPitchScale(1, 1 / size, 2, False)
    if abs(pitch - 1) > .01:
        s = s.timeStretchPitchScale(1, pitch, 2, True)
    x = np.array(s.data(), float).mean(axis=1)
    n = max(1, int(sr * .05))
    e = np.sqrt((x[: len(x) // n * n].reshape(-1, n) ** 2).mean(1)) if len(x) >= n else np.abs(x)
    loud = float(np.sqrt((e[e > e.max() * .1] ** 2).mean())) if len(e) and e.max() > 1e-5 else 0  # pauses do not count
    if loud:
        x = x * 10 ** (level / 20) / loud
        over = np.abs(x) > .7  # round off the few peaks that would clip
        x[over] = np.sign(x[over]) * (.7 + .27 * np.tanh((np.abs(x[over]) - .7) / .27))
    save_wav(path, x, sr)


def spoken(path: str | None) -> dict:
    """What voice_say knows about a file it made: text, language and exact sound timings."""
    f = Path(str(path) + ".json")
    try:
        return json.loads(f.read_text()) if path and f.exists() else {}
    except ValueError:
        return {}


def cast(arm, **over) -> dict:
    """The character's saved voice, with anything given for this line on top."""
    v = json.loads(arm.get("kf_voice", "{}"))
    st = {**v.pop("style", {}), **(over.pop("style", None) or {})}
    v.update({k: x for k, x in over.items() if x is not None})
    return {**v, "style": st}


def save_wav(path, x, sr):
    import wave

    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(sr))
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def wav_seconds(path) -> float:
    x, sr = sp.load_wav(path)
    return len(x) / sr


def remember_audio(path: str, frame: int):
    """Scenes carry their dialogue, so video_add_scene can lay it under the shot."""
    s = bpy.context.scene
    a = [x for x in json.loads(s.get("kf_audio", "[]")) if not (x["path"] == path and x["frame"] == frame)]
    s["kf_audio"] = json.dumps([*a, {"path": path, "frame": int(frame)}])


# ---- the face

def base_face(arm, expression: str, strength: float) -> dict:
    if expression not in EXPRESSIONS:
        raise ToolError(f"No expression '{expression}'. Available: {', '.join(EXPRESSIONS)}")
    b = face_keys(arm)
    return dict.fromkeys(b, 0.0) | spread({k: v * strength for k, v in EXPRESSIONS[expression].items()}, b)


def face_value(arm, name, frame):
    sk = obj(arm["kf_face"]).data.shape_keys
    f = next((f for f in fcurves(sk) if f.data_path == f'key_blocks["{name}"].value'), None)
    return f.evaluate(frame) if f else sk.key_blocks[name].value


def face_write(arm, f0: int, curves: dict, blend=5):
    """Write face curves from f0, easing from whatever the face was doing."""
    sk = obj(arm["kf_face"]).data.shape_keys
    n = len(next(iter(curves.values())))
    frames = [f0 + i for i in range(n)]
    w = np.array([ease(i / blend) if blend else 1.0 for i in range(n)])
    for k, c in curves.items():
        old = np.array([face_value(arm, k, f) for f in frames])
        write_curves(sk, f'key_blocks["{k}"].value', frames, old * (1 - w) + np.asarray(c) * w)


def blink_curve(n: int, at: list[float], rate: float) -> np.ndarray:
    """Lids close in about 80 ms and open in about 170."""
    t = np.arange(n) / rate
    c = np.zeros(n)
    for b in at:
        x = t - b
        c = np.maximum(c, np.where(x < 0, np.clip(1 + x / .085, 0, 1), np.clip(1 - (x - .035) / .17, 0, 1)) ** 1.0 * (x > -.085))
        i = int(round(b * rate))
        if 0 <= i < n:
            c[i] = 1
    return c


def blink_times(dur: float, rng, every=3.4, start=.6) -> list[float]:
    out, t = [], start + rng.uniform(0, 1.2)
    while t < dur - .15:
        out.append(t)
        if rng.random() < .14:
            out.append(t + .33)
        t += rng.uniform(.5, 1.6) * every
    return out


@tool("performance")
def face_blink(character: str, start: int = 1, end: int = 240, every: float = 3.4, seed: int = 0) -> dict:
    """Natural blinking over a frame range (irregular gaps, sometimes double).

    every: average seconds between blinks
    """
    arm = face_rig(character)
    n = int(end - start) + 1
    at = blink_times(n / fps(), np.random.default_rng(seed), every)
    c = blink_curve(n, at, fps())
    base = max(face_value(arm, "blink.L", start), 0)
    face_write(arm, start, {f"blink.{s}": np.maximum(base, c) for s in "LR"}, 0)
    return {"character": character, "blinks": len(at)}


# ---- hands and arms

def rest_arm(rig: Rig, side: str) -> dict:
    """An arm hanging the way arms hang: elbow a little bent, fingers half curled."""
    sg = 1 if side == "L" else -1
    Da = rot("y", sg * 5) @ rot("x", 3)
    Df = Da @ rot("z", sg * -16) @ rot("x", -13)
    Dh = Df @ rot("x", -3) @ rot("y", sg * 5)
    d = {f"shoulder.{side}": IDENT, f"upper_arm.{side}": rig.basis(f"upper_arm.{side}", Da, IDENT),
         f"forearm.{side}": rig.basis(f"forearm.{side}", Df, Da), f"hand.{side}": rig.basis(f"hand.{side}", Dh, Df)}
    return d | mo.finger_basis(HANDS["relaxed"], side)


def P(*a, **k):
    return ArmPose(*a, **k)


# seconds and poses. (out, forward, up) from the shoulder, in arm lengths. Palm and finger directions likewise
def g_wave(rng):
    k = [(.42, P((.42, .36, .42), (.10, .05, 1), (0, 1, .05), "open", (.8, -.1, -.6)))]
    for i in range(5):
        s = 1 if i % 2 == 0 else -1
        k.append((.42 + .20 * (i + 1), P((.42 + .11 * s, .36, .42 - .02 * s), (.10 + .42 * s, .05, 1), (0, 1, .05), "open", (.8, -.1, -.6))))
    return k, .95


def g_beat(rng, size=1.0):
    o, f = rng.uniform(.08, .26), rng.uniform(.42, .56)
    up = P((o, f, -.22 + .10 * size), (-.12, 1, .32), (-.55, -.1, .72), "cup")
    dn = P((o + .05, f + .05, -.40), (-.05, 1, -.05), (-.72, 0, .55), "open")
    return [(.30, up), (.46, dn), (.62, P((o + .04, f + .04, -.36), (-.05, 1, .05), (-.7, 0, .6), "cup"))], .3


GESTURES = {
    "wave": g_wave, "beat": g_beat,
    "offer": lambda r: ([(.55, P((.12, .72, -.22), (.05, 1, -.05), (.05, -.12, 1), "cup")), (.75, P((.12, .75, -.20), (.05, 1, -.02), (.05, -.12, 1), "open"))], .7),
    "heart": lambda r: ([(.55, P((-.50, .36, -.24), (-.95, .10, .22), (0, -1, .05), "flat", (.8, .1, -.6)))], .9),
    "think": lambda r: ([(.60, P((-.30, .36, .06), (-.30, -.05, 1), (-.45, -.85, .1), "point", (.35, .2, -1)))], 1.3),
    "stop": lambda r: ([(.34, P((.05, .80, .02), (0, .1, 1), (0, 1, .05), "flat"))], .7),
    "beckon": lambda r: ([(.45, P((.10, .62, -.05), (-.1, .9, .5), (0, -.5, 1), "open")), (.68, P((.08, .55, 0), (-.1, .2, 1), (0, -1, .3), "grip")),
                          (.90, P((.10, .62, -.05), (-.1, .9, .5), (0, -.5, 1), "open")), (1.12, P((.08, .55, 0), (-.1, .2, 1), (0, -1, .3), "grip"))], .2),
    "thumbs_up": lambda r: ([(.45, P((.05, .62, -.12), (-.35, .9, .05), (-.9, -.35, 0), "thumbs_up"))], .9),
    "fist": lambda r: ([(.40, P((.10, .50, -.05), (-.1, .45, 1), (-.8, -.4, .2), "fist")), (.55, P((.10, .54, -.14), (-.1, .55, .9), (-.8, -.4, .2), "fist"))], .6),
    "point_up": lambda r: ([(.45, P((.18, .45, .16), (0, .12, 1), (-.4, .9, 0), "point"))], .9),
    "salute": lambda r: ([(.40, P((.10, .30, .42), (-.9, -.1, .45), (.1, .4, -.9), "flat", (.95, .1, -.1)))], .8),
    "shy": lambda r: ([(.70, P((-.28, .30, -.62), (-.9, .4, -.35), (-.1, -.9, .3), "cup", (.8, -.2, -.5)))], 1.4),
}
BOTH = {
    "shrug": lambda r: ([(.50, P((.40, .48, -.18), (.55, .85, .10), (.15, -.1, 1), "open", (.4, -.3, -.9)))], .65),
    "big": lambda r: ([(.32, P((-.10, .50, -.05), (.1, .8, .5), (-1, .2, 0), "cup")), (.85, P((.62, .52, .10), (.35, .85, .35), (-.9, .4, 0), "open"))], .7),
    "small": lambda r: ([(.55, P((-.30, .55, .02), (-.35, .85, .35), (-.9, 0, -.1), "pinch"))], .8),
    "explain": lambda r: ([(.45, P((.08, .58, -.24), (-.1, 1, .15), (-.6, 0, .75), "open")), (.80, P((.26, .60, -.28), (.15, 1, .05), (-.35, 0, .9), "open"))], .5),
    "cheer": lambda r: ([(.38, P((.30, .20, .82), (0, .1, 1), (-.2, 1, 0), "fist", (.8, 0, -.4))), (.55, P((.32, .20, .72), (0, .1, 1), (-.2, 1, 0), "fist", (.8, 0, -.4))),
                         (.72, P((.30, .20, .84), (0, .1, 1), (-.2, 1, 0), "open", (.8, 0, -.4)))], .6),
    "clap": lambda r: ([(.36, P((-.22, .50, -.10), (-.1, .8, .6), (-1, 0, 0), "flat"))] + [(.36 + .13 * (i + 1), P((-.325 if i % 2 == 0 else -.17, .50, -.10), (-.1, .8, .6), (-1, 0, 0), "flat")) for i in range(7)], .15),
    "plead": lambda r: ([(.60, P((-.325, .46, -.08), (-.12, .45, 1), (-1, .05, 0), "flat"))], 1.2),
    "hips": lambda r: ([(.55, P((-.02, .05, -.70), (-.75, .55, -.35), (-.6, -.3, .1), "grip", (1, -.5, 0)))], 1.6),
    "gasp": lambda r: ([(.28, P((-.24, .34, .22), (-.55, -.05, .85), (-.3, -1, 0), "cup", (.6, .2, -.8)))], 1.0),
    "cradle": lambda r: ([(.70, P((-.27, .52, -.30), (-.60, .75, .10), (-.15, -.35, 1), "cup"))], 2.0),
}
ALL_GESTURES = sorted([*GESTURES, *BOTH, "point", "reach"])


def do_gesture(rig: Rig, name: str, start: int, side="R", target=None, hold: float | None = None, seed=0, fade_out=.55) -> int:
    r = fps()
    rng = np.random.default_rng(seed + start)
    if name in ("point", "reach"):
        if target is None:
            raise ToolError(f"'{name}' needs a target (an object name or [x,y,z])")
        now = at_frame(start)
        p = world_point(target)
        m = rig.arm.matrix_world @ rig.arm.pose.bones["chest"].matrix @ rig.arm.data.bones["chest"].matrix_local.inverted()
        q = m.inverted() @ p
        bpy.context.scene.frame_set(now)
        if side == "auto":
            side = "L" if q.x > 0 else "R"
        sg = 1 if side == "L" else -1
        v = q - rig.h[f"upper_arm.{side}"]
        A = rig.length(f"upper_arm.{side}") + rig.length(f"forearm.{side}")
        hand = rig.length(f"hand.{side}") * 1.5
        dist = v.length
        d = v.normalized()
        d = Vector((d.x * sg, -d.y, d.z))
        ln = .90 if name == "point" else min(.99, max(.3, (dist - hand) / A))
        if name == "point":
            keys, h = [(.18, P((.12, .30, -.45), d, (-.3, -.3, -.9), "relaxed")), (.60, P(d * ln, d, (-.45, 0, -1), "point"))], .9
        else:
            keys, h = [(.35, P(d * ln * .75, d, (-.4, 0, -.9), "open")), (.80, P(d * ln, d, (-.4, 0, -.9), "cup"))], .5
        sides = {side: keys}
    elif name in BOTH:
        keys, h = BOTH[name](rng)
        sides = {"L": keys, "R": [(t + .035, p) for t, p in keys]}  # hands never move in perfect unison
    elif name in GESTURES:
        keys, h = GESTURES[name](rng)
        sides = {"R" if side == "auto" else side: keys}
    else:
        raise ToolError(f"No gesture '{name}'. Available: {', '.join(ALL_GESTURES)}")
    h = h if hold is None else hold
    first = 0.0
    end = start
    for s, ks in sides.items():
        last = ks[-1][0] + h
        frames = [(start + t * r, p) for t, p in ks] + [(start + last * r, ks[-1][1])]
        fn = arm_track(rig, s, [(start + first, ks[0][1]), *frames], seed)
        f1 = int(start + (last + fade_out) * r)
        overlay(rig, start, f1, fn, fade_in=max(4, ks[0][0] * r), fade_out=max(4, int(fade_out * r)))
        end = max(end, f1)
    return end


@tool("performance")
def gesture(character: str, name: str, start: int = 1, side: Literal["L", "R", "auto"] = "R", target: str | list[float] | None = None,
            hold: float | None = None) -> dict:
    """Play a human hand and arm gesture over whatever the character is doing, with fingers, wrist lag and natural arcs.

    name: wave, point, reach, offer, heart, think, stop, beckon, thumbs_up, fist, point_up, salute, shy, beat, shrug, big, small, explain, cheer, clap, plead, hips, gasp, cradle
    target: object or [x,y,z] for point and reach; side auto picks the nearer hand
    hold: seconds to hold the final pose
    """
    end = do_gesture(rigged(character), name, start, side, target, hold)
    note_range(end)
    return {"character": character, "gesture": name, "frames": [start, end]}


@tool("performance")
def hand_pose(character: str, side: Literal["L", "R", "both"] = "R", shape: str | None = None, fingers: dict | None = None,
              frame: int = 1, blend: int = 8, until: int | None = None) -> dict:
    """Shape the fingers. They close one after another, as real ones do.

    shape: relaxed, open, flat, fist, point, pinch, grip, cup, peace, thumbs_up, claw, one, two, three, four, five
    fingers: per finger [knuckle, middle, tip, spread] in degrees, e.g. {"index":[0,5,3,0]}
    until: hold up to this frame, then ease back
    """
    rig = rigged(character)
    if shape and shape not in HANDS:
        raise ToolError(f"No hand shape '{shape}'. Available: {', '.join(HANDS)}")
    if bad := set(fingers or {}) - set(mo.FINGERS):
        raise ToolError(f"Unknown fingers: {', '.join(bad)}. Use {', '.join(mo.FINGERS)}")
    want = {**HANDS[shape or "relaxed"], **{k: tuple(v) for k, v in (fingers or {}).items()}}
    for s in ("L", "R") if side == "both" else (side,):
        def fn(f, s=s):
            return mo.finger_basis(mo.mix_hand(HANDS["relaxed"], want, (f - frame + blend) / blend), s)
        if until:
            overlay(rig, frame - blend, until + blend, fn, fade_in=3, fade_out=blend)
        else:
            overlay(rig, frame - blend, frame, fn, fade_in=3, fade_out=0)
    return {"character": character, "side": side, "shape": shape, "frame": frame}


# ---- body

def lay_idle(rig: Rig, f0: int, f1: int, energy=1.0, seed=0, blend=9, height=None) -> None:
    """Standing (or sitting) and alive: breath, slow weight shifts over planted feet, small head drift."""
    r = fps()
    arm = rig.arm
    ph = np.random.default_rng(seed + sum(map(ord, arm.name))).uniform(0, 6.28, 8)
    leg = rig.length("thigh.L") + rig.length("shin.L")
    seat = arm.get("kf_seat") if height is None else height
    drop = max(0.0, rig.h["thigh.L"].z - seat) if seat else 0
    frames = list(range(f0, f1 + 1))
    rows, loc = {}, []
    for f in frames:
        t = f / r
        shift = (math.sin(t * .83 + ph[0]) + .6 * math.sin(t * .39 + ph[1])) * .016 * leg / .8 * energy * (0 if seat else 1)
        br = math.sin(t * 1.55 + ph[2])
        off = Vector((shift, .0 if not seat else drop * .55, -.007 * leg - abs(shift) * .12 - drop))
        tilt = shift / leg * 95
        D = {"hips": rot("y", -tilt * .9) @ rot("z", 1.2 * math.sin(t * .5 + ph[3]) * energy)}
        lean = 1.5 if not seat else 4
        D["spine"] = rot("y", tilt * .4) @ rot("x", lean * .5)
        D["chest"] = rot("y", tilt * .7) @ rot("x", lean - .9 * br) @ rot("z", 1.0 * math.sin(t * .61 + ph[4]) * energy)
        D["neck"] = rot("x", lean * .5 + .3 * br)
        D["head"] = rot("z", 2.4 * math.sin(t * .47 + ph[5]) * energy) @ rot("x", 1.2 * math.sin(t * .71 + ph[6])) @ rot("y", 1.4 * math.sin(t * .36 + ph[7]) * energy)
        hp = rig.h["hips"] + off
        for sd, s in ((1, "L"), (-1, "R")):
            an = rig.h[f"foot.{s}"] + (Vector((0, -.30 * leg if drop > .1 * leg else 0, 0)) if seat else Vector((sd * .010 * leg, 0, 0)))
            hj = hp + D["hips"] @ (rig.h[f"thigh.{s}"] - rig.h["hips"])
            D[f"thigh.{s}"], D[f"shin.{s}"] = rig.ik(f"thigh.{s}", f"shin.{s}", hj, an, rot("z", sd * 9) @ FWD)
            D[f"foot.{s}"] = D[f"toe.{s}"] = rot("z", sd * 9)
        row = {b: rig.basis(b, d, D.get(rig.par[b], IDENT) if rig.par[b] else IDENT) for b, d in D.items()}
        for s, k in (("L", 0), ("R", 1)):
            a = rest_arm(rig, s)
            a[f"shoulder.{s}"] = a[f"shoulder.{s}"] @ rot("x", .8 * br)
            a[f"forearm.{s}"] = a[f"forearm.{s}"] @ rot("x", -2 * math.sin(t * .8 + ph[k]))
            row |= a
        for b, q in row.items():
            rows.setdefault(b, []).append(q)
        loc.append(tuple(rig.R["hips"].inverted() @ off))
    old = {b: rig.sample(b, f0) for b in rows}
    lc = {c.array_index: c for c in fcurves(arm) if c.data_path == 'pose.bones["hips"].location'}
    l0 = [lc[i].evaluate(f0) if i in lc else arm.pose.bones["hips"].location[i] for i in range(3)]
    for i in range(len(frames)):
        w = ease(i / blend)
        if w >= 1:
            break
        for b in rows:
            rows[b][i] = old[b].slerp(rows[b][i], w)
        loc[i] = tuple(a + (b - a) * w for a, b in zip(l0, loc[i]))
    rig.write(frames, rows)
    write_curves(arm, 'pose.bones["hips"].location', frames, np.array(loc))
    root_hold(rig, f0, f1)


def root_state(rig: Rig, f):
    a = rig.arm
    out = []
    for path in ("location", "rotation_euler"):
        c = {k.array_index: k for k in fcurves(a) if k.data_path == path}
        out.append([c[i].evaluate(f) if i in c else getattr(a, path)[i] for i in range(3)])
    return out


def root_hold(rig: Rig, f0, f1):
    p, e = root_state(rig, f0)
    write_curves(rig.arm, "location", [f0, f1], np.array([p, p]))
    write_curves(rig.arm, "rotation_euler", [f0, f1], np.array([e, e]))


@tool("performance")
def idle(character: str, start: int = 1, end: int = 120, energy: float = 1) -> dict:
    """Stand (or keep sitting) and stay alive: breathing, weight shifts over planted feet, small head movement, relaxed hands.

    energy: 0.3 calm, 1 normal, 2 restless
    """
    lay_idle(rigged(character), start, end, energy)
    note_range(end)
    return {"character": character, "frames": [start, end]}


def do_turn(rig: Rig, heading: float, start: int) -> int:
    """Turn on the spot with real steps. heading: radians, rig rotation."""
    p, e = root_state(rig, start)
    diff = (heading - e[2] + math.pi) % math.tau - math.pi
    if abs(diff) < math.radians(12):
        return start
    r = fps()
    rounds = max(1, math.ceil(abs(math.degrees(diff)) / 80))
    dur = .62 * rounds
    n = int(dur * r) + 1
    lay_idle(rig, start, start + n, .4)
    lead = 1 if diff > 0 else -1  # the inside foot steps first
    rows, locs, hd = {}, [], []
    leg = rig.length("thigh.L") + rig.length("shin.L")
    base = {b: [rig.sample(b, start + i) for i in range(n)] for b in ("hips", "chest", "head")}
    for i in range(n):
        x = i / (n - 1)
        h = e[2] + diff * ease(x)
        hd.append((e[0], e[1], h))
        feet = {}
        for sd in (1, -1):
            u = x * rounds - (0 if sd == lead else .42)
            k = min(rounds - 1, max(0, math.floor(u)))
            q = min(1, max(0, (u - k) / .52))
            feet[sd] = (e[2] + diff * (k + ease(q)) / rounds - h, math.sin(math.pi * q) * .055 * leg)
        off = Vector((0, 0, -.018 * leg - .012 * leg * abs(math.sin(x * math.pi * rounds))))
        Dh = rig.delta("hips", base["hips"][i], IDENT)
        for sd, s in ((1, "L"), (-1, "R")):
            a, lift = feet[sd]
            R = rot("z", math.degrees(a) + sd * 9)
            an = rot("z", math.degrees(a)) @ rig.h[f"foot.{s}"] + Vector((0, 0, lift))
            hj = rig.h["hips"] + off + Dh @ (rig.h[f"thigh.{s}"] - rig.h["hips"])
            Dt, Ds = rig.ik(f"thigh.{s}", f"shin.{s}", hj, an, rot("z", math.degrees(a) * .5) @ FWD)
            for b, D, Dp in ((f"thigh.{s}", Dt, Dh), (f"shin.{s}", Ds, Dt), (f"foot.{s}", R @ rot("x", lift / leg * 260), Ds)):
                rows.setdefault(b, []).append(rig.basis(b, D, Dp))
        ahead = math.degrees(diff) * (ease(min(1, x * 1.5)) - ease(x))  # eyes and head lead the body
        rows.setdefault("head", []).append(base["head"][i] @ rot("y", max(-35, min(35, ahead * .6))))
        rows.setdefault("chest", []).append(base["chest"][i] @ rot("y", max(-15, min(15, ahead * .25))))
        locs.append(tuple(rig.R["hips"].inverted() @ off))
    fr = [start + i for i in range(n)]
    rig.write(fr, rows)
    write_curves(rig.arm, 'pose.bones["hips"].location', fr, np.array(locs))
    write_curves(rig.arm, "rotation_euler", fr, np.array(hd))
    return fr[-1]


@tool("performance")
def turn_to(character: str, target: str | list[float] | float, start: int = 1) -> dict:
    """Turn on the spot with small steps, head first.

    target: object, [x,y,z] to face, or a heading in degrees (0 faces -Y)
    """
    rig = rigged(character)
    p, _ = root_state(rig, start)
    if isinstance(target, (int, float)):
        h = math.radians(target)
    else:
        q = world_point(target)
        h = math.atan2(q.y - p[1], q.x - p[0]) + math.pi / 2
    end = do_turn(rig, h, start)
    note_range(end)
    return {"character": character, "frames": [start, end]}


def do_walk(rig: Rig, to, start: int, style="natural", speed=None, ground=None, stop_short=0.0, **tweak) -> dict:
    p, _ = root_state(rig, start)
    pts = [p[:2]]
    raw = to if isinstance(to, (list, tuple)) and to and isinstance(to[0], (list, tuple, str)) else [to]
    for q in raw:
        w = world_point(q) if isinstance(q, str) or len(q) == 3 else Vector((*q, 0))
        pts.append((w.x, w.y))
    if stop_short:
        a, b = np.array(pts[-2]), np.array(pts[-1])
        ln = np.linalg.norm(b - a)
        pts[-1] = tuple(b - (b - a) / max(ln, 1e-6) * min(stop_short, ln * .95))
    h = math.atan2(pts[1][1] - p[1], pts[1][0] - p[0]) + math.pi / 2
    start = do_turn(rig, h, start)
    rig.arm.pop("kf_seat", None)
    out = mo.walk(rig, pts, start, fps(), style, speed, mo.ground_from(ground), **tweak)
    return {"start": start, **out}


@tool("performance")
def walk_to(character: str, to: str | list, start: int = 1, style: Style = "natural", speed: float | None = None,
            ground: str | None = None, stop_short: float = 0, tweak: dict | None = None) -> dict:
    """Walk or run to a place like a person: planned footsteps that never slide, heel-to-toe roll, pelvis, spine, arm and finger motion, natural start and stop.

    to: object name, [x,y], [x,y,z], or a list of waypoints for a curved path
    style: natural, happy, sad, tired, sneaky, confident, old, run
    speed: metres per second; default suits the style and leg length
    ground: mesh object to walk on (hills, stairs, uneven floors)
    stop_short: stop this many metres before the target
    tweak: fine control, e.g. {"step":0.9,"arm":30,"lean":5,"sway":1.2,"lift":0.15,"rise":55,"width":0.8,"head":0,"elbow":20,"crouch":0.02,"duty":0.62}; "human" 0-1 sets how uneven and relaxed the walk is (1 = a person, 0 = perfectly regular), "give" how much the knees take the weight, "seed" picks another person
    """
    rig = rigged(character)
    if bad := set(tweak or {}) - {*mo.GAITS["natural"], "hop", "first", "human", "seed", "give"}:
        raise ToolError(f"Unknown gait settings: {', '.join(bad)}. Available: {', '.join([*mo.GAITS['natural'], 'hop', 'first', 'human', 'seed', 'give'])}")
    if ground:
        obj(ground, "MESH")
    out = do_walk(rig, to, start, style, speed, ground, stop_short, **(tweak or {}))
    note_range(out["end"])
    update()
    return {"character": character, "style": style, **out}


@tool("character")
def spring_bones(character: str, start: int = 1, end: int | None = None, bones: list[str] | None = None, stiffness: float = 1,
                 damping: float = 1, wind: float = 0) -> dict:
    """Let hair tails, scarf ends or any other bones swing and settle from the body's own motion. Call it last, when the performance is finished.

    bones: default: every hair, scarf, tail, ear or cape bone. Chains are followed from the root outwards
    stiffness: above 1 returns faster, below 1 hangs looser
    wind: metres per second squared, from the front
    """
    arm = obj(character, "ARMATURE")
    soft = ("hair", "scarf", "tail", "ear", "cape", "cloth")
    names = bones or [b.name for b in arm.data.bones if b.name.split(".")[0].lower() in soft]
    if not names:
        raise ToolError(f"'{character}' has no loose bones. Give their names in bones")
    if bad := [n for n in names if n not in arm.data.bones]:
        raise ToolError(f"No bones named {', '.join(bad)} on '{character}'")
    names.sort(key=lambda n: len(arm.data.bones[n].parent_recursive))
    s = bpy.context.scene
    end, now = end or s.frame_end, s.frame_current
    fps = s.render.fps / s.render.fps_base
    from .animation import fcurves

    for c in [c for c in fcurves(arm) if '"' in c.data_path and c.data_path.split('"')[1] in names and c.data_path.endswith("rotation_euler")]:
        for q in [q for q in c.keyframe_points if start <= q.co.x <= end][::-1]:
            c.keyframe_points.remove(q, fast=True)
        c.update()
    for n in names:
        arm.pose.bones[n].rotation_mode, arm.pose.bones[n].rotation_euler = "XYZ", (0, 0, 0)
    roots = {n: arm.data.bones[n].parent.name for n in names if arm.data.bones[n].parent}
    fixed = sorted({p for p in roots.values() if p not in names})
    frames = list(range(int(start), int(end) + 1))
    # only the skeleton is needed: evaluating the whole scene for every frame would take minutes
    hidden = [(o, o.hide_viewport) for o in s.objects if o != arm]
    track = []
    try:
        for o, _ in hidden:
            o.hide_viewport = True
        for f in frames:
            s.frame_set(f)
            track.append((arm.matrix_world.copy(), {p: arm.pose.bones[p].matrix.copy() for p in fixed}))
    finally:
        for o, v in hidden:
            o.hide_viewport = v
        s.frame_set(now)
    data = arm.data.bones
    local = {n: (data[roots[n]].matrix_local.inverted() if n in roots else Matrix()) @ data[n].matrix_local for n in names}
    ln = {n: data[n].length for n in names}
    k0, sub = 70 * stiffness, 4
    dt = 1 / fps / sub
    tip, vel, rows, prev_root = {}, {}, {n: [] for n in names}, None
    for mw, par in track:
        done_ = {}
        at = mw.translation
        cut = prev_root is not None and (at - prev_root).length > .5  # a jump to another place, not a movement
        prev_root = at.copy()
        for n in names:
            up = done_.get(roots.get(n)) or (mw @ par[roots[n]] if n in roots else mw)
            m = up @ local[n]
            head, rest = m.translation, m @ Vector((0, ln[n], 0))
            L_ = (rest - head).length
            if n not in tip or cut:
                tip[n], vel[n] = rest.copy(), Vector()
            depth = names.index(n) if n.split(".")[0] == "scarf" else 0
            k, c = k0 / (1 + .5 * depth), 7.5 * damping
            for _ in range(sub):
                acc = (rest - tip[n]) * k - vel[n] * c + Vector((0, wind, 0))
                vel[n] += acc * dt
                tip[n] += vel[n] * dt
                d = tip[n] - head
                tip[n] = head + d.normalized() * L_  # hair does not stretch
            d = tip[n] - head
            far = (rest - head).angle(d, 0)
            if far > .95:  # never folds back on itself
                d = (rest - head).slerp(d, .95 / far)
                tip[n], vel[n] = head + d.normalized() * L_, vel[n] * .5
            a = m.to_3x3().inverted() @ d
            if n.startswith("scarf"):  # it hangs in front of the body, never inside it
                w = mw.to_3x3().inverted() @ (d - (rest - head))
                if w.y > 0:
                    w.y *= .12
                    d = (rest - head) + mw.to_3x3() @ w
                    a = m.to_3x3().inverted() @ d
            q = Vector((0, 1, 0)).rotation_difference(a.normalized())
            rows[n].append(q)
            done_[n] = m @ q.to_matrix().to_4x4()
    for n in names:
        prev, vals = None, []
        for q in rows[n]:
            prev = q.to_euler("XYZ", prev) if prev else q.to_euler("XYZ")
            vals.append(tuple(prev))
        write_curves(arm, f'pose.bones["{n}"].rotation_euler', frames, np.array(vals))
    update()
    return {"character": character, "bones": names, "frames": [frames[0], frames[-1]]}


def body_shift(rig: Rig, start, end, off_fn, lean_fn) -> None:
    """Move the pelvis (armature space offset) with both feet planted, leaning the spine."""
    fr = list(range(start, end + 1))
    base = {b: [rig.sample(b, f) for f in fr] for b in ("spine", "chest", "neck", "head")}
    rows, locs = {}, []
    for i, f in enumerate(fr):
        off, lean, lift = Vector(off_fn(f)), lean_fn(f), 0
        if off.z > 0:
            lift = off.z
        Dh = rot("x", lean * .45)
        for sd, s in ((1, "L"), (-1, "R")):
            an = rig.h[f"foot.{s}"] + Vector((sd * .01, 0, lift))
            hj = rig.h["hips"] + off + Dh @ (rig.h[f"thigh.{s}"] - rig.h["hips"])
            Dt, Ds = rig.ik(f"thigh.{s}", f"shin.{s}", hj, an, rot("z", sd * 12) @ FWD)
            toe = 48 * min(1, lift / .10)
            for b, D, Dp in ((f"thigh.{s}", Dt, Dh), (f"shin.{s}", Ds, Dt), (f"foot.{s}", rot("z", sd * 9) @ rot("x", toe), Ds)):
                rows.setdefault(b, []).append(rig.basis(b, D, Dp))
        rows.setdefault("hips", []).append(rig.basis("hips", Dh, IDENT))
        rows.setdefault("spine", []).append(base["spine"][i] @ rot("x", lean * .3))
        rows.setdefault("chest", []).append(base["chest"][i] @ rot("x", lean * .3))
        rows.setdefault("neck", []).append(base["neck"][i] @ rot("x", -lean * .3))
        rows.setdefault("head", []).append(base["head"][i] @ rot("x", -lean * .45))
        locs.append(tuple(rig.R["hips"].inverted() @ off))
    rig.write(fr, rows)
    write_curves(rig.arm, 'pose.bones["hips"].location', fr, np.array(locs))


def ramp(points):
    """Eased piecewise curve: [(frame, value), ...]"""
    def f(x):
        if x <= points[0][0]:
            return points[0][1]
        for (a, u), (b, v) in zip(points, points[1:]):
            if x <= b:
                return u + (v - u) * ease((x - a) / max(b - a, 1e-6))
        return points[-1][1]
    return f


def do_jump(rig: Rig, start: int, height=.28) -> int:
    r = fps()
    leg = rig.length("thigh.L") + rig.length("shin.L")
    height *= leg / .8
    air = 2 * math.sqrt(2 * height / 9.81)
    a, b = start + .34 * r, start + (.34 + .13) * r
    c, end = b + air * r, int(b + (air + .55) * r)
    lay_idle(rig, start, end, .3)
    low = -.24 * leg

    def off(f):
        if f < b:
            return 0, .02 * leg, ramp([(start, -.007 * leg), (a, low), (b, .0)])(f)
        if f < c:
            t = (f - b) / r
            return 0, 0, math.sqrt(2 * 9.81 * height) * t - 9.81 / 2 * t * t
        return 0, .02 * leg, ramp([(c, 0), (c + .16 * r, low * .8), (end, -.007 * leg)])(f)

    body_shift(rig, start, end, off, ramp([(start, 0), (a, 30), (b, -4), (c, 4), (c + .16 * r, 24), (end, 0)]))
    back = P((.12, -.45, -.80), (0, -.3, -1), (-.6, -.4, 0), "relaxed")
    up = P((.35, .35, .70), (.1, .3, 1), (-.3, 1, 0), "open", (.8, 0, -.4))
    dn = P((.30, .45, -.60), (.1, .6, -.6), (-.5, 0, -.6), "cup")
    for s in "LR":
        fn = arm_track(rig, s, [(start, back), (a, back), (b + .08 * r, up), (c, up), (c + .2 * r, dn), (end, dn)])
        overlay(rig, start, end, fn, fade_in=int(.25 * r), fade_out=int(.3 * r))
    return end


def do_bend(rig: Rig, start: int, depth=.34, lean=48, hold=.5, down=.7) -> int:
    r = fps()
    leg = rig.length("thigh.L") + rig.length("shin.L")
    a, b = start + down * r, start + (down + hold) * r
    end = int(b + .75 * r)
    lay_idle(rig, start, end, .4)
    z = ramp([(start, -.007 * leg), (a, -depth * leg), (b, -depth * leg), (end, -.007 * leg)])
    body_shift(rig, start, end, lambda f: (0, -z(f) * .30, z(f)), ramp([(start, 0), (a, lean), (b, lean), (end, 0)]))
    return end


def do_sit(rig: Rig, start: int, height: float, stand=False) -> int:
    r = fps()
    n = int(1.15 * r)
    end = start + n
    lay_idle(rig, start, end, .3)
    if stand:
        rig.arm.pop("kf_seat", None)
    else:
        rig.arm["kf_seat"] = float(height)
    lay_idle(rig, start, end, .3, blend=n)
    wave = ramp([(start, 0), (start + n * .5, 26), (end, 0)])
    overlay(rig, start, end, lambda f: {"spine": rot("x", wave(f) * .5), "chest": rot("x", wave(f) * .5), "head": rot("x", -wave(f) * .5)}, 1, 1, additive=True)
    return end


def head_motion(rig: Rig, start: int, kind: str) -> int:
    r = fps()
    if kind == "nod":
        v = ramp([(start, 0), (start + .16 * r, -3), (start + .34 * r, 15), (start + .54 * r, -2), (start + .74 * r, 11), (start + 1.0 * r, 0)])
        fn, end = (lambda f: {"head": rot("x", v(f)), "neck": rot("x", v(f) * .35)}), int(start + 1.0 * r)
    elif kind == "shake":
        v = ramp([(start, 0), (start + .22 * r, 20), (start + .50 * r, -22), (start + .78 * r, 18), (start + 1.04 * r, -12), (start + 1.3 * r, 0)])
        fn, end = (lambda f: {"head": rot("y", v(f)), "neck": rot("y", v(f) * .3)}), int(start + 1.3 * r)
    elif kind == "bow":
        v = ramp([(start, 0), (start + .75 * r, 34), (start + 1.15 * r, 34), (start + 1.9 * r, 0)])
        fn, end = (lambda f: {"spine": rot("x", v(f) * .6), "chest": rot("x", v(f) * .55), "head": rot("x", v(f) * .3)}), int(start + 1.9 * r)
    elif kind == "sigh":
        v = ramp([(start, 0), (start + .55 * r, -5), (start + 1.3 * r, 9), (start + 1.8 * r, 8), (start + 2.4 * r, 0)])
        fn, end = (lambda f: {"chest": rot("x", v(f)), "head": rot("x", v(f) * 1.1), "shoulder.L": rot("x", -v(f) * .7), "shoulder.R": rot("x", -v(f) * .7)}), int(start + 2.4 * r)
    else:  # tilt
        v = ramp([(start, 0), (start + .45 * r, 13), (start + 1.3 * r, 13), (start + 1.8 * r, 0)])
        fn, end = (lambda f: {"head": rot("z", v(f)), "neck": rot("z", v(f) * .3)}), int(start + 1.8 * r)
    overlay(rig, start, end, fn, 1, 1, additive=True)
    return end


@tool("performance")
def body_action(character: str, action: Literal["jump", "crouch", "pick_up", "sit", "stand_up", "nod", "shake_head", "bow", "sigh", "tilt_head"],
                start: int = 1, target: str | list[float] | None = None, seat_height: float = 0.45) -> dict:
    """Whole-body actions with weight: anticipation, planted feet, follow-through.

    target: for pick_up, the object the hand reaches for (then use hold_object)
    seat_height: metres, for sit
    """
    end = do_action(rigged(character), action, start, target, seat_height)
    note_range(end)
    return {"character": character, "action": action, "frames": [start, end]}


def do_action(rig, action, start, target=None, seat_height=.45) -> int:
    if action == "jump":
        return do_jump(rig, start)
    if action == "crouch":
        return do_bend(rig, start, .42, 34, 1.0)
    if action == "pick_up":
        end = do_bend(rig, start, .50, 62, .55)
        if target is not None:
            r = fps()
            now = at_frame(start + int(.85 * r))
            p = world_point(target)
            m = rig.arm.matrix_world @ rig.arm.pose.bones["chest"].matrix @ rig.arm.data.bones["chest"].matrix_local.inverted()
            q = m.inverted() @ p
            bpy.context.scene.frame_set(now)
            for s, sg in (("L", 1), ("R", -1)):
                v = q - rig.h[f"upper_arm.{s}"]
                A = rig.length(f"upper_arm.{s}") + rig.length(f"forearm.{s}")
                d = v.normalized()
                d = Vector((d.x * sg, -d.y, d.z))
                w = d * min(.985, max(.3, (v.length - rig.length(f"hand.{s}")) / A))
                hold_ = P((-.24, .52, -.26), (-.5, .8, .1), (-.4, -.35, 1), "cup")
                fn = arm_track(rig, s, [(start, P(w * .6, d, (-1, 0, .1), "open")), (start + .75 * r, P(w, d, (-1, 0, .15), "open")),
                                        (start + 1.05 * r, P(w, d, (-1, 0, .3), "cup")), (start + 1.75 * r, hold_), (end, hold_)])
                overlay(rig, start, end, fn, fade_in=int(.5 * r), fade_out=0)
        return end
    if action in ("sit", "stand_up"):
        return do_sit(rig, start, seat_height, action == "stand_up")
    kind = {"nod": "nod", "shake_head": "shake", "bow": "bow", "sigh": "sigh", "tilt_head": "tilt"}[action]
    return head_motion(rig, start, kind)


@tool("performance")
def hold_object(character: str, object: str, start: int, end: int | None = None, hand: Literal["L", "R", "both"] = "R",
                offset: list[float] | None = None, blend: float = .15) -> dict:
    """Put an object in a character's hand from `start` until `end`; it follows the palm.

    hand: both = carried between the two hands
    offset: metres from the grip point, in world axes at the start
    blend: seconds to travel into and out of the hand; 0 snaps, for a cut
    """
    rig, o = rigged(character), obj(object)
    c = o.constraints.new("COPY_LOCATION")
    c.name = f"hold {character}"
    c.target, c.subtarget, c.head_tail = rig.arm, f"middle.1.{'R' if hand == 'both' else hand}", .2
    cs = [c]
    if hand == "both":
        d = o.constraints.new("COPY_LOCATION")
        d.name, d.target, d.subtarget, d.head_tail, d.influence = f"hold {character} L", rig.arm, "middle.1.L", .2, .5
        cs.append(d)
    if offset:
        d = o.constraints.new("LIMIT_LOCATION")
        o.constraints.remove(d)
        o.delta_location = vec3(offset)
        for x in cs[:1]:
            x.use_offset = False
    r = fps()
    for x in cs:
        full = x.influence
        lead = max(blend * r, 1)
        for f, v in ((start - lead, 0), (start, full), *(((end, full), (end + lead, 0)) if end else ())):
            x.influence = v
            key(x, "influence", f)
    update()
    return {"object": object, "held_by": character, "frames": [start, end]}


# ---- gaze

def do_look(rig: Rig, target, start: int, end: int, amount=1.0, seed=0) -> None:
    """Eyes jump first, the head follows and settles with the eyes re-centred, the chest helps a little."""
    r = fps()
    s = bpy.context.scene
    now = s.frame_current
    frames = list(range(start, end + 1))
    rng = np.random.default_rng(seed + start)
    sac, nxt, cur = [], 0, (0, 0)
    for f in frames:  # tiny fixational jumps, as living eyes make
        if f >= nxt:
            cur, nxt = (rng.normal(0, .9), rng.normal(0, .6)), f + rng.uniform(.5, 1.7) * r
        sac.append(cur)
    # body orientation without the head, sampled sparsely
    samp = sorted({start, end, *range(start, end, 3)})
    ang = []
    follow = isinstance(target, str)
    pt = None if follow else world_point(target)
    for f in samp:
        s.frame_set(f)
        p = world_point(target) if follow else pt
        a = rig.arm
        M = a.matrix_world @ a.pose.bones["chest"].matrix @ a.data.bones["chest"].matrix_local.inverted()
        eye = a.matrix_world @ a.pose.bones["head"].head
        up = a.matrix_world.to_quaternion() @ Vector((0, 0, rig.length("head") * .55))
        v = (M.to_quaternion().inverted() @ (p - eye - up)).normalized()
        ang.append((math.degrees(math.atan2(v.x, -v.y)), math.degrees(math.asin(max(-1, min(1, v.z))))))
    s.frame_set(now)
    yaw = np.interp(frames, samp, np.degrees(np.unwrap(np.radians([a[0] for a in ang]))))
    pit = np.interp(frames, samp, [a[1] for a in ang])

    HEAD = ("chest", "neck", "head")
    came = {b: rig.sample(b, max(1, start - 1)) for b in HEAD}  # where an earlier look or gesture left the head
    left = {}  # what is still to turn from there

    def fn(f):
        i = f - start
        y, p = max(-95, min(95, yaw[i])), max(-45, min(50, pit[i]))
        kh = ease((i / r - .10) / .42) * amount
        ke = ease(i / r / .09) * amount
        hy, hp_ = y * .72 * kh, p * .62 * kh
        ey, ep = y * ke - hy, p * ke - hp_
        for b in ("neck", "head"):  # the eyes make up for a head that is still on its way
            if b in left:
                o = Quaternion().slerp(left[b], away(i)).to_euler()
                ey, ep = ey - math.degrees(o.y), ep + math.degrees(o.x)
        ey, ep = max(-30, min(30, ey)) + sac[i][0], max(-20, min(20, ep)) + sac[i][1]
        ch = max(-18, min(18, y * .15 * kh))
        # yaw about the bone's own up axis (y), pitch about x; + yaw looks to the character's left
        head = rot("y", hy * .62) @ rot("x", -hp_ * .65)
        neck = rot("y", hy * .38) @ rot("x", -hp_ * .35)
        out = {"chest": rot("y", ch), "neck": neck @ rot("y", -ch * .5), "head": head @ rot("y", -ch * .5)}
        for b in ("eye.L", "eye.R"):
            D = rot("z", ey) @ rot("x", -ep)
            out[b] = rig.basis(b, D, Quaternion())
        return out

    def away(i):
        return 1 - ease((i / r - .04) / .42)

    old = {b: rig._curves().get(b) for b in HEAD}
    held = {b: [rig.sample(b, f) if old[b] else Quaternion() for f in frames] for b in old}
    calm = {b: [Quaternion().slerp(q, .75) for q in held[b]] for b in HEAD}  # keep the body's own rhythm underneath
    first = fn(start)
    cuts = {m.frame for m in s.timeline_markers if m.camera}
    if not cuts & {start - 1, start}:  # nobody sees a jump across a cut
        left.update({b: came[b] @ (calm[b][0] @ first[b]).inverted() for b in HEAD})
    rows = {}
    for i, f in enumerate(frames):
        d = fn(f)
        for b in HEAD:
            rows.setdefault(b, []).append(Quaternion().slerp(left.get(b, Quaternion()), away(i)) @ calm[b][i] @ d[b])
        for b in ("eye.L", "eye.R"):
            rows.setdefault(b, []).append(d[b])
    e0 = {b: rig.sample(b, start) for b in ("eye.L", "eye.R")}
    for b in e0:
        for i in range(min(3, len(frames))):
            rows[b][i] = e0[b].slerp(rows[b][i], (i + 1) / 3)
    # then ease back into whatever the body does next
    out = end + round(.45 * r)
    cut = min((c for c in cuts if end < c <= out), default=0)  # no time to turn back before a cut: hold the look
    after = list(range(end + 1, min(cut - 1 if cut else out, s.frame_end) + 1))
    back = {}
    for b in HEAD:
        if after and old[b] and any(c and c.keyframe_points[-1].co.x > end for c in old[b]):
            body = [rig.sample(b, f) for f in after]
            off = rows[b][-1] @ body[0].inverted()
            back[b] = [Quaternion().slerp(off, 1 if cut else 1 - ease((i + 1) / (len(after) + 1))) @ q for i, q in enumerate(body)]
    rig.write(frames, rows)
    if back:
        rig.write(after, back)


@tool("performance")
def look_at(character: str, target: str | list[float], start: int = 1, end: int | None = None, amount: float = 1) -> dict:
    """Look at something: eyes first, then head, with living micro-movements. Follows moving objects. Apply after walking and gestures.

    target: object, character name (their face) or [x,y,z]
    end: last frame of the look; default the scene's end
    """
    end = end or max(bpy.context.scene.frame_end, start + 24)
    do_look(rigged(character), target, start, end, amount)
    return {"character": character, "target": target, "frames": [start, end]}


# ---- speech

MEANING = [  # words that call for a particular gesture
    (r"\b(hello|hi|hey|goodbye|bye|farewell)\b", "wave"), (r"\b(big|huge|enormous|whole|everything|everyone|world|sky)\b", "big"),
    (r"\b(tiny|small|little)\b", "small"), (r"\b(i|me|my|mine|myself|heart|love)\b", "heart"), (r"\b(you|your|yours|here|take|give|please)\b", "offer"),
    (r"\b(think|wonder|remember|idea|maybe|perhaps)\b", "think"), (r"\b(stop|wait|don't)\b", "stop"), (r"\b(up|above|star|stars|moon)\b", "point_up"),
    (r"\b(yes!|hooray|hurray|did it|yay)\b", "cheer"), (r"\b(come|follow)\b", "beckon"),
]


def carrying(arm, start: int, end: int) -> set:
    """Hands that hold something at any point between two frames."""
    out = set()
    for o in bpy.context.scene.objects:
        for c in o.constraints:
            if c.name.startswith("hold ") and getattr(c, "target", None) == arm and c.subtarget:
                cu = next((x for x in fcurves(o) if x.data_path == c.path_from_id("influence")), None)
                if any((cu.evaluate(f) if cu else c.influence) > .4 for f in range(start, end + 1, 3)):
                    out.add(c.subtarget[-1])
    return out


def do_speak(rig: Rig, text, audio, start, emotion, intensity, gestures, voice: dict, seed, strength) -> dict:
    """voice: arguments for voice_say, from cast()"""
    arm = rig.arm
    r = fps()
    ft, words = None, []
    if audio is None and text is None:
        raise ToolError("Give text, audio or both")
    if audio is None:
        try:
            audio = voice_say(text, emotion=emotion if emotion in VOICE_MOOD or emotion in vo.EMOTIONS else "neutral", **voice)["path"]
        except ToolError as e:
            if "No speech engine" not in str(e):
                raise
            audio = None  # no engine: silent performance timed from the text
    if text:
        text, cue = vo.cues(text)
        if emotion == "neutral" and cue.get("emotion") in EXPRESSIONS:
            emotion = cue["emotion"]
    if audio:
        audio = existing(audio)
        x, sr = sp.load_wav(audio)
        if len(x) < sr * .1:
            raise ToolError(f"{audio} is too short to hold speech")
        ft = sp.features(x, sr)
        known = spoken(audio)
        lang = known.get("language") or voice.get("language")
        words = [w for w, _ in sp.words_of(text or "")]
        if words and known.get("ipa") and known.get("text") == text:
            ph = sp.timed_ipa(known["ipa"], len(words))
        elif words and sp.is_english(text, lang):
            seq, words = sp.sequence(text)
            ph = sp.align(ft, seq)
        elif words and (sym := vo.ipa(text, lang or "en")):
            seq, words = sp.ipa_sequence(sym, text)
            ph = sp.align(ft, seq)
        else:
            words = []
            ph = sp.recognise(ft)
    else:
        words = [w for w, _ in sp.words_of(text)]
        ph = sp.plan_text(text, 165 * voice.get("speed", 1))
    cur = sp.mouth_curves(ph, r, ft["loud"] if ft else None, intensity)
    t = cur.pop("_t")
    n = len(t)
    rng = np.random.default_rng(seed + start)
    acc = sp.accents(ft, ph, words) if words else []
    if ft is not None and not words:  # no transcript: loudness peaks stand in for stressed words
        L = np.convolve(ft["loud"], np.hanning(15) / 7, "same")
        acc = [{"word": "", "start": i / 100, "end": i / 100 + .2, "time": i / 100, "score": .8} for i in range(8, len(L) - 8) if L[i] == L[i - 8:i + 9].max() and L[i] > .8]
    strong = sorted((a for a in acc if a["score"] > .62), key=lambda a: a["time"])
    base = base_face(arm, emotion, strength)
    mouth = {k: np.full(n, v) for k, v in base.items()}
    talk = np.zeros(n)
    for p, _, s, e in ph:
        if p != "sil":
            talk = np.maximum(talk, np.clip(1 - np.maximum(np.maximum(s - .08 - t, t - e - .12), 0) / .12, 0, 1))
    for k in ("smile.L", "smile.R", "frown.L", "frown.R"):  # the mood stays visible but makes room for the words
        mouth[k] = mouth[k] * (1 - talk * .40)
    for k in ("jaw_open", "wide", "round", "press", "f_lip", "upper_up", "tongue_up"):
        mouth[k] = np.clip(mouth[k] * (1 - talk) + cur[k] * (talk if k not in ("press", "f_lip") else 1), 0, 1.15)
    # brows and squints ride the stress of the voice
    brow = sum((np.exp(-((t - a["time"] + .04) / .13) ** 2) * min(1, a["score"]) for a in strong[::2]), np.zeros(n))
    for s in "LR":
        mouth[f"brow_up.{s}"] = mouth[f"brow_up.{s}"] + brow * .42 * intensity
    gaps = [a["end"] for a, b in zip(acc, acc[1:]) if b["start"] - a["end"] > .16]  # people blink at phrase ends
    bl = sorted(gaps + [b for b in blink_times(t[-1], rng, 3.0) if all(abs(b - g) > .9 for g in gaps)])
    c = blink_curve(n, bl, r)
    for s in "LR":
        mouth[f"blink.{s}"] = np.maximum(mouth[f"blink.{s}"], c)
    end = start + n - 1
    face_write(arm, start, mouth)
    # the head dips into stressed syllables and tilts with phrases
    amp = np.zeros(n)
    for i, a in enumerate(strong):
        amp += np.exp(-((t - a["time"] - .05) / .11) ** 2) * min(1.1, a["score"]) * (4.2 if i % 2 == 0 else 2.6)
        amp -= np.exp(-((t - a["time"] + .17) / .11) ** 2) * 1.3
    tilt = 2.6 * np.sin(t * 1.1 + rng.uniform(0, 6)) + 1.6 * np.sin(t * 2.3 + rng.uniform(0, 6))
    turn = 3.0 * np.sin(t * .8 + rng.uniform(0, 6))

    def nod(f):
        i = min(n - 1, max(0, f - start))
        q = rot("x", amp[i] * intensity) @ rot("z", tilt[i] * intensity) @ rot("y", turn[i] * intensity)
        return {"head": q, "neck": rot("x", amp[i] * .35 * intensity), "chest": rot("x", amp[i] * .22 * intensity) @ rot("y", turn[i] * .3)}

    overlay(rig, start, end, nod, 6, 8, additive=True)
    done = []
    full = carrying(rig.arm, start, end)
    hands = [h for h in "RL" if h not in full]
    if gestures and hands:  # nobody waves a full cup about: only a free hand talks
        free, side = 0.0, hands[0]
        low = [w.lower() for w in words]
        for a in strong:
            if a["time"] < free or a["time"] > t[-1] - .15:
                continue
            i = next((i for i, w in enumerate(words) if w == a["word"]), None)
            g = "beat"
            near = " ".join(low[max(0, (i or 0) - 1): (i or 0) + 2]) if i is not None else ""
            for pat, name in MEANING:
                if re.search(pat, near):
                    g = name
                    break
            if done and g == done[-1]["gesture"] and g != "beat":
                g = "beat"
            lead = .44 if g != "beat" else .46  # the stroke lands on the stressed syllable
            f = max(start, int(start + (a["time"] - lead) * r))
            hold = .25 if g != "beat" else .10
            e = do_gesture(rig, g, f, side, hold=hold, seed=seed, fade_out=.5)
            done.append({"word": a["word"], "gesture": g, "frame": f})
            free = (e - start) / r - .20
            if g == "beat":
                side = hands[(hands.index(side) + 1) % len(hands)]
    if audio:
        remember_audio(audio, start)
    note_range(end)
    return {"start": start, "end": end, "seconds": round(float(t[-1]), 2), "audio": audio,
            "words": [{"word": a["word"], "frame": round(start + a["start"] * r)} for a in acc if a["word"]], "gestures": done}


@tool("performance")
def speak(character: str, text: str | None = None, audio: str | None = None, start: int = 1, emotion: str = "neutral",
          intensity: float = 1, gestures: bool = True, voice: str | None = None, speed: float | None = None, pitch: float | None = None,
          strength: float = 0.8, seed: int = 0, language: str | None = None, style: dict | None = None,
          size: float | None = None) -> dict:
    """Make a character speak: lip sync from the actual voice, plus brows, blinks, head and hand movement on the stressed words.

    text: what is said, with cues if wanted: '[whispers] I *believe* in you.' With audio, it is aligned to the recording, which gives the most exact lip sync
    audio: a recorded voice (wav, mp3, m4a, ...). Without it the text is spoken by voice_say
    emotion: any face_set expression, held under the speech and heard in the voice
    intensity: 0.6 mumbling, 1 normal, 1.3 theatrical
    voice, speed, pitch, size, language, style: for voice_say; what is left out comes from voice_cast
    strength: how strong the emotion shows
    """
    rig = rigged(character)
    face_rig(character)
    out = do_speak(rig, text, audio, start, emotion, intensity, gestures, cast(rig.arm, voice=voice, speed=speed, pitch=pitch, language=language, style=style, size=size), seed, strength)
    update()
    return {"character": character, **out}


# ---- stage directions

VERBS = [  # pattern -> (kind, value); first match wins
    (r"\b(says?|asks?|whispers?|shouts?|replies|answers|calls out|exclaims?)\b", ("say", None)),
    (r"\b(runs?|sprints?|races|dashes)\b", ("walk", "run")), (r"\b(sneaks?|tiptoes?|creeps?)\b", ("walk", "sneaky")),
    (r"\b(strides?|marches|struts?)\b", ("walk", "confident")), (r"\b(shuffles?|trudges?|plods?)\b", ("walk", "tired")),
    (r"\b(skips?|bounces)\b", ("walk", "happy")), (r"\b(walks?|goes|moves?|steps?|strolls?|wanders?|comes)\b", ("walk", "natural")),
    (r"\bpicks? up\b|\bgrabs?\b|\blifts?\b", ("act", "pick_up")), (r"\bstands? up\b|\bgets? up\b|\brises\b", ("act", "stand_up")),
    (r"\bsits?( down)?\b", ("act", "sit")), (r"\bjumps?\b|\bleaps?\b|\bhops\b", ("act", "jump")), (r"\bcrouches\b|\bkneels?\b|\bducks?\b", ("act", "crouch")),
    (r"\bnods?\b", ("act", "nod")), (r"\bshakes? (his|her|their|the|its) head\b", ("act", "shake_head")), (r"\bbows?\b", ("act", "bow")),
    (r"\bsighs?\b", ("act", "sigh")), (r"\btilts? (his|her|their|the|its) head\b", ("act", "tilt_head")),
    (r"\bturns?( around)?\b", ("turn", None)), (r"\b(looks?|gazes?|stares?|glances?|watches)\b", ("look", None)),
    (r"\bpoints?\b", ("gesture", "point")), (r"\breaches?\b", ("gesture", "reach")), (r"\bwaves?\b", ("gesture", "wave")),
    (r"\bshrugs?\b", ("gesture", "shrug")), (r"\bclaps?\b", ("gesture", "clap")), (r"\bcheers?\b|\bcelebrates?\b", ("gesture", "cheer")),
    (r"\bthinks?\b|\bponders?\b", ("gesture", "think")), (r"\bbeckons?\b", ("gesture", "beckon")), (r"\bgasps?\b", ("gesture", "gasp")),
    (r"\boffers?\b|\bholds? out\b", ("gesture", "offer")), (r"\bsalutes?\b", ("gesture", "salute")), (r"\bpleads?\b|\bbegs?\b|\bprays?\b", ("gesture", "plead")),
    (r"\bthumbs up\b", ("gesture", "thumbs_up")), (r"\bhands? on (his|her|their) (heart|chest)\b", ("gesture", "heart")),
    (r"\bhands? on (his|her|their) hips\b", ("gesture", "hips")), (r"\bwaits?\b|\bpauses?\b", ("wait", None)),
    (r"\b(smiles?|grins?|beams)\b", ("face", "happy")), (r"\blaughs?\b", ("face", "joy")), (r"\bfrowns?\b|\bscowls?\b", ("face", "angry")),
    (r"\bcries\b|\bweeps?\b", ("face", "sad")),
]
MOODS = {"happily": "happy", "cheerfully": "happy", "happy": "happy", "joyfully": "joy", "excitedly": "joy", "sadly": "sad", "sad": "sad", "angrily": "angry", "angry": "angry",
         "surprised": "surprised", "nervously": "afraid", "scared": "afraid", "afraid": "afraid", "tenderly": "tender", "gently": "tender", "softly": "tender", "kindly": "tender",
         "proudly": "determined", "bravely": "determined", "firmly": "determined", "thoughtfully": "thinking", "curiously": "wonder", "in wonder": "wonder", "in awe": "wonder",
         "slyly": "mischief", "sleepily": "sleepy"}
GAIT_WORDS = {"slowly": ("natural", .7), "quickly": ("natural", 1.35), "happily": ("happy", 1), "sadly": ("sad", 1), "tiredly": ("tired", 1), "proudly": ("confident", 1), "quietly": ("sneaky", 1)}


def find_target(s: str, me: str):
    m = re.search(r"\(?\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)(?:\s*,\s*(-?\d+(?:\.\d+)?))?\s*\)?", s)
    if m:
        return [float(x) for x in m.groups() if x is not None]
    low = s.lower()
    hits = [(low.find(o.name.lower()), -len(o.name), o.name) for o in bpy.data.objects
            if o.name != me and not o.name.startswith(f"{me} ") and re.search(rf"\b{re.escape(o.name.lower())}\b", low)]
    return min(hits)[2] if hits else None


def parse(script: str, me: str) -> list[dict]:
    """Plain stage directions to a list of timed actions."""
    quotes: list[str] = []

    def stash(m):
        quotes.append(m[1])
        return f" «{len(quotes) - 1}» "

    s = re.sub(r"[\"“]([^\"”]+)[\"”]", stash, script)
    s = re.sub(r"(?<=\d)\s*,\s*(?=-?\d)", ",", s)
    out = []
    pieces = re.split(r"(?:\.(?!\d)|;|\n|,\s*(?:and\s+)?then\b|\bthen\b|,\s+and\b|,\s+|\s+and\s+)", s, flags=re.I)
    for piece in pieces:
        for i, c in enumerate(re.split(r"\bwhile\b|\bas (?:she|he|they|it)\b", piece, flags=re.I)):
            c = c.strip()
            if not c:
                continue
            low = c.lower()
            q = re.search(r"«(\d+)»", c)
            mood = next((v for k, v in MOODS.items() if re.search(rf"\b{k}\b", low)), None)
            a: dict = {}
            for pat, (kind, val) in VERBS:
                if re.search(pat, low):
                    a = {"do": kind, "what": val}
                    break
            if q:
                a = {"do": "say", "text": quotes[int(q[1])]}
                if "whisper" in low:
                    a["intensity"], a["style"] = .7, {"whisper": 1}
                if "shout" in low or "exclaim" in low:
                    a["intensity"], a["style"] = 1.3, {"shout": .7}
            if not a:
                if mood:
                    a = {"do": "face", "what": mood}
                elif low in ("she", "he", "they", "it", me.lower(), "and"):
                    continue
                else:
                    raise ToolError(f"Can't act out '{c}'. Verbs I know: walk/run/sneak/skip to, turn, look at, point at, reach, wave, say \"...\", nod, shake head, "
                                    "shrug, think, clap, cheer, gasp, offer, bow, sigh, jump, crouch, sit, stand up, pick up, smile, laugh, cry, wait 2 seconds")
            if mood:
                a["mood"] = mood
            if a["do"] == "walk":
                for k, (st, sp_) in GAIT_WORDS.items():
                    if k in low:
                        a["what"], a["pace"] = st if a["what"] == "natural" else a["what"], sp_
            if a["do"] in ("walk", "turn", "look") or a.get("what") in ("point", "reach", "pick_up"):
                tg = find_target(c, me)
                if tg is None and re.search(r"\baround\b|\bback\b", low) and a["do"] == "turn":
                    tg = "around"
                if tg is None and a["do"] == "walk" and (m := re.search(r"(\d+(?:\.\d+)?)\s*(?:m\b|met)", low)):
                    tg = {"forward": float(m[1])}
                if tg is None and a["do"] == "look":
                    tg = {"up": 40} if "up" in low else {"up": -30} if "down" in low else {"side": 50} if "left" in low else {"side": -50} if "right" in low else None
                if tg is None and a.get("what") != "pick_up":
                    names = ", ".join(o.name for o in bpy.data.objects if o.parent is None and o.name != me)[:300]
                    raise ToolError(f"'{c}': where? Name an object or give coordinates like (2, -1). Objects: {names or 'none'}")
                a["target"] = tg
            if m := re.search(r"(\d+(?:\.\d+)?)\s*s(?:ec|\b)", low):
                a["seconds"] = float(m[1])
            if i:
                a["with_previous"] = True
            out.append(a)
    return out


@tool("performance")
def perform(character: str, script: str | list[dict], start: int = 1, voice: str | None = None, pitch: float | None = None, speed: float | None = None,
            ground: str | None = None, seed: int = 0) -> dict:
    """Text to acting. Write stage directions in plain words and the character plays them: walking, gestures, gaze, expressions and spoken lines with lip sync.

    script: e.g. 'She walks to the Lantern, looks up in wonder and says "Hello, little star!" Then she waves happily while saying "Goodbye!"'
    Or exact steps: [{"do":"walk","target":[2,0],"what":"happy"},{"do":"say","text":"Hi","mood":"happy","audio":"line.wav"},{"do":"gesture","what":"wave","with_previous":true},{"do":"look","target":"Pip"},{"do":"wait","seconds":1}]
    voice, pitch, speed: see voice_say; left out, the character's own voice from voice_cast
    ground: mesh to walk on
    """
    rig = rigged(character)
    arm = face_rig(character)
    say = cast(rig.arm, voice=voice, speed=speed, pitch=pitch)
    steps = parse(script, character) if isinstance(script, str) else [dict(s) for s in script]
    r = fps()
    t = start
    prev = start
    mood = "neutral"
    looks, log = [], []
    for st in steps:
        kind, what = st.get("do"), st.get("what")
        f = prev if st.get("with_previous") else t
        if "at" in st:  # explicit second, from the start of the performance
            f = int(start + float(st["at"]) * r)
        if st.get("mood") and kind != "face":
            mood = st["mood"]
            if kind != "say":
                blk = base_face(arm, mood, .8)
                face_write(arm, f, {k: np.full(int(r), v) for k, v in blk.items()}, 8)
        end = f
        tg = st.get("target")
        if kind == "walk":
            p, e = root_state(rig, f)
            if isinstance(tg, dict):
                h = e[2] - math.pi / 2
                tg = [p[0] + math.cos(h) * tg["forward"], p[1] + math.sin(h) * tg["forward"]]
            pace = st.get("pace", 1)
            g = mo.GAITS.get(what or "natural")
            if not g:
                raise ToolError(f"No walking style '{what}'. Available: {', '.join(mo.GAITS)}")
            leg = (rig.length("thigh.L") + rig.length("shin.L")) / .85
            near = .55 if isinstance(tg, str) else 0
            res = do_walk(rig, tg, f, what or "natural", st.get("speed") or g["speed"] * math.sqrt(leg) * pace, st.get("ground", ground), st.get("stop_short", near))
            end = res["end"]
        elif kind == "say":
            guess = f + int(1.0 * r)
            line = {**say, "style": {**say["style"], **(st.get("style") or {})}}
            standing = not st.get("with_previous")
            if st.get("audio") or st.get("text"):
                if standing:
                    dur = wav_seconds(existing(st["audio"])) if st.get("audio") else None
                    if dur is None:
                        try:
                            m = st.get("mood") or mood
                            st["audio"] = voice_say(st["text"], emotion=m if m in VOICE_MOOD or m in vo.EMOTIONS else "neutral", **line)["path"]
                            dur = wav_seconds(st["audio"])
                        except ToolError:
                            dur = sp.plan_text(vo.cues(st["text"])[0], 165 * say.get("speed", 1))[-1][3]
                    guess = f + int((dur + .5) * r)
                    lay_idle(rig, f, guess, .8, seed)
            res = do_speak(rig, st.get("text"), st.get("audio"), f, st.get("mood") or mood, st.get("intensity", 1), st.get("gestures", True), line, seed, .8)
            end = max(res["end"], guess) if standing else res["end"]
        elif kind == "turn":
            if tg == "around":
                h = root_state(rig, f)[1][2] + math.pi
            elif isinstance(tg, (int, float)):
                h = math.radians(tg)
            else:
                q, p = world_point(tg), root_state(rig, f)[0]
                h = math.atan2(q.y - p[1], q.x - p[0]) + math.pi / 2
            end = do_turn(rig, h, f)
        elif kind == "look":
            looks.append((f, tg, st.get("seconds")))
            end = f + int((.75 if not st.get("with_previous") else 0) * r)
            if end > f:
                lay_idle(rig, f, end, .5, seed)
        elif kind == "gesture":
            if not st.get("with_previous"):
                lay_idle(rig, f, f + int(2.4 * r), .8, seed)
            end = do_gesture(rig, what, f, st.get("side", "auto"), tg, st.get("seconds"), seed)
        elif kind == "act":
            if what in ("nod", "shake_head", "bow", "sigh", "tilt_head") and not st.get("with_previous"):
                lay_idle(rig, f, f + int(2.5 * r), .6, seed)
            end = do_action(rig, what, f, tg, st.get("seat_height", .45))
        elif kind == "face":
            mood = what
            blk = base_face(arm, what, st.get("strength", .9))
            n = int((st.get("seconds") or .9) * r)
            face_write(arm, f, {k: np.full(n, v) for k, v in blk.items()}, 8)
            if not st.get("with_previous"):
                end = f + n
                lay_idle(rig, f, end, .6, seed)
        elif kind == "wait":
            end = f + int(st.get("seconds", 1) * r)
            lay_idle(rig, f, end, .8, seed)
        else:
            raise ToolError(f"Unknown step {st}. 'do' is one of walk, say, turn, look, gesture, act, face, wait")
        log.append({"do": kind, "what": st.get("text") or what or tg, "frames": [f, end]})
        prev = f
        t = max(t, end)
    for i, (f, tg, sec) in enumerate(looks):
        end = min(int(f + sec * r) if sec else 10 ** 9, looks[i + 1][0] - 1 if i + 1 < len(looks) else t)
        if isinstance(tg, dict):
            now = at_frame(f)
            e = rig.arm.matrix_world @ rig.arm.pose.bones["head"].head
            d = rot("z", tg.get("side", 0)) @ (rot("x", -tg.get("up", 0)) @ FWD)
            tg = list(e + rig.arm.matrix_world.to_quaternion() @ d * 6)
            bpy.context.scene.frame_set(now)
        if end > f:
            do_look(rig, tg, f, end, seed=seed)
    # blinks wherever nobody spoke
    silent = [(a["frames"][0], a["frames"][1]) for a in log if a["do"] != "say"]
    for a, b in silent:
        if b - a > r:
            n = b - a + 1
            c = blink_curve(n, blink_times(n / r, np.random.default_rng(seed + a), 3.2, .3), r)
            face_write(arm, a, {f"blink.{s}": np.maximum(c, face_value(arm, f"blink.{s}", a) * (np.arange(n) < 3)) for s in "LR"}, 0)
    note_range(t)
    bpy.context.scene.frame_set(bpy.context.scene.frame_current)
    return {"character": character, "frames": [start, t], "seconds": round((t - start) / r, 2), "timeline": log}

