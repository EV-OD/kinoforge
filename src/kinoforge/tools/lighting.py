"""Lights, environment and cameras."""

from __future__ import annotations

import math
from typing import Literal

import bpy
from mathutils import Vector

from ..core.registry import ToolError, tool
from ..core.util import color as rgba
from ..core.util import existing, link, obj, rad3, summary, update, vec3
from .objects import finish


def aim(o, target) -> None:
    d = Vector(target) - o.location
    if d.length < 1e-6:
        raise ToolError("Can't aim at a point it is already on")
    o.rotation_mode = "XYZ"
    o.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


def point(target: str | list[float]) -> Vector:
    """An object's visual centre, or coordinates."""
    if isinstance(target, str):
        o = obj(target)
        update()
        if o.type in ("MESH", "FONT", "CURVE", "GREASEPENCIL", "META"):
            return sum(((o.matrix_world @ Vector(c)) for c in o.bound_box), Vector()) / 8
        return o.matrix_world.translation.copy()
    return Vector(vec3(target))


@tool("lighting")
def light_add(type: Literal["POINT", "SUN", "SPOT", "AREA"] = "AREA", name: str | None = None,
              location: list[float] | None = None, look_at: str | list[float] | None = None,
              rotation: list[float] | None = None, energy: float | None = None, color: str | list[float] | None = None,
              temperature: float | None = None, size: float = 1, spot_angle: float = 45, spot_blend: float = 0.3) -> dict:
    """Add a light.

    look_at: object name or [x,y,z] to aim at
    energy: watts (sun: strength, about 1-5)
    temperature: Kelvin, e.g. 3200 tungsten, 5600 daylight
    size: softness: area width or source radius in metres
    """
    d = bpy.data.lights.new(name or type.title(), type)
    d.energy = energy if energy is not None else {"SUN": 3, "POINT": 300, "SPOT": 500, "AREA": 300}[type]
    if color is not None:
        d.color = rgba(color)[:3]
    if temperature:
        d.use_temperature, d.temperature = True, temperature
    if type == "AREA":
        d.size = size
    elif type == "SUN":
        d.angle = math.radians(min(size, 90))
    else:
        d.shadow_soft_size = size / 10
    if type == "SPOT":
        d.spot_size, d.spot_blend = math.radians(spot_angle), spot_blend
    o = link(bpy.data.objects.new(d.name, d))
    o.location = vec3(location, (3, -3, 4))
    if rotation is not None:
        o.rotation_euler = rad3(rotation)
    elif type != "POINT":
        aim(o, point(look_at) if look_at is not None else (0, 0, 0))
    return finish(o)


@tool("lighting")
def world_set(color: str | list[float] | None = None, strength: float | None = None, hdri: str | None = None,
              rotation: float = 0, sky: bool = False, sun_elevation: float = 15, sun_rotation: float = 0) -> dict:
    """Set the environment: flat colour, an HDRI image, or a physical sky.

    hdri: path to an .hdr/.exr panorama
    rotation: degrees, turns the HDRI
    sky: use the physical sky
    sun_elevation: degrees above the horizon (2 = sunset)
    """
    s = bpy.context.scene
    w = s.world or bpy.data.worlds.new("World")
    s.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    bg, out = nt.nodes.new("ShaderNodeBackground"), nt.nodes.new("ShaderNodeOutputWorld")
    nt.links.new(bg.outputs[0], out.inputs["Surface"])
    bg.inputs["Strength"].default_value = strength if strength is not None else (0.15 if sky else 1)
    if hdri:
        env = nt.nodes.new("ShaderNodeTexEnvironment")
        env.image = bpy.data.images.load(existing(hdri), check_existing=True)
        co, mp = nt.nodes.new("ShaderNodeTexCoord"), nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Rotation"].default_value = (0, 0, math.radians(rotation))
        nt.links.new(co.outputs["Generated"], mp.inputs[0])
        nt.links.new(mp.outputs[0], env.inputs[0])
        nt.links.new(env.outputs[0], bg.inputs[0])
    elif sky:
        t = nt.nodes.new("ShaderNodeTexSky")
        t.sky_type = "MULTIPLE_SCATTERING"
        t.sun_elevation, t.sun_rotation = math.radians(sun_elevation), math.radians(sun_rotation)
        nt.links.new(t.outputs[0], bg.inputs[0])
    else:
        c = rgba(color if color is not None else "#0b0d12")
        bg.inputs["Color"].default_value = c
        w.color = c[:3]
    return {"world": w.name, "mode": "hdri" if hdri else "sky" if sky else "color"}


