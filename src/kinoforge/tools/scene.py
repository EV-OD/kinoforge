"""Project, scenes, frame range, output settings."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import bpy

from ..core.engine import engine
from ..core.registry import ToolError, tool
from ..core.util import find, out_path, summary

ENGINES = {"eevee": "BLENDER_EEVEE", "cycles": "CYCLES", "workbench": "BLENDER_WORKBENCH"}


@tool("project")
def project_new(width: int = 1920, height: int = 1080, fps: float = 24, duration: float = 5) -> dict:
    """Start an empty project (no objects, no camera).

    duration: seconds
    """
    engine.reset(keep_undo=True)
    scene_settings(width=width, height=height, fps=fps, start=1, end=max(1, round(duration * fps)))
    return project_info()


@tool("project")
def project_open(path: str) -> dict:
    """Open a .blend project (any Blender file works)."""
    p = Path(path).expanduser().resolve()
    if not p.exists():
        raise ToolError(f"File not found: {p}")
    bpy.ops.wm.open_mainfile(filepath=str(p), load_ui=False)
    bpy.ops.file.make_paths_absolute()
    engine.project = p
    engine.editor.update(selected=None, strip=None)
    engine.clear_undo()
    return project_info()


@tool("project", mutates=False)
def project_save(path: str | None = None) -> dict:
    """Save the project as a .blend file. Opens in Blender too.

    path: defaults to where it was last saved
    """
    if not path and not engine.project:
        raise ToolError("Not saved yet: pass a path")
    p = out_path(path or str(engine.project), ".blend")
    # copy=True keeps absolute media paths and leaves undo snapshots untouched
    bpy.ops.wm.save_as_mainfile(filepath=p, copy=True, compress=True, relative_remap=False)
    engine.project, engine.dirty = Path(p), False
    engine.touch()
    return {"saved": p}


@tool("project", mutates=False)
def project_info() -> dict:
    """Overview of the project: scenes, settings, objects, camera, edit. Call this first to orient yourself."""
    s = bpy.context.scene
    r = s.render
    objs = list(s.objects)
    return {
        "project": str(engine.project) if engine.project else None,
        "unsaved_changes": engine.dirty,
        "scene": s.name,
        "scenes": [x.name for x in bpy.data.scenes],
        "engine": next((k for k, v in ENGINES.items() if v == r.engine), r.engine),
        "gpu": engine.gpu,
        "resolution": [r.resolution_x, r.resolution_y],
        "fps": round(r.fps / r.fps_base, 3),
        "frame": s.frame_current,
        "frame_range": [s.frame_start, s.frame_end],
        "camera": s.camera.name if s.camera else None,
        "objects": [summary(o) for o in objs[:150]],
        "object_count": len(objs),
        "materials": [m.name for m in bpy.data.materials][:100],
        "edit_strips": sum(len(x.sequence_editor.strips_all) for x in bpy.data.scenes if x.sequence_editor),
    }


@tool("project")
def scene_settings(width: int | None = None, height: int | None = None, fps: float | None = None,
                   start: int | None = None, end: int | None = None, frame: int | None = None,
                   engine_name: Literal["eevee", "cycles", "workbench"] | None = None, samples: int | None = None,
                   transparent: bool | None = None, motion_blur: bool | None = None,
                   exposure: float | None = None,
                   view_transform: Literal["AgX", "Filmic", "Standard", "Khronos PBR Neutral"] | None = None,
                   look: str | None = None) -> dict:
    """Change output size, frame rate, frame range, render engine and look of the current scene.

    start: first frame
    end: last frame
    frame: current frame
    engine_name: eevee is fast real-time, cycles is physically accurate path tracing
    samples: render samples for the chosen engine
    transparent: render the background transparent (for compositing)
    look: contrast look, e.g. "AgX - Punchy"
    """
    s = bpy.context.scene
    r = s.render
    if width:
        r.resolution_x = width
    if height:
        r.resolution_y = height
    if fps:
        r.fps = max(1, round(fps))
        r.fps_base = r.fps / fps
    if start is not None:
        s.frame_start = start
    if end is not None:
        s.frame_end = end
    if engine_name:
        r.engine = ENGINES[engine_name]
    if samples:
        if r.engine == "CYCLES":
            s.cycles.samples = samples
        else:
            s.eevee.taa_render_samples = samples
    if transparent is not None:
        r.film_transparent = transparent
    if motion_blur is not None:
        r.use_motion_blur = motion_blur
    if exposure is not None:
        s.view_settings.exposure = exposure
    if view_transform:
        s.view_settings.view_transform = view_transform
    if look:
        s.view_settings.look = look
    if frame is not None:
        s.frame_set(frame)
    return {"resolution": [r.resolution_x, r.resolution_y], "fps": round(r.fps / r.fps_base, 3),
            "frame_range": [s.frame_start, s.frame_end], "frame": s.frame_current, "engine": r.engine,
            "samples": s.cycles.samples if r.engine == "CYCLES" else s.eevee.taa_render_samples}


@tool("project", mutates=False)
def frame_set(frame: int) -> dict:
    """Move the playhead of the current scene."""
    bpy.context.scene.frame_set(frame)
    engine.touch()
    return {"frame": frame}


@tool("project")
def scene_manage(action: Literal["add", "switch", "remove", "rename", "duplicate"], name: str,
                 new_name: str | None = None) -> dict:
    """Manage scenes. Use one scene per 3D/2D shot, then cut them together with video_add_scene.

    name: scene to act on (for add/duplicate: the new scene's name)
    new_name: for rename
    """
    cur = bpy.context.scene
    if action in ("add", "duplicate"):
        if name in bpy.data.scenes:
            raise ToolError(f"Scene '{name}' already exists")
        if action == "duplicate":
            bpy.ops.scene.new(type="FULL_COPY")
            s = bpy.context.scene
            s.name = name
        else:
            s = bpy.data.scenes.new(name)
            for a in ("resolution_x", "resolution_y", "fps", "fps_base", "engine"):
                setattr(s.render, a, getattr(cur.render, a))
            s.frame_start, s.frame_end = cur.frame_start, cur.frame_end
            s.cycles.device, s.cycles.samples = cur.cycles.device, cur.cycles.samples
            s.cycles.use_denoising = True
            s.cycles.denoising_use_gpu = cur.cycles.denoising_use_gpu
            s.cycles.adaptive_threshold = cur.cycles.adaptive_threshold
            s.eevee.use_raytracing, s.eevee.taa_render_samples = True, cur.eevee.taa_render_samples
            s.world = bpy.data.worlds.new(name)
        bpy.context.window.scene = s
    else:
        s = find(bpy.data.scenes, name, "scene")
        if action == "switch":
            bpy.context.window.scene = s
        elif action == "rename":
            if not new_name:
                raise ToolError("rename needs new_name")
            s.name = new_name
        elif len(bpy.data.scenes) == 1:
            raise ToolError("Can't remove the only scene")
        else:
            bpy.data.scenes.remove(s)
    engine.editor["selected"] = None
    return {"scene": bpy.context.scene.name, "scenes": [x.name for x in bpy.data.scenes]}


@tool("project", mutates=False)
def undo(steps: int = 1) -> dict:
    """Undo the last change (every mutating tool call is one step)."""
    return engine.step(-steps)


@tool("project", mutates=False)
def redo(steps: int = 1) -> dict:
    """Redo an undone change."""
    return engine.step(steps)


@tool("project", mutates=False)
def history(limit: int = 30) -> list:
    """Recent tool calls made by anyone (user, agent, scripts) on this project."""
    return engine.log[-limit:]
