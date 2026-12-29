"""Shared helpers for tool implementations."""

from __future__ import annotations

import math
from pathlib import Path

import bpy

from .registry import ToolError

NAMED = {
    "white": "#ffffff", "black": "#000000", "red": "#e02424", "green": "#1fa84a", "blue": "#2463eb",
    "yellow": "#f5c518", "orange": "#f07818", "purple": "#7c3aed", "pink": "#ec4899", "cyan": "#22c1d6",
    "grey": "#808080", "gray": "#808080", "brown": "#6b4226", "gold": "#ffc356", "teal": "#128a80",
}


def _lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def color(v, alpha: float = 1.0, linear: bool = True) -> tuple[float, float, float, float]:
    """'#rrggbb[aa]', a colour name (both sRGB) or [r,g,b(,a)] floats (already linear)."""
    if isinstance(v, str):
        h = NAMED.get(v.lower(), v).lstrip("#")
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        try:
            raw = [int(h[i:i + 2], 16) / 255 for i in range(0, len(h), 2)]
        except ValueError:
            raw = []
        if len(raw) not in (3, 4):
            raise ToolError(f"Colour {v!r} not understood. Use '#rrggbb', [r,g,b] or one of: {', '.join(NAMED)}")
        rgb = [_lin(c) for c in raw[:3]] if linear else raw[:3]
        return (*rgb, raw[3] if len(raw) == 4 else alpha)
    v = [float(x) for x in v]
    if len(v) == 3:
        v.append(alpha)
    if len(v) != 4:
        raise ToolError("Colour lists need 3 or 4 numbers")
    return tuple(v)


def hex_color(c) -> str:
    """Linear RGB to '#rrggbb'."""
    def f(x):
        x = max(0.0, min(1.0, x))
        return round(255 * (x * 12.92 if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055))
    return "#" + "".join(f"{f(x):02x}" for x in list(c)[:3])


def find(coll, name: str, what: str):
    o = coll.get(name)
    if o is None:
        names = [x.name for x in coll][:30]
        raise ToolError(f"No {what} named '{name}'. Existing: {', '.join(names) or 'none'}")
    return o


def obj(name: str, type_: str | None = None):
    o = find(bpy.data.objects, name, "object")
    if type_ and o.type != type_:
        raise ToolError(f"'{name}' is a {o.type.lower()}, this needs a {type_.lower()}")
    return o


def vec3(v, default=(0, 0, 0)):
    if v is None:
        return tuple(default)
    if isinstance(v, (int, float)):
        return (v, v, v)
    if len(v) != 3:
        raise ToolError(f"Expected 3 numbers, got {v}")
    return tuple(v)


def rad3(v):
    return tuple(math.radians(a) for a in vec3(v))


def existing(path: str) -> str:
    p = Path(path).expanduser().resolve()
    if not p.exists():
        raise ToolError(f"File not found: {p}")
    return str(p)


def out_path(path: str, suffix: str = "") -> str:
    p = Path(path).expanduser()
    if suffix and not p.suffix:
        p = p.with_suffix(suffix)
    p = p.resolve()
    p.parent.mkdir(parents=True, exist_ok=True)
    return str(p)


def link(o, collection: str | None = None):
    coll = bpy.context.scene.collection
    if collection:
        coll = bpy.data.collections.get(collection)
        if not coll:
            coll = bpy.data.collections.new(collection)
            bpy.context.scene.collection.children.link(coll)
    coll.objects.link(o)
    return o


def select_only(*objs, active=None):
    vl = bpy.context.view_layer
    for o in vl.objects:
        o.select_set(False)
    for o in objs:
        o.select_set(True)
    vl.objects.active = active or (objs[-1] if objs else None)


def summary(o) -> dict:
    d = {
        "name": o.name,
        "type": o.type,
        "location": [round(x, 4) for x in o.matrix_world.translation],
        "rotation": [round(math.degrees(x), 2) for x in o.rotation_euler],
        "scale": [round(x, 4) for x in o.scale],
    }
    if o.parent:
        d["parent"] = o.parent.name
    return d


def update():
    bpy.context.view_layer.update()


def set_attrs(target, values: dict, what: str):
    """Assign RNA properties with errors that list what is valid."""
    for k, v in values.items():
        if k not in target.bl_rna.properties:
            valid = [p.identifier for p in target.bl_rna.properties if not p.is_readonly]
            raise ToolError(f"{what} has no setting '{k}'. Available: {', '.join(valid)}")
        p = target.bl_rna.properties[k]
        if p.type == "POINTER" and isinstance(v, str):
            pool = {"Object": bpy.data.objects, "Material": bpy.data.materials, "Collection": bpy.data.collections,
                    "Image": bpy.data.images, "Texture": bpy.data.textures, "NodeTree": bpy.data.node_groups,
                    "Scene": bpy.data.scenes, "Action": bpy.data.actions}.get(p.fixed_type.identifier)
            if pool is not None:
                v = find(pool, v, p.fixed_type.name.lower())
        elif p.type == "ENUM" and p.is_enum_flag:
            v = set(v if isinstance(v, (list, tuple, set)) else [v])
        elif p.type in ("INT",) and isinstance(v, float) and v.is_integer():
            v = int(v)
        setattr(target, k, v)
