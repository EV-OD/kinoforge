import json
import math
import wave
from pathlib import Path

import pytest

from kinoforge.core.registry import ToolError, registry


def pixels(path):
    import bpy
    import numpy as np

    img = bpy.data.images.load(path)
    w, h = img.size
    a = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(a)
    bpy.data.images.remove(img)
    return a.reshape(h, w, 4)


def shot(kf, **k):
    k = {"engine_name": "workbench", "width": 160, "height": 90, **k}
    return pixels(kf.render_still(**k)["image"])


def test_schemas_are_valid(eng):
    assert len(registry.tools) > 120
    for t in registry.tools.values():
        assert t.description, t.name
        json.dumps(t.public())


def test_validation(kf):
    with pytest.raises(ToolError, match="Did you mean"):
        kf.call("object_ad")
    with pytest.raises(ToolError, match="unknown argument"):
        kf.object_add(shape="cube", colour="red")
    with pytest.raises(ToolError, match="missing required"):
        kf.object_add()
    with pytest.raises(ToolError, match="not one of"):
        kf.object_add(shape="blob")
    with pytest.raises(ToolError, match="No object named"):
        kf.object_info(name="nope")


def test_objects_and_undo(kf):
    kf.object_add(shape="cube", name="A", size=[2, 1, 1], bevel=0.05, material="gold")
    assert kf.object_info(name="A")["dimensions"] == [2, 1, 1]
    kf.object_transform(name="A", location=[1, 0, 0], rotation=[0, 0, 90])
    kf.undo()
    assert kf.object_info(name="A")["location"] == [0, 0, 0]
    kf.redo()
    assert kf.object_info(name="A")["rotation"][2] == 90
    kf.object_duplicate(name="A", count=3, offset=[0, 2, 0])
    assert len(kf.object_list(type="MESH")) == 4
    kf.object_add(shape="sphere", name="Cut", size=[1, 1, 1], location=[1, 0, 0])
    kf.boolean(object="A", cutter="Cut")
    kf.modifier_add(object="A", type="SUBSURF", settings={"levels": 1})
    kf.modifier_edit(object="A", modifier="Subsurf", action="apply")
    kf.object_add(shape="grid", name="Ground", size=[10, 10, 1])
    assert kf.object_scatter(name="A", surface="Ground", count=12)["count"] == 12
    kf.text_add(text="Hi", name="T")
    assert kf.object_convert(name="T")["type"] == "MESH"
    kf.mesh_create(vertices=[[0, 0, 0], [1, 0, 0], [0, 1, 0]], faces=[[0, 1, 2]])
    kf.object_edit(name="T", parent="Ground", new_name="T2", origin="base")
    kf.object_join(names=["T2", "Mesh"])
    kf.object_delete(names=["T2"])


def test_import_export(kf, tmp_path):
    kf.object_add(shape="monkey", name="M", material="gold")
    for ext in ("glb", "fbx", "obj", "stl", "ply", "usdz", "abc"):
        p = tmp_path / f"m.{ext}"
        assert kf.export_file(path=str(p))["bytes"] > 100
        assert kf.import_file(path=str(p), location=[3, 0, 0])["objects"], ext


def test_animation(kf):
    kf.object_add(shape="cube", name="A")
    kf.animate(target="A", property="location", keys=[[1, [0, 0, 0]], [25, [0, 0, 4]]], interpolation="LINEAR")
    kf.frame_set(frame=13)
    assert kf.object_info(name="A")["location"][2] == pytest.approx(2)
    kf.animate(target="A", property="location[0]", keys=[[1, 0], [25, 2]])
    kf.material_set(name="M", color="red", objects=["A"])
    kf.animate(target="material:M", property="color", keys=[[1, "red"], [20, "#0000ff"]])
    kf.animate(target="scene", property="view_settings.exposure", keys=[[1, 0], [9, 1]])
    kf.animation_clear(target="scene")
    kf.animation_noise(target="A", property="rotation", strength=0.2)
    kf.keyframes_shift(target="A", scale=2)
    chans = kf.animation_list(target="A")[0]["channels"]
    assert chans["location"][-1] == 49
    kf.driver_add(target="A", property="scale", expression="1+x", variables={"x": "A.location[2]"}, index=2)
    kf.object_add(shape="sphere", name="B")
    for p in ("pop_in", "slide_in", "drop_in", "spin", "float", "pulse", "shake", "swing", "bounce", "squash_stretch", "slide_out", "pop_out"):
        kf.motion_preset(object="B", preset=p)
        kf.animation_clear(target="B")
    kf.curve_create(points=[[0, 0, 0], [3, 0, 0], [3, 3, 1]], name="Path")
    kf.follow_path(object="B", path="Path", end=50)
    kf.frame_set(frame=50)
    assert kf.object_info(name="B")["location"][1] == pytest.approx(3, abs=0.1)
    kf.shape_key(object="A", name="up", offsets={"0": [0, 0, 1]})
    kf.shape_key_animate(object="A", name="up", keys=[[1, 0], [10, 1]])


