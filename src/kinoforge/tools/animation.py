"""Keyframes, easing, motion presets, paths, shape keys, drivers. All times are frames."""

from __future__ import annotations

import math
from typing import Any, Literal

import bpy

from ..core.registry import ToolError, tool
from ..core.util import color, find, obj, rad3, update, vec3

ALIASES = {"rotation": "rotation_euler", "position": "location", "hide": "hide_render"}
Interp = Literal["BEZIER", "LINEAR", "CONSTANT", "SINE", "QUAD", "CUBIC", "EXPO", "BACK", "BOUNCE", "ELASTIC"]


def fcurves(id_) -> list:
    """All F-curves animating an ID block (slotted actions)."""
    ad = getattr(id_, "animation_data", None)
    if not ad or not ad.action or not ad.action_slot:
        return []
    return [f for layer in ad.action.layers for st in layer.strips
            for bag in [st.channelbag(ad.action_slot)] if bag for f in bag.fcurves]


def bag_of(id_, fc):
    ad = id_.animation_data
    for layer in ad.action.layers:
        for st in layer.strips:
            b = st.channelbag(ad.action_slot)
            if b and any(f == fc for f in b.fcurves):
                return b


def full_path(target, path: str) -> str:
    """Data path from the owning ID."""
    if target == target.id_data:
        return path
    base = target.path_from_id()
    return base + path if path.startswith("[") else f"{base}.{path}"


def key(target, path: str, frame: float, index: int = -1) -> None:
    if not target.keyframe_insert(path, index=index, frame=frame):
        raise ToolError(f"Can't keyframe {path}")


def set_interp(target, path: str | None, interp: str, easing: str = "AUTO", frames: set | None = None) -> None:
    fp = full_path(target, path) if path else None
    for f in fcurves(target.id_data):
        if fp is None or f.data_path == fp:
            for k in f.keyframe_points:
                if frames is None or k.co.x in frames:
                    k.interpolation, k.easing = interp, easing
            f.update()


def noise(target, path: str, strength: float, scale: float, start: int | None = None, end: int | None = None):
    fp = full_path(target, path)
    for i, f in enumerate(f for f in fcurves(target.id_data) if f.data_path == fp):
        m = f.modifiers.new("NOISE")
        m.strength, m.scale, m.phase, m.depth = strength, scale, i * 37.7 + 1, 1
        if start is not None and end is not None:
            m.use_restricted_range, m.frame_start, m.frame_end = True, start, end
            m.blend_in = m.blend_out = min(6, (end - start) / 3)


def resolve(target: str):
    """'Cube', 'Rig:hand.L', 'material:Gold', 'camera:Cam', 'light:Key', 'scene', 'world', 'strip:Title'
    or 'Cube.modifiers.Bevel' -> the RNA struct to animate."""
    s = bpy.context.scene
    if target == "scene":
        return s
    if target == "world":
        return s.world
    kind, _, rest = target.partition(":")
    if rest and kind == "material":
        from .materials import principled

        return principled(find(bpy.data.materials, rest, "material"))
    if rest and kind == "strip":
        from .video import strip

        return strip(rest)
    if rest and kind in ("camera", "light", "data"):
        return obj(rest).data
    if rest:
        o = obj(kind, "ARMATURE")
        return find(o.pose.bones, rest, "bone")
    if ".modifiers." in target or ".constraints." in target:
        for c in ("modifiers", "constraints"):
            name, sep, sub = target.partition(f".{c}.")
            if sep:
                return find(getattr(obj(name), c), sub, c[:-1])
    return obj(target)


def prop_of(t, prop: str) -> tuple[Any, str]:
    """Map a friendly property onto (struct, path), including material sockets."""
    if getattr(t, "bl_idname", "") == "ShaderNodeBsdfPrincipled":
        from .materials import SOCKETS

        s = t.inputs.get(SOCKETS.get(prop, prop))
        if not s:
            raise ToolError(f"Material has no '{prop}'. Try: {', '.join(SOCKETS)}")
        return s, "default_value"
    path = ALIASES.get(prop, prop)
    try:
        t.path_resolve(path)
    except ValueError:
        raise ToolError(f"'{getattr(t, 'name', t)}' has no property '{prop}'") from None
    return t, path


