import math
import wave

import numpy as np
import pytest

from kinoforge.core.registry import ToolError


@pytest.fixture
def mira(kf):
    kf.character_stylized(name="Mira", age="child", hair="bob", outfit="dress")
    return "Mira"


def bone_world(name, bone, tail=False):
    import bpy

    a = bpy.data.objects[name]
    return (a.matrix_world @ (a.pose.bones[bone].tail if tail else a.pose.bones[bone].head)).copy()


def go(f):
    import bpy

    bpy.context.scene.frame_set(int(f))


@pytest.mark.parametrize("age,build,hair,outfit,extras", [("adult", "average", "long", "sweater", ["lashes"]), ("elder", "round", "short", "coat", ["beard", "glasses", "belt"]),
                                                         ("teen", "strong", "curly", "shirt", ["scarf", "freckles"]), ("child", "slim", "pigtails", "dress", []), ("adult", "slim", "bun", "dress", [])])
def test_character_variants(kf, age, build, hair, outfit, extras):
    import bpy

    r = kf.character_stylized(name="P", age=age, build=build, hair=hair, outfit=outfit, extras=extras)
    assert {"jaw_open", "blink.L", "smile.R", "press"} <= set(r["face_controls"])
    for n in r["objects"]:
        o = bpy.data.objects[n]
        if o.type == "CURVES":  # single hairs ride on a bone
            co = np.zeros(len(o.data.points) * 3)
            o.data.points.foreach_get("position", co)
            assert len(co) and np.isfinite(co).all() and o.parent and o.parent_bone, n
            continue
        co = np.zeros(len(o.data.vertices) * 3)
        o.data.vertices.foreach_get("co", co)
        assert np.isfinite(co).all()
        assert all(v.groups for v in o.data.vertices), n  # everything follows the rig
    top = max((bpy.data.objects[n].matrix_world @ v.co).z for n in r["objects"] if bpy.data.objects[n].type == "MESH" for v in bpy.data.objects[n].data.vertices)
    assert r["height"] * .97 < top < r["height"] * 1.12


def test_expressions(kf, mira):
    import bpy

    kf.face_set(character=mira, expression="happy", frame=20)
    k = bpy.data.objects["Mira face"].data.shape_keys.key_blocks
    go(20)
    assert k["smile.L"].value > .5 and k["frown.L"].value == 0
    go(1)
    assert k["smile.L"].value == 0
    with pytest.raises(ToolError, match="Available"):
        kf.face_set(character=mira, expression="hangry")


@pytest.mark.parametrize("style", ["natural", "run", "old", "sneaky"])
def test_walking_feet_do_not_slide(kf, mira, style):
    r = kf.walk_to(character=mira, to=[[1, -1.5], [2.5, -2]], style=style)
    assert r["foot_error_m"] < .02
    pts = {s: [] for s in "LR"}
    for f in range(r["start"], r["end"] + 1):
        go(f)
        for s in "LR":
            pts[s].append(bone_world(mira, f"foot.{s}", tail=True))
    for s in "LR":
        p = np.array(pts[s])
        down = p[:, 2] < np.percentile(p[:, 2], 5) + .004  # ball of the foot on the ground
        both = down[1:] & down[:-1]
        assert both.sum() >= 3
        slide = np.linalg.norm(np.diff(p[:, :2], axis=0), axis=1)[both]
        assert np.median(slide) < max(.002, .06 * r["speed"] / 24)  # a planted foot only rolls; the body moves on over it
        assert p[:, 2].min() > -.01
    import bpy

    assert (bpy.data.objects[mira].location.xy - __import__("mathutils").Vector((2.5, -2))).length < .02


def test_walks_on_hills(kf, mira):
    kf.object_add(shape="cube", name="Ramp", size=[4, 6, .2], location=[0, -3, .4], rotation=[12, 0, 0])
    r = kf.walk_to(character=mira, to=[0, -3], ground="Ramp")
    go(r["end"])
    import bpy

    assert bpy.data.objects[mira].location.z > .3