def test_camera(kf):
    kf.object_add(shape="cube", name="A", location=[0, 0, 1])
    kf.camera_add(location=[0, -8, 1], look_at="A", lens=35)
    kf.camera_frame(objects=["A"])
    assert shot(kf)[45, 80, :3].std() < 1
    kf.camera_set(focus="A", fstop=2)
    for m in ("orbit", "dolly_in", "crane_up", "zoom_in", "dolly_zoom", "handheld", "truck_left"):
        kf.camera_move(move=m, target="A" if m != "handheld" else None)
        kf.animation_clear(target="Camera")
        kf.animation_clear(target="camera:Camera")
    kf.camera_move(move="orbit", target="A", end=100)
    kf.frame_set(frame=100)
    kf.camera_add(name="Cam2")
    kf.camera_cut(frame=50, camera="Cam2")


def test_armature(kf):
    kf.character_create(name="Hero")
    i = kf.object_info(name="Hero")
    assert len(i["bones"]) == 19
    kf.pose_set(armature="Hero", bones={"upper_arm.L": [0, 0, 60], "hips": {"location": [0, 0.1, 0]}}, frame=1)
    assert "upper_arm.L" in kf.pose_get(armature="Hero")
    kf.pose_mirror(armature="Hero")
    assert "upper_arm.R" in kf.pose_get(armature="Hero")
    kf.pose_reset(armature="Hero")
    r = kf.pose_ik(armature="Hero", limb="hand.L", location=[0.3, -0.35, 1.3])
    assert r["error_m"] < 0.03
    kf.walk_cycle(armature="Hero", end=60)
    kf.frame_set(frame=60)
    assert kf.object_info(name="Hero")["location"][1] < -2
    kf.armature_chain(name="Tail", points=[[0, 0, 0], [0, 0, 1], [0, 0, 2]], ik=True)
    kf.object_add(shape="cylinder", name="Tube", location=[0, 0, 1], size=[0.3, 0.3, 2])
    kf.armature_bind(mesh="Tube", armature="Tail", method="automatic")
    kf.object_add(shape="cube", name="Prop")
    kf.armature_bind(mesh="Prop", armature="Tail", method="bone", bone="Tail.02")
    kf.object_add(shape="cube", name="Box")
    kf.armature_bind(mesh="Box", armature="Tail", method="rigid")


def test_skin_deforms(kf):
    import bpy

    kf.character_create(name="H", ik=False)
    body = bpy.data.objects["H body"]

    def width():
        dg = bpy.context.evaluated_depsgraph_get()
        me = body.evaluated_get(dg).to_mesh()
        xs = [v.co.x for v in me.vertices]
        return max(xs) - min(xs)

    w = width()
    kf.pose_set(armature="H", bones={"upper_arm.L": [0, 0, 80], "upper_arm.R": [0, 0, -80]})
    assert width() > w * 1.8  # arms out: a T-pose is far wider


