"""2D: Grease Pencil drawing, motion graphics shapes, image planes.

The 2D canvas is 16 units wide, centred on [0,0], x right and y up. `layer` stacks things front to back.
"""

from __future__ import annotations

import math
from typing import Literal

import bpy

from ..core.registry import ToolError, tool
from ..core.util import color, existing, link, obj, select_only
from .objects import finish

LAYER_GAP = 0.05


def at(p, layer: float) -> tuple[float, float, float]:
    return (p[0], -layer * LAYER_GAP, p[1])


@tool("2d")
def canvas_2d(background: str | list[float] | None = "#f4f1ea", width: int | None = None, height: int | None = None,
              canvas_width: float = 16) -> dict:
    """Set the current scene up for 2D: orthographic front camera, flat colour background, true colours.

    canvas_width: units across the frame (centre is 0,0)
    """
    from .lighting import world_set
    from .scene import scene_settings

    scene_settings(width=width, height=height, view_transform="Standard")
    s = bpy.context.scene
    c = bpy.data.objects.get(f"{s.name} 2D Camera")
    if not c:
        d = bpy.data.cameras.new("2D Camera")
        c = link(bpy.data.objects.new(f"{s.name} 2D Camera", d))
    c.location, c.rotation_euler = (0, -50, 0), (math.pi / 2, 0, 0)
    c.data.type, c.data.ortho_scale = "ORTHO", canvas_width
    r = s.render
    if r.resolution_y > r.resolution_x:  # ortho scale follows the longer side
        c.data.ortho_scale = canvas_width * r.resolution_y / r.resolution_x
    s.camera = c
    if background is not None:
        world_set(color=background)
    h = canvas_width * r.resolution_y / r.resolution_x
    return {"camera": c.name, "x": [-canvas_width / 2, canvas_width / 2], "y": [-h / 2, h / 2]}


def flat_material(col, name: str | None = None):
    c = color(col)
    n = name or "flat " + "".join(f"{round(x * 255):02x}" for x in c)
    m = bpy.data.materials.get(n)
    if m:
        return m
    m = bpy.data.materials.new(n)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    e, out = nt.nodes.new("ShaderNodeEmission"), nt.nodes.new("ShaderNodeOutputMaterial")
    e.inputs[0].default_value = (*c[:3], 1)
    src = e.outputs[0]
    if c[3] < 1:
        t, mix = nt.nodes.new("ShaderNodeBsdfTransparent"), nt.nodes.new("ShaderNodeMixShader")
        mix.inputs[0].default_value = c[3]
        nt.links.new(t.outputs[0], mix.inputs[1])
        nt.links.new(src, mix.inputs[2])
        src = mix.outputs[0]
        m.surface_render_method = "BLENDED"
    nt.links.new(src, out.inputs[0])
    m.diffuse_color = c
    return m


def outline(shape: str, w: float, h: float, sides: int, radius: float, inner: float) -> list[tuple[float, float]]:
    if shape == "circle":
        return [(w / 2 * math.cos(t * math.tau / 96), h / 2 * math.sin(t * math.tau / 96)) for t in range(96)]
    if shape in ("polygon", "star"):
        n = sides * (2 if shape == "star" else 1)
        return [((inner if shape == "star" and i % 2 else 1) * w / 2 * math.cos(math.pi / 2 + i * math.tau / n),
                 (inner if shape == "star" and i % 2 else 1) * h / 2 * math.sin(math.pi / 2 + i * math.tau / n))
                for i in range(n)]
    if shape == "arrow":
        b, k = h * .22, min(w * .5, h * .6)
        return [(-w / 2, -b), (w / 2 - k, -b), (w / 2 - k, -h / 2), (w / 2, 0), (w / 2 - k, h / 2), (w / 2 - k, b), (-w / 2, b)]
    r = min(radius, w / 2, h / 2)
    if r <= 0:
        return [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]
    out = []
    for cx, cy, a0 in ((w / 2 - r, -h / 2 + r, -90), (w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90),
                       (-w / 2 + r, -h / 2 + r, 180)):
        out += [(cx + r * math.cos(math.radians(a0 + i * 9)), cy + r * math.sin(math.radians(a0 + i * 9))) for i in range(11)]
    return out


