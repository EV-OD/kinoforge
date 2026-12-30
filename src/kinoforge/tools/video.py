"""Non-linear video editing on Blender's sequencer. All times here are seconds on the edit timeline."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Literal

import bpy

from ..core.engine import engine
from ..core.registry import ToolError, tool
from ..core.util import color as rgba
from ..core.util import existing, find, out_path, set_attrs

EDIT = "Edit"


def edit_scene(create: bool = True):
    s = bpy.data.scenes.get(EDIT)
    if not s and create:
        cur = bpy.context.scene
        s = bpy.data.scenes.new(EDIT)
        for a in ("resolution_x", "resolution_y", "fps", "fps_base"):
            setattr(s.render, a, getattr(cur.render, a))
        s.frame_start = 1
        s.view_settings.view_transform = "Standard"  # footage and rendered shots are already display-ready
        s.sequence_editor_create()
    return s


def strips():
    s = edit_scene(False)
    return list(s.sequence_editor.strips) if s and s.sequence_editor else []


def strip(name: str):
    s = edit_scene(False)
    if not s:
        raise ToolError("The edit is empty: add clips with video_import, video_add_scene or video_add_text")
    return find(s.sequence_editor.strips, name, "strip")


def rate() -> float:
    r = edit_scene().render
    return r.fps / r.fps_base


def fr(t: float) -> int:
    return round(t * rate()) + 1


def sec(f: float) -> float:
    return round((f - 1) / rate(), 3)


def content_end(channels=None) -> int:
    return max([s.right_handle for s in strips() if channels is None or s.channel in channels], default=1)


def free_channel(a: int, b: int, first: int = 1) -> int:
    used = {s.channel for s in strips() if s.left_handle < b and s.right_handle > a}
    c = first
    while c in used:
        c += 1
    return c


def clear_of(ch: int, a: int, b: int, ignore=()) -> bool:
    return not any(s.channel == ch and s.left_handle < b and s.right_handle > a and s not in ignore for s in strips())


def sync() -> None:
    s = edit_scene()
    s.frame_end = max(1, content_end() - 1)


def describe(s) -> dict:
    d = {"name": s.name, "type": s.type, "channel": s.channel, "start": sec(s.left_handle), "end": sec(s.right_handle),
         "duration": round(s.duration / rate(), 3)}
    if s.mute:
        d["muted"] = True
    if s.type == "TEXT":
        d["text"] = s.text
    for a in ("filepath",):
        if getattr(s, a, None):
            d["source"] = bpy.path.abspath(getattr(s, a))
    if s.type == "SOUND":
        d["source"], d["volume"] = bpy.path.abspath(s.sound.filepath), round(s.volume, 3)
    if s.type == "SCENE":
        d["scene"] = s.scene.name if s.scene else None
    if s.type not in ("SOUND",):
        d["opacity"], d["blend"] = round(s.blend_alpha, 3), s.blend_type
    if len(s.modifiers):
        d["modifiers"] = [m.name for m in s.modifiers]
    if getattr(s, "input_1", None):
        d["inputs"] = [x.name for x in (s.input_1, getattr(s, "input_2", None)) if x]
    return d


def done(s) -> dict:
    sync()
    engine.editor["strip"] = s.name
    return describe(s)


def place(length: int, start: float | None, channel: int | None, first: int, append_to=None) -> tuple[int, int]:
    """Frame and channel for a new strip. Without a start it goes after the last picture clip."""
    if start is None:
        a = content_end(append_to) if append_to else 1
    else:
        a = fr(start)
    ch = channel or free_channel(a, a + length, first)
    if channel and not clear_of(channel, a, a + length):
        raise ToolError(f"Channel {channel} is occupied there. Omit channel to use a free one.")
    return a, ch


def picture_channels():
    return {s.channel for s in strips() if s.type in ("MOVIE", "IMAGE", "SCENE", "COLOR")} or {0}


@tool("video")
def video_setup(width: int = 1920, height: int = 1080, fps: float = 24) -> dict:
    """Set the edit's frame size and rate (e.g. 1080x1920 for vertical reels). Do this before adding clips."""
    if strips() and abs(rate() - fps) > 1e-3:
        raise ToolError("Changing fps after adding clips would shift every cut. Start with video_setup.")
    s = edit_scene()
    s.render.resolution_x, s.render.resolution_y = width, height
    s.render.fps = max(1, round(fps))
    s.render.fps_base = s.render.fps / fps
    return {"resolution": [width, height], "fps": fps}