def test_2d(kf, tmp_path):
    c = kf.canvas_2d(background="#ffffff")
    assert c["y"] == [-4.5, 4.5]
    kf.shape_2d(shape="rect", size=[4, 4], color="#ff0000", radius=0.4)
    a = shot(kf, engine_name="cycles", samples=1)
    assert a[45, 80, 0] > 0.9 and a[45, 80, 1] < 0.1
    assert a[5, 5, 1] > 0.9
    for s in ("circle", "polygon", "star", "arrow"):
        kf.shape_2d(shape=s, layer=2, stroke=0.1 if s == "star" else 0)
    kf.shape_2d(shape="path", points=[[0, 0], [1, 0], [1, 1]], name="tri")
    kf.text_2d(text="Hello")
    kf.draw(strokes=[{"points": [[-3, 0], [0, 2], [3, 0]], "color": "#111111", "width": 0.2, "fill": "#ffd400", "closed": True}], name="D")
    r = kf.draw(strokes=[{"points": [[0, 0], [1, 1]]}], name="D", frame=5)
    assert r["frames"] == [1, 5]
    kf.project_new()
    kf.canvas_2d(background="#ffffff")
    kf.draw(strokes=[{"points": [[-3, -3], [3, -3], [3, 3], [-3, 3]], "color": None, "fill": "#0000ff", "closed": True, "smooth": False}], name="D")
    a = shot(kf, engine_name="workbench")[45, 80]
    assert a[2] > 0.9 and a[0] < 0.1  # fills draw
    kf.draw_effect(drawing="D", effect="boil")
    kf.draw_effect(drawing="D", effect="build")
    svg = tmp_path / "a.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100"><rect width="50" height="50" fill="#f00"/></svg>')
    assert kf.import_file(path=str(svg))["objects"]
    p = kf.render_still(engine_name="workbench", width=64, height=64, path=str(tmp_path / "card.png"))["image"]
    kf.image_plane(path=p, name="Card")
    kf.rig_2d(object="Card", joints=[[-4, 0], [0, 0], [4, 0]])
    kf.line_art()


def test_materials_and_nodes(kf):
    kf.object_add(shape="sphere", name="S")
    presets = kf.preset_list(kind="material")["materials"]
    for p in presets:
        kf.material_assign(object="S", material=p)
    g = kf.node_graph(target="material:gold", nodes=[{"name": "N", "type": "ShaderNodeTexNoise", "inputs": {"Scale": 9}}],
                      links=[["N.0", "Principled BSDF.Roughness"]])
    assert ["N.Factor", "Principled BSDF.Roughness"] in g["links"]
    kf.node_graph(target="geometry:S", nodes=[{"name": "T", "type": "GeometryNodeTransform", "inputs": {"Scale": [2, 2, 2]}}],
                  links=[["Input.0", "T.Geometry"], ["T.0", "Output.0"]])
    with pytest.raises(ToolError, match="no socket"):
        kf.node_graph(target="material:gold", links=[["N.zzz", "Principled BSDF.Roughness"]])


def test_physics_and_particles(kf):
    kf.object_add(shape="plane", name="Floor", size=[20, 20, 1])
    kf.object_add(shape="cube", name="Box", location=[0, 0, 5])
    kf.physics_add(object="Floor", kind="passive", shape="BOX")
    kf.physics_add(object="Box", kind="active", bounce=0)
    kf.physics_bake(end=60)
    kf.frame_set(frame=60)
    assert kf.object_info(name="Box")["location"][2] == pytest.approx(0.5, abs=0.1)
    for p in ("sparks", "snow", "rain", "dust", "confetti", "bubbles", "embers", "debris"):
        kf.particles_emit(preset=p, count=20)
    kf.object_add(shape="grid", name="Cloth", location=[0, 0, 3], size=[2, 2, 1])
    kf.vertex_group_set(object="Cloth", name="pin", vertices=[0, 64])
    kf.physics_add(object="Cloth", kind="cloth", pin_group="pin")
    kf.force_field(kind="WIND")
    for v in ("fog", "fire", "smoke", "clouds", "god_rays"):
        kf.volume_add(kind=v)
    kf.ocean_add()


def test_presets(kf):
    from kinoforge.tools.extend import macros

    for n, m in macros().items():
        if not n.startswith("grade"):
            kf.preset_apply(name=n)
            kf.comp_clear()
        assert m["steps"]


