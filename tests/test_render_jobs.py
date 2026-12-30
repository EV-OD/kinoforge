"""Films rendered by several processes: right length, crash repair, cancel."""

import time

import bpy
import pytest


@pytest.fixture
def scene(kf):
    kf.scene_settings(start=1, end=61, fps=24, width=160, height=96)
    kf.object_add(shape="cube", name="Box")
    kf.animate(target="Box", property="location", keys=[[1, [-2, 0, 0]], [61, [2, 0, 0]]])
    kf.camera_add(name="C", location=[0, -9, 0], look_at=[0, 0, 0], active=True)
    kf.light_add(type="POINT", name="Lamp", location=[2, -3, 3], energy=300)
    return kf


def clip(path):
    c = bpy.data.movieclips.load(str(path))
    return c.frame_duration, round(c.fps), tuple(c.size)


def test_preview_keeps_timing_and_leaves_the_scene_alone(scene, tmp_path):
    lamp = bpy.data.objects["Lamp"].data
    r = scene.render_video(path=str(tmp_path / "a.mp4"), source="scene", quality="preview", engine_name="workbench", workers=2, wait=True)
    assert r["state"] == "done"
    n, fps, size = clip(tmp_path / "a.mp4")
    assert (n, fps, size) == (61, 24, (80, 48))  # every second frame drawn, every frame shown
    assert lamp.use_shadow and bpy.context.scene.render.resolution_percentage == 100


def test_a_crashed_process_is_repaired(scene, tmp_path):
    from kinoforge.core.jobs import jobs

    r = scene.render_video(path=str(tmp_path / "b.mp4"), source="scene", engine_name="workbench", workers=2)
    j = jobs.get(r["id"])
    until = time.time() + 60
    while not j.done and time.time() < until:
        time.sleep(.02)
    j.procs[0].kill()
    while j.state == "running" and time.time() < until:
        time.sleep(.05)
    assert j.state == "done", j.error
    assert clip(tmp_path / "b.mp4")[0] == 61


def test_cancel_stops_every_process(scene, tmp_path):
    from kinoforge.core.jobs import jobs

    r = scene.render_video(path=str(tmp_path / "c.mp4"), source="scene", engine_name="workbench", workers=2)
    j = jobs.get(r["id"])
    while not j.procs:
        time.sleep(.02)
    assert scene.render_cancel(id=j.id)["state"] == "cancelled"
    for p in j.procs:
        p.wait(20)
    assert not (tmp_path / "c.mp4").exists()


def test_new_scenes_keep_the_fast_cycles_settings(kf):
    c = bpy.context.scene.cycles
    c.adaptive_threshold, c.denoising_use_gpu = .05, True
    kf.scene_manage(action="add", name="Shot 2")
    n = bpy.data.scenes["Shot 2"].cycles
    assert round(n.adaptive_threshold, 3) == .05 and n.denoising_use_gpu
