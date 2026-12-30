"""Stills, previews and background renders."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Literal

import bpy

from ..core.engine import engine
from ..core.jobs import auto_workers, jobs
from ..core.plugins import plugins
from ..core.registry import ToolError, tool
from ..core.util import find, out_path
from .scene import ENGINES

FORMATS = {
    ".mp4": ("MPEG4", "H264", "AAC"), ".mov": ("QUICKTIME", "PRORES", "PCM"), ".mkv": ("MKV", "H264", "AAC"),
    ".webm": ("WEBM", "WEBM", "OPUS"),
}
STILLS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".exr": "OPEN_EXR", ".webp": "WEBP", ".tif": "TIFF", ".tiff": "TIFF"}


class Settings:
    """Restore render settings after a temporary change."""

    KEYS = ("engine", "filepath", "resolution_x", "resolution_y", "resolution_percentage", "use_sequencer", "use_compositing",
            "film_transparent", "use_file_extension")

    def __init__(self, scene) -> None:
        self.s = scene

    def __enter__(self):
        # Blender renders at the active scene's frame, whatever scene is asked for
        self.active = bpy.context.window.scene
        if self.active != self.s:
            bpy.context.window.scene = self.s
        r, i = self.s.render, self.s.render.image_settings
        self.keep = {k: getattr(r, k) for k in self.KEYS}
        self.img = (i.media_type, i.file_format, i.color_mode, i.quality)
        self.samples = (self.s.eevee.taa_render_samples, self.s.cycles.samples, self.s.eevee.use_raytracing)
        self.cam, self.frame = self.s.camera, self.s.frame_current
        return self

    def __exit__(self, *_):
        r, i = self.s.render, self.s.render.image_settings
        for k, v in self.keep.items():
            setattr(r, k, v)
        i.media_type = self.img[0]
        i.file_format = self.img[1]
        i.color_mode, i.quality = self.img[2:]
        self.s.eevee.taa_render_samples, self.s.cycles.samples, self.s.eevee.use_raytracing = self.samples
        self.s.camera = self.cam
        if self.s.frame_current != self.frame:
            self.s.frame_set(self.frame)
        if self.active != self.s:
            bpy.context.window.scene = self.active


def still_format(s, path: str) -> None:
    i = s.render.image_settings
    ext = Path(path).suffix.lower()
    if ext not in STILLS:
        raise ToolError(f"Can't write '{ext}' stills. Use {' '.join(STILLS)}")
    i.media_type, i.file_format = "IMAGE", STILLS[ext]
    if i.file_format == "JPEG":
        i.color_mode, i.quality = "RGB", 92
    elif s.render.film_transparent:
        i.color_mode = "RGBA"


def video_scene(source: str):
    if source == "edit":
        s = bpy.data.scenes.get("Edit")
        if not s or not s.sequence_editor or not len(s.sequence_editor.strips):
            raise ToolError("The edit is empty")
        if all(x.type == "SOUND" for x in s.sequence_editor.strips):
            raise ToolError("The edit has only sound so far. Add a clip, picture or title first")
        return s, True
    s = bpy.context.scene if source == "scene" else find(bpy.data.scenes, source, "scene")
    if not s.camera:
        raise ToolError(f"Scene '{s.name}' has no camera: call camera_add")
    return s, False


@tool("render", mutates=False)
def render_still(path: str | None = None, source: str = "scene", frame: int | None = None, seconds: float | None = None,
                 engine_name: str | None = None, samples: int | None = None, width: int | None = None,
                 height: int | None = None, scale: float = 1) -> dict:
    """Render one frame and return the image. Use this to look at your work.

    path: .png .jpg .exr .webp .tif; omit for a temporary preview
    source: "scene" (current), "edit" (video timeline) or a scene name
    frame: scene frame to render
    seconds: time on the edit timeline, for source "edit"
    engine_name: eevee, cycles, workbench or a plugin engine; defaults to the scene's own
    scale: e.g. 0.5 for a fast half-size preview
    """
    s, seq = video_scene(source)
    p = out_path(path, ".png") if path else str(engine.cache / f"still-{time.time_ns()}.png")
    r = s.render
    t = time.time()
    with Settings(s):
        if seconds is not None:
            frame = round(seconds * r.fps / r.fps_base) + 1
        if frame is not None:
            s.frame_set(frame)
        r.filepath, r.use_file_extension = p, False
        if seq and (width or height):  # text and offsets are in full-size pixels: scale, never resize
            scale *= width / r.resolution_x if width else height / r.resolution_y
        else:
            r.resolution_x, r.resolution_y = width or r.resolution_x, height or r.resolution_y
        r.resolution_percentage = max(1, round(100 * scale))
        r.use_sequencer = seq
        size = [r.resolution_x * r.resolution_percentage // 100, r.resolution_y * r.resolution_percentage // 100]
        custom = plugins.engines.get(engine_name or "")
        if custom:
            custom["fn"](s.name, s.frame_current, p, *size)
        else:
            if engine_name:
                if engine_name not in ENGINES:
                    raise ToolError(f"Unknown engine '{engine_name}'. Available: {', '.join([*ENGINES, *plugins.engines])}")
                r.engine = ENGINES[engine_name]
            if samples:
                s.eevee.taa_render_samples = s.cycles.samples = samples
            still_format(s, p)
            bpy.ops.render.render(write_still=True, scene=s.name)
        used = engine_name or r.engine
        fr = s.frame_current
    if not Path(p).exists():
        raise ToolError("The renderer produced no image")
    return {"image": p, "size": size, "frame": fr, "engine": used, "seconds": round(time.time() - t, 2)}


QUALITY = {"preview": (.5, "LOW", "REALTIME", 3), "draft": (.5, "VERYLOW", "REALTIME", 8), "good": (1, "HIGH", "GOOD", None), "master": (1, "PERC_LOSSLESS", "BEST", None)}


def quick_look(s):
    """Cheap light for previews: only the sun and the strongest lamps cast shadows, nothing is ray traced. Returns the undo."""
    e = s.eevee
    keep = {k: getattr(e, k) for k in ("use_raytracing", "shadow_ray_count", "shadow_step_count", "shadow_resolution_scale")}
    e.use_raytracing, e.shadow_ray_count, e.shadow_step_count, e.shadow_resolution_scale = False, 1, 1, .5
    lamps = {o.data: o.data.use_shadow for o in s.objects if o.type == "LIGHT"}
    for x in lamps:
        x.use_shadow = x.type == "SUN" and lamps[x]

    def undo():
        for k, v in keep.items():
            setattr(e, k, v)
        for x, v in lamps.items():
            x.use_shadow = v
    return undo


@tool("render", mutates=False)
def render_video(path: str | None = None, source: str = "edit", start: int | None = None, end: int | None = None,
                 quality: Literal["preview", "draft", "good", "master"] = "good", engine_name: Literal["eevee", "cycles", "workbench"] | None = None,
                 samples: int | None = None, codec: Literal["h264", "h265", "av1", "prores", "webm"] | None = None,
                 workers: int | None = None, wait: bool = False) -> dict:
    """Render a video or image sequence in the background. Poll render_status with the returned id.

    path: .mp4 .mov (ProRes) .mkv .webm, or a pattern like frames/shot_####.png / .exr. Leave it out for a preview kept in the cache
    source: "edit" (video timeline), "scene" (current) or a scene name
    start: first frame
    end: last frame
    quality: preview is the fastest look at a film (half size, every second frame, simple light, right timing and sound); draft is half size with every frame
    workers: processes sharing the work; default suits the computer. Any crash is finished by another process
    wait: block until finished
    """
    s, seq = video_scene(source)
    path = path or str(engine.cache / f"watch-{time.time_ns()}.mp4")
    ext = Path(path).suffix.lower()
    if ext not in FORMATS and ext not in STILLS:
        raise ToolError(f"Unknown output '{ext}'. Use {' '.join([*FORMATS, *STILLS])}")
    a, b = start or s.frame_start, end or s.frame_end
    if b < a:
        raise ToolError("end is before start")
    p = out_path(path)
    blend = str(engine.cache / f"render-{time.time_ns()}.blend")
    r, i = s.render, s.render.image_settings
    scale, crf, preset, smp = QUALITY[quality]
    ff = r.ffmpeg
    keep_ff = {k: getattr(ff, k) for k in ("format", "codec", "audio_codec", "constant_rate_factor", "ffmpeg_preset")}
    shots = [x.scene for x in s.sequence_editor.strips if x.type == "SCENE" and x.scene] if seq else []
    keep = [(x, x.render.engine, x.eevee.taa_render_samples, x.cycles.samples) for x in {s, *shots}]
    with Settings(s):
        r.resolution_percentage = round(100 * scale)
        r.use_sequencer, r.use_file_extension = seq, False
        for x, *_ in keep:
            if engine_name and (x != s or not seq):
                x.render.engine = ENGINES[engine_name]
            if samples or smp:
                x.eevee.taa_render_samples = x.cycles.samples = samples or smp
        if ext in FORMATS:
            i.media_type = "VIDEO"
            ff.format, ff.codec, ff.audio_codec = FORMATS[ext]
            if codec:
                ff.codec = {"h264": "H264", "h265": "H265", "av1": "AV1", "prores": "PRORES", "webm": "WEBM"}[codec]
            if ff.codec == "PRORES":
                ff.ffmpeg_prores_profile = "422_HQ"
            ff.constant_rate_factor, ff.ffmpeg_preset = crf, preset
            ff.audio_bitrate, ff.audio_mixrate = 256, 48000
            for d in ("x", "y"):  # encoders need even dimensions
                v = getattr(r, f"resolution_{d}")
                setattr(r, f"resolution_{d}", v + v % 2)
        else:
            still_format(s, p)
        light = {}
        if quality == "preview":  # shadows of every plant, for every light, are most of the cost
            for x, *_ in keep:
                light[x] = quick_look(x)
        bpy.ops.wm.save_as_mainfile(filepath=blend, copy=True, compress=False, relative_remap=False)
        for undo in light.values():
            undo()
        used = r.engine
    live = (not seq or bool(shots)) and ext in FORMATS
    step = 2 if quality == "preview" and live else 1
    n = workers or (auto_workers((b - a) // step + 1) if "CYCLES" not in {x.render.engine for x, *_ in keep} else 1)
    split = {}
    if live and (n > 1 or step > 1):
        split = {"frames": str(engine.cache / f"frames-{time.time_ns()}"), "still": ".png" if quality in ("good", "master") else ".jpg", "workers": max(1, min(n, 8)), "step": step}
    for x, e, es, cs in keep:
        x.render.engine, x.eevee.taa_render_samples, x.cycles.samples = e, es, cs
    for k, v in keep_ff.items():
        if v:  # fresh scenes report unset enums as ""
            setattr(ff, k, v)
    job = jobs.start({"blend": blend, "scene": s.name, "start": a, "end": b, "out": p,
                      "engine": "sequencer" if seq else engine_name or used, **split}, engine.cache)
    if wait:
        while job.state == "running":
            time.sleep(.1)
        if job.state != "done":
            raise ToolError(f"Render {job.state}: {job.error}")
    return job.info()


@tool("render", mutates=False, main=False)
def render_status(id: str | None = None, wait: float = 0) -> list:
    """Progress of background renders.

    id: one job; omit for all
    wait: seconds to wait for it to finish before answering
    """
    sel = [jobs.get(id)] if id else list(jobs.jobs.values())
    until = time.time() + min(wait, 600)
    while time.time() < until and any(j.state == "running" for j in sel):
        time.sleep(.1)
    return [j.info() for j in sel]


@tool("render", mutates=False, main=False)
def render_cancel(id: str) -> dict:
    """Stop a background render."""
    jobs.get(id).cancel()
    return jobs.get(id).info()


@tool("render", mutates=False)
def contact_sheet(source: str = "scene", frames: int = 9, engine_name: str | None = None, width: int = 384) -> dict:
    """Render evenly spaced frames into one grid image: the quickest way to review motion or an edit.

    frames: number of thumbnails
    """
    import math

    import numpy as np

    s, _ = video_scene(source)
    h = round(width * s.render.resolution_y / s.render.resolution_x)
    a, b = s.frame_start, s.frame_end
    picks = [round(a + (b - a) * i / max(1, frames - 1)) for i in range(frames)]
    cols = math.ceil(math.sqrt(frames))
    rows = math.ceil(frames / cols)
    sheet = np.zeros((rows * h, cols * width, 4), np.float32)
    sheet[..., 3] = 1
    for n, f in enumerate(picks):
        p = render_still(None, source, f, None, engine_name, 8 if engine_name != "workbench" else None, width, h)["image"]
        img = bpy.data.images.load(p)
        if tuple(img.size) != (width, h):
            img.scale(width, h)
        buf = np.empty(width * h * 4, np.float32)
        img.pixels.foreach_get(buf)
        bpy.data.images.remove(img)
        Path(p).unlink()
        y, x = rows - 1 - n // cols, n % cols
        sheet[y * h:(y + 1) * h, x * width:(x + 1) * width] = buf.reshape(h, width, 4)
    out = bpy.data.images.new("kf sheet", cols * width, rows * h)
    out.pixels.foreach_set(sheet.ravel())
    p = str(engine.cache / f"sheet-{time.time_ns()}.png")
    out.filepath_raw, out.file_format = p, "PNG"
    out.save()
    bpy.data.images.remove(out)
    return {"image": p, "frames": picks, "layout": [cols, rows]}


@tool("render", mutates=False)
def image_preview(path: str, width: int = 1024) -> dict:
    """Look at an image file: returns it scaled down.

    width: maximum width in pixels
    """
    from ..core.util import existing

    img = bpy.data.images.load(existing(path))
    try:
        w, h = img.size
        if not w:
            raise ToolError(f"Can't read {path}")
        k = min(1, width / w)
        img.scale(max(1, round(w * k)), max(1, round(h * k)))
        p = str(engine.cache / f"preview-{time.time_ns()}.jpg")
        img.filepath_raw, img.file_format = p, "JPEG"
        img.save()
    finally:
        bpy.data.images.remove(img)
    return {"image": p, "size": [round(w * k), round(h * k)], "original_size": [w, h]}


@tool("render", mutates=False)
def engine_list() -> dict:
    """Render engines and GPU devices available on this machine."""
    return {"engines": {"eevee": "real-time rasteriser, seconds per frame", "cycles": "path tracer, physically accurate",
                        "workbench": "instant solid preview",
                        **{k: v["description"] for k, v in plugins.engines.items()}},
            "gpu": engine.gpu, "blender": bpy.app.version_string}


def viewport(view: dict, path: str) -> None:
    """Fast frame for the editor, from a free camera or the scene camera."""
    from mathutils import Matrix

    if view.get("edit"):
        s = bpy.data.scenes.get("Edit")
        if not s or not s.sequence_editor or not len(s.sequence_editor.strips):
            raise ToolError("The edit is empty")
    else:
        s = bpy.context.scene
    r = s.render
    w, h = max(16, int(view["w"])), max(16, int(view["h"]))
    tmp = None
    with Settings(s):
        r.filepath, r.use_file_extension = path, False
        if view.get("edit"):
            r.resolution_percentage = max(1, min(100, round(100 * w / r.resolution_x)))
        else:
            r.resolution_percentage = 100
            r.resolution_x, r.resolution_y = w, h
        r.use_sequencer = bool(view.get("edit"))
        r.film_transparent = False
        still_format(s, path)
        if view.get("frame") is not None and int(view["frame"]) != s.frame_current:
            s.frame_set(int(view["frame"]))
        if not view.get("edit"):
            shading = view.get("shading", "eevee")
            r.engine = ENGINES.get(shading, "BLENDER_EEVEE")
            q = view.get("samples", 8)
            s.eevee.taa_render_samples = q
            s.cycles.samples = max(4, q)
            r.use_compositing = view.get("camera", False) and shading != "workbench"
            if view.get("camera"):
                if not s.camera:
                    raise ToolError("No camera yet: add one from the Add menu")
            else:
                cd = bpy.data.cameras.new(".kfview")
                tmp = bpy.data.objects.new(".kfview", cd)
                s.collection.objects.link(tmp)
                cd.sensor_fit, cd.clip_end, cd.clip_start = "VERTICAL", 10000, .01
                if view.get("ortho"):
                    cd.type, cd.ortho_scale = "ORTHO", view["ortho"]
                else:
                    cd.angle_y = view["fov"]
                tmp.matrix_world = Matrix(view["matrix"])
                s.camera = tmp
        black = None
        if view.get("edit") and all(x.type == "SOUND" for x in s.sequence_editor.strips):  # sound only: Blender would look for a camera
            black = s.sequence_editor.strips.new_effect(".black", "COLOR", 128, frame_start=s.frame_current, length=1)
        try:
            bpy.ops.render.render(write_still=True, scene=s.name)
        finally:
            if black:
                s.sequence_editor.strips.remove(black)
            if tmp:
                s.camera = None
                bpy.data.objects.remove(tmp)
                bpy.data.cameras.remove(cd)