def assign_value(st, path: str, value: Any) -> int:
    """Set a value (friendly units) and return the keyframe index."""
    if path == "default_value" and getattr(st, "type", "") == "RGBA":
        st.default_value = color(value)
        return -1
    if path == "rotation_euler":
        if hasattr(st, "rotation_mode") and st.rotation_mode == "QUATERNION":
            st.rotation_mode = "XYZ"
        value = rad3(value)
    elif isinstance(value, str) and "color" in path:
        c = color(value)
        value = c[: len(st.path_resolve(path))]
    owner, _, attr = path.rpartition(".")
    holder = st.path_resolve(owner) if owner else st
    index = -1
    if attr.endswith("]"):  # location[2], ["custom"]
        attr, _, i = attr[:-1].rpartition("[")
        if i.strip("\"'") != i:
            holder[i.strip("\"'")] = value
            return -1
        getattr(holder, attr)[int(i)] = value
        return int(i)
    cur = getattr(holder, attr)
    if not isinstance(value, (list, tuple)) and hasattr(cur, "__len__") and not isinstance(cur, str):
        value = (value,) * len(cur)
    setattr(holder, attr, value)
    return index


@tool("animation")
def animate(target: str, property: str, keys: list[list[Any]], interpolation: Interp = "BEZIER",
            easing: Literal["AUTO", "EASE_IN", "EASE_OUT", "EASE_IN_OUT"] = "AUTO", replace: bool = False) -> dict:
    """Animate any property with keyframes. The main animation tool.

    target: "Cube", "Rig:hand.L" (bone), "material:Gold", "camera:Cam" or "light:Key" (their data), "world", "scene", "strip:Clip", "Cube.modifiers.Bevel", "Cube.constraints.Track To"
    property: location, rotation (degrees), scale, hide, lens, energy, color, emission_strength, location[2], or any Blender path
    keys: [[frame, value], ...] e.g. [[1,[0,0,0]],[48,[0,0,3]]]
    interpolation: BACK overshoots, BOUNCE and ELASTIC are physical, CONSTANT holds (stop motion)
    replace: delete this property's old keys first
    """
    t = resolve(target)
    st, path = prop_of(t, property)
    base = path.split("[")[0] if path[-1] == "]" and path[-2].isdigit() else path
    if replace:
        _clear(st, base)
    for k in keys:
        if len(k) != 2:
            raise ToolError("keys must be [[frame, value], ...]")
        idx = assign_value(st, path, k[1])
        key(st, base, float(k[0]), idx)
    set_interp(st, base, interpolation, easing, {float(k[0]) for k in keys})
    s = bpy.context.scene
    s.frame_set(s.frame_current)
    return {"target": target, "property": property, "keys": len(keys)}


def _clear(st, path: str | None) -> int:
    id_ = st.id_data
    fp = full_path(st, path) if path else (None if st == id_ else st.path_from_id())
    n = 0
    for f in list(fcurves(id_)):
        if fp is None or f.data_path == fp or (path is None and f.data_path.startswith(fp)):
            bag_of(id_, f).fcurves.remove(f)
            n += 1
    return n


@tool("animation")
def animation_clear(target: str, property: str | None = None) -> dict:
    """Remove animation from a target, or only from one property."""
    t = resolve(target)
    st, path = prop_of(t, property) if property else (t, None)
    return {"removed_curves": _clear(st, path)}


def animated_ids() -> list:
    s = bpy.context.scene
    ids: list = []
    for o in s.objects:
        ids += [o] + ([o.data] if o.data else [])
        ids += [m.material.node_tree for m in o.material_slots if m.material and m.material.node_tree]
    return [*ids, s]


