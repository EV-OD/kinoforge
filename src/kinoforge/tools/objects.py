"""3D objects: create, transform, model, import, export."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Literal

import bpy
from mathutils import Vector

from ..core.engine import engine
from ..core.registry import ToolError, tool
from ..core.util import (
    existing,
    find,
    hex_color,
    link,
    obj,
    out_path,
    rad3,
    select_only,
    set_attrs,
    summary,
    update,
    vec3,
)

SHAPES = {
    "cube": lambda **k: bpy.ops.mesh.primitive_cube_add(size=1, **k),
    "sphere": lambda **k: bpy.ops.mesh.primitive_uv_sphere_add(radius=0.5, segments=48, ring_count=24, **k),
    "icosphere": lambda **k: bpy.ops.mesh.primitive_ico_sphere_add(radius=0.5, subdivisions=3, **k),
    "cylinder": lambda **k: bpy.ops.mesh.primitive_cylinder_add(radius=0.5, depth=1, vertices=48, **k),
    "cone": lambda **k: bpy.ops.mesh.primitive_cone_add(radius1=0.5, depth=1, vertices=48, **k),
    "torus": lambda **k: bpy.ops.mesh.primitive_torus_add(major_radius=0.5, minor_radius=0.15, major_segments=64,
                                                          minor_segments=24, **k),
    "plane": lambda **k: bpy.ops.mesh.primitive_plane_add(size=1, **k),
    "circle": lambda **k: bpy.ops.mesh.primitive_circle_add(radius=0.5, vertices=64, fill_type="NGON", **k),
    "grid": lambda **k: bpy.ops.mesh.primitive_grid_add(size=1, x_subdivisions=64, y_subdivisions=64, **k),
    "monkey": lambda **k: bpy.ops.mesh.primitive_monkey_add(size=1, **k),
}


def finish(o, name=None, material=None, parent=None, collection=None):
    if name:
        o.name = name
    if collection:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        link(o, collection)
    if parent:
        p = obj(parent)
        o.parent = p
    if material:
        from .materials import assign

        assign(o, material)
    update()
    engine.editor["selected"] = o.name
    return summary(o)


@tool("objects")
def object_add(shape: Literal["cube", "sphere", "icosphere", "cylinder", "cone", "torus", "plane", "circle", "grid",
                              "monkey", "empty"],
               name: str | None = None, location: list[float] | None = None, rotation: list[float] | None = None,
               size: list[float] | None = None, smooth: bool = True, bevel: float = 0, material: str | None = None,
               parent: str | None = None, collection: str | None = None) -> dict:
    """Add a primitive. Base shapes are 1 unit wide, so size is the final dimensions in metres. Z is up.

    rotation: degrees XYZ
    size: [x,y,z] dimensions in metres
    smooth: smooth shading with sharp edges kept
    bevel: rounded edge radius in metres
    material: existing material or material preset name, e.g. "gold", "glass"
    """
    loc, rot = vec3(location), rad3(rotation)
    if shape == "empty":
        o = link(bpy.data.objects.new(name or "Empty", None))
        o.location, o.rotation_euler = loc, rot
    else:
        SHAPES[shape](location=loc, rotation=rot)
        o = bpy.context.object
        o.name = name or shape.capitalize()
    if size:
        o.scale = vec3(size)
        if o.type == "MESH":
            select_only(o)
            bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if o.type == "MESH" and smooth and shape not in ("cube", "plane", "circle"):
        select_only(o)
        bpy.ops.object.shade_auto_smooth(angle=math.radians(35))
    if shape == "monkey" and smooth:
        o.modifiers.clear()
        o.data.shade_smooth()
        m = o.modifiers.new("Subsurf", "SUBSURF")
        m.levels = m.render_levels = 2
    if bevel and o.type == "MESH":
        m = o.modifiers.new("Bevel", "BEVEL")
        m.width, m.segments, m.limit_method = bevel, 4, "ANGLE"
        o.data.shade_smooth()
    return finish(o, None, material, parent, collection)


@tool("objects")
def mesh_create(vertices: list[list[float]], faces: list[list[int]], name: str = "Mesh", smooth: bool = False,
                location: list[float] | None = None, material: str | None = None) -> dict:
    """Build a mesh from raw geometry.

    vertices: [[x,y,z], ...]
    faces: vertex indices per face, e.g. [[0,1,2,3]]
    """
    me = bpy.data.meshes.new(name)
    me.from_pydata([vec3(v) for v in vertices], [], faces)
    if me.validate():
        raise ToolError("Geometry has invalid faces (repeated or out-of-range vertex indices)")
    me.update()
    if smooth:
        me.shade_smooth()
    o = link(bpy.data.objects.new(name, me))
    o.location = vec3(location)
    return finish(o, material=material)


@tool("objects")
def curve_create(points: list[list[float]], name: str = "Curve", closed: bool = False, thickness: float = 0,
                 kind: Literal["smooth", "straight"] = "smooth", material: str | None = None) -> dict:
    """Create a 3D curve through points: use it as a pipe/cable (thickness) or a motion path.

    thickness: tube radius in metres
    """
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.resolution_u = 24
    cu.bevel_depth = thickness
    cu.use_path = True
    if kind == "smooth":
        sp = cu.splines.new("BEZIER")
        sp.bezier_points.add(len(points) - 1)
        for bp, p in zip(sp.bezier_points, points):
            bp.co = vec3(p)
            bp.handle_left_type = bp.handle_right_type = "AUTO"
    else:
        sp = cu.splines.new("POLY")
        sp.points.add(len(points) - 1)
        for pt, p in zip(sp.points, points):
            pt.co = (*vec3(p), 1)
    sp.use_cyclic_u = closed
    return finish(link(bpy.data.objects.new(name, cu)), material=material)


@tool("objects")
def text_add(text: str, name: str = "Text", location: list[float] | None = None, rotation: list[float] | None = None,
             size: float = 1, depth: float = 0.05, bevel: float = 0.005, font: str | None = None,
             align: Literal["LEFT", "CENTER", "RIGHT"] = "CENTER", material: str | None = None) -> dict:
    """Add 3D text. Default rotation stands it upright facing -Y (the front view).

    depth: extrusion in metres (0 = flat)
    font: path to a .ttf/.otf file
    """
    cu = bpy.data.curves.new(name, "FONT")
    cu.body, cu.size, cu.extrude, cu.bevel_depth, cu.bevel_resolution = text, size, depth, bevel, 3
    cu.align_x, cu.align_y = align, "CENTER"
    if font:
        cu.font = bpy.data.fonts.load(existing(font), check_existing=True)
    o = link(bpy.data.objects.new(name, cu))
    o.location = vec3(location)
    o.rotation_euler = rad3(rotation if rotation is not None else [90, 0, 0])
    return finish(o, material=material)


@tool("objects", mutates=False)
def object_list(type: str | None = None, contains: str | None = None) -> list:
    """List objects in the current scene.

    type: MESH, CAMERA, LIGHT, ARMATURE, GREASEPENCIL, CURVE, FONT, EMPTY...
    contains: filter by name
    """
    return [summary(o) for o in bpy.context.scene.objects
            if (not type or o.type == type.upper()) and (not contains or contains.lower() in o.name.lower())]


@tool("objects", mutates=False)
def object_info(name: str) -> dict:
    """Everything about one object: transform, size, materials, modifiers, constraints, animation, bones."""
    from .animation import fcurves

    o = obj(name)
    d = summary(o)
    d["dimensions"] = [round(x, 4) for x in o.dimensions]
    d["hidden"] = [o.hide_viewport, o.hide_render]
    d["materials"] = [m.material.name for m in o.material_slots if m.material]
    if o.active_material and o.active_material.node_tree:
        from .materials import values

        d["material_values"] = values(o.active_material)
    d["modifiers"] = [{"name": m.name, "type": m.type} for m in o.modifiers]
    d["constraints"] = [{"name": c.name, "type": c.type} for c in o.constraints]
    d["children"] = [c.name for c in o.children]
    d["animated"] = sorted({f.data_path for f in fcurves(o)})
    if o.type == "MESH":
        d["vertices"], d["faces"] = len(o.data.vertices), len(o.data.polygons)
        d["shape_keys"] = [k.name for k in o.data.shape_keys.key_blocks] if o.data.shape_keys else []
        d["vertex_groups"] = [g.name for g in o.vertex_groups][:100]
    elif o.type == "ARMATURE":
        d["bones"] = [{"name": b.name, "parent": b.parent.name if b.parent else None,
                       "head": [round(x, 3) for x in b.head_local], "tail": [round(x, 3) for x in b.tail_local]}
                      for b in o.data.bones]
    elif o.type == "LIGHT":
        d.update(light=o.data.type, energy=o.data.energy, color=hex_color(o.data.color))
    elif o.type == "CAMERA":
        d.update(lens=o.data.lens, projection=o.data.type, dof=o.data.dof.use_dof, fstop=round(o.data.dof.aperture_fstop, 2))
    return d


@tool("objects")
def object_transform(name: str, location: list[float] | None = None, rotation: list[float] | None = None,
                     scale: list[float] | None = None, dimensions: list[float] | None = None,
                     relative: bool = False, space: Literal["local", "world"] = "local") -> dict:
    """Move, rotate or scale an object.

    rotation: degrees XYZ
    dimensions: set the final size in metres instead of a scale factor
    relative: add to (or multiply, for scale) the current values
    space: whether location is relative to the parent or the world
    """
    o = obj(name)
    if location is not None:
        v = Vector(vec3(location))
        if space == "world" and o.parent:
            update()
            m = o.matrix_world.copy()
            m.translation = m.translation + v if relative else v
            o.matrix_world = m
        else:
            o.location = o.location + v if relative else v
    if rotation is not None:
        o.rotation_mode = "XYZ" if o.rotation_mode == "QUATERNION" else o.rotation_mode
        r = rad3(rotation)
        o.rotation_euler = [a + b for a, b in zip(o.rotation_euler, r)] if relative else r
    if scale is not None:
        s = vec3(scale)
        o.scale = [a * b for a, b in zip(o.scale, s)] if relative else s
    if dimensions is not None:
        update()
        o.dimensions = vec3(dimensions)
    update()
    return summary(o)


@tool("objects")
def object_edit(name: str, new_name: str | None = None, parent: str | None = None, unparent: bool = False,
                hide: bool | None = None, collection: str | None = None, origin: Literal["center", "base"] | None = None,
                shade: Literal["smooth", "flat"] | None = None, apply_scale: bool = False,
                settings: dict | None = None) -> dict:
    """Rename, parent, hide, regroup or change any property of an object.

    origin: move the pivot to the geometry's centre or bottom
    settings: other Blender object properties, e.g. {"visible_shadow": false, "pass_index": 3}
    """
    o = obj(name)
    if parent:
        p = obj(parent)
        if p == o:
            raise ToolError("An object can't be its own parent")
        mw = o.matrix_world.copy()
        o.parent = p
        o.matrix_parent_inverse = p.matrix_world.inverted()
        o.matrix_world = mw
    if unparent:
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = mw
    if hide is not None:
        o.hide_render = hide
        o.hide_viewport = hide
    if collection:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        link(o, collection)
    if origin or apply_scale or shade:
        select_only(o)
    if origin and o.type == "MESH":
        bpy.ops.object.origin_set(type="ORIGIN_GEOMETRY", center="BOUNDS")
        if origin == "base":
            low = min(v.co.z for v in o.data.vertices)
            for v in o.data.vertices:
                v.co.z -= low
            o.location.z += low * o.scale.z
    if apply_scale:
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if shade:
        if o.type != "MESH":
            raise ToolError("shade works on meshes")
        o.data.shade_smooth() if shade == "smooth" else o.data.shade_flat()
    if settings:
        set_attrs(o, settings, name)
    if new_name:
        o.name = new_name
    update()
    return summary(o)


@tool("objects")
def object_delete(names: list[str]) -> dict:
    """Delete objects (their children stay, unparented in place)."""
    targets = [obj(n) for n in names]
    for o in targets:
        for c in o.children:
            mw = c.matrix_world.copy()
            c.parent = None
            c.matrix_world = mw
        bpy.data.objects.remove(o)
    engine.editor["selected"] = None
    return {"deleted": names}


@tool("objects")
def object_duplicate(name: str, new_name: str | None = None, location: list[float] | None = None, count: int = 1,
                     offset: list[float] | None = None, linked: bool = False) -> list:
    """Duplicate an object once or as a row of copies.

    count: number of copies
    offset: step between copies in metres
    linked: share geometry (far less memory for many copies)
    """
    src = obj(name)
    out = []
    base = Vector(vec3(location)) if location is not None else src.location.copy()
    step = Vector(vec3(offset))
    for i in range(count):
        o = src.copy()
        if src.data and not linked:
            o.data = src.data.copy()
        if src.animation_data and src.animation_data.action:
            o.animation_data.action = src.animation_data.action.copy()
        link(o)
        o.location = base + step * (i if location is not None else i + 1)
        if new_name:
            o.name = new_name
        out.append(o)
    update()
    return [summary(o) for o in out]


@tool("objects")
def object_scatter(name: str, surface: str, count: int = 100, seed: int = 0, scale_min: float = 0.7,
                   scale_max: float = 1.3, align: bool = True) -> dict:
    """Scatter linked copies of an object over a surface (trees, rocks, crowds, debris).

    align: tilt copies to the surface normal
    """
    import random

    src, surf = obj(name), obj(surface, "MESH")
    rnd = random.Random(seed)
    ev = surf.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = ev.data
    me.calc_loop_triangles()
    tris = me.loop_triangles
    if not tris:
        raise ToolError(f"{surface} has no faces")
    mw = surf.matrix_world
    picks = rnd.choices(range(len(tris)), weights=[max(t.area, 1e-9) for t in tris], k=count)
    coll = f"{name} scatter"
    for i in picks:
        a, b, c = (me.vertices[v].co for v in tris[i].vertices)
        r1, r2 = math.sqrt(rnd.random()), rnd.random()
        co = mw @ (a * (1 - r1) + b * (r1 * (1 - r2)) + c * (r1 * r2))
        n = (mw.to_3x3().inverted().transposed() @ tris[i].normal).normalized()
        o = src.copy()
        link(o, coll)
        o.location = co
        q = (n if align else Vector((0, 0, 1))).to_track_quat("Z", "Y")
        o.rotation_mode = "XYZ"
        o.rotation_euler = q.to_euler()
        o.rotation_euler.rotate_axis("Z", rnd.uniform(0, math.tau))
        k = rnd.uniform(scale_min, scale_max)
        o.scale = [x * k for x in src.scale]
    return {"collection": coll, "count": count}


@tool("objects")
def modifier_add(object: str, type: str, name: str | None = None, settings: dict | None = None,
                 apply: bool = False) -> dict:
    """Add a modifier: SUBSURF, BEVEL, ARRAY, MIRROR, SOLIDIFY, BOOLEAN, DISPLACE, DECIMATE, REMESH, WIREFRAME, SCREW,
    SIMPLE_DEFORM, CURVE, WAVE, BUILD, SKIN, SHRINKWRAP, OCEAN, CLOTH, GREASE_PENCIL_NOISE and all others.

    settings: modifier properties, e.g. {"levels": 2}. Object properties take object names
    apply: bake it into the mesh
    """
    o = obj(object)
    try:
        m = o.modifiers.new(name or type.title(), type.upper())
    except TypeError:
        kinds = [e.identifier for e in bpy.types.Modifier.bl_rna.properties["type"].enum_items]
        raise ToolError(f"Unknown modifier '{type}'. Types: {', '.join(kinds)}") from None
    if m is None:
        raise ToolError(f"A {o.type.lower()} can't have a {type} modifier")
    try:
        if settings:
            set_attrs(m, settings, type)
    except Exception:
        o.modifiers.remove(m)
        raise
    if apply:
        select_only(o)
        bpy.ops.object.modifier_apply(modifier=m.name)
        return {"object": o.name, "applied": type}
    return {"object": o.name, "modifier": m.name}


@tool("objects")
def modifier_edit(object: str, modifier: str, settings: dict | None = None,
                  action: Literal["set", "remove", "apply"] = "set") -> dict:
    """Change, remove or apply an existing modifier."""
    o = obj(object)
    m = find(o.modifiers, modifier, f"modifier on {object}")
    if action == "remove":
        o.modifiers.remove(m)
    elif action == "apply":
        select_only(o)
        bpy.ops.object.modifier_apply(modifier=m.name)
    else:
        set_attrs(m, settings or {}, modifier)
    return {"object": object, "modifiers": [x.name for x in o.modifiers]}


@tool("objects")
def boolean(object: str, cutter: str, operation: Literal["DIFFERENCE", "UNION", "INTERSECT"] = "DIFFERENCE",
            keep_cutter: bool = False) -> dict:
    """Cut, merge or intersect one mesh with another."""
    o, c = obj(object, "MESH"), obj(cutter, "MESH")
    m = o.modifiers.new("Boolean", "BOOLEAN")
    m.object, m.operation = c, operation
    select_only(o)
    bpy.ops.object.modifier_apply(modifier=m.name)
    if not keep_cutter:
        bpy.data.objects.remove(c)
    return object_info(object)


@tool("objects")
def object_join(names: list[str], name: str | None = None) -> dict:
    """Merge several meshes into one object."""
    objs = [obj(n, "MESH") for n in names]
    select_only(*objs, active=objs[0])
    bpy.ops.object.join()
    if name:
        objs[0].name = name
    return summary(objs[0])


@tool("objects")
def object_convert(name: str, to: Literal["MESH", "CURVE", "GREASEPENCIL"] = "MESH") -> dict:
    """Convert text or curves to a mesh (needed before booleans, physics or skinning) or a mesh to Grease Pencil."""
    o = obj(name)
    select_only(o)
    bpy.ops.object.convert(target=to)
    return summary(bpy.context.object)


@tool("objects")
def constraint_add(object: str, type: str, target: str | None = None, bone: str | None = None,
                   subtarget: str | None = None, settings: dict | None = None) -> dict:
    """Constrain an object or a bone: TRACK_TO, COPY_LOCATION, COPY_ROTATION, CHILD_OF, FOLLOW_PATH, LIMIT_LOCATION, FLOOR,
    STRETCH_TO, IK, SHRINKWRAP and all others.

    bone: put the constraint on this pose bone of an armature
    subtarget: bone on the target armature
    """
    o = obj(object)
    owner = find(o.pose.bones, bone, "bone") if bone else o
    try:
        c = owner.constraints.new(type.upper())
    except TypeError:
        kinds = [e.identifier for e in bpy.types.Constraint.bl_rna.properties["type"].enum_items]
        raise ToolError(f"Unknown constraint '{type}'. Types: {', '.join(kinds)}") from None
    if target:
        c.target = obj(target)
    if subtarget:
        c.subtarget = subtarget
    if settings:
        set_attrs(c, settings, type)
    update()
    return {"object": object, "constraint": c.name}


IMPORTERS: dict[str, Any] = {
    ".glb": lambda p: bpy.ops.import_scene.gltf(filepath=p), ".gltf": lambda p: bpy.ops.import_scene.gltf(filepath=p),
    ".fbx": lambda p: bpy.ops.wm.fbx_import(filepath=p), ".obj": lambda p: bpy.ops.wm.obj_import(filepath=p),
    ".stl": lambda p: bpy.ops.wm.stl_import(filepath=p), ".ply": lambda p: bpy.ops.wm.ply_import(filepath=p),
    ".abc": lambda p: bpy.ops.wm.alembic_import(filepath=p, as_background_job=False),
    ".usd": lambda p: bpy.ops.wm.usd_import(filepath=p), ".usda": lambda p: bpy.ops.wm.usd_import(filepath=p),
    ".usdc": lambda p: bpy.ops.wm.usd_import(filepath=p), ".usdz": lambda p: bpy.ops.wm.usd_import(filepath=p),
    ".svg": lambda p: bpy.ops.wm.grease_pencil_import_svg(filepath=p),
    ".bvh": lambda p: bpy.ops.import_anim.bvh(filepath=p, global_scale=0.01),
    ".spz": lambda p: bpy.ops.wm.spz_import(filepath=p),
}


@tool("objects")
def import_file(path: str, location: list[float] | None = None, scale: float = 1, name: str | None = None) -> dict:
    """Import a model, mocap or drawing: glb, gltf, fbx, obj, stl, ply, abc, usd, svg, bvh, spz (Gaussian splats), blend.

    name: name for the imported root (several roots are grouped under an empty)
    """
    p = existing(path)
    ext = Path(p).suffix.lower()
    before = set(bpy.data.objects)
    if ext == ".blend":
        with bpy.data.libraries.load(p, link=False) as (src, dst):
            dst.objects = src.objects
        for o in dst.objects:
            if o:
                link(o)
    elif ext in IMPORTERS:
        IMPORTERS[ext](p)
    else:
        raise ToolError(f"Can't import '{ext}'. Supported: {' '.join([*IMPORTERS, '.blend'])}. "
                        "Use video_import for footage and image_plane for pictures.")
    new = [o for o in bpy.data.objects if o not in before]
    if not new:
        raise ToolError(f"Nothing was imported from {p}")
    roots = [o for o in new if o.parent is None or o.parent not in new]
    if len(roots) > 1:
        root = link(bpy.data.objects.new(name or Path(p).stem, None))
        for r in roots:
            r.parent = root
    else:
        root = roots[0]
        if name:
            root.name = name
    if location is not None:
        root.location = vec3(location)
    if scale != 1:
        root.scale = [s * scale for s in root.scale]
    update()
    return {"root": root.name, "objects": [o.name for o in new]}


@tool("objects", mutates=False)
def export_file(path: str, objects: list[str] | None = None, animation: bool = True) -> dict:
    """Export the scene or chosen objects: glb, gltf, fbx, obj, stl, ply, usd, usdz, abc."""
    p = out_path(path)
    ext = Path(p).suffix.lower()
    sel = bool(objects)
    if objects:
        select_only(*[obj(n) for n in objects])
    if ext in (".glb", ".gltf"):
        bpy.ops.export_scene.gltf(filepath=p, export_format="GLB" if ext == ".glb" else "GLTF_SEPARATE",
                                  use_selection=sel, export_animations=animation)
    elif ext == ".fbx":
        bpy.ops.export_scene.fbx(filepath=p, use_selection=sel, bake_anim=animation)
    elif ext == ".obj":
        bpy.ops.wm.obj_export(filepath=p, export_selected_objects=sel)
    elif ext == ".stl":
        bpy.ops.wm.stl_export(filepath=p, export_selected_objects=sel)
    elif ext == ".ply":
        bpy.ops.wm.ply_export(filepath=p, export_selected_objects=sel)
    elif ext.startswith(".usd"):
        bpy.ops.wm.usd_export(filepath=p, selected_objects_only=sel, export_animation=animation)
    elif ext == ".abc":
        bpy.ops.wm.alembic_export(filepath=p, selected=sel, as_background_job=False)
    else:
        raise ToolError(f"Can't export '{ext}'")
    return {"path": p, "bytes": Path(p).stat().st_size}