@tool("video")
def video_import(path: str, start: float | None = None, channel: int | None = None, name: str | None = None,
                 trim_start: float = 0, trim_end: float = 0, audio: bool = True,
                 fit: Literal["fit", "fill", "stretch", "original"] = "fit") -> dict:
    """Add a video clip with its audio to the edit.

    start: seconds; omit to append after the last clip
    trim_start: seconds to cut from the head
    trim_end: seconds to cut from the tail
    fit: fill crops to cover the frame
    """
    p = existing(path)
    se = edit_scene().sequence_editor
    fm = {"fit": "FIT", "fill": "FILL", "stretch": "STRETCH", "original": "ORIGINAL"}[fit]
    a, _ = place(1, start, None, 1, picture_channels())
    try:
        v = se.strips.new_movie(name or Path(p).stem, p, 100, a, fit_method=fm)
    except RuntimeError as e:
        raise ToolError(f"Can't read video {p}: {e}") from None
    if not v.content_duration or not v.elements[0].orig_width:
        se.strips.remove(v)
        raise ToolError(f"{p} has no readable video stream")
    snd = None
    if v.fps and abs(v.fps - rate()) > .01:  # play at real speed whatever the footage's rate
        retime(v, v.fps / rate())
    if audio:
        try:
            snd = se.strips.new_sound(f"{v.name} audio", p, 101, a)
        except RuntimeError:
            snd = None  # silent footage
        if snd and not snd.content_duration:
            se.strips.remove(snd)
            snd = None
        if snd:
            snd.right_handle = min(snd.right_handle, v.right_handle)
    hs, he = round(trim_start * rate()), round(trim_end * rate())
    if hs + he >= v.duration:
        se.strips.remove(v)
        if snd:
            se.strips.remove(snd)
        raise ToolError("Trims are longer than the clip")
    for s in filter(None, (v, snd)):
        s.right_handle -= he
        s.left_handle += hs
        s.content_start -= hs
    ln = v.duration
    ch = channel or free_channel(a, a + ln, 2 if snd else 1)
    if channel and not clear_of(channel, a, a + ln, (v, snd)):
        se.strips.remove(v)
        if snd:
            se.strips.remove(snd)
        raise ToolError(f"Channel {channel} is occupied there")
    v.channel = ch
    if snd:
        snd.channel = free_channel(a, a + ln, 1)
    r = done(v)
    if snd:
        r["audio"] = snd.name
    return r


@tool("video")
def video_add_image(path: str, duration: float = 4, start: float | None = None, channel: int | None = None,
                    name: str | None = None, ken_burns: float = 0) -> dict:
    """Add a still picture to the edit.

    start: seconds; omit to append
    ken_burns: slow zoom over the clip, e.g. 0.1 = 10% in, -0.1 = out
    """
    n = max(1, round(duration * rate()))
    p = existing(path)
    a, ch = place(n, start, channel, 2, picture_channels())
    s = edit_scene().sequence_editor.strips.new_image(name or Path(p).stem, p, ch, a, fit_method="FILL" if ken_burns else "FIT")
    s.duration = n
    if ken_burns:
        z = s.transform.scale_x
        for f, k in ((a, 1 if ken_burns > 0 else 1 - ken_burns), (a + n - 1, 1 + ken_burns if ken_burns > 0 else 1)):
            s.transform.scale_x = s.transform.scale_y = z * k
            s.transform.keyframe_insert("scale_x", frame=f)
            s.transform.keyframe_insert("scale_y", frame=f)
    return done(s)


@tool("video")
def video_add_scene(scene: str, start: float | None = None, channel: int | None = None, camera: str | None = None,
                    name: str | None = None, dialogue: bool = True) -> dict:
    """Cut a 3D/2D scene into the edit as a live shot. It re-renders with whatever engine that scene uses.

    camera: override the scene's camera for this shot
    dialogue: also lay in the voices from speak and perform, in sync
    """
    sc = find(bpy.data.scenes, scene, "scene")
    if sc == edit_scene():
        raise ToolError("The edit can't contain itself")
    if not (sc.camera or camera):
        raise ToolError(f"Scene '{scene}' has no camera")
    n = sc.frame_end - sc.frame_start + 1
    a, ch = place(n, start, channel, 2, picture_channels())
    s = edit_scene().sequence_editor.strips.new_scene(name or scene, sc, ch, a)
    if camera:
        s.scene_camera = find(bpy.data.objects, camera, "camera")
    voices = []
    for v in json.loads(sc.get("kf_audio", "[]")) if dialogue else []:
        at = s.left_handle + v["frame"] - sc.frame_start
        if at < s.right_handle and Path(v["path"]).exists():
            x = edit_scene().sequence_editor.strips.new_sound(f"{s.name} voice", v["path"], 100, at)
            x.channel = free_channel(x.left_handle, x.right_handle, 1)
            voices.append(x.name)
    return {**done(s), **({"dialogue": voices} if voices else {})}