@tool("2d")
def shape_2d(shape: Literal["rect", "circle", "polygon", "star", "arrow", "path"], position: list[float] | None = None,
             size: list[float] | None = None, color: str | list[float] = "#2463eb", name: str | None = None,
             layer: float = 0, rotation: float = 0, radius: float = 0, sides: int = 5, inner: float = 0.45,
             points: list[list[float]] | None = None, stroke: float = 0) -> dict:
    """Add a crisp flat 2D shape (motion graphics, infographics, UI mockups, cutout animation).

    position: [x,y] centre
    size: [w,h]
    layer: higher is in front
    rotation: degrees
    radius: rounded corners for rect
    sides: for polygon and star
    points: outline for shape "path", [[x,y],...]
    stroke: outline width; 0 fills the shape
    """
    w, h = (size or [2, 2]) if len(size or [2, 2]) == 2 else (size[0], size[0])
    pts = [tuple(p) for p in points] if shape == "path" and points else outline(shape, w, h, sides, radius, inner)
    if len(pts) < 3:
        raise ToolError("path needs at least 3 points")
    cu = bpy.data.curves.new(name or shape, "CURVE")
    cu.dimensions = "2D"
    cu.fill_mode = "NONE" if stroke else "BOTH"
    sp = cu.splines.new("POLY")
    sp.points.add(len(pts) - 1)
    for a, p in zip(sp.points, pts):
        a.co = (p[0], p[1], 0, 1)
    sp.use_cyclic_u = True
    o = link(bpy.data.objects.new(name or shape, cu))
    if stroke:
        cu.dimensions = "3D"
        cu.bevel_depth = stroke / 2
    cu.materials.append(flat_material(color))
    o.location = at(position or [0, 0], layer)
    o.rotation_euler = (math.pi / 2, -math.radians(rotation), 0)
    return finish(o)


@tool("2d")
def text_2d(text: str, position: list[float] | None = None, size: float = 1, color: str | list[float] = "#111111",
            name: str | None = None, layer: float = 1, font: str | None = None,
            align: Literal["LEFT", "CENTER", "RIGHT"] = "CENTER", spacing: float = 1) -> dict:
    """Add flat text to the 2D canvas.

    size: cap height scale in canvas units
    font: path to .ttf/.otf
    spacing: letter spacing factor
    """
    cu = bpy.data.curves.new(name or "Text", "FONT")
    cu.body, cu.size, cu.align_x, cu.align_y, cu.space_character = text, size, align, "CENTER", spacing
    if font:
        cu.font = bpy.data.fonts.load(existing(font), check_existing=True)
    cu.materials.append(flat_material(color))
    o = link(bpy.data.objects.new(name or "Text", cu))
    o.location, o.rotation_euler = at(position or [0, 0], layer), (math.pi / 2, 0, 0)
    return finish(o)


@tool("2d")
def image_plane(path: str, position: list[float] | None = None, width: float = 8, name: str | None = None,
                layer: float = 0, lit: bool = False) -> dict:
    """Place a picture, transparent PNG or video as a flat card: 2D layers, matte paintings, screens, billboards.

    width: canvas units / metres
    lit: react to scene lights instead of showing true colours
    """
    img = bpy.data.images.load(existing(path), check_existing=True)
    iw, ih = img.size
    if not iw:
        raise ToolError(f"Can't read {path}")
    h = width * ih / iw
    me = bpy.data.meshes.new(name or img.name)
    x, y = width / 2, h / 2
    me.from_pydata([(-x, -y, 0), (x, -y, 0), (x, y, 0), (-x, y, 0)], [], [(0, 1, 2, 3)])
    uv = me.uv_layers.new()
    for i, c in enumerate(((0, 0), (1, 0), (1, 1), (0, 1))):
        uv.data[i].uv = c
    m = bpy.data.materials.new(f"{img.name} card")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    tex, out = nt.nodes.new("ShaderNodeTexImage"), nt.nodes.new("ShaderNodeOutputMaterial")
    tex.image, tex.extension = img, "CLIP"
    if img.source == "MOVIE":
        tex.image_user.frame_duration, tex.image_user.use_auto_refresh = max(1, img.frame_duration), True
    sh = nt.nodes.new("ShaderNodeBsdfDiffuse" if lit else "ShaderNodeEmission")
    tr, mix = nt.nodes.new("ShaderNodeBsdfTransparent"), nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(tex.outputs[0], sh.inputs[0])
    nt.links.new(tex.outputs[1], mix.inputs[0])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(sh.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs[0])
    m.surface_render_method = "BLENDED"
    me.materials.append(m)
    o = link(bpy.data.objects.new(name or img.name, me))
    o.location, o.rotation_euler = at(position or [0, 0], layer), (math.pi / 2, 0, 0)
    return {**finish(o), "size": [width, round(h, 3)]}