def test_compositor_changes_pixels(kf):
    from kinoforge.tools.vfx import Effect

    kf.object_add(shape="plane", size=[50, 50, 1])
    kf.camera_add(location=[0, 0, 5], look_at=[0, 0.001, 0])
    kf.world_set(color="#808080")
    base = shot(kf, engine_name="cycles", samples=1)
    kf.comp_effect(effect="vignette", amount=0.9)
    v = shot(kf, engine_name="cycles", samples=1)
    assert v[2, 2, 0] < base[2, 2, 0] * 0.6
    assert v[45, 80, 0] == pytest.approx(base[45, 80, 0], abs=0.08)
    kf.comp_clear()
    for e in Effect.__args__:
        kf.comp_effect(effect=e)
    assert len(kf.comp_list()["effects"]) == len(Effect.__args__)
    kf.comp_clear()
    kf.comp_background(color="#00ff00")


@pytest.fixture
def tone(tmp_path):
    p = tmp_path / "tone.wav"
    with wave.open(str(p), "wb") as w:
        w.setparams((1, 2, 48000, 0, "NONE", ""))
        w.writeframes(b"".join(int(9000 * math.sin(i * 0.05)).to_bytes(2, "little", signed=True) for i in range(48000 * 3)))
    return str(p)


@pytest.fixture
def clip(kf, tone, tmp_path):
    """A real 2s mp4 with audio, made by the studio itself."""
    kf.video_setup(width=160, height=90, fps=24)
    kf.video_add_color(color="#ff0000", duration=2)
    kf.video_add_audio(path=tone, duration=2)
    p = str(tmp_path / "clip.mp4")
    r = kf.render_video(path=p, wait=True)
    assert r["state"] == "done", r
    assert r["frames_done"] == 48
    kf.project_new()
    return p


def test_video_edit(kf, clip, tone, tmp_path):
    kf.video_setup(width=160, height=90, fps=24)
    a = kf.video_import(path=clip, name="A")
    assert a["duration"] == pytest.approx(2, abs=0.05) and a["audio"] == "A audio"
    b = kf.video_import(path=clip, name="B", trim_start=0.5)
    assert b["start"] == a["end"] and b["duration"] == pytest.approx(1.5, abs=0.05)
    kf.video_add_color(color="#0000ff", duration=2, name="C")
    kf.video_transition(first="A", second="B", kind="cross", duration=0.5)
    t = {s["name"]: s for s in kf.video_timeline()["strips"]}
    assert t["B"]["start"] == pytest.approx(1.5, abs=0.05)
    assert t["B audio"]["start"] == t["B"]["start"]
    assert t["C"]["start"] == pytest.approx(3, abs=0.05)
    kf.video_transition(first="B", second="C", kind="dip", duration=0.4)
    s = kf.video_split(name="A", at=1)
    assert s["left"]["end"] == s["right"]["start"] == 1
    names = [x["name"] for x in kf.video_timeline()["strips"]]
    assert {"A", "A.001", "A.001 audio", "B", "A > B"} <= set(names)
    kf.video_add_text(text="Title", duration=1)
    kf.video_add_text(text="Who", style="lower_third", start=1, duration=1)
    kf.video_grade(name="B", contrast=10, saturation=0, gain=[1.1, 1, 0.9])
    kf.video_transform(name="B", scale=0.5, position=[0.2, 0.2], opacity=0.8)
    kf.video_fade(name="C", fade_out=0.3)
    kf.subtitles_import(srt="1\n00:00:00,500 --> 00:00:01,000\nHello\n\n2\n00:00:01,200 --> 00:00:02,000\nWorld")
    assert kf.subtitles_export(path=str(tmp_path / "s.srt"))["cues"] == 4
    for fx in ("echo", "normalize", "pitch", "lowpass", "highpass", "reverse"):
        assert fx in kf.video_audio_effect(name="B", effect=fx)["source"]
    kf.video_adjustment(effect="vignette")
    img = pixels(kf.render_still(source="edit", seconds=4.2)["image"])
    assert img[45, 80, 2] > 0.8 and img[45, 80, 0] < 0.2
    kf.contact_sheet(source="edit", frames=4, width=80)
    n = kf.video_timeline()["duration"]
    kf.video_delete(names=["C"], ripple=True)
    assert kf.video_timeline()["duration"] <= n