@tool("camera")
def camera_add(name: str = "Camera", location: list[float] | None = None, look_at: str | list[float] | None = None,
               rotation: list[float] | None = None, lens: float = 50, ortho_scale: float | None = None,
               active: bool = True) -> dict:
    """Add a camera and make it the active one.

    look_at: object name or [x,y,z]
    lens: focal length in mm (24 wide, 50 normal, 85+ portrait)
    ortho_scale: set for an orthographic camera (2D, isometric)
    """
    d = bpy.data.cameras.new(name)
    d.lens = lens
    if ortho_scale:
        d.type, d.ortho_scale = "ORTHO", ortho_scale
    o = link(bpy.data.objects.new(name, d))
    o.location = vec3(location, (7, -7, 5))
    if rotation is not None:
        o.rotation_euler = rad3(rotation)
    else:
        aim(o, point(look_at) if look_at is not None else (0, 0, 0))
    if active or not bpy.context.scene.camera:
        bpy.context.scene.camera = o
    return finish(o)


def active_camera(name: str | None):
    o = obj(name, "CAMERA") if name else bpy.context.scene.camera
    if not o:
        raise ToolError("The scene has no camera: call camera_add first")
    return o


@tool("camera")
def camera_set(name: str | None = None, active: bool | None = None, look_at: str | list[float] | None = None,
               lens: float | None = None, focus: str | float | None = None, fstop: float | None = None,
               ortho_scale: float | None = None, perspective: bool = False, clip_end: float | None = None,
               shift_x: float | None = None, shift_y: float | None = None) -> dict:
    """Adjust a camera: aim, lens and depth of field.

    name: defaults to the active camera
    focus: object to focus on or a distance in metres; turns on depth of field
    fstop: lower = blurrier background
    """
    o = active_camera(name)
    d = o.data
    if active:
        bpy.context.scene.camera = o
    if look_at is not None:
        aim(o, point(look_at))
    if lens:
        d.lens = lens
    if focus is not None:
        d.dof.use_dof = True
        try:
            d.dof.focus_distance = float(focus)
            d.dof.focus_object = None
        except ValueError:
            d.dof.focus_object = obj(focus)
    if fstop:
        d.dof.use_dof, d.dof.aperture_fstop = True, fstop
    if ortho_scale:
        d.type, d.ortho_scale = "ORTHO", ortho_scale
    if perspective:
        d.type = "PERSP"
    for k, v in (("clip_end", clip_end), ("shift_x", shift_x), ("shift_y", shift_y)):
        if v is not None:
            setattr(d, k, v)
    return summary(o)


@tool("camera")
def camera_frame(objects: list[str] | None = None, name: str | None = None, margin: float = 1.15) -> dict:
    """Move the camera (keeping its angle) so objects fill the frame.

    objects: defaults to everything visible
    margin: 1 = tight
    """
    o = active_camera(name)
    update()
    objs = [obj(n) for n in objects] if objects else [
        x for x in bpy.context.scene.objects if x.type in ("MESH", "FONT", "CURVE", "GREASEPENCIL") and not x.hide_render]
    pts = [x.matrix_world @ Vector(c) for x in objs for c in x.bound_box]
    if not pts:
        raise ToolError("Nothing to frame")
    s = bpy.context.scene
    dg = bpy.context.evaluated_depsgraph_get()
    co, scale = o.camera_fit_coords(dg, [c for p in pts for c in p])
    centre = sum(pts, Vector()) / len(pts)
    if o.data.type == "ORTHO":
        o.data.ortho_scale = scale * margin
        o.location = co
    else:
        o.location = centre + (Vector(co) - centre) * margin
    update()
    return {**summary(o), "scene": s.name}