@tool("animation")
def keyframe_edit(id: str, kind: str, channel: str, frame: float, action: Literal["move", "delete", "interpolation"] = "move",
                  to: float | None = None, interpolation: Interp | None = None) -> dict:
    """Move, delete or re-ease the keys of one channel at a frame. id, kind and channel come from animation_list.

    to: new frame, for move
    """
    owner = next((i for i in animated_ids() if i.name == id and kind_of(i) == kind and any(f.data_path == channel for f in fcurves(i))), None)
    if owner is None:
        raise ToolError(f"No animated channel '{channel}' on {kind} '{id}'")
    n = 0
    for f in [f for f in fcurves(owner) if f.data_path == channel]:
        for k in [k for k in f.keyframe_points if abs(k.co.x - frame) < .01]:
            if action == "delete":
                f.keyframe_points.remove(k)
            elif action == "move" and to is not None:
                k.co_ui.x = to
            elif interpolation:
                k.interpolation = interpolation
            n += 1
        if len(f.keyframe_points):
            f.update()
        else:
            bag_of(owner, f).fcurves.remove(f)
    if not n:
        raise ToolError(f"No key at frame {frame}")
    s = bpy.context.scene
    s.frame_set(s.frame_current)
    return {"keys": n}


def kind_of(i) -> str:
    return i.id_type if hasattr(i, "id_type") else type(i).__name__


@tool("animation", mutates=False)
def animation_list(target: str | None = None) -> list:
    """List keyframes. Without a target: everything animated in the scene."""
    ids = [resolve(target).id_data] if target else animated_ids()
    out, seen = [], set()
    for i in ids:
        if i.as_pointer() in seen:
            continue
        seen.add(i.as_pointer())
        ch: dict[str, set] = {}
        for f in fcurves(i):
            ch.setdefault(f.data_path, set()).update(round(k.co.x, 2) for k in f.keyframe_points)
        if ch:
            out.append({"id": i.name, "kind": kind_of(i),
                        "channels": {p: sorted(v)[:400] for p, v in ch.items()}})
    return out


@tool("animation")
def keyframes_shift(target: str, offset: float = 0, scale: float = 1, start: float | None = None,
                    end: float | None = None) -> dict:
    """Move or retime existing keyframes of a target.

    offset: frames to add
    scale: stretch factor around the first key (2 = half speed)
    start: only keys from this frame
    end: only keys up to this frame
    """
    n = 0
    fcs = fcurves(resolve(target).id_data)
    pts = [k.co.x for f in fcs for k in f.keyframe_points]
    if not pts:
        raise ToolError(f"{target} has no keyframes")
    first = min(pts)
    for f in fcs:
        for k in f.keyframe_points:
            x = k.co.x
            if (start is None or x >= start) and (end is None or x <= end):
                k.co_ui.x = first + (x - first) * scale + offset
                n += 1
        f.update()
    return {"moved": n}


@tool("animation")
def animation_loop(target: str, mode: Literal["REPEAT", "REPEAT_OFFSET", "MIRROR"] = "REPEAT") -> dict:
    """Loop a target's animation forever (cycles modifier)."""
    n = 0
    for f in fcurves(resolve(target).id_data):
        for m in [m for m in f.modifiers if m.type == "CYCLES"]:
            f.modifiers.remove(m)
        m = f.modifiers.new("CYCLES")
        m.mode_before = m.mode_after = mode
        n += 1
    return {"looped_curves": n}


@tool("animation")
def animation_noise(target: str, property: str, strength: float = 0.1, scale: float = 10, start: int | None = None,
                    end: int | None = None) -> dict:
    """Add organic jitter: camera shake, flicker, wobble.

    scale: frames per wobble
    start: limit to a range, e.g. an explosion's shake
    """
    st, path = prop_of(resolve(target), property)
    if not any(f.data_path == full_path(st, path) for f in fcurves(st.id_data)):
        key(st, path, bpy.context.scene.frame_start)
    noise(st, path, strength, scale, start, end)
    return {"target": target, "property": property}