@tool("video")
def video_bake_scene(name: str, path: str | None = None, samples: int | None = None,
                     quality: Literal["preview", "draft", "good", "master"] = "master") -> dict:
    """Render a live scene strip once and swap in the clip, so playback and every later export are fast. Voices, cuts and fades stay.

    path: where the clip goes; defaults to the project's cache folder
    samples: override the scene's render samples
    quality: preview is the fastest look; draft is half size
    """
    from .animation import fcurves
    from .render import render_video

    s = strip(name)
    if s.type != "SCENE":
        raise ToolError(f"'{name}' is a {s.type.lower()} strip. Only live scene strips can be baked")
    sc, ch, a, b = s.scene, s.channel, s.left_handle, s.right_handle
    at = round(s.content_start) - sc.frame_start  # timeline frame = scene frame + at
    cam = sc.camera
    sc.camera = s.scene_camera or cam
    out = path or str(engine.cache / f"{name}-{time.time_ns()}.mp4")
    try:
        r = render_video(path=out, source=sc.name, start=a - at, end=b - 1 - at, quality=quality, samples=samples, wait=True)
    finally:
        sc.camera = cam
    ed = edit_scene().sequence_editor
    keep = (s.blend_type, s.blend_alpha)
    m = ed.strips.new_movie(f"{name} baked", r["output"], free_channel(a, b, ch), a, fit_method="FIT")
    mine = s.path_from_id("blend_alpha")
    alpha = [tuple(k.co) for c in fcurves(edit_scene()) if c.data_path == mine for k in c.keyframe_points]
    ed.strips.remove(s)
    m.name, m.channel, (m.blend_type, m.blend_alpha) = name, ch, keep
    for f, v in alpha:
        m.blend_alpha = v
        m.keyframe_insert("blend_alpha", frame=f)
    return {**done(m), "clip": r["output"]}


@tool("video")
def video_add_audio(path: str, start: float = 0, volume: float = 1, channel: int | None = None, name: str | None = None,
                    trim_start: float = 0, duration: float | None = None, fade_in: float = 0, fade_out: float = 0,
                    loop_to_end: bool = False) -> dict:
    """Add music, voice-over or a sound effect.

    trim_start: seconds to skip at the head
    duration: seconds to keep
    loop_to_end: cut the audio at the end of the picture
    """
    p = existing(path)
    se = edit_scene().sequence_editor
    end = content_end(picture_channels())
    s = se.strips.new_sound(name or Path(p).stem, p, 100, fr(start))
    if not s.content_duration:
        se.strips.remove(s)
        raise ToolError(f"{p} has no readable audio")
    hs = round(trim_start * rate())
    s.left_handle += hs
    s.content_start -= hs
    if duration:
        s.right_handle = min(s.right_handle, s.left_handle + round(duration * rate()))
    if loop_to_end and end > s.left_handle:
        s.right_handle = min(s.right_handle, end)
    s.volume = volume
    ch = channel or free_channel(s.left_handle, s.right_handle, 1)
    if not clear_of(ch, s.left_handle, s.right_handle, (s,)):
        se.strips.remove(s)
        raise ToolError(f"Channel {ch} is occupied there")
    s.channel = ch
    if fade_in or fade_out:
        fade(s, fade_in, fade_out)
    return done(s)


TEXT_STYLES = {
    "title": dict(font_size=.13, location=(.5, .5), use_bold=True),
    "subtitle": dict(font_size=.05, location=(.5, .09), use_outline=True, outline_width=.12),
    "lower_third": dict(font_size=.05, location=(.06, .16), use_box=True, use_bold=True, alignment_x="LEFT", anchor_x="LEFT"),
    "caption": dict(font_size=.075, location=(.5, .28), use_bold=True, use_outline=True, outline_width=.2),
    "credits": dict(font_size=.045, location=(.5, .5)),
}