@tool("camera")
def camera_move(move: Literal["orbit", "dolly_in", "dolly_out", "truck_left", "truck_right", "crane_up", "crane_down",
                              "zoom_in", "zoom_out", "dolly_zoom", "handheld", "static"],
                start: int | None = None, end: int | None = None, target: str | list[float] | None = None,
                amount: float | None = None, ease: bool = True, name: str | None = None) -> dict:
    """Animate a classic camera move between two frames.

    start: defaults to the scene start
    end: defaults to the scene end
    target: object or point the move is about; the camera keeps looking at it
    amount: orbit degrees (default 360), distance in metres, zoom factor, or handheld strength
    """
    from .animation import key, noise, set_interp

    cam = active_camera(name)
    s = bpy.context.scene
    a, b = start or s.frame_start, end or s.frame_end
    if b <= a:
        raise ToolError("end must be after start")
    interp = "BEZIER" if ease else "LINEAR"
    tgt = point(target) if target is not None else None
    if move == "static":
        return summary(cam)
    if move == "handheld":
        k = amount or 1
        for path, st, sc in (("location", 0.03 * k, 45), ("rotation_euler", 0.008 * k, 35)):
            key(cam, path, a)
            noise(cam, path, st, sc)
        return {"camera": cam.name, "move": move}
    m = cam.matrix_world.copy()
    fwd, right, up = -m.col[2].xyz, m.col[0].xyz, m.col[1].xyz
    if move == "orbit":
        c = tgt if tgt is not None else Vector((0, 0, 0))
        deg = amount if amount is not None else 360
        off = cam.location - c
        n = max(2, math.ceil(abs(deg) / 10))
        prev = None
        for i in range(n + 1):
            t = i / n
            f = t * t * (3 - 2 * t) if ease and abs(deg) % 360 else t  # full turns stay seamless
            ang = math.radians(deg) * f
            cam.location = c + Vector((off.x * math.cos(ang) - off.y * math.sin(ang),
                                       off.x * math.sin(ang) + off.y * math.cos(ang), off.z))
            e = (c - cam.location).to_track_quat("-Z", "Y").to_euler("XYZ", prev) if prev else \
                (c - cam.location).to_track_quat("-Z", "Y").to_euler("XYZ")
            cam.rotation_mode = "XYZ"
            cam.rotation_euler = prev = e
            key(cam, "location", a + (b - a) * t)
            key(cam, "rotation_euler", a + (b - a) * t)
        interp = "BEZIER" if n < 4 else "LINEAR"
        set_interp(cam, None, interp)
        return {"camera": cam.name, "move": move, "frames": [a, b]}
    if move in ("zoom_in", "zoom_out"):
        k = amount or 1.5
        key(cam.data, "lens", a)
        cam.data.lens *= k if move == "zoom_in" else 1 / k
        key(cam.data, "lens", b)
        set_interp(cam.data, "lens", interp)
        return {"camera": cam.name, "move": move, "frames": [a, b]}
    dist = amount if amount is not None else 2
    vec = {"dolly_in": fwd, "dolly_out": -fwd, "truck_left": -right, "truck_right": right, "crane_up": up,
           "crane_down": -up, "dolly_zoom": fwd}[move] * dist
    p0 = cam.location.copy()
    steps = 12 if move == "dolly_zoom" or tgt is not None else 1
    lens0 = cam.data.lens
    d0 = ((tgt if tgt is not None else p0 + fwd * 5) - p0).length
    for i in range(steps + 1):
        t = i / steps
        f = t * t * (3 - 2 * t) if ease and steps > 1 else t
        cam.location = p0 + vec * f
        fr = a + (b - a) * t
        key(cam, "location", fr)
        if tgt is not None and move != "dolly_zoom":
            aim(cam, tgt)
            key(cam, "rotation_euler", fr)
        if move == "dolly_zoom":
            cam.data.lens = lens0 * max(0.05, (d0 - dist * f) / d0)
            key(cam.data, "lens", fr)
    set_interp(cam, None, interp if steps == 1 else "LINEAR")
    return {"camera": cam.name, "move": move, "frames": [a, b]}


@tool("camera")
def camera_cut(frame: int, camera: str) -> dict:
    """Switch to another camera at a frame (multi-camera editing inside one scene)."""
    c = obj(camera, "CAMERA")
    s = bpy.context.scene
    m = next((m for m in s.timeline_markers if m.frame == frame), None) or s.timeline_markers.new(camera, frame=frame)
    m.camera = c
    return {"cuts": sorted([m.frame, m.camera.name] for m in s.timeline_markers if m.camera)}