def test_edit_renders_the_requested_time(kf):
    kf.video_setup(width=64, height=36)
    for c in ("#ff0000", "#00ff00", "#0000ff"):
        kf.video_add_color(color=c, duration=1)
    for i in (2, 0, 1):
        assert pixels(kf.render_still(source="edit", seconds=i + 0.5)["image"])[18, 32, :3].argmax() == i
    assert kf.project_info()["scene"] == "Scene"


def test_titles_keep_their_size_in_previews_and_follow_moves(kf):
    kf.video_setup(width=1920, height=1080)
    kf.video_add_color(color="#000000", duration=4)
    kf.video_add_text(text="HELLO", start=0, duration=2, fade=0.25, name="T")

    def ink(**k):
        return (pixels(kf.render_still(source="edit", seconds=1, **k)["image"])[..., 0] > 0.5).mean()

    big = ink(scale=0.5)
    assert ink(width=240) == pytest.approx(big, rel=0.15)
    kf.video_move(name="T", start=2)
    lit = lambda t: (pixels(kf.render_still(source="edit", seconds=t, scale=0.25)["image"])[..., 0] > 0.5).any()  # noqa: E731
    assert not lit(1) and lit(3) and not lit(2)


def test_exported_audio_is_audible(kf, clip):
    import aud
    import numpy as np

    d = aud.Sound(clip).data()
    assert len(d) > 48000 and np.abs(d).max() > 0.1


def test_speed(kf, clip):
    kf.video_setup(width=160, height=90, fps=24)
    kf.video_import(path=clip, name="A")
    kf.video_import(path=clip, name="B")
    s = kf.video_speed(name="A", factor=2)
    assert s["duration"] == pytest.approx(1, abs=0.06)
    t = {x["name"]: x for x in kf.video_timeline()["strips"]}
    assert t["B"]["start"] == pytest.approx(1, abs=0.06)
    s = kf.video_speed(name="B", factor=0.5)
    assert s["duration"] == pytest.approx(4, abs=0.1)
    assert pixels(kf.render_still(source="edit", seconds=4.5)["image"])[45, 80, 0] > 0.7


def test_footage_with_other_fps_plays_in_real_time(kf, clip):
    kf.video_setup(width=160, height=90, fps=30)
    assert kf.video_import(path=clip)["duration"] == pytest.approx(2, abs=0.1)


def test_chroma_key(kf, tmp_path):
    kf.video_setup(width=160, height=90)
    kf.video_add_color(color="#0000ff", duration=1, name="BG", start=0, channel=1)
    kf.video_add_color(color="#00b140", duration=1, name="GS", start=0, channel=2)
    assert pixels(kf.render_still(source="edit", seconds=0.5)["image"])[45, 80, 1] > 0.5
    kf.video_effect(name="GS", effect="chroma_key", color="#00b140")
    a = pixels(kf.render_still(source="edit", seconds=0.5)["image"])[45, 80]
    assert a[2] > 0.8 and a[1] < 0.2


def test_scene_in_edit(kf):
    kf.video_setup(width=160, height=90)
    kf.object_add(shape="cube", name="A", material="neon_pink")
    kf.camera_add(location=[0, -3, 0], look_at="A")
    kf.scene_settings(engine_name="cycles", samples=1, end=24)
    kf.video_add_scene(scene="Scene")
    a = pixels(kf.render_still(source="edit", frame=5)["image"])
    assert a[45, 80, 0] > 0.5


def test_render_engines(kf, eng, can_eevee, tmp_path, monkeypatch):
    if can_eevee:  # a hosted Mac's virtual GPU hangs Cycles as well
        monkeypatch.delenv("KINOFORGE_GPU")
    eng.reset()  # picks up the real GPU if there is one
    kf.preset_apply(name="scene_starter")
    kf.preset_apply(name="look_cinematic")
    for e in ("workbench", "cycles", *(["eevee"] if can_eevee else [])):
        a = shot(kf, engine_name=e, samples=4)
        assert a[..., :3].std() > 0.03, e
    p = tmp_path / "f_####.png"
    kf.scene_settings(end=3, width=160, height=90)
    r = kf.render_video(path=str(p), source="scene", engine_name="workbench", wait=True)
    assert r["state"] == "done" and len(list(tmp_path.glob("f_*.png"))) == 3