# ---- Grease Pencil

def gp_material(gp, stroke_col, fill_col):
    name = f"ink {stroke_col} {fill_col}"
    m = bpy.data.materials.get(name)
    if not m:
        m = bpy.data.materials.new(name)
        bpy.data.materials.create_gpencil_data(m)
        g = m.grease_pencil
        g.show_stroke = stroke_col is not None
        if stroke_col is not None:
            g.color = color(stroke_col)
        g.show_fill = fill_col is not None
        if fill_col is not None:
            g.fill_color = color(fill_col)
    i = gp.materials.find(name)
    if i < 0:
        gp.materials.append(m)
        i = len(gp.materials) - 1
    return i


@tool("2d")
def draw(strokes: list[dict], name: str = "Drawing", frame: int = 1, drawing_layer: str = "Lines", layer: float = 2,
         clear_frame: bool = False, smooth: bool = True) -> dict:
    """Draw with Grease Pencil: hand-drawn 2D animation, frame by frame. Drawing on a new frame makes a new drawing that holds until the next.

    strokes: [{"points":[[x,y],...],"color":"#111","width":0.08,"fill":"#ffd400","closed":true,"opacity":1,"pressure":[0.2,1,...]}]; color null = fill only
    frame: frame this drawing appears on
    drawing_layer: layer inside the drawing, e.g. Lines, Fill
    layer: depth on the canvas
    clear_frame: replace what is drawn on that frame
    smooth: round out the line between points
    """
    o = bpy.data.objects.get(name)
    if o and o.type != "GREASEPENCIL":
        raise ToolError(f"'{name}' exists and is not a drawing")
    if not o:
        gp = bpy.data.grease_pencils.new(name)
        o = link(bpy.data.objects.new(name, gp))
        o.location = at([0, 0], layer)
    gp = o.data
    lay = gp.layers.get(drawing_layer) or gp.layers.new(drawing_layer, set_active=True)
    lay.use_lights = False
    fr = next((f for f in lay.frames if f.frame_number == frame), None) or lay.frames.new(frame)
    dr = fr.drawing
    if clear_frame and len(dr.strokes):
        dr.remove_strokes()
    for s in strokes:
        pts = s.get("points") or []
        if len(pts) < 2:
            raise ToolError("Each stroke needs at least 2 points")
        press = s.get("pressure") or [1] * len(pts)
        if smooth and len(pts) > 2 and s.get("smooth", True):
            pts, press = spline(pts, press, s.get("closed", False))
        n0 = len(dr.strokes)
        dr.add_strokes([len(pts)])
        st = dr.strokes[n0]
        st.material_index = gp_material(gp, s.get("color", "#111111"), s.get("fill"))
        st.cyclic = bool(s.get("closed", False))
        if s.get("fill") is not None:
            st.fill_id = n0 + 1  # strokes sharing an id fill as one shape; 0 means no fill
        w = float(s.get("width", 0.08)) / 2
        for p, q, pr in zip(st.points, pts, press):
            p.position = (q[0], 0, q[1])
            p.radius = w * pr
            p.opacity = float(s.get("opacity", 1))
    dr.tag_positions_changed()
    return {"object": o.name, "frame": frame, "strokes": len(dr.strokes),
            "frames": [f.frame_number for f in lay.frames]}


