def test_bake_scene_keeps_cut_and_fades(kf, tmp_path):
    """A baked strip sits exactly where the live one did."""
    import bpy

    kf.object_add(shape="cube", name="Box")
    kf.camera_add(location=[0, -6, 2], look_at="Box")
    kf.scene_settings(width=64, height=36, start=1, end=24, engine_name="workbench")
    kf.video_setup(width=64, height=36, fps=24)
    kf.video_add_scene(scene=bpy.context.scene.name, start=0, name="Shot")
    kf.video_trim(name="Shot", start=.25, end=.75)
    kf.video_fade(name="Shot", fade_in=.1)

    def shot():
        return next(s for x in bpy.data.scenes if x.sequence_editor for s in x.sequence_editor.strips if s.name == "Shot")

    before = (shot().left_handle, shot().right_handle, shot().channel, shot().blend_type)
    r = kf.video_bake_scene(name="Shot", path=str(tmp_path / "shot.mp4"))
    s = shot()
    assert s.type == "MOVIE" and (tmp_path / "shot.mp4").exists() and r["clip"].endswith("shot.mp4")
    assert (s.left_handle, s.right_handle, s.channel, s.blend_type) == before
