"""Render process entry point: python -m kinoforge.core.worker job.json [frames|join]

Plain jobs render straight to the output. Split jobs share a folder of frames: each `frames` worker claims the next
free chunk until none are left, then `join` turns the pictures and the sound into the final file.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def chunks(spec: dict) -> list[list[int]]:
    """Frame numbers, in runs short enough to share out evenly."""
    fr = list(range(spec["start"], spec["end"] + 1, spec.get("step", 1)))
    n = spec.get("chunk", 24)
    return [fr[i:i + n] for i in range(0, len(fr), n)]


def frame_file(spec: dict, f: int) -> Path:
    return Path(spec["frames"]) / f"{f:06d}{spec['still']}"


def main() -> None:
    spec = json.loads(open(sys.argv[1]).read())
    mode = sys.argv[2] if len(sys.argv) > 2 else "all"
    out = os.fdopen(os.dup(1), "w", buffering=1)
    os.dup2(2, 1)  # Blender chatters on stdout; keep the protocol channel clean

    def say(**m):
        out.write("KF:" + json.dumps(m) + "\n")

    import bpy

    from kinoforge.core.engine import configure_gpu

    bpy.ops.wm.open_mainfile(filepath=spec["blend"], load_ui=False)
    configure_gpu()
    s = bpy.data.scenes[spec["scene"]]
    bpy.context.window.scene = s
    s.frame_start, s.frame_end, s.frame_step = spec["start"], spec["end"], spec.get("step", 1)
    s.render.use_overwrite = True
    if s.render.engine == "CYCLES" and not s.render.use_sequencer:  # an edit would hold every shot in memory at once
        s.render.use_persistent_data = True  # only rebuild what moved since the last frame
    n = [0]

    def tick(*_):
        n[0] += 1
        say(done=n[0])

    try:
        if mode == "join":
            join(bpy, s, spec)
            return
        bpy.app.handlers.render_write.append(tick)
        if mode == "all":
            s.render.filepath = spec["out"]
            bpy.ops.render.render(animation=True, scene=s.name)
            return
        i = s.render.image_settings
        i.media_type, i.file_format, i.color_mode = "IMAGE", "JPEG" if spec["still"] == ".jpg" else "PNG", "RGB"
        i.quality, i.compression = 95, 15
        s.render.use_file_extension = True
        for k, fr in enumerate(chunks(spec)):
            try:
                os.close(os.open(Path(spec["frames"]) / f"claim-{k}", os.O_CREAT | os.O_EXCL))
            except FileExistsError:
                continue
            s.frame_start, s.frame_end = fr[0], fr[-1]
            s.render.filepath = str(Path(spec["frames"]) / "######")
            bpy.ops.render.render(animation=True, scene=s.name)
    except Exception as e:  # noqa: BLE001
        say(error=str(e))
        sys.exit(1)


def join(bpy, s, spec: dict) -> None:
    """Frames and sound to a video. Skipped frames are held, so the timing never changes."""
    d = Path(spec["frames"])
    wav = None
    has_sound = any(x.type in ("SOUND", "SCENE", "META") for x in (s.sequence_editor.strips if s.sequence_editor else ())) or any(o.type == "SPEAKER" for o in s.objects)
    if has_sound:
        wav = str(d / "sound.wav")
        s.frame_set(spec["start"])
        try:
            bpy.ops.sound.mixdown(filepath=wav, container="WAV", codec="PCM", format="S16")
        except (RuntimeError, TypeError):
            wav = None
    r, f = s.render, s.render.ffmpeg
    j = bpy.data.scenes.new("join")
    q, g = j.render, j.render.ffmpeg
    k = r.resolution_percentage / 100
    q.resolution_x, q.resolution_y, q.resolution_percentage = int(r.resolution_x * k) // 2 * 2, int(r.resolution_y * k) // 2 * 2, 100
    q.fps, q.fps_base = r.fps, r.fps_base
    q.image_settings.media_type = "VIDEO"
    for key in ("format", "codec", "audio_codec", "constant_rate_factor", "ffmpeg_preset", "audio_bitrate", "audio_mixrate", "ffmpeg_prores_profile"):
        try:
            setattr(g, key, getattr(f, key))
        except (TypeError, AttributeError):
            pass  # not every codec has every setting
    j.view_settings.view_transform = "Standard"
    j.sequencer_colorspace_settings.name = "sRGB"
    ed = j.sequence_editor_create()
    step = spec.get("step", 1)
    names = [frame_file(spec, x).name for x in range(spec["start"], spec["end"] + 1, step) for _ in range(step)][:spec["end"] - spec["start"] + 1]
    st = ed.strips.new_image("film", str(d / names[0]), 1, 1, fit_method="FIT")
    for x in names[1:]:
        st.elements.append(x)
    st.right_handle = 1 + len(names)
    if wav and os.path.exists(wav):
        ed.strips.new_sound("sound", wav, 2, 1)
    j.frame_start, j.frame_end = 1, len(names)
    q.use_sequencer, q.use_compositing, q.use_file_extension, q.filepath = True, False, False, spec["out"]
    bpy.context.window.scene = j
    bpy.ops.render.render(animation=True, scene=j.name)


if __name__ == "__main__":
    main()