def spline(pts, press, closed: bool, k: int = 6):
    """Catmull-Rom through the points."""
    n = len(pts)

    def g(a, i):
        return a[i % n] if closed else a[max(0, min(n - 1, i))]

    out, pr = [], []
    for i in range(n if closed else n - 1):
        p0, p1, p2, p3 = (g(pts, i + d) for d in (-1, 0, 1, 2))
        for j in range(k):
            t = j / k
            out.append([0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3)
                        for a, b, c, d in zip(p0, p1, p2, p3)])
            pr.append(g(press, i) * (1 - t) + g(press, i + 1) * t)
    if not closed:
        out.append(pts[-1])
        pr.append(press[-1])
    return out, pr


@tool("2d")
def draw_effect(drawing: str, effect: Literal["build", "boil", "thickness", "outline", "tint", "smooth", "dash", "opacity"],
                amount: float | None = None, start: int = 1, duration: int = 48, color: str | list[float] | None = None) -> dict:
    """Animate or style a Grease Pencil drawing.

    effect: build = draws itself on over time, boil = hand-drawn line wobble
    duration: frames, for build
    """
    from ..core.util import color as rgba

    o = obj(drawing, "GREASEPENCIL")
    kind = {"build": "GREASE_PENCIL_BUILD", "boil": "GREASE_PENCIL_NOISE", "thickness": "GREASE_PENCIL_THICKNESS",
            "outline": "GREASE_PENCIL_OUTLINE", "tint": "GREASE_PENCIL_TINT", "smooth": "GREASE_PENCIL_SMOOTH",
            "dash": "GREASE_PENCIL_DASH", "opacity": "GREASE_PENCIL_OPACITY"}[effect]
    m = o.modifiers.new(effect, kind)
    if effect == "build":
        m.start_delay, m.length = max(0, start - 1), duration
    elif effect == "boil":
        m.factor, m.use_random, m.step = amount or 0.25, True, 3
    elif effect == "thickness":
        m.thickness_factor = amount or 1.5
    elif effect == "tint" and color is not None:
        m.color, m.factor = rgba(color)[:3], amount or 1
    elif effect == "opacity":
        m.color_factor = amount if amount is not None else 0.5
    return {"drawing": drawing, "modifier": m.name}


@tool("2d")
def line_art(name: str = "Line Art", objects: list[str] | None = None, color: str = "#111111", width: float = 0.02,
             crease: float = 140) -> dict:
    """Draw ink outlines over 3D objects (toon / comic / blueprint look).

    objects: defaults to the whole scene
    """
    gp = bpy.data.grease_pencils.new(name)
    o = link(bpy.data.objects.new(name, gp))
    lay = gp.layers.new("Lines")
    lay.use_lights = False
    lay.frames.new(bpy.context.scene.frame_start)
    i = gp_material(gp, color, None)
    m = o.modifiers.new("Line Art", "LINEART")
    if objects:
        c = bpy.data.collections.new(f"{name} source")
        bpy.context.scene.collection.children.link(c)
        for n in objects:
            c.objects.link(obj(n))
        m.source_type, m.source_collection = "COLLECTION", c
    else:
        m.source_type = "SCENE"
    m.target_layer, m.target_material = lay.name, gp.materials[i]
    m.radius, m.crease_threshold = width / 2, math.radians(crease)
    o.show_in_front = True
    return finish(o)


@tool("2d")
def rig_2d(object: str, joints: list[list[float]], name: str | None = None) -> dict:
    """Cutout animation: bind a 2D shape or image card to a bone chain so it can bend.

    joints: [[x,y],...] from root to tip in canvas units
    """
    from .armature import armature_bind, armature_chain

    o = obj(object)
    if o.type != "MESH":
        select_only(o)
        bpy.ops.object.convert(target="MESH")
        o = bpy.context.object
    select_only(o)
    m = o.modifiers.new("Dense", "SUBSURF")
    m.subdivision_type, m.levels = "SIMPLE", 5
    bpy.ops.object.modifier_apply(modifier=m.name)
    n = name or f"{object} rig"
    y = o.location.y
    armature_chain(n, [[p[0], y, p[1]] for p in joints])
    try:
        armature_bind(o.name, n, "automatic")
    except ToolError:
        armature_bind(o.name, n, "rigid")
    return {"rig": n, "bones": [b.name for b in obj(n).data.bones]}