@tool("animation")
def motion_preset(object: str, preset: Literal["pop_in", "pop_out", "slide_in", "slide_out", "drop_in", "spin", "float",
                                               "pulse", "shake", "swing", "bounce", "squash_stretch"],
                  start: int = 1, duration: int = 24, direction: list[float] | None = None,
                  amount: float | None = None) -> dict:
    """Ready-made motion for objects, logos, titles and 2D shapes.

    duration: frames
    direction: for slides: offset in metres, default from the left
    amount: strength (turns for spin, metres for float/bounce/shake, factor for pulse)
    """
    o = obj(object)
    a, b = start, start + duration
    loc, sc, rot = o.location.copy(), o.scale.copy(), o.rotation_euler.copy()

    def put(path, frame, value):
        setattr(o, path, value)
        key(o, path, frame)

    def interp(path, i, e="AUTO"):
        set_interp(o, path, i, e, None)

    if preset in ("pop_in", "pop_out"):
        z = tuple(x * 0.0001 for x in sc)
        put("scale", a, z if preset == "pop_in" else sc)
        put("scale", b, sc if preset == "pop_in" else z)
        interp("scale", "BACK", "EASE_OUT" if preset == "pop_in" else "EASE_IN")
    elif preset in ("slide_in", "slide_out", "drop_in"):
        d = vec3(direction, (0, 0, 6) if preset == "drop_in" else (-12, 0, 0))
        off = tuple(p + q for p, q in zip(loc, d))
        put("location", a, off if preset != "slide_out" else loc)
        put("location", b, loc if preset != "slide_out" else off)
        interp("location", "BOUNCE" if preset == "drop_in" else "EXPO", "EASE_IN" if preset == "slide_out" else "EASE_OUT")
    elif preset == "spin":
        put("rotation_euler", a, rot)
        put("rotation_euler", b, (rot.x, rot.y, rot.z + math.tau * (amount or 1)))
        interp("rotation_euler", "LINEAR")
    elif preset in ("float", "bounce"):
        h = amount or (0.2 if preset == "float" else 1)
        put("location", a, loc)
        put("location", (a + b) / 2, (loc.x, loc.y, loc.z + h))
        put("location", b, loc)
        if preset == "float":
            interp("location", "SINE", "EASE_IN_OUT")
        else:
            set_interp(o, "location", "QUAD", "EASE_OUT", {float(a)})
            set_interp(o, "location", "QUAD", "EASE_IN", {(a + b) / 2})
        animation_loop(object)
    elif preset == "pulse":
        k = amount or 1.12
        put("scale", a, sc)
        put("scale", (a + b) / 2, tuple(x * k for x in sc))
        put("scale", b, sc)
        interp("scale", "SINE", "EASE_IN_OUT")
        animation_loop(object)
    elif preset == "shake":
        put("location", a, loc)
        noise(o, "location", amount or 0.2, 2, a, b)
    elif preset == "swing":
        k = math.radians(amount or 15)
        for f, m in ((a, -1), ((a + b) / 2, 1), (b, -1)):
            put("rotation_euler", f, (rot.x, rot.y + k * m, rot.z))
        interp("rotation_euler", "SINE", "EASE_IN_OUT")
        animation_loop(object)
    elif preset == "squash_stretch":
        k = amount or 0.3
        for f, z in ((a, 1), (a + duration * 0.3, 1 - k), (a + duration * 0.6, 1 + k), (b, 1)):
            put("scale", f, (sc.x / math.sqrt(z), sc.y / math.sqrt(z), sc.z * z))
    bpy.context.scene.frame_set(bpy.context.scene.frame_current)
    return {"object": object, "preset": preset, "frames": [a, b]}