def test_reach_and_pose_hands(kf, mira):
    kf.object_add(shape="sphere", name="Ball", size=[.1] * 3, location=[-.25, -.35, .75])
    r = kf.gesture(character=mira, name="reach", target="Ball", side="R", start=1, hold=1)
    go(30)
    from mathutils import Vector

    assert (bone_world(mira, "middle.1.R") - Vector((-.25, -.35, .75))).length < .07
    kf.hand_pose(character=mira, side="L", shape="fist", frame=60)
    go(60)
    tip, palm = bone_world(mira, "index.3.L", True), bone_world(mira, "hand.L")
    fist = (tip - palm).length
    go(40)
    assert fist < (bone_world(mira, "index.3.L", True) - bone_world(mira, "hand.L")).length * .85
    assert r["frames"][1] > 30


def test_sit_jump_pick_up(kf, mira):
    go(1)
    z = bone_world(mira, "hips").z
    r = kf.body_action(character=mira, action="sit", seat_height=.3)
    go(r["frames"][1])
    assert bone_world(mira, "hips").z < z - .08
    f = r["frames"][1] + 10
    r = kf.body_action(character=mira, action="stand_up", start=f)
    r = kf.body_action(character=mira, action="jump", start=r["frames"][1] + 1)
    peak = 0
    for f in range(r["frames"][0], r["frames"][1]):
        go(f)
        peak = max(peak, bone_world(mira, "foot.L").z)
    assert peak > .15


def test_look_at(kf, mira):
    kf.look_at(character=mira, target=[2, -2, 1.5], start=1, end=60)
    go(50)
    from mathutils import Vector

    a, b = bone_world(mira, "eye.L"), bone_world(mira, "eye.L", True)
    want = (Vector((2, -2, 1.5)) - a).normalized()
    assert (b - a).normalized().angle(want) < math.radians(12)


def test_the_head_never_snaps_between_looks(kf, mira):
    import bpy

    bpy.context.scene.frame_end = 140
    for b in ("chest", "neck", "head"):  # a body that already moves: the looks are laid over it
        p = bpy.data.objects[mira].pose.bones[b]
        p.rotation_mode = "XYZ"
        for f in range(1, 141):
            p.keyframe_insert("rotation_euler", frame=f)
    kf.look_at(character=mira, target=[2, -2, .4], start=1, end=50)
    kf.look_at(character=mira, target=[-2, -2, 2.5], start=53, end=100)
    kf.look_at(character=mira, target=[2, -2, 1.5], start=101, end=130)
    was, worst = None, 0
    for f in range(20, 141):
        go(f)
        q = bpy.data.objects[mira].pose.bones["head"].matrix.to_quaternion()
        worst = max(worst, was.rotation_difference(q).angle if was else 0)
        was = q
    assert math.degrees(worst) < 14


def tone(path, spans, dur, sr=16000):
    """Buzzing vowel-like sound in the given spans, silence elsewhere."""
    t = np.arange(int(dur * sr)) / sr
    x = sum(np.sin(2 * np.pi * 130 * k * t) / k * np.exp(-((130 * k - 700) / 500) ** 2) + .3 * np.sin(2 * np.pi * 130 * k * t) / k for k in range(1, 20))
    gate = np.zeros_like(t)
    for a, b in spans:
        gate[(t > a) & (t < b)] = 1
    x = x * gate / abs(x).max() * .6
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((x * 32767).astype("<i2").tobytes())
    return str(path)


def test_lip_sync_follows_the_voice(kf, mira, tmp_path):
    import bpy

    p = tone(tmp_path / "v.wav", [(.5, 1.0), (1.6, 2.1)], 2.6)
    kf.speak(character=mira, audio=p, start=1, gestures=False)
    k = bpy.data.objects["Mira face"].data.shape_keys.key_blocks["jaw_open"]

    def jaw(t):
        go(1 + t * 24)
        return k.value

    assert min(jaw(.75), jaw(1.85)) > .3
    assert max(jaw(.15), jaw(1.32), jaw(2.55)) < .1


def test_lips_close_on_m_b_p():
    from kinoforge.core import speech

    ph = speech.plan_text("mama papa")
    c = speech.mouth_curves(ph, 24)
    for p, _, s, e in ph:
        if p in "MP":
            i = round((s + e) / 2 * 24)
            assert max(c["press"][max(0, i - 1): i + 2]) > .6 and min(c["jaw_open"][max(0, i - 1): i + 2]) < .25
    assert c["jaw_open"].max() > .3