@tool("video")
def video_add_text(text: str, start: float = 0, duration: float = 3,
                   style: Literal["title", "subtitle", "lower_third", "caption", "credits"] = "title",
                   color: str | list[float] = "#ffffff", size: float | None = None, position: list[float] | None = None,
                   font: str | None = None, box: str | list[float] | None = None, fade: float = 0.25,
                   name: str | None = None, channel: int | None = None) -> dict:
    """Add a title, subtitle, lower third or caption.

    size: fraction of frame height, e.g. 0.1
    position: [x,y] 0-1 from bottom left
    font: path to .ttf/.otf
    box: background box colour, e.g. "#000000aa"
    fade: fade in/out seconds
    """
    n = max(1, round(duration * rate()))
    a, ch = place(n, start, channel, max([1, *picture_channels()]) + 1)
    s = edit_scene().sequence_editor.strips.new_effect(name or text.splitlines()[0][:24] or "Text", "TEXT", ch, a, length=n)
    s.text, s.color = text, rgba(color, linear=False)
    h = edit_scene().render.resolution_y
    st = dict(TEXT_STYLES[style])
    s.font_size = (size or st.pop("font_size")) * h
    st.pop("font_size", None)
    s.alignment_x, s.anchor_x, s.anchor_y = "CENTER", "CENTER", "CENTER"
    s.wrap_width = .9
    s.use_shadow = style != "lower_third"
    s.shadow_color = (0, 0, 0, .5)
    for k, v in st.items():
        setattr(s, k, v)
    if s.use_outline:
        s.outline_color = (0, 0, 0, 1)
    if s.use_box or box:
        s.use_box, s.box_color, s.box_margin = True, rgba(box or "#101418d0", linear=False), .012
    if position:
        s.location = position
    if font:
        s.font = bpy.data.fonts.load(existing(font), check_existing=True)
    s.blend_type = "ALPHA_OVER"
    if fade:
        _fade(s, min(fade, duration / 2), min(fade, duration / 2))
    return done(s)


@tool("video")
def video_add_color(color: str | list[float] = "#000000", duration: float = 2, start: float | None = None,
                    channel: int | None = None, name: str = "Color") -> dict:
    """Add a solid colour clip (backgrounds, gaps, flashes)."""
    n = max(1, round(duration * rate()))
    a, ch = place(n, start, channel, 2, picture_channels())
    s = edit_scene().sequence_editor.strips.new_effect(name, "COLOR", ch, a, length=n)
    s.color = rgba(color, linear=False)[:3]
    return done(s)


@tool("video", mutates=False)
def video_timeline() -> dict:
    """List every strip in the edit with times in seconds."""
    s = edit_scene(False)
    if not s:
        return {"strips": [], "duration": 0}
    r = s.render
    return {"resolution": [r.resolution_x, r.resolution_y], "fps": round(rate(), 3), "duration": sec(content_end()),
            "playhead": sec(s.frame_current),
            "strips": [describe(x) for x in sorted(strips(), key=lambda x: (x.left_handle, x.channel))]}


def cut(name: str, f: int) -> str:
    """Split one strip and return the right part's name. Blender duplicates strips joined by a transition
    and drops one copy, so give the survivors their old names back."""
    before = {x.name for x in strips()}
    left = strip(name)
    right = left.split(f, "SOFT").name
    now = {x.name: x for x in strips()}
    for n in before - set(now):
        twin = next((x for k, x in now.items() if k not in before and k != right and re.fullmatch(re.escape(n) + r"\.\d+", k)), None)
        if twin:
            twin.name = n
    return right


@tool("video")
def video_split(name: str, at: float, with_audio: bool = True) -> dict:
    """Cut a strip in two at a time (razor).

    with_audio: cut "<name> audio" at the same point
    """
    s = strip(name)
    f = fr(at)
    if not s.left_handle < f < s.right_handle:
        raise ToolError(f"{at}s is outside '{name}' ({sec(s.left_handle)}-{sec(s.right_handle)}s)")
    right = cut(name, f)
    au = next((x for x in strips() if x.name == f"{name} audio"), None)
    if with_audio and au and au.left_handle < f < au.right_handle:
        strip(cut(au.name, f)).name = f"{right} audio"
    return {"left": describe(strip(name)), "right": describe(strip(right))}


@tool("video")
def video_trim(name: str, start: float | None = None, end: float | None = None, ripple: bool = False) -> dict:
    """Set where a strip begins or ends on the timeline, revealing or hiding footage.

    start: new in point on the timeline, seconds
    end: new out point, seconds
    ripple: close or open the gap for everything after it
    """
    s = strip(name)
    a0, b0 = s.left_handle, s.right_handle
    a, b = fr(start) if start is not None else a0, fr(end) if end is not None else b0
    if b <= a:
        raise ToolError("end must be after start")
    later = [x for x in strips() if x != s and x.left_handle >= b0 and not getattr(x, "input_1", None)]
    s.left_handle, s.right_handle = a, b
    if ripple:
        if a != a0:
            s.content_start -= a - a0
        shift(later, (b - a) - (b0 - a0))
    return done(s)