@tool("animation")
def follow_path(object: str, path: str, start: int = 1, end: int = 120, orient: bool = True, ease: bool = False) -> dict:
    """Move an object (or camera) along a curve made with curve_create.

    orient: turn to face along the path
    """
    o, c = obj(object), obj(path, "CURVE")
    o.location = (0, 0, 0)
    con = o.constraints.new("FOLLOW_PATH")
    con.target, con.use_fixed_location, con.use_curve_follow = c, True, orient
    if orient:
        con.forward_axis = "TRACK_NEGATIVE_Z" if o.type == "CAMERA" else "FORWARD_Y"
        con.up_axis = "UP_Y" if o.type == "CAMERA" else "UP_Z"
        o.rotation_euler = (0, 0, 0)
    con.offset_factor = 0
    key(con, "offset_factor", start)
    con.offset_factor = 1
    key(con, "offset_factor", end)
    set_interp(con, "offset_factor", "SINE" if ease else "LINEAR", "EASE_IN_OUT" if ease else "AUTO")
    return {"object": object, "path": path, "frames": [start, end]}


@tool("animation")
def shape_key(object: str, name: str, offsets: dict | None = None, value: float | None = None) -> dict:
    """Create or set a shape key (morph target / facial expression). Animate it with python or raw_set afterwards.

    offsets: {"vertex index": [dx,dy,dz]} from the base shape
    value: 0-1 influence
    """
    o = obj(object, "MESH")
    if not o.data.shape_keys:
        o.shape_key_add(name="Basis")
    kb = o.data.shape_keys.key_blocks.get(name) or o.shape_key_add(name=name, from_mix=False)
    basis = o.data.shape_keys.key_blocks[0]
    for i, d in (offsets or {}).items():
        kb.data[int(i)].co = [a + b for a, b in zip(basis.data[int(i)].co, vec3(d))]
    if value is not None:
        kb.value = value
    update()
    return {"object": object, "shape_keys": {k.name: round(k.value, 3) for k in o.data.shape_keys.key_blocks}}


@tool("animation")
def shape_key_animate(object: str, name: str, keys: list[list[float]]) -> dict:
    """Keyframe a shape key's influence.

    keys: [[frame, 0-1], ...]
    """
    o = obj(object, "MESH")
    if not o.data.shape_keys:
        raise ToolError(f"{object} has no shape keys")
    kb = find(o.data.shape_keys.key_blocks, name, "shape key")
    for f, v in keys:
        kb.value = v
        kb.keyframe_insert("value", frame=f)
    return {"object": object, "shape_key": name, "keys": len(keys)}


@tool("animation")
def driver_add(target: str, property: str, expression: str, variables: dict | None = None, index: int = -1) -> dict:
    """Drive a property with a live expression.

    expression: e.g. "sin(frame/10)*2" or "x*0.5"
    variables: {"x": "Cube.location[0]"} object name + property path
    index: component for vectors (0=x)
    """
    st, path = prop_of(resolve(target), property)
    st.driver_remove(path, index) if index >= 0 else st.driver_remove(path)
    r = st.driver_add(path, index) if index >= 0 else st.driver_add(path)
    for fc in r if isinstance(r, list) else [r]:
        for vn, ref in (variables or {}).items():
            oname, _, p = ref.partition(".")
            v = fc.driver.variables.new()
            v.name = vn
            v.targets[0].id = obj(oname)
            v.targets[0].data_path = p
        fc.driver.expression = expression
        if not fc.driver.is_valid:
            raise ToolError(f"Invalid driver expression: {expression}")
    update()
    return {"target": target, "property": property, "expression": expression}


@tool("animation")
def marker_set(frame: int, name: str, remove: bool = False) -> dict:
    """Add or remove a named timeline marker."""
    s = bpy.context.scene
    if remove:
        for m in [m for m in s.timeline_markers if m.frame == frame or m.name == name]:
            s.timeline_markers.remove(m)
    else:
        s.timeline_markers.new(name, frame=frame)
    return {"markers": sorted([m.frame, m.name] for m in s.timeline_markers)}