def test_alignment_places_words(tmp_path):
    from kinoforge.core import speech


    p = tone(tmp_path / "a.wav", [(.4, .7), (1.5, 1.8)], 2.2)
    with wave.open(p) as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(10 ** 8), "<i2") / 32768
    seq, _ = speech.sequence("ah, ah")
    al = [a for a in speech.align(speech.features(x, sr), seq) if a[0] != "sil"]
    assert abs(al[0][2] - .4) < .08
    assert any(abs(a[2] - 1.5) < .1 for a in al)


def test_perform_from_text(kf, mira, monkeypatch, tmp_path):
    monkeypatch.setattr("kinoforge.tools.performance.voice_say", lambda *a, **k: {"path": tone(tmp_path / "s.wav", [(.1, .9)], 1.0)})
    kf.object_add(shape="cube", name="Lantern", size=[.2] * 3, location=[1.5, -1.5, .5])
    r = kf.perform(character=mira, script='She walks to the Lantern, looks up in wonder and says "Hello, little star!" Then she waves happily while saying "Goodbye!"')
    assert [t["do"] for t in r["timeline"]] == ["walk", "look", "say", "gesture", "say"]
    go(r["frames"][1])
    import bpy

    assert .3 < (bpy.data.objects[mira].location.xy - bpy.data.objects["Lantern"].location.xy).length < .8
    kf.camera_add(name="C", location=[0, -5, 1])
    out = kf.video_add_scene(scene=bpy.context.scene.name)
    assert len(out["dialogue"]) >= 1
    with pytest.raises(ToolError, match="Verbs I know"):
        kf.perform(character=mira, script="She photosynthesizes")


def test_texture_maps(kf, tmp_path):
    from test_tools import pixels, shot

    r = kf.texture_maps(kind="brick", size=128, folder=str(tmp_path))
    n = pixels(r["maps"]["normal"])[..., :3] * 2 - 1
    assert abs(np.linalg.norm(n, axis=-1) - 1).max() < .03
    h = pixels(r["maps"]["height"])[..., 0]
    seam, inner = abs(h[0] - h[-1]).mean(), abs(np.diff(h, axis=0)).mean()
    assert seam < inner * 4  # tiles without a visible edge
    kf.object_add(shape="sphere", name="S", size=[2, 2, 2])
    kf.camera_add(name="C", location=[0, -5, 0], look_at=[0, 0, 0])
    kf.light_add(type="SUN", energy=3, rotation=[60, 0, 30])
    kf.material_maps(material="B", maps=r["maps"], objects=["S"], tile=1, displacement=.1, subdivide=2)
    a = shot(kf, engine_name="cycles", samples=2)
    kf.material_maps(material="B", maps={"color": r["maps"]["color"]}, objects=["S"])
    assert abs(a - shot(kf, engine_name="cycles", samples=2)).mean() > .004


def test_bake_and_tone_map(kf, tmp_path):
    import bpy
    from test_tools import pixels

    kf.object_add(shape="monkey", name="Hi")
    kf.object_add(shape="icosphere", name="Lo", size=[1.2] * 3)
    r = kf.maps_bake(low="Lo", high="Hi", maps=["normal"], size=64, samples=1, cage=.3, folder=str(tmp_path))
    assert pixels(r["maps"]["normal"])[..., :3].std() > .02
    t = kf.tone_map(transform="Filmic", look="High Contrast", exposure=.5, temperature=5000, curve=[[0, 0], [.5, .6], [1, 1]])
    assert t["transform"] == "Filmic" and "High Contrast" in t["look"] and t["white_balance"] == 5000
    assert kf.tone_map(reset=True)["transform"] == "AgX"
    with pytest.raises(ToolError, match="no look"):
        kf.tone_map(look="Sparkly")
    assert bpy.context.scene.view_settings.exposure == 0


def test_full_hand_stays_still(kf, mira):
    """The free hand does the talking; the one with the cup does not."""
    import bpy

    from kinoforge.tools.performance import Rig, carrying

    kf.object_add(shape="sphere", name="Cup", size=[.05, .05, .05])
    kf.hold_object(character=mira, object="Cup", start=1, hand="L", blend=0)
    assert carrying(Rig(bpy.data.objects[mira]).arm, 10, 50) == {"L"}
    kf.hold_object(character=mira, object="Cup", start=1, end=20, hand="R", blend=0)
    assert "R" not in carrying(Rig(bpy.data.objects[mira]).arm, 30, 50)