def shift(items, d: int) -> None:
    if not d:
        return
    for x in sorted(items, key=lambda x: x.left_handle, reverse=d > 0):
        x.content_start += d


@tool("video")
def video_move(name: str, start: float | None = None, channel: int | None = None, with_audio: bool = True) -> dict:
    """Move a strip in time or to another channel. Higher channels are drawn on top.

    with_audio: keep "<name> audio" in sync
    """
    s = strip(name)
    group = [s]
    au = next((x for x in strips() if x.name == f"{name} audio"), None)
    if with_audio and au:
        group.append(au)
    d = fr(start) - s.left_handle if start is not None else 0
    ch = channel or s.channel
    if not clear_of(ch, s.left_handle + d, s.right_handle + d, group):
        if channel:
            raise ToolError(f"Channel {channel} is occupied there")
        ch = free_channel(s.left_handle + d, s.right_handle + d, s.channel)
    if au in group and not clear_of(au.channel, au.left_handle + d, au.right_handle + d, group):
        au.channel = free_channel(au.left_handle + d, au.right_handle + d, 1)
    s.channel = ch
    for x in group:
        x.content_start += d
    return done(s)


@tool("video")
def video_delete(names: list[str], ripple: bool = False) -> dict:
    """Remove strips.

    ripple: close the gap they leave
    """
    se = edit_scene().sequence_editor
    items = [strip(n) for n in names]
    a, b = min(s.left_handle for s in items), max(s.right_handle for s in items)
    for n in names:
        s = se.strips.get(n)
        if s:
            for fx in [x for x in se.strips if s in (getattr(x, "input_1", None), getattr(x, "input_2", None))]:
                se.strips.remove(fx)
            se.strips.remove(s)
    if ripple:
        shift([x for x in strips() if x.left_handle >= b and not getattr(x, "input_1", None)], a - b)
    sync()
    engine.editor["strip"] = None
    return {"deleted": names, "duration": sec(content_end())}