def test_raw(kf):
    kf.object_add(shape="cube", name="A")
    kf.raw_set(path="scene.cycles.max_bounces", value=3)
    assert kf.raw_get(path="scene.cycles.max_bounces") == 3
    assert any(x["name"] == "max_bounces" for x in kf.raw_describe(path="scene.cycles", contains="bounce"))
    kf.operator(name="mesh.subdivide", active="A", mode="EDIT")
    assert kf.object_info(name="A")["vertices"] > 8
    assert kf.operator_search(query="mesh bevel")
    r = kf.python(code="print('hi')\nkf.object_add(shape='cube', name='Z')\nresult = len(D.objects)")
    assert r == {"result": 2, "output": "hi\n"}
    with pytest.raises(ToolError, match="line 2"):
        kf.python(code="x = 1\nx / 0")


def test_project_roundtrip(kf, tmp_path):
    kf.object_add(shape="cube", name="Keep")
    p = str(tmp_path / "a.blend")
    kf.project_save(path=p)
    kf.project_new()
    assert not kf.object_list()
    kf.project_open(path=p)
    assert kf.object_list()[0]["name"] == "Keep"
    kf.scene_manage(action="add", name="Two")
    kf.scene_manage(action="duplicate", name="Three")
    kf.scene_manage(action="switch", name="Scene")
    kf.scene_manage(action="remove", name="Two")


def test_extend(kf, tmp_path):
    import shutil

    kf.tool_create(name="tower", language="python", description="Stack cubes", params={"n": {"type": "integer", "default": 3}},
                   code="for i in range(n):\n    kf.object_add(shape='cube', location=[0, 0, i])\nreturn n")
    assert kf.tower(n=4) == 4 and len(kf.object_list()) == 4
    with pytest.raises(ToolError, match="already exists"):
        kf.tool_create(name="tower", language="python", description="x", code="return 1")
    with pytest.raises(ToolError, match="did not load"):
        kf.tool_create(name="bad", language="python", description="x", code="return (")
    if shutil.which("node"):
        kf.tool_create(name="js_row", language="javascript", description="Row", params={"n": {"type": "integer"}}, required=["n"], code=(
            "let s='';process.stdin.on('data',d=>s+=d).on('end',()=>{const {args}=JSON.parse(s);"
            "console.log(JSON.stringify({calls:[...Array(args.n)].map((_,i)=>({tool:'object_add',args:{shape:'cube',location:[i,5,0]}}))}))})"))
        assert len(kf.js_row(n=3)["results"]) == 3
    sh = tmp_path / "s.sh"
    sh.write_text('echo \'{"calls":[{"tool":"object_add","args":{"shape":"cone","name":"FromBash"}}]}\'')
    kf.script_run(path=str(sh))
    assert kf.object_info(name="FromBash")
    kf.preset_save(name="two", steps=[{"tool": "object_add", "args": {"shape": "${shape}", "name": "P"}}], params={"shape": None})
    with pytest.raises(ToolError, match="needs: shape"):
        kf.preset_apply(name="two")
    kf.preset_apply(name="two", params={"shape": "torus"})
    r = kf.plugin_manage(action="scaffold", source="demo")
    assert "flat" in r["engines"]
    kf.demo_hello(count=2)
    kf.camera_add()
    assert pixels(kf.render_still(engine_name="flat", width=32, height=32)["image"])[5, 5, 2] > 0.3
    kf.plugin_manage(action="remove", source="demo")
    assert "demo_hello" not in registry.tools
    wav = Path(tmp_path / "x.wav")
    wav.write_bytes(b"RIFF")
    kf.asset_add(path=str(wav))
    assert kf.asset_list(kind="audio")
    kf.skill_save(name="My way", description="d", body="b")
    assert kf.skill_read(name="my-way").strip() == "b"
    assert len(kf.skill_read()) >= 8
    kf.editor_set(workspace="edit", message="hi")
    assert kf.editor_get()["workspace"] == "edit"


def test_preview_clip_needs_no_path(kf):
    from kinoforge.core.engine import engine

    kf.video_setup(width=64, height=36, fps=24)
    kf.video_add_color(color="#ff0000", duration=.25)
    r = kf.render_video(wait=True)
    assert r["state"] == "done" and str(engine.cache) in r["output"]