@pytest.mark.parametrize("other", [{}, {"squint": .4}, {"squint": 1}, {"eyes_wide": 1}])
def test_eye_never_shows_through_the_lids(kf, other):
    """Seen from the front, the eyeball shows only between the two lid edges, through a whole blink, also while smiling."""
    import bpy
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    kf.character_stylized(name="Lids", age="child")
    face = bpy.data.objects["Lids face"]
    k = face.data.shape_keys.key_blocks
    assert not [n for n in kf.face_set(character="Lids", expression="happy")["set"] if n.startswith("_")]

    def tree(o, skin):
        e = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
        me = e.to_mesh()
        t = BVHTree.FromPolygons([o.matrix_world @ v.co for v in me.vertices], [p.vertices[:] for p in me.polygons if not skin or p.material_index == 0])
        e.to_mesh_clear()
        return t

    eyes = []
    for s in "LR":
        o = bpy.data.objects[f"Lids eye.{s}"]
        pts = [o.matrix_world @ v.co for v in o.data.vertices]
        c = sum(pts, Vector()) / len(pts)
        eyes.append((tree(o, False), c, max(q.z for q in pts) - c.z))
    seen, bad = [], []
    for blink in (0, .12, .25, .5, .75, 1):
        kf.face_set(character="Lids", values={"squint": 0, "eyes_wide": 0, **other, "blink": blink})
        bpy.context.view_layer.update()
        assert abs(k["_arc.L"].value - 4 * blink * (1 - blink)) < .01
        skin, total = tree(face, True), 0
        for eye, c, r in eyes:
            for dx in np.linspace(-.6, .6, 9):
                col = []
                for dz in np.linspace(-.9, .9, 37):
                    at = Vector((c.x + dx * r, c.y - 1, c.z + dz * r))
                    lid, ball = (t.ray_cast(at, Vector((0, 1, 0)))[3] for t in (skin, eye))
                    col.append(bool(ball and (lid is None or lid > ball)))
                if np.abs(np.diff(np.array(col, int))).sum() > 2 or (blink == 1 and any(col)):  # one opening, not eyeball coming through skin
                    bad.append((blink, round(dx, 2), "".join(".#"[x] for x in col)))
                total += sum(col)
        seen.append(total)
    assert not bad, bad
    assert seen[-1] == 0 and seen == sorted(seen, reverse=True) and seen[0] > 60


@pytest.mark.parametrize("style", ["short", "bob", "long", "bun", "pigtails", "curly"])
def test_hair_grows_from_the_skin(style):
    """Every hair on the head starts at the skin, inside the hairline, and never runs through the skull."""
    import numpy as np

    from kinoforge.core import figure, groom

    head = figure.Head()
    skull = groom.Skull(head)
    g = groom.hair(head, style, np.random.default_rng(1))
    for s in (s for s in g.strands if not s.group):
        assert np.isfinite(s.pts).all()
        off = np.linalg.norm(s.pts - groom.CENTRE, axis=-1) - skull(s.pts - groom.CENTRE)
        if s.pts.shape[1] < 30:  # the wound bun is made of coils
            assert abs(off[:, 0]).max() < .02
            assert np.quantile(off, .01) > -.03
    # no bald crown: hair covers the skin all round the whorl
    d = groom.unit(np.concatenate([s.pts.reshape(-1, 3) for s in g.strands if not s.group]) - groom.CENTRE)
    for a in np.linspace(0, 6.28, 12, endpoint=False):
        q = groom.unit(groom.WHORL + .12 * np.array([np.cos(a), np.sin(a), 0]))
        assert (d @ q > np.cos(.06)).sum() > 10


@pytest.mark.parametrize("style", ["beard", "goatee", "moustache", "stubble"])
def test_beards_move_with_the_mouth(kf, style):
    import bpy
    import numpy as np

    kf.character_stylized(name="B", hair="bald", extras=[style], beard_length=1.2)
    o, face = bpy.data.objects["B beard"], bpy.data.objects["B face"]

    def points():
        bpy.context.view_layer.update()
        me = o.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        v = np.zeros(len(me.vertices) * 3)
        me.vertices.foreach_get("co", v)
        return v.reshape(-1, 3)

    rest = points()
    face.data.shape_keys.key_blocks["smile.L"].value = 1
    assert np.abs(points() - rest).max() > .002
    with pytest.raises(Exception, match="Pick one"):
        kf.character_stylized(name="C", extras=["beard", "goatee"])