@tool("video")
def video_transition(first: str, second: str, kind: Literal["cross", "gamma_cross", "wipe", "iris", "clock", "dip"] = "cross",
                     duration: float = 0.5, color: str | list[float] = "#000000") -> dict:
    """Transition between two clips. If they don't overlap, the second clip and everything after it slide earlier.

    kind: dip fades through a colour and needs no overlap
    """
    a, b = strip(first), strip(second)
    if a.left_handle > b.left_handle:
        a, b = b, a
    n = max(2, round(duration * rate()))
    if n >= min(a.duration, b.duration):
        raise ToolError("The transition is longer than one of the clips")
    se = edit_scene().sequence_editor
    if kind == "dip":
        h = n / rate() / 2
        bg = se.strips.new_effect(f"{a.name} dip", "COLOR", 100, a.right_handle - n // 2, length=n)
        bg.color = rgba(color, linear=False)[:3]
        _fade(a, 0, h)
        _fade(b, h, 0)
        low = min(a.channel, b.channel)
        if low == 1 or not clear_of(low - 1, bg.left_handle, bg.right_handle, (bg,)):
            for x in sorted(strips(), key=lambda x: -x.channel):
                if x != bg and x.channel >= low:
                    x.channel += 1
            low += 1
        bg.channel = low - 1
        a.blend_type = b.blend_type = "ALPHA_OVER"
        return done(bg)
    have = a.right_handle - b.left_handle
    if have < n:
        at = b.left_handle
        later = [x for x in strips() if x.left_handle >= at and x != a and not getattr(x, "input_1", None)]
        if a.channel == b.channel or not clear_of(b.channel, a.right_handle - n, b.right_handle, (*later, b)):
            b.channel = free_channel(a.left_handle, content_end() + 1, max(a.channel, b.channel) + 1)
        for x in later:  # audio that would collide moves up a lane
            if x != b and not clear_of(x.channel, x.left_handle - (n - have), x.right_handle - (n - have), later):
                x.channel = free_channel(x.left_handle - n, content_end() + 1, x.channel + 1)
        shift(later, have - n)
    t = {"cross": "CROSS", "gamma_cross": "GAMMA_CROSS"}.get(kind, "WIPE")
    ch = free_channel(b.left_handle, a.right_handle, max(a.channel, b.channel) + 1)
    x = se.strips.new_effect(f"{a.name} > {b.name}", t, ch, b.left_handle, input1=a, input2=b)
    if t == "WIPE":
        x.transition_type = {"wipe": "SINGLE", "iris": "IRIS", "clock": "CLOCK"}[kind]
        x.blur_width = .1
    # crossfade the clips' own sound as well
    by = {s.name: s for s in strips()}
    h = (a.right_handle - b.left_handle) / rate()
    if f"{a.name} audio" in by:
        _fade(by[f"{a.name} audio"], 0, h)
    if f"{b.name} audio" in by:
        _fade(by[f"{b.name} audio"], h, 0)
    return done(x)


def _fade(s, fin: float, fout: float) -> None:
    path = "volume" if s.type == "SOUND" else "blend_alpha"
    v = getattr(s, path) or 1
    if path == "blend_alpha" and s.blend_type == "REPLACE":
        s.blend_type = "ALPHA_OVER"
    a, b = s.left_handle, s.right_handle - 1

    def k(f, x):
        setattr(s, path, x)
        s.keyframe_insert(path, frame=f)

    if fin:
        k(a, 0)
        k(a + round(fin * rate()), v)
    if fout:
        k(b - round(fout * rate()), v)
        k(b, 0)
    setattr(s, path, v)


fade = _fade


@tool("video")
def video_fade(name: str, fade_in: float = 0, fade_out: float = 0) -> dict:
    """Fade a clip's picture or a sound's volume in and out, in seconds."""
    s = strip(name)
    if (fade_in + fade_out) * rate() >= s.duration:
        raise ToolError("Fades are longer than the clip")
    _fade(s, fade_in, fade_out)
    return done(s)


def retime(s, factor: float) -> None:
    keys = s.retiming_keys
    keys.reset()
    ln = s.duration
    if len(keys) < 2:
        keys.add(timeline_frame=s.left_handle)
        keys.add(timeline_frame=s.right_handle)
    keys[len(keys) - 1].timeline_frame = s.left_handle + max(1, round(ln / factor))
    s.right_handle = s.left_handle + max(1, round(ln / factor))


@tool("video")
def video_speed(name: str, factor: float, ripple: bool = True) -> dict:
    """Play a clip faster or slower, together with its audio (pitch kept).

    factor: 2 = twice as fast, 0.5 = slow motion
    ripple: move later clips to follow the new end
    """
    if factor <= 0:
        raise ToolError("factor must be positive")
    s = strip(name)
    if not hasattr(s, "retiming_keys"):
        raise ToolError(f"A {s.type.lower()} strip can't be retimed")
    b0 = s.right_handle
    later = [x for x in strips() if x.left_handle >= b0 and not getattr(x, "input_1", None)]
    if factor < 1 and ripple:
        shift(later, round(s.duration / factor) - s.duration)
        later = []
    group = [s] + [x for x in strips() if x.name == f"{name} audio"]
    for x in group:
        retime(x, factor)
        if x.type == "SOUND":
            x.pitch_correction = True
    if ripple:
        shift(later, s.right_handle - b0)
    return done(s)


@tool("video")
def video_transform(name: str, scale: float | None = None, position: list[float] | None = None, rotation: float | None = None,
                    opacity: float | None = None, crop: list[int] | None = None, flip_x: bool | None = None,
                    flip_y: bool | None = None, blend: str | None = None, volume: float | None = None,
                    mute: bool | None = None, reverse: bool | None = None, settings: dict | None = None) -> dict:
    """Picture-in-picture, crop, flip, opacity, blend mode, volume and more for one strip.

    scale: multiplies the fitted size
    position: [x,y] offset from the centre as a fraction of the frame, e.g. [0.3,-0.3]
    rotation: degrees
    crop: [left,right,top,bottom] source pixels
    blend: ALPHA_OVER, ADD, SCREEN, MULTIPLY, OVERLAY, SOFT_LIGHT, LIGHTEN, DARKEN...
    settings: any other property of the strip, e.g. {"text":"New title"}
    """
    s = strip(name)
    r = edit_scene().render
    visual = s.type != "SOUND"
    if visual:
        t = s.transform
        if scale is not None:
            t.scale_x *= scale
            t.scale_y *= scale
        if position is not None:
            t.offset_x, t.offset_y = position[0] * r.resolution_x, position[1] * r.resolution_y
        if rotation is not None:
            import math

            t.rotation = math.radians(rotation)
        if crop:
            s.crop.min_x, s.crop.max_x, s.crop.max_y, s.crop.min_y = crop
        if (scale is not None or position is not None or crop) and s.blend_type == "REPLACE":
            s.blend_type = "ALPHA_OVER"
        for a, v in (("use_flip_x", flip_x), ("use_flip_y", flip_y), ("blend_alpha", opacity), ("use_reverse_frames", reverse)):
            if v is not None:
                setattr(s, a, v)
        if blend:
            s.blend_type = blend.upper()
    if volume is not None:
        if not hasattr(s, "volume"):
            au = next((x for x in strips() if x.name == f"{name} audio"), None)
            if not au:
                raise ToolError(f"'{name}' has no audio")
            au.volume = volume
        else:
            s.volume = volume
    if mute is not None:
        s.mute = mute
    if settings:
        set_attrs(s, settings, f"{s.type.lower()} strip")
    return done(s)


@tool("video")
def video_grade(name: str, brightness: float = 0, contrast: float = 0, saturation: float | None = None,
                lift: str | list[float] | None = None, gamma: str | list[float] | None = None,
                gain: str | list[float] | None = None, white_balance: str | list[float] | None = None,
                clear: bool = False) -> dict:
    """Colour grade a strip. Presets: see preset_list kind "macro" (grade_*).

    brightness: about -50 to 50
    contrast: about -50 to 50
    saturation: 1 = unchanged, 0 = black and white
    lift: shadows as [r,g,b] around 1
    gamma: midtones as [r,g,b] around 1
    gain: highlights as [r,g,b] around 1
    white_balance: colour that should become white
    clear: remove the existing grade first
    """
    s = strip(name)
    if s.type == "SOUND":
        raise ToolError("Can't grade a sound")
    if clear:
        for m in [m for m in s.modifiers if m.name.startswith("grade")]:
            s.modifiers.remove(m)
        s.color_saturation = 1
    if saturation is not None:
        s.color_saturation = saturation
    if brightness or contrast:
        m = s.modifiers.new("grade contrast", "BRIGHT_CONTRAST")
        m.bright, m.contrast = brightness / 100, contrast
    if any(x is not None for x in (lift, gamma, gain)):
        cb = s.modifiers.new("grade balance", "COLOR_BALANCE").color_balance
        for a, v in (("lift", lift), ("gamma", gamma), ("gain", gain)):
            if v is not None:
                setattr(cb, a, rgba(v, linear=False)[:3])
    if white_balance is not None:
        s.modifiers.new("grade white", "WHITE_BALANCE").white_value = rgba(white_balance, linear=False)[:3]
    return done(s)


@tool("video")
def video_effect(name: str, effect: Literal["blur", "glow", "bloom", "vignette", "grain", "chroma_key", "chromatic_aberration",
                                            "lens_distortion", "pixelate", "painterly", "posterize", "sharpen",
                                            "teal_orange", "streaks", "exposure", "tint"],
                 amount: float | None = None, color: str | list[float] | None = None, size: float | None = None) -> dict:
    """Apply a visual effect to one strip, including chroma key (green screen). Put the background on a lower channel.

    color: key colour for chroma_key (default green), or tint
    """
    from .vfx import effect_nodes

    s = strip(name)
    if s.type == "SOUND":
        raise ToolError("Use video_audio_effect for sounds")
    if effect == "glow":
        effect = "bloom"
    ng = bpy.data.node_groups.new(f"{name} {effect}", "CompositorNodeTree")
    ng.interface.new_socket("Image", in_out="INPUT", socket_type="NodeSocketColor")
    ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    i, o = ng.nodes.new("NodeGroupInput"), ng.nodes.new("NodeGroupOutput")
    ng.links.new(effect_nodes(ng, effect, amount, color, size, i.outputs[0], effect), o.inputs[0])
    m = s.modifiers.new(effect, "COMPOSITOR")
    m.node_group = ng
    if effect == "chroma_key":
        s.blend_type = "ALPHA_OVER"
    return done(s)


@tool("video")
def video_audio_effect(name: str, effect: Literal["normalize", "echo", "pitch", "lowpass", "highpass", "reverse"],
                       amount: float | None = None) -> dict:
    """Process a sound strip. Writes a new file; the original is untouched and undo restores it.

    amount: normalize: peak 0-1; echo: decay 0-1; pitch: factor (length kept); lowpass/highpass: cutoff in Hz
    """
    import hashlib
    import wave

    import aud
    import numpy as np

    from ..core.paths import user_dir

    s = strip(name)
    if s.type != "SOUND":
        s = strip(f"{name} audio")
    src = existing(bpy.path.abspath(s.sound.filepath))
    snd = aud.Sound(src)
    hz = int(snd.specs[0])
    if effect == "normalize":
        peak = float(np.abs(snd.data()).max())
        if peak < 1e-5:
            raise ToolError(f"'{s.name}' is silent")
        out = snd.volume((amount or .95) / peak)
    elif effect == "echo":
        d = snd.data()
        n, k = int(hz * .28), amount if amount is not None else .4
        if not 0 <= k < 1:
            raise ToolError("echo decay must be between 0 and 1")
        wet = d.copy()
        for i in range(1, 6):
            if i * n < len(d):
                wet[i * n:] += d[:-i * n] * k ** i
        out = aud.Sound.buffer(np.ascontiguousarray(wet / max(1, np.abs(wet).max()), np.float32), hz)
    elif effect == "pitch":
        out = snd.timeStretchPitchScale(1, amount or 1.2)
    elif effect == "reverse":
        out = aud.Sound.buffer(np.ascontiguousarray(snd.data()[::-1], np.float32), hz)
    else:
        out = snd.lowpass(amount or 800) if effect == "lowpass" else snd.highpass(amount or 200)
    tag = hashlib.sha1(f"{src}|{Path(src).stat().st_mtime_ns}|{effect}|{amount}".encode()).hexdigest()[:10]
    p = user_dir("media") / f"{Path(src).stem[:60]}-{effect}-{tag}.wav"
    if not p.exists():
        d = np.asarray(out.data())
        with wave.open(str(p), "wb") as w:
            w.setparams((d.shape[1], 2, hz, 0, "NONE", ""))
            w.writeframes((np.clip(d, -1, 1) * 32767).astype("<i2").tobytes())
        Path(f"{p}.from").write_text(src)  # so rights_check can follow a processed sound to its source
    s.sound = bpy.data.sounds.load(str(p), check_existing=True)
    return done(s)


@tool("video")
def video_adjustment(effect: Literal["bloom", "vignette", "grain", "chromatic_aberration", "teal_orange", "sharpen", "tint",
                                     "exposure", "blur", "pixelate"],
                     start: float = 0, duration: float | None = None, amount: float | None = None,
                     color: str | list[float] | None = None) -> dict:
    """Apply an effect to everything below it for a time range (adjustment layer). Defaults to the whole edit."""
    a = fr(start)
    n = round(duration * rate()) if duration else content_end() - a
    if n < 1:
        raise ToolError("The edit is empty")
    ch = max((s.channel for s in strips()), default=1) + 1
    s = edit_scene().sequence_editor.strips.new_effect(f"{effect} layer", "ADJUSTMENT", ch, a, length=n)
    return video_effect(s.name, effect, amount, color)


@tool("video", mutates=False)
def frame_goto(seconds: float) -> dict:
    """Move the edit's playhead."""
    s = edit_scene()
    s.frame_current = fr(seconds)
    engine.touch()
    return {"frame": s.frame_current}


def ts(v: str) -> float:
    h, m, s = v.strip().replace(",", ".").split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


@tool("video")
def subtitles_import(path: str | None = None, srt: str | None = None, style: Literal["subtitle", "caption"] = "subtitle",
                     offset: float = 0) -> dict:
    """Add subtitles from an .srt/.vtt file or inline SRT text.

    offset: seconds to shift all cues
    """
    if not (path or srt):
        raise ToolError("Pass path or srt")
    raw = srt or Path(existing(path)).read_text(encoding="utf-8-sig")
    n = 0
    ch = max([1, *(s.channel for s in strips())]) + 1
    for block in re.split(r"\n\s*\n", raw.replace("\r", "")):
        m = re.search(r"((?:\d+:)?\d+:\d+[.,]\d+)\s*-->\s*((?:\d+:)?\d+:\d+[.,]\d+)[^\n]*\n(.+)", block, re.S)
        if m:
            a, b = (ts(x if x.count(":") == 2 else "0:" + x) for x in m.groups()[:2])
            n += 1
            video_add_text(re.sub(r"<[^>]+>", "", m.group(3)).strip(), a + offset, max(b - a, 1 / rate()), style, fade=0,
                           name=f"sub {n:03d}", channel=ch if clear_of(ch, fr(a + offset), fr(b + offset)) else None)
    if not n:
        raise ToolError("No subtitle cues found")
    return {"subtitles": n}


@tool("video", mutates=False)
def subtitles_export(path: str) -> dict:
    """Write all text strips to an .srt file."""
    def f(t):
        ms = round(t * 1000)
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

    subs = sorted((s for s in strips() if s.type == "TEXT"), key=lambda s: s.left_handle)
    p = out_path(path, ".srt")
    Path(p).write_text("\n".join(f"{i}\n{f(sec(s.left_handle))} --> {f(sec(s.right_handle))}\n{s.text}\n"
                                 for i, s in enumerate(subs, 1)), encoding="utf-8")
    return {"path": p, "cues": len(subs)}
