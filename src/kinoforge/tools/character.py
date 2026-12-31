"""Stylised characters: sculpted face with expressions, hair, body, hands with real fingers, clothes."""

from __future__ import annotations

import math
from typing import Literal

import bpy
import numpy as np
from mathutils import Matrix, Vector

from ..core import figure as fg
from ..core import groom
from ..core.figure import Part, ball, gauss, grid, smooth, tube
from ..core.registry import ToolError, tool
from ..core.util import color as rgba
from ..core.util import link, obj, select_only, update, vec3
from . import tailor
from .animation import key

FINGERS = ("thumb", "index", "middle", "ring", "pinky")
AGES = {  # heads tall, shoulder, hip, torso depth, limb thickness, eye size, jaw, face extras
    "child": dict(heads=4.3, lips=.72, shoulder=.090, hip=.062, girth=1.0, limb=.98, eye=.127, width=.425, jaw=.17, nose=.60, brow=.6, neck=.040, sink=.055, round=1.0),
    "teen": dict(heads=5.2, shoulder=.102, hip=.062, girth=.88, limb=.90, eye=.123, width=.41, jaw=.29, nose=.9, brow=.8, neck=.032, sink=.055, round=.6),
    "adult": dict(heads=5.9, shoulder=.110, hip=.062, girth=.92, limb=.92, eye=.114, width=.40, jaw=.29, nose=1.0, brow=1.0, neck=.034, sink=.048, round=.35),
    "elder": dict(heads=5.4, shoulder=.104, hip=.060, girth=1.0, limb=.86, eye=.104, width=.41, jaw=.26, nose=1.45, brow=1.5, neck=.033, sink=.055, round=.45),
}
BUILDS = {"slim": (.90, .90), "average": (1, 1), "strong": (1.10, 1.22), "round": (1.38, 1.14)}
ARM = math.radians(42)  # modelling pose; the rest pose has the arms down


def joints(a: dict, height: float) -> dict:
    """Joint positions in metres, arms out in the modelling pose. Left side only (+x)."""
    hh = height / a["heads"]
    L = (height - hh) / (1 - a["sink"])
    sh = np.array([a["shoulder"] * L, 0, .876 * L])
    d = np.array([math.sin(ARM), 0, -math.cos(ARM)])
    el = sh + d * .185 * L + (0, .004 * L, 0)
    wr = el + d * .165 * L + (0, -.012 * L, 0)
    return {"L": L, "head_h": hh, "hips": .545 * L, "waist": .62 * L, "chest": .725 * L, "neck": .915 * L, "chin": L,
            "shoulder": sh, "elbow": el, "wrist": wr, "arm_dir": d,
            "hip": np.array([a["hip"] * L, 0, .530 * L]), "knee": np.array([a["hip"] * L * 1.02, -.006 * L, .295 * L]),
            "ankle": np.array([a["hip"] * L * 1.02, .006 * L, .055 * L]),
            "ball": np.array([a["hip"] * L * 1.10, -.078 * L, .016 * L]), "toe": np.array([a["hip"] * L * 1.12, -.120 * L, .014 * L])}


def finger_layout(j: dict, scale: float):
    """Joint chains for the left hand: name -> 4 points, with radii."""
    L, d = j["L"], j["arm_dir"]
    n = np.array([-math.cos(ARM), 0, -math.sin(ARM)])  # palm faces the body
    t = np.array([0, -1.0, 0])
    u = .108 * L * scale  # hand length
    w = j["wrist"]
    out = {}
    for name, across, start, ln, r, spread in (("index", .125, .50, .47, .049, .10), ("middle", .030, .52, .52, .050, .02),
                                               ("ring", -.068, .50, .48, .047, -.06), ("pinky", -.158, .455, .39, .041, -.16)):
        p0 = w + d * u * start + t * u * across
        dr = fg.unit(d + t * spread + n * .06)
        out[name] = ([p0, p0 + dr * u * ln * .44, p0 + fg.unit(dr + n * .10) * u * ln * .74, p0 + fg.unit(dr + n * .16) * u * ln],
                     [r * u, r * u * .95, r * u * .88, r * u * .72])
    p0 = w + d * u * .13 + t * u * .10 + n * u * .035
    p1 = p0 + fg.unit(d * .74 + t * .72 + n * .22) * u * .25
    p2 = p1 + fg.unit(d * .88 + t * .48 + n * .16) * u * .19
    p3 = p2 + fg.unit(d * .95 + t * .30 + n * .10) * u * .16
    out["thumb"] = ([p0, p1, p2, p3], [.062 * u, .056 * u, .053 * u, .042 * u])
    return out, u, d, n, t


def mirror(p):
    return np.asarray(p, float) * (-1, 1, 1)


def build_mesh(name: str, part: Part, mats: list, arm=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata(part.v.tolist(), [], part.f)
    me.polygons.foreach_set("material_index", part.mat)
    me.polygons.foreach_set("use_smooth", [True] * len(part.f))
    loops = np.zeros(len(me.loops), int)
    me.loops.foreach_get("vertex_index", loops)
    uv = part.uv[loops].copy()
    if part.wrap.any():
        cnt = np.array([len(f) for f in part.f])
        at = np.concatenate([[0], np.cumsum(cnt)[:-1]])
        u, w = uv[:, 0], part.wrap[loops]
        lo, hi = np.repeat(np.minimum.reduceat(u, at), cnt), np.repeat(np.maximum.reduceat(u, at), cnt)
        uv[:, 0] = np.where((w > 0) & (hi - lo > w * .5) & (u < (lo + hi) / 2) & (np.repeat(cnt, cnt) < 5), u + w, u)
    me.uv_layers.new(name="UVMap").data.foreach_set("uv", uv.ravel())
    me.color_attributes.new("tint", "FLOAT_COLOR", "POINT").data.foreach_set("color", part.tint.ravel())
    me.attributes.new("rest", "FLOAT_VECTOR", "POINT").data.foreach_set("vector", part.v.ravel())
    for m in mats:
        me.materials.append(m)
    me.validate()
    o = link(bpy.data.objects.new(name, me))
    if part.keys:
        o.shape_key_add(name="Basis")
        for k, d in part.keys.items():
            kb = o.shape_key_add(name=k, from_mix=False)
            kb.data.foreach_set("co", (part.v + d).ravel())
            kb.value = 0
            kb.slider_min = -.5
            kb.slider_max = 1.5
        for k in part.keys:
            if k.startswith("_"):  # helpers that follow the blink
                d = o.data.shape_keys.key_blocks[k].driver_add("value").driver
                other = {"_unsquint": f"squint.{k[-1]}", "_unwide": "eyes_wide"}.get(k[:-2])
                for n, src in (("b", f"blink.{k[-1]}"), ("q", other)):
                    if src:
                        x = d.variables.new()
                        x.name = n
                        x.targets[0].id_type, x.targets[0].id = "KEY", o.data.shape_keys
                        x.targets[0].data_path = f'key_blocks["{src}"].value'
                b = "max(0, min(1, b))"
                d.expression = f"min(1, 5 * {b}) * q" if other == "eyes_wide" else f"{b} * q" if other else f"4 * {b} * (1 - {b})"
    if arm:
        o.parent = arm
    return o


def fuse(name: str, parts: list[Part], mats: list, voxel: float, steps=8, shape=None):
    """Union overlapping solids into one smooth skin."""
    o = build_mesh(name, Part.join(parts), mats)
    o.data.remesh_voxel_size = voxel
    select_only(o)
    bpy.ops.object.voxel_remesh()
    me = o.data
    v = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get("co", v)
    e = np.zeros(len(me.edges) * 2, int)
    me.edges.foreach_get("vertices", e)
    v = fg.smooth_mesh(v.reshape(-1, 3), e.reshape(-1, 2), steps)
    if shape:
        v = shape(v)
    me.vertices.foreach_set("co", v.ravel())
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.polygons.foreach_set("material_index", [0] * len(me.polygons))
    if "tint" not in me.color_attributes:
        me.color_attributes.new("tint", "FLOAT_COLOR", "POINT")
    if "rest" not in me.attributes:
        me.attributes.new("rest", "FLOAT_VECTOR", "POINT")
    me.attributes["rest"].data.foreach_set("vector", v.ravel())
    box_uv(me, v)
    me.update()
    return o, v


def box_uv(me, v, size=1.0):
    """Metre-scaled box projection, so texture maps tile evenly on any body part."""
    if not me.uv_layers:
        me.uv_layers.new(name="UVMap")
    n = np.zeros(len(me.polygons) * 3)
    me.polygons.foreach_get("normal", n)
    tot = np.zeros(len(me.polygons), int)
    me.polygons.foreach_get("loop_total", tot)
    ax = np.repeat(np.argmax(abs(n.reshape(-1, 3)), 1), tot)
    lp = np.zeros(len(me.loops), int)
    me.loops.foreach_get("vertex_index", lp)
    p = v[lp] / size
    uv = np.where((ax == 0)[:, None], p[:, [1, 2]], np.where((ax == 1)[:, None], p[:, [0, 2]], p[:, [0, 1]]))
    me.uv_layers[0].data.foreach_set("uv", uv.ravel())


def skin_to(o, arm, weights: dict, relax=0):
    names = list(weights)
    w = np.stack([weights[n] for n in names], 1)
    w = w / w.sum(1, keepdims=True).clip(1e-9)
    if relax:  # spread the blend over neighbouring vertices so joints bend without pinching
        e = np.zeros(len(o.data.edges) * 2, int)
        o.data.edges.foreach_get("vertices", e)
        e = e.reshape(-1, 2)
        deg = np.bincount(e.ravel(), minlength=len(w)).clip(1)[:, None]
        for _ in range(relax):
            m = np.stack([np.bincount(e[:, 0], w[e[:, 1], i], len(w)) + np.bincount(e[:, 1], w[e[:, 0], i], len(w)) for i in range(w.shape[1])], 1)
            w = .4 * w + .6 * m / deg
    top = np.sort(w, 1)[:, -min(4, w.shape[1])][:, None]
    w = np.where(w >= top, w, 0)
    w /= w.sum(1, keepdims=True).clip(1e-9)
    for i, n in enumerate(names):
        g = o.vertex_groups.new(name=n)
        q = np.round(w[:, i], 2)
        for val in np.unique(q[q > 0]):
            g.add(np.nonzero(q == val)[0].tolist(), float(val), "REPLACE")
    o.parent = arm
    m = o.modifiers.new("Armature", "ARMATURE")
    m.object = arm
    m.use_deform_preserve_volume = True


def near(v, segs, power=7):
    """Weights by distance to bones, each scaled by how thick the body is there."""
    return {n: 1 / np.maximum(fg.seg_dist(v, np.asarray(a, float), np.asarray(b, float)) / r, .12) ** power for n, (a, b, r) in segs.items()}


# ---- materials

def surface_material(name, base, rough=.6, *, kind="cloth", blush=None, lips=None, scale=1.0, roots=None):
    from .materials import ensure, principled

    mat = bpy.data.materials.get(name)
    if mat:
        return mat
    mat = ensure(name, {"color": base, "roughness": rough})
    nt, b = mat.node_tree, principled(mat)
    N, link_ = nt.nodes, nt.links.new

    def node(t, **inp):
        n = N.new(t)
        for k, v in inp.items():
            n.inputs[k.replace("_", " ")].default_value = v
        return n

    co = node("ShaderNodeTexCoord")
    rest = node("ShaderNodeAttribute")  # where each point was modelled, so patterns stay put when the body bends
    rest.attribute_name = "rest"
    if kind == "skin":
        at = node("ShaderNodeVertexColor")
        at.layer_name = "tint"
        sep = node("ShaderNodeSeparateColor")
        link_(at.outputs[0], sep.inputs[0])
        prev = None
        for ch, c in ((0, blush), (1, lips), (2, None)):
            m = N.new("ShaderNodeMix")
            m.data_type = "RGBA"
            A, B, out = m.inputs[6], m.inputs[7], m.outputs[2]
            dark = tuple(x * k for x, k in zip(rgba(base)[:3], (.52, .36, .32)))
            B.default_value = rgba(c) if c else (*dark, 1)
            if prev:
                link_(prev, A)
            else:
                A.default_value = rgba(base)
            link_(sep.outputs[ch], m.inputs[0])
            prev = out
        # living skin is never one colour: warm and cool patches, and fine speckle
        for sc_, amt, cc in ((16 / scale, .30, tuple(x * k for x, k in zip(rgba(base)[:3], (1.10, .74, .70)))), (75 / scale, .22, tuple(x * k for x, k in zip(rgba(base)[:3], (.78, .70, .66)))),
                             (240 / scale, .14, tuple(min(1, x * 1.35) for x in rgba(base)[:3]))):
            nz, mr, m = node("ShaderNodeTexNoise", Scale=sc_, Detail=2.0), node("ShaderNodeMapRange"), N.new("ShaderNodeMix")
            m.data_type = "RGBA"
            link_(rest.outputs["Vector"], nz.inputs[0])
            link_(nz.outputs[0], mr.inputs[0])
            mr.inputs[1].default_value, mr.inputs[2].default_value, mr.inputs[4].default_value = .46, .72, amt
            link_(mr.outputs[0], m.inputs[0])
            link_(prev, m.inputs[6])
            m.inputs[7].default_value = (*cc, 1)
            prev = m.outputs[2]
        if roots:  # skin seen between hairs: the tint's alpha says where they grow
            inv, m = node("ShaderNodeMath"), N.new("ShaderNodeMix")
            inv.operation, m.data_type = "SUBTRACT", "RGBA"
            inv.inputs[0].default_value = 1
            link_(at.outputs["Alpha"], inv.inputs[1])
            link_(inv.outputs[0], m.inputs[0])
            link_(prev, m.inputs[6])
            m.inputs[7].default_value = (*(np.array(rgba(roots)[:3]) * (.42 + .30 * float(np.mean(rgba(roots)[:3]))) + np.array(rgba(base)[:3]) * .05), 1)
            prev = m.outputs[2]
        link_(prev, b.inputs["Base Color"])
        r = node("ShaderNodeMapRange")
        r.inputs[3].default_value, r.inputs[4].default_value = rough, .30
        link_(sep.outputs[1], r.inputs[0])
        if roots:  # a scalp is matt
            dull = node("ShaderNodeMath")
            dull.operation = "MULTIPLY_ADD"
            dull.inputs[1].default_value = .45
            link_(inv.outputs[0], dull.inputs[0])
            link_(r.outputs[0], dull.inputs[2])
            r = dull
        link_(r.outputs[0], b.inputs["Roughness"])
        b.inputs["Subsurface Weight"].default_value = .32
        b.inputs["Sheen Weight"].default_value = .10  # the soft edge light of tiny hairs
        b.inputs["Sheen Roughness"].default_value = .35
        b.inputs["Subsurface Radius"].default_value = (1, .30, .16)
        b.inputs["Subsurface Scale"].default_value = .018 * scale
        b.inputs["Specular IOR Level"].default_value = .38
        tex, strength, dist = node("ShaderNodeTexNoise", Scale=520 / scale, Detail=4.0), .22, .0012
        link_(rest.outputs["Vector"], tex.inputs[0])
        # close up: pores, and the fine upright lines of the lips
        pore, line, stretch = node("ShaderNodeTexVoronoi", Scale=640 / scale), node("ShaderNodeTexNoise", Scale=1.0, Detail=3.0), node("ShaderNodeMapping")
        stretch.inputs["Scale"].default_value = (420 / scale, 420 / scale, 38 / scale)
        link_(rest.outputs["Vector"], pore.inputs["Vector"])
        link_(rest.outputs["Vector"], stretch.inputs[0])
        link_(stretch.outputs[0], line.inputs[0])
        pits, both = node("ShaderNodeMapRange"), N.new("ShaderNodeMix")
        pits.inputs[1].default_value, pits.inputs[2].default_value = .0, .42
        link_(pore.outputs["Distance"], pits.inputs[0])
        add_ = node("ShaderNodeMath")
        add_.operation, add_.inputs[2].default_value = "MULTIPLY_ADD", 0
        add_.inputs[1].default_value = .30
        link_(pits.outputs[0], add_.inputs[0])
        link_(tex.outputs[0], add_.inputs[2])
        both.data_type = "FLOAT"
        link_(sep.outputs[1], both.inputs[0])
        link_(add_.outputs[0], both.inputs[2])
        deep = node("ShaderNodeMath")
        deep.operation, deep.inputs[1].default_value = "MULTIPLY", 2.2
        link_(line.outputs[0], deep.inputs[0])
        link_(deep.outputs[0], both.inputs[3])
        strength, dist = .17, .0012
        h = both.outputs[0]
    elif kind == "hair":
        mp = node("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (46, 1.4, 1)
        link_(co.outputs["UV"], mp.inputs[0])
        tex, strength, dist = node("ShaderNodeTexNoise", Scale=1.0, Detail=5.0), .55, .004
        link_(mp.outputs[0], tex.inputs[0])
        ramp = node("ShaderNodeMix")
        ramp.data_type = "RGBA"
        c = rgba(base)
        ramp.inputs[6].default_value = (*[x * .45 for x in c[:3]], 1)
        ramp.inputs[7].default_value = (*[min(1, x * 1.45 + .01) for x in c[:3]], 1)
        link_(tex.outputs[0], ramp.inputs[0])
        link_(ramp.outputs[2], b.inputs["Base Color"])
        b.inputs["Specular IOR Level"].default_value = .55
        b.inputs["Coat Weight"].default_value = .12
        b.inputs["Coat Roughness"].default_value = .35
        h = tex.outputs[0]
    elif kind == "leather":
        tex, strength, dist = node("ShaderNodeTexVoronoi", Scale=260.0 / scale), .22, .0015
        link_(rest.outputs["Vector"], tex.inputs[0])
        h = tex.outputs[0]
        b.inputs["Coat Weight"].default_value = .15
    else:  # woven or knitted cloth: two crossed waves make the thread normal map
        mp = node("ShaderNodeMapping")
        k = (260 if kind == "cloth" else 95) / scale
        mp.inputs["Scale"].default_value = (k, k, k)
        link_(co.outputs["UV"], mp.inputs[0])
        waves = []
        for d in ("X", "Y"):
            w = node("ShaderNodeTexWave", Scale=.5, Distortion=.6 if kind == "cloth" else 2.2, Detail=1.0)
            w.bands_direction = d
            link_(mp.outputs[0], w.inputs[0])
            waves.append(w)
        mx = node("ShaderNodeMath")
        mx.operation = "MAXIMUM" if kind == "cloth" else "MULTIPLY"
        link_(waves[0].outputs["Factor"], mx.inputs[0])
        link_(waves[1].outputs["Factor"], mx.inputs[1])
        h, strength, dist = mx.outputs[0], .30 if kind == "cloth" else .6, .0016 if kind == "cloth" else .004
        big = node("ShaderNodeTexNoise", Scale=9.0 / scale, Detail=3.0)
        link_(rest.outputs["Vector"], big.inputs[0])
        v = node("ShaderNodeHueSaturation")
        v.inputs["Color"].default_value = rgba(base)
        r = node("ShaderNodeMapRange")
        r.inputs[3].default_value, r.inputs[4].default_value = .78, 1.18
        link_(big.outputs[0], r.inputs[0])
        link_(r.outputs[0], v.inputs["Value"])
        link_(v.outputs[0], b.inputs["Base Color"])
        b.inputs["Sheen Weight"].default_value = .35
        b.inputs["Sheen Roughness"].default_value = .45
        b.inputs["Specular IOR Level"].default_value = .2
    bump = node("ShaderNodeBump", Strength=strength, Distance=dist)
    bump.name = "Detail"
    link_(h, bump.inputs["Height"])
    link_(bump.outputs[0], b.inputs["Normal"])
    return mat


def strand_material(name, base, mesh=False):
    """Single hairs: dark at the root, lighter at the tip, whole locks a little different, with a soft moving highlight.
    mesh: read shade and position along the hair from the UVs instead of the curve."""
    from .materials import ensure, principled

    mat = ensure(name, {"color": base, "roughness": .44})
    nt, b = mat.node_tree, principled(mat)
    N, link_ = nt.nodes, nt.links.new
    c = np.array(rgba(base)[:3])
    warm = c * (1.12, 1.0, .88)
    if mesh:
        uv = N.new("ShaderNodeSeparateXYZ")
        link_(N.new("ShaderNodeTexCoord").outputs["UV"], uv.inputs[0])
        tone, along = uv.outputs[0], uv.outputs[1]
    else:
        at = N.new("ShaderNodeAttribute")
        at.attribute_name = "tone"
        tone, along = at.outputs["Fac"], N.new("ShaderNodeHairInfo").outputs["Intercept"]
    shade_, root = N.new("ShaderNodeMix"), N.new("ShaderNodeMix")
    shade_.data_type = root.data_type = "RGBA"
    shade_.inputs[6].default_value = (*(c * .42), 1)
    shade_.inputs[7].default_value = (*(warm + (1 - warm) * .12 * np.sqrt(c.mean()) + warm * .45 * (1 - c.mean())).clip(0, .92), 1)
    r = N.new("ShaderNodeMapRange")
    r.inputs[2].default_value, r.inputs[3].default_value, r.inputs[4].default_value = .45, .50, 1.0
    link_(tone, shade_.inputs[0])
    link_(along, r.inputs[0])
    link_(r.outputs[0], root.inputs[0])
    root.inputs[6].default_value = (*(c * .22), 1)
    link_(shade_.outputs[2], root.inputs[7])
    link_(root.outputs[2], b.inputs["Base Color"])
    b.inputs["Specular IOR Level"].default_value = .13
    b.inputs["Specular Tint"].default_value = (*(.45 + .55 * warm / max(warm.max(), 1e-6)), 1)
    return mat


def strand_object(name, pts, mat, radius, width=None, tone=None):
    """Hair curves from (count, points, 3)."""
    n, k = pts.shape[:2]
    cu = bpy.data.hair_curves.new(name)
    cu.add_curves([k] * n)
    cu.points.foreach_set("position", pts.astype(np.float32).ravel())
    r = np.interp(np.linspace(0, 1, k), [0, .12, .6, 1], [.30, 1, .85, .12])[None] * radius * (np.ones(n) if width is None else width)[:, None]
    cu.points.foreach_set("radius", r.astype(np.float32).ravel())
    if tone is not None:
        cu.attributes.new("tone", "FLOAT", "CURVE").data.foreach_set("value", np.asarray(tone, np.float32))
    cu.materials.append(mat)
    return link(bpy.data.objects.new(name, cu))


def beard_object(name, head, rng, style, length, color, hh, hw, face_o):
    """Whiskers as fine mesh, so they move with the jaw and lips: every face control that reaches them is copied and linked."""
    s, roots = groom.beard(head, rng, style=style, length=length)
    lone = np.linalg.norm(roots[:, None] - roots[None], axis=-1) < .030
    keep = lone.sum(1) > 14  # no single hairs standing far from the rest
    s, roots = groom.Strands(s.pts[keep], s.tone[keep], s.width[keep], s.group), roots[keep]
    keys = head.keys(roots, np.where(roots[:, 2] > head.mouth_line(roots[:, 0]), 1.0, -1.0))
    part = groom.strips(s, .0040)
    per = len(part.v) // len(roots)
    part.v = hw(part.v)
    part.keys = {k: np.repeat(v, per, 0) * hh for k, v in keys.items() if np.abs(v).max() > .003 and not k.startswith("brow")}
    o = build_mesh(f"{name} beard", part, [strand_material(f"{name} whiskers", color, mesh=True)])
    for kb in o.data.shape_keys.key_blocks[1:]:
        d = kb.driver_add("value").driver
        d.type = "AVERAGE"
        x = d.variables.new()
        x.targets[0].id_type, x.targets[0].id = "KEY", face_o.data.shape_keys
        x.targets[0].data_path = f'key_blocks["{kb.name}"].value'
    return o


def eye_material(name, iris):
    from .materials import ensure, principled

    mat = ensure(name, {"color": "#ffffff", "roughness": .25, "coat": 1.0, "coat_roughness": .02})
    nt, b = mat.node_tree, principled(mat)
    N, link_ = nt.nodes, nt.links.new
    at = N.new("ShaderNodeVertexColor")
    at.layer_name = "tint"
    sep = N.new("ShaderNodeSeparateColor")
    link_(at.outputs[0], sep.inputs[0])
    c = np.array(rgba(iris)[:3])

    def math_(op, x, y, z=None):
        n = N.new("ShaderNodeMath")
        n.operation = op
        for i, v in zip(n.inputs, (x, y, z)):
            if isinstance(v, (int, float)):
                i.default_value = v
            elif v is not None:
                link_(v, i)
        return n.outputs[0]

    def blend(fac, x, y):
        n = N.new("ShaderNodeMix")
        n.data_type = "RGBA"
        for i, v in zip((n.inputs[0], n.inputs[6], n.inputs[7]), (fac, x, y)):
            if isinstance(v, bpy.types.NodeSocket):
                link_(v, i)
            else:
                i.default_value = v if isinstance(v, (int, float)) else (*v, 1)
        return n.outputs[2]

    def ramp(x, stops):
        n = N.new("ShaderNodeValToRGB")
        e = n.color_ramp.elements
        e[0].position, e[1].position = stops[0][0], stops[-1][0]
        for p, _ in stops[1:-1]:
            e.new(p)
        for el, (p, col) in zip(e, stops):
            el.position, el.color = p, (*(col if hasattr(col, "__len__") else (col,) * 3), 1)
        link_(x, n.inputs[0])
        return n.outputs[0]

    R, X, Z = sep.outputs[0], sep.outputs[1], sep.outputs[2]  # angle from the pupil; cos and sin around it
    fib = []
    for k, det in ((7, 1.5), (17, 3.0)):  # fibres run outwards: noise stretched along the radius
        comb, tex = N.new("ShaderNodeCombineXYZ"), N.new("ShaderNodeTexNoise")
        link_(math_("MULTIPLY", X, k), comb.inputs[0])
        link_(math_("MULTIPLY", Z, k), comb.inputs[1])
        link_(math_("MULTIPLY", R, 4.0), comb.inputs[2])
        link_(comb.outputs[0], tex.inputs[0])
        tex.inputs["Scale"].default_value, tex.inputs["Detail"].default_value = 1.0, det
        fib.append(tex.outputs[0])
    f = ramp(math_("MULTIPLY_ADD", fib[0], .45, math_("MULTIPLY", fib[1], .55)), [(.36, 0), (.64, 1)])
    rr = math_("MULTIPLY_ADD", math_("SUBTRACT", fib[0], .5), .05, R)
    deep = blend(f, c * .38, c * 1.75 + .015)
    ring = blend(ramp(rr, [(.20, 1), (.30, .75), (.38, 0)]), deep, c * (2.5, 1.9, 1.2) + (.05, .025, .005))  # lighter collar by the pupil
    lit = N.new("ShaderNodeHueSaturation")  # light gathers on the side away from the lamp
    link_(ring, lit.inputs["Color"])
    link_(math_("MULTIPLY_ADD", Z, -.95, 1.42), lit.inputs["Value"])
    iris_ = blend(ramp(R, [(.43, 0), (.52, 1)]), lit.outputs[0], c * .05)
    iris_ = blend(ramp(rr, [(.205, 1), (.228, 0)]), iris_, (.002,) * 3)
    vein = N.new("ShaderNodeTexNoise")
    vein.inputs["Scale"].default_value, vein.inputs["Detail"].default_value, vein.inputs["Distortion"].default_value = 5.0, 5.0, 1.6
    link_(at.outputs[0], vein.inputs[0])
    white = blend(ramp(R, [(.56, 0), (.95, .55)]), (.74, .71, .68), (.66, .46, .40))
    white = blend(math_("MULTIPLY", ramp(vein.outputs[0], [(.485, 0), (.50, 1), (.515, 0)]), ramp(R, [(.60, 0), (.9, .35)])), white, (.55, .12, .09))
    link_(blend(ramp(R, [(.515, 0), (.560, 1)]), iris_, white), b.inputs["Base Color"])
    bump = N.new("ShaderNodeBump")  # the iris is a rough bowl under a smooth clear dome
    bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = .35, .002
    link_(math_("MULTIPLY", f, ramp(R, [(.21, 0), (.25, 1), (.48, 1), (.54, 0)])), bump.inputs["Height"])
    link_(bump.outputs[0], b.inputs["Normal"])
    b.inputs["Roughness"].default_value = .38
    b.inputs["Subsurface Weight"].default_value = 0
    return mat


def eyeball(r: float) -> Part:
    """Sphere with a cornea bulge; its pole looks along -Y. tint.r = angle from the pupil."""
    n, m = 40, 34
    a = np.concatenate([np.linspace(.004, .75, 22), np.linspace(.82, math.pi - .02, m - 22)])[:, None]
    t = np.linspace(0, math.tau, n, endpoint=False)[None]
    rad = r * (1 + .045 * gauss(a / .42))
    v = np.stack(np.broadcast_arrays(rad * np.sin(a) * np.cos(t), -rad * np.cos(a), rad * np.sin(a) * np.sin(t)), -1)
    p = grid(v, closed=True, caps=True)
    A, T = (np.broadcast_to(x, (m, n)).ravel() for x in (a, t))
    p.tint = np.stack([np.clip(A / 1.17, 0, 1), .5 + .5 * np.cos(T), .5 + .5 * np.sin(T), np.ones(m * n)], -1)
    return p


def principled_of(mat):
    from .materials import principled

    return principled(mat)


def scarf(name, arm, L, nr, ts, wy, color, rng, plaid=False):
    """A knitted scarf, or a looser one in checked wool: soft folds round the neck, two hanging ends with fringe, a real knit normal map."""
    from .materials import principled
    from .surfaces import material_maps

    c = np.array(rgba(color, linear=False)[:3])
    hexa = ["#" + "".join(f"{int(255 * x):02x}" for x in np.clip(q, 0, 1)) for q in (c * .42, np.minimum(c * 1.35 + .05, 1))]
    if plaid:
        material_maps(f"{name} scarf", kind="plaid", tile=.17, projection="uv", normal_strength=.8)
    else:
        material_maps(f"{name} scarf", kind="knit", tile=.075 * L, projection="uv", colors=hexa, normal_strength=1.6)
    m = bpy.data.materials[f"{name} scarf"]
    b = principled(m)
    b.inputs["Sheen Weight"].default_value, b.inputs["Sheen Roughness"].default_value = .3, .5
    b.inputs["Sheen Tint"].default_value = (.75, .55, .35, 1) if plaid else (*np.minimum(np.array(rgba(color)[:3]) * 1.6 + .02, 1), 1)
    b.inputs["Specular IOR Level"].default_value = .15
    parts, W = [], []

    def band(pts, wide, thick, up, bones, fold=.16, n=44):
        """Cloth with rounded edges and folds running along it."""
        q = np.linspace(0, 1, len(pts))
        t = tube(pts, wide, flat=thick, n=n, up=up)
        r_, c_ = len(t.v) // n, n
        v = t.v.reshape(r_, c_, 3)
        mid = v.mean(1, keepdims=True)
        a = np.linspace(0, math.tau, n, endpoint=False)[None]
        s = np.linspace(0, 1, r_)[:, None]
        ph = rng.uniform(0, 6)
        k = fold * (np.sin(a * 3 + ph + 5 * s) * .55 + np.sin(a * 5 - ph + 9 * s) * .35 + np.sin(a * 2 + 23 * s + ph) * .30)
        t.v = (mid + (v - mid) * (1 + k * np.sin(np.pi * np.clip(s, .02, .98)) ** .3)[..., None]).reshape(-1, 3)
        ln = np.linalg.norm(np.diff(pts, axis=0), axis=1).sum()
        t.uv = np.stack(np.broadcast_arrays(a / math.tau * 5.2 * np.mean(wide), s * ln), -1).reshape(-1, 2)
        t.wrap = np.full(len(t.v), 5.2 * float(np.mean(wide)))
        parts.append(t)
        W.append(bones(np.repeat(s, n, 1).ravel()))
        del q

    for k, (r0, z, wide, tilt) in enumerate(((1.78, .922, .0250, .020), (1.52, .944, .0205, .006), (2.02, .905, .0230, .028)) if plaid else ((1.50, .930, .0245, .012), (1.36, .951, .0215, -.008), (1.72, .913, .0205, .016))):
        th = np.linspace(0, math.tau, 56) + k * 2.0
        rr = nr / L * r0 * (1 + .05 * np.sin(th * 3 + k))
        pts = np.stack([np.sin(th) * rr * 1.05, -np.cos(th) * rr + .002, z + tilt * np.cos(th + .4) + .006 * np.sin(th * 2 + k)], -1) * L
        band(pts, np.full(56, wide * L), .66, (0, 0, 1), lambda s: {"chest": .62 + 0 * s, "neck": .38 + 0 * s}, .20)
    s_ = np.linspace(0, 1, 22)
    for i, (sx, ln, out_) in enumerate(((.052, .225, .016), (-.052, .170, .016)) if plaid else ((.020, .190, .012), (.046, .150, .022))):
        yy = -np.interp(.915 - s_ * ln, ts, wy, right=.06) * 1.08 - out_
        yy = np.minimum(yy, -.056 - out_) - .012 * np.sin(s_ * 3) * (1 - s_)
        pts = np.stack([sx + .012 * np.sin(s_ * 3.4 + i) + .010 * s_, yy, .918 - s_ * ln], -1) * L
        hang = lambda s: {"chest": 1 - smooth(.0, .22, s), "scarf.1": smooth(.0, .22, s) * (1 - smooth(.42, .68, s)), "scarf.2": smooth(.42, .68, s)}  # noqa: E731
        wide = (.0265 if plaid else .0225) * L * np.interp(s_, [0, .18, 1], [.62, .95, 1.12])
        band(pts, wide, .24, (0, -1, 0), hang, .22)
        for j in range(15):  # fringe
            x = (j / 14 - .5) * 1.9 * wide[-1]
            q = np.linspace(0, 1, 6)
            a_, l_ = rng.normal(0, .10), .026 * L * rng.uniform(.8, 1.15)
            p = pts[-1] + np.stack([x + a_ * l_ * q ** 2 * 3, rng.normal(0, .0012 * L) - .001 * L * np.sin(q * 5 + j), -l_ * q], -1)
            t = tube(p, .0016 * L * np.array([1, .9, .8, .9, 1, .7]), n=5)
            t.uv = t.uv * .02 + (.02 * j if plaid else 0)
            parts.append(t)
            W.append({"scarf.2": np.ones(len(t.v))})
    pt = Part.join(parts)
    o = build_mesh(f"{name} scarf", pt, [m])
    names = {k for w in W for k in w}
    skin_to(o, arm, {k: np.concatenate([w.get(k, np.zeros(len(p.v))) * np.ones(len(p.v)) for w, p in zip(W, parts)]) for k in sorted(names)})
    return o


EXTRAS = ("scarf", "plaid_scarf", "glasses", "belt", "freckles", "lashes", "barrel", "wide", "loafers", "earrings", "tucked")


# ---- the tool

@tool("character")
def character_stylized(name: str, age: Literal["child", "teen", "adult", "elder"] = "adult",
                       build: Literal["slim", "average", "strong", "round"] = "average", height: float | None = None,
                       skin: str = "#e8b48f", hair: Literal["short", "bob", "long", "bun", "pigtails", "curly", "bald"] = "short",
                       hair_color: str = "#4a2a18", eyes: str = "#5a7d3a",
                       outfit: Literal["dress", "shirt", "sweater", "cardigan", "coat", "jacket", "puffer"] = "shirt", colors: dict | None = None, fabrics: dict | None = None,
                       extras: list[str] | None = None, face: dict | None = None, location: list[float] | None = None,
                       rotation: float = 0, seed: int = 1, hair_length: float = 1, hair_volume: float = 1,
                       beard_length: float = 1) -> dict:
    """Create a complete animated-film style character: sculpted face, eyes, hair, body, five-finger hands, clothes, rig and 23 facial controls. Faces -Y.

    height: metres; default suits the age
    colors: {"top":"#..","bottom":"#..","shoes":"#..","accent":"#.."}; dress and coat use top and accent; a jacket or puffer (padded, with a hood) is worn open over a T-shirt in "inner"; a cardigan is buttoned over a ribbed top in "inner", with "buttons"
    fabrics: real cloth with seams and creases: {"top":"cable_knit","bottom":"denim"}; one of cable_knit, rib_knit, jersey, denim, wool_check, herringbone, fine_knit, nylon, twill
    extras: any of scarf, plaid_scarf (checked wool, worn loose), glasses, belt, freckles, lashes, barrel (wide trousers that taper to the ankle, with a pressed crease), wide (straight wide legs), loafers, earrings (flower and pearl), tucked (long hair behind one ear), and one of beard, goatee, moustache, stubble
    face: fine control, e.g. {"nose":1.3,"jaw":0.35,"eye_size":0.12,"eye_spacing":0.165,"cheeks":1.2,"chin":1,"lips":1,"mouth_width":0.105,"brow":1,"ears":1,"width":0.41,"round":0.8,"wrinkles":0.5,"eye_open":1}
    rotation: heading in degrees
    seed: varies the hair
    hair_length, hair_volume, beard_length: 1 is natural for the style; e.g. .6 cropped, 1.5 long
    """
    if name in bpy.data.objects:
        raise ToolError(f"'{name}' already exists. Pick another name or delete it first")
    extras = set(extras or [])
    if bad := extras - {*EXTRAS, *groom.BEARDS}:
        raise ToolError(f"Unknown extras: {', '.join(bad)}. Available: {', '.join([*EXTRAS, *groom.BEARDS])}")
    if len(whiskers := [x for x in groom.BEARDS if x in extras]) > 1:
        raise ToolError(f"Pick one of {', '.join(whiskers)}")
    whiskers = whiskers[0] if whiskers else ""
    for k, v in (("hair_length", hair_length), ("hair_volume", hair_volume), ("beard_length", beard_length)):
        if not .2 <= v <= 3:
            raise ToolError(f"{k} must be between 0.2 and 3")
    if bad := set(face or {}) - set(fg.DEFAULT_FACE):
        raise ToolError(f"Unknown face settings: {', '.join(bad)}. Available: {', '.join(fg.DEFAULT_FACE)}")
    a = AGES[age]
    g, limb = BUILDS[build]
    g, limb = g * a["girth"], limb * a["limb"]
    H = height or {"child": 1.15, "teen": 1.55, "adult": 1.72, "elder": 1.62}[age]
    j = joints(a, H)
    L, hh = j["L"], j["head_h"]
    cols = {"top": "#3f6f8f", "bottom": "#3b3a45", "shoes": "#5a3422", "accent": "#d8b25a", "inner": "#f4f2ee", **(colors or {})}
    rng = np.random.default_rng(seed)
    old_active = bpy.context.scene.frame_current

    # materials
    sc = np.array(rgba(skin)[:3])
    blush = [float(x) for x in sc * ((1.0, .50, .46) if age in ("child", "teen") else (.98, .62, .57))]
    lipc = [float(x) for x in (sc * ((.90, .47, .50) if age == "child" else (.76, .32, .40)) if not whiskers and age != "elder" else sc * (.90, .62, .58))]
    m_skin = surface_material(f"{name} skin", skin, .50, kind="skin", blush=blush, lips=lipc, scale=H / 1.7, roots=hair_color)
    m_mouth = surface_material(f"{name} mouth", "#3a0b10", .8, kind="leather")
    principled_of(m_mouth).inputs["Coat Weight"].default_value, principled_of(m_mouth).inputs["Specular IOR Level"].default_value = 0, .08
    m_hair = surface_material(f"{name} hair", hair_color, .42, kind="hair")
    from .materials import ensure

    m_lash = ensure(f"{name} lashes", {"color": "#160d0a", "roughness": .7})
    m_teeth = ensure(f"{name} teeth", {"color": "#dcd3c6", "roughness": .30})
    m_tongue = ensure(f"{name} tongue", {"color": "#8e2f36", "roughness": .75, "specular": .1})
    m_accent = surface_material(f"{name} accent", cols["accent"], .7)
    knitted, opened = outfit in ("sweater", "cardigan"), outfit in ("jacket", "puffer")
    m_top = surface_material(f"{name} top", cols["top"], .85, kind="knit" if knitted else "cloth")
    fabrics = fabrics or {}
    if odd := set(fabrics.values()) - set(tailor.FABRICS) or set(fabrics) - {"top", "bottom"}:
        raise ToolError(f"Unknown fabrics: {', '.join(sorted(odd))}. Use top and bottom with {', '.join(tailor.FABRICS)}")
    if "top" in fabrics:
        bpy.data.materials.remove(m_top)
        m_top = tailor.cloth(f"{name} top", cols["top"], fabrics["top"], "band" if knitted else None, not knitted)
    if outfit == "jacket" and "top" not in fabrics:  # smooth wool, not velvet
        principled_of(m_top).inputs["Sheen Weight"].default_value = .06
    m_bottom = surface_material(f"{name} bottom", cols["bottom"], .85)
    if "bottom" in fabrics:
        bpy.data.materials.remove(m_bottom)
        m_bottom = tailor.cloth(f"{name} bottom", cols["bottom"], fabrics["bottom"], None, True)
    m_shoes = surface_material(f"{name} shoes", cols["shoes"], .45, kind="leather")

    # rig, in the modelling pose
    from .armature import edit_bones

    arm = link(bpy.data.objects.new(name, bpy.data.armatures.new(name)))
    arm.show_in_front = True
    cz = L * (1 - a["sink"])  # chin height
    hz = .5 * hh + cz
    bones = [("hips", None, (0, 0, j["hips"]), (0, 0, j["waist"])), ("spine", "hips", None, (0, 0, j["chest"])),
             ("chest", "spine", None, (0, 0, j["neck"])), ("neck", "chest", None, (0, -.004 * L, cz + .06 * hh)),
             ("head", "neck", None, (0, -.004 * L, hz + .45 * hh))]
    fl, u, d, n, t = finger_layout(j, {"child": .98}.get(age, 1.04))
    for s, m in (("L", lambda p: np.asarray(p, float)), ("R", mirror)):
        sh = j["shoulder"]
        kn = j["wrist"] + d * u * .50
        bones += [(f"shoulder.{s}", "chest", m((.018 * L, 0, sh[2] + .006 * L)), m(sh)), (f"upper_arm.{s}", f"shoulder.{s}", None, m(j["elbow"])),
                  (f"forearm.{s}", f"upper_arm.{s}", None, m(j["wrist"])), (f"hand.{s}", f"forearm.{s}", None, m(kn))]
        for fn in FINGERS:
            pts = fl[fn][0]
            for i in range(3):
                bones.append((f"{fn}.{i + 1}.{s}", f"hand.{s}" if i == 0 else f"{fn}.{i}.{s}", m(pts[i]), m(pts[i + 1])))
        bones += [(f"thigh.{s}", "hips", m(j["hip"]), m(j["knee"])), (f"shin.{s}", f"thigh.{s}", None, m(j["ankle"])),
                  (f"foot.{s}", f"shin.{s}", None, m(j["ball"])), (f"toe.{s}", f"foot.{s}", None, m(j["toe"]))]
    fparams = {"width": a["width"], "jaw": a["jaw"], "nose": a["nose"], "brow": a["brow"], "eye_size": a["eye"], "round": a["round"], "lips": a.get("lips", 1),
               "wrinkles": .8 if age == "elder" else 0, **(face or {})}
    head = fg.Head(**fparams)
    org = np.array([0, -.02 * hh, L * (1 - a["sink"])])  # chin height, head slightly forward

    def hw(v):
        return org + np.asarray(v) * hh

    for s, sg in (("L", 1), ("R", -1)):
        c = hw(head.eye_center(sg))
        bones.append((f"eye.{s}", "head", c, c + (0, -.12 * hh, 0)))
        if hair == "pigtails":  # tails swing on their own bones: see spring_bones
            q = hw(groom.Skull(head).at(groom.PIGTAIL * (sg, 1, 1), .03))
            bones.append((f"hair.{s}", "head", q, q + np.array([sg * .06, .02, -.50]) * hh))
    if extras & {"scarf", "plaid_scarf"}:
        z_ = np.array([.028 * L, -.080 * L, .905 * L])
        bones += [("scarf.1", "chest", z_, z_ + (0, -.006 * L, -.085 * L)), ("scarf.2", "scarf.1", None, z_ + (.004 * L, -.004 * L, -.175 * L))]
    ends = {}
    spec = []
    for bn, par, h_, t_ in bones:
        b = {"name": bn, "tail": [float(x) for x in t_]}
        if par:
            b["parent"] = par
        if h_ is not None:
            b["head"] = [float(x) for x in h_]
        else:
            b["connect"] = True
        ends[bn] = (np.asarray(h_ if h_ is not None else ends[par][1], float), np.asarray(t_, float))
        spec.append(b)
    edit_bones(arm, spec)
    select_only(arm)
    bpy.ops.object.mode_set(mode="EDIT")
    for eb in arm.data.edit_bones:
        side = eb.name[-1]
        if eb.name.split(".")[0] in FINGERS:
            z = Vector(n if side == "L" else mirror(n))
            if eb.name.startswith("thumb"):
                z = (z + Vector((0, 1.1, 0))).normalized()
            eb.align_roll(z)
        elif eb.name.split(".")[0] in ("upper_arm", "forearm", "hand", "thigh", "shin"):
            eb.align_roll((0, 1, 0))
    bpy.ops.object.mode_set(mode="OBJECT")

    made = []

    def add(o, w, relax=0):
        skin_to(o, arm, w, relax)
        made.append(o)

    seg = {k: v for k, v in ends.items()}
    # head
    parts = [head.mesh()]
    for sg in (1, -1):
        parts += [*head.lids(sg), head.brow(sg, {"elder": 1.7, "child": .75}.get(age, 1) * head.p["brow"]), head.ear(sg)]
    parts += head.teeth()
    recede = {"elder": .75, "adult": .25 if whiskers else 0}.get(age, 0)
    sh_, rs = (np.asarray(j["shoulder"], float) - org) / hh, .062 * L / hh * g
    chest_ = (np.array([0, 0, .80 * L]) - org) / hh
    trunk = [(sh_ * (-1, 1, 1), sh_, rs), (chest_, chest_ - (0, 0, .8), .105 * L / hh * g), (np.array([0, .03, -.3]), np.array([0, .05, .15]), a["neck"] * L / hh * 1.15)]
    grown = groom.hair(head, hair, rng, length=hair_length, volume=hair_volume, recede=recede, body=trunk, tuck=1 if "tucked" in extras else 0)
    groom.shade(head, parts[0], style=hair, beard_style=whiskers, recede=recede)
    tails = [p for p in grown.parts if getattr(p, "group", "")]
    parts += [p for p in grown.parts if not getattr(p, "group", "")]
    if "glasses" in extras:
        for sg in (1, -1):
            c = head.eye_center(sg) + (0, -head.p["eye_size"] * 1.55, -.01)
            th = np.linspace(0, math.tau, 33)
            r = head.p["eye_size"] * 1.12
            parts.append(tube(c + r * np.stack([np.cos(th), .12 * np.cos(th) ** 2, np.sin(th)], -1), .009, n=8, caps=False, mat=7))
            tip = head.base(np.array(sg * 1.7), np.array(-.05)) + (sg * .02, .02, 0)
            parts.append(tube(np.stack([c + (sg * r, .015, 0), c + (sg * (r + .05), .12, 0), tip]), .008, n=8, mat=7))
        c = head.eye_center(1) + (0, -head.p["eye_size"] * 1.55, 0)
        x = np.linspace(-1, 1, 7) * (c[0] - head.p["eye_size"] * 1.1)
        parts.append(tube(np.stack([x, np.full(7, c[1]), c[2] + .02 * (1 - (x / x[-1]) ** 2)], -1), .008, n=8, mat=7))
    hp = Part.join(parts)
    # neck, same skin
    nr = a["neck"] * L * (1.12 if build == "strong" else 1.2 if build == "round" else 1)
    nk = tube([(0, .002 * L, .87 * L), (0, .005 * L, .91 * L), (0, .006 * L, cz + .02 * hh), (0, .010 * L, cz + .20 * hh)],
              [nr * 1.02, nr * 1.02, nr, nr * 1.05], n=28)
    hp.v = hw(hp.v)
    hp.keys = {k: v * hh for k, v in hp.keys.items()}
    if "freckles" in extras:
        fr = np.zeros(len(hp.v))
        for _ in range(34):
            q = hw(head.at(rng.normal(0, .15), .315 + rng.normal(0, .035)))
            fr = np.maximum(fr, gauss(np.linalg.norm(hp.v - q, axis=1) / (.0075 * hh * rng.uniform(.7, 1.2))))
        hp.tint[:, 2] = np.maximum(hp.tint[:, 2], fr * .38)
    whole = Part.join([hp, nk])
    brows = "#" + "".join(f"{int(round(255 * x)):02x}" for x in np.array(rgba(hair_color, linear=False)[:3]) * (.62 if sum(rgba(hair_color)[:3]) > .9 else .75))
    face_o = build_mesh(f"{name} face", whole, [m_skin, m_mouth, m_hair, m_lash, m_teeth, m_tongue, m_accent,
                                                ensure(f"{name} frames", {"color": "#2a1c14", "roughness": .3}), ensure(f"{name} brows", {"color": brows, "roughness": .6})])
    zz = whole.v[:, 2]
    isneck = np.arange(len(whole.v)) >= len(hp.v)
    k = np.where(isneck, smooth(.93 * L, cz + .12 * hh, zz), 1.0)
    low = np.where(isneck, 1 - smooth(.87 * L, .93 * L, zz), 0.0)
    add(face_o, {"head": k, "neck": (1 - k) * (1 - low), "chest": (1 - k) * low})
    if whiskers:
        o = beard_object(name, head, rng, whiskers, beard_length, hair_color, hh, hw, face_o)
        add(o, {"head": np.ones(len(o.data.vertices))})
    for t_ in tails:
        t_.v = hw(t_.v)
        o = build_mesh(f"{name} {t_.group}", t_, [m_hair] * 3)
        add(o, {t_.group: np.ones(len(t_.v))})
    # eyes ride their own bones, so look_at can aim them
    m_eye = eye_material(f"{name} iris", eyes)
    for s, sg in (("L", 1), ("R", -1)):
        p = eyeball(head.p["eye_size"] * hh)
        p.v += hw(head.eye_center(sg))
        o = build_mesh(f"{name} eye.{s}", p, [m_eye])
        add(o, {f"eye.{s}": np.ones(len(p.v))})

    if "earrings" in extras:  # a lilac flower with a gold edge and a hanging pearl
        gold = ensure(f"{name} gold", {"color": "#d9a94a", "roughness": .22, "metallic": 1})
        petal = ensure(f"{name} enamel", {"color": "#b9a3e0", "roughness": .12, "coat": 1})
        pearl = ensure(f"{name} pearl", {"color": "#f6f1ea", "roughness": .16, "coat": .8})
        ps = []
        for sg in (1, -1):
            e_ = head.ear(sg).v
            low = e_[e_[:, 2] < e_[:, 2].min() + .022]
            at_ = np.array([sg * (np.abs(low[:, 0]).max() + .004), low[:, 1].min() + .008, low[:, 2].mean() + .004])
            face_ = fg.unit(np.array([sg * 1.0, -.55, 0]))
            side_v = np.array([-face_[1], face_[0], 0])
            turn_ = np.stack([side_v, face_, [0, 0, 1.0]])
            for a_ in np.arange(5) / 5 * math.tau + math.pi / 2:
                for size_, off_z, mat_ in ((1.0, 0, 0), (.80, .0028, 1)):
                    b_ = ball((0, 0, 0), np.array([.0105, .0030, .0150]) * size_, 16, 10, mat=mat_)
                    c_, s_ = math.cos(a_ - math.pi / 2), math.sin(a_ - math.pi / 2)
                    b_.v = b_.v @ np.array([[c_, 0, s_], [0, 1, 0], [-s_, 0, c_]]) + [math.cos(a_) * .0155, off_z, math.sin(a_) * .0155]
                    b_.v = b_.v @ turn_ + at_
                    ps.append(b_)
            ps.append(ball(at_ + face_ * .004, (.0050,) * 3, 12, 8, mat=0))
            ps.append(ball(at_ + face_ * .003 - (0, 0, .051), (.0205,) * 3, 24, 16, mat=2))
            ps.append(ball(at_ + face_ * .002 - (0, 0, .029), (.0036,) * 3, 8, 6, mat=0))
        bits = Part.join(ps)
        bits.v = hw(bits.v)
        add(build_mesh(f"{name} earrings", bits, [gold, petal, pearl]), {"head": np.ones(len(bits.v))})

    # hands and arms
    sleeve_long = outfit != "dress"
    for s, sg in (("L", 1), ("R", -1)):
        ps = [tube([j["shoulder"], (j["shoulder"] + j["elbow"]) / 2, j["elbow"], j["elbow"] * .6 + j["wrist"] * .4, j["wrist"], j["wrist"] + d * u * .12],
                   np.array([.024, .025, .021, .021, .0165, .017] if sleeve_long else [.029, .030, .024, .0245, .0165, .017]) * L * limb, flat=[1, 1, 1, 1, .86, .72], n=22, up=n)]
        w = j["wrist"]
        for fn in FINGERS:
            pts, rr = fl[fn]
            ps.append(tube(pts, np.array(rr) * (1 + .5 * (limb - 1)), n=14, up=n))
            if fn != "thumb":  # metacarpals make the palm
                ps.append(tube([w + d * u * .06 + (pts[0] - w) * .12, w + (pts[0] - w) * .55 + n * u * .01, pts[0]],
                               np.array([.085, .082, .060]) * u, flat=.85, n=14, up=n))
        ps.append(tube([w + d * u * .14 + t * u * .06 + n * u * .02, w + d * u * .30 + t * u * .15 + n * u * .03], np.array([.085, .078]) * u, n=14, up=n))
        ps.append(tube([w + d * u * .15 - t * u * .10 + n * u * .02, w + d * u * .36 - t * u * .14 + n * u * .015], np.array([.070, .060]) * u, flat=.8, n=14, up=n))
        if sg < 0:
            for p in ps:
                p.v = mirror(p.v)
                p.f = [f[::-1] for f in p.f]
        o, v = fuse(f"{name} arm.{s}", ps, [m_skin], u / 58, steps=5)
        segs = {f"upper_arm.{s}": (*seg[f"upper_arm.{s}"], .03 * L), f"forearm.{s}": (*seg[f"forearm.{s}"], .024 * L),
                f"hand.{s}": (*seg[f"hand.{s}"], .20 * u)}
        for fn in FINGERS:
            for i in (1, 2, 3):
                segs[f"{fn}.{i}.{s}"] = (*seg[f"{fn}.{i}.{s}"], fl[fn][1][i - 1] * 1.15)
        W = near(v, segs, 9)
        along = (v * (sg, 1, 1) - w) @ d / u  # fingers never pull on the wrist or each other's knuckle rows
        for kn in W:
            if kn.split(".")[0] in FINGERS[1:]:
                W[kn] = W[kn] * smooth(.40, .54, along)
            elif kn.startswith("thumb"):
                W[kn] = W[kn] * smooth(.06, .20, along)
            elif kn.startswith(("upper", "fore")):
                W[kn] = W[kn] * (1 - smooth(-.10, .14, along)) + 1e-9
        # knuckle and fingertip colour
        blushv = np.zeros(len(v))
        for fn in FINGERS:
            tip = fl[fn][0][3] * (sg, 1, 1)
            blushv = np.maximum(blushv, .5 * gauss(np.linalg.norm(v - tip, axis=1) / (.10 * u)))
        o.data.color_attributes["tint"].data.foreach_set("color", np.stack([blushv, blushv * 0, blushv * 0, np.ones(len(v))], -1).ravel())
        add(o, W)
        if sleeve_long:  # nothing under the sleeve that could poke through it
            import bmesh

            bm = bmesh.new()
            bm.from_mesh(o.data)
            deep = (v * (sg, 1, 1) - j["wrist"]) @ d < -.040 * L
            bm.verts.ensure_lookup_table()
            bmesh.ops.delete(bm, geom=[bm.verts[i] for i in np.nonzero(deep)[0]], context="VERTS")
            bm.to_mesh(o.data)
            bm.free()

    # legs
    lt = {"dress": m_bottom if (colors or {}).get("bottom") else m_skin}.get(outfit, m_bottom)
    trousers = outfit != "dress"
    puff = 1.22 if trousers else .92
    wide = trousers and "wide" in extras
    barrel, loafers = trousers and ("barrel" in extras or wide), "loafers" in extras
    bow = [0, .011, .018, .021, .023] if wide else [0, .014, .018, .010, 0]  # how far the legs stand out, hip to ankle
    ps = []
    for sg in (1, -1):
        pts = [j["hip"] + (0, .004 * L, .02 * L), (j["hip"] + j["knee"]) / 2, j["knee"], j["knee"] * .62 + j["ankle"] * .38 + (0, .010 * L, 0),
               j["ankle"] + (0, .002 * L, .012 * L if trousers else 0)]
        rr = np.array([.052 if trousers else .056, .046, .034, .034, .0235]) * L * limb * puff
        if trousers:
            rr[3:] = np.maximum(rr[3:], .033 * L * limb)
        if barrel:  # full from hip to knee and bowed outwards, narrow and short at the ankle
            rr = np.array([.052, .061, .062, .063, .065] if wide else [.052, .061, .060, .051, .038]) * L * limb
            pts = np.asarray(pts, float) + np.array([[b_, .004 * (i == 3), .010 * (i == 4)] for i, b_ in enumerate(bow)]) * L
            q_, k_ = np.linspace(0, 4, 41), np.hanning(11) / np.hanning(11).sum()  # one long curve, no corner at the knee
            ease_ = lambda c, q_=q_, k_=k_: np.convolve(np.pad(np.interp(q_, range(5), c), 5, mode="reflect", reflect_type="odd"), k_, "valid")  # noqa: E731
            pts, rr = np.stack([ease_(pts[:, i]) for i in range(3)], -1), ease_(rr)
        p = tube(np.asarray(pts) * (sg, 1, 1), rr, n=26)
        ps.append(p)
    pelvis = ball((0, .006 * L, .555 * L), np.array([a["hip"] * 1.62 * (.6 + .4 * g), .058 * g, .060]) * L)
    ps.append(pelvis)

    def folds(v):
        """Cloth creases behind the knees and at the ankles."""
        if not trousers:
            return v
        cx = np.sign(v[:, 0]) * j["hip"][0]
        o_ = np.stack([v[:, 0] - cx, v[:, 1], np.zeros(len(v))], -1)
        z = v[:, 2] / L
        turn = np.arctan2(o_[:, 1], o_[:, 0])
        if barrel:
            o_[:, 0] -= np.sign(v[:, 0]) * np.interp(z, [.05, .14, .27, .40, .52], [.023, .021, .018, .011, 0] if wide else [0, .008, .018, .014, 0]) * L
            turn = np.arctan2(o_[:, 1], o_[:, 0])
            pressed = .0050 * gauss((turn + math.pi / 2) / .16) * smooth(.07, .11, z) * smooth(.54, .48, z)
            soft = np.sin(z * 95 + 2 * np.sin(turn * 2)) * (.0022 * gauss((z - .12) / .025) + .0014 * gauss((z - .27) / .03))
            v = v + fg.unit(o_) * ((pressed + soft) * L)[:, None]
            v[:, :2] *= (1 - .10 * smooth(.485, .515, z))[:, None]  # slimmer where the jacket covers it
            v[:, 2] = np.maximum(v[:, 2], (.056 if wide else .066) * L)  # a cut hem
            return v
        wv = np.sin(z * 130 + 2.2 * np.sin(turn + 1) + 1.7 * np.sin(turn * 2 + z * 40)) * (.0032 * gauss((z - .095) / .035) + .0016 * gauss((z - .295) / .03))
        return v + fg.unit(o_) * (wv * L)[:, None] * smooth(.52, .45, z)[:, None]

    o, v = fuse(f"{name} legs", ps, [lt], L / 190, steps=6, shape=folds)
    cx_ = np.sign(v[:, 0]) * j["hip"][0]
    if "bottom" in fabrics:
        tailor.lay(o, v, [(np.ones(len(v), bool), lambda v: (np.arctan2(v[:, 1], (v[:, 0] - cx_) * np.sign(v[:, 0])), v[:, 2], np.hypot(v[:, 0] - cx_, v[:, 1])))])
    segs = {f"{b}.{s}": (*seg[f"{b}.{s}"], r * L) for s in "LR" for b, r in (("thigh", .055), ("shin", .038))}
    W = near(v, segs, 7)
    for s, sg in (("L", 1), ("R", -1)):
        for b in ("thigh", "shin"):
            W[f"{b}.{s}"] = W[f"{b}.{s}"] * smooth(-.012 * L, .012 * L, v[:, 0] * sg)
    tot = sum(W.values())
    W = {kn: x / tot for kn, x in W.items()}
    up = smooth(.485 * L, .565 * L, v[:, 2])
    W = {kn: x * (1 - up) for kn, x in W.items()} | {"hips": up}
    add(o, W, 8)

    # shoes
    for s, sg in (("L", 1), ("R", -1)):
        an, bl, to = j["ankle"], j["ball"], j["toe"]
        heel = np.array([an[0], an[1] + .030 * L, .024 * L])
        fat = 1 + .4 * (limb - 1)
        ps = [tube([heel, [an[0], -.02 * L, .030 * L], bl + (0, 0, .010 * L), to + (0, .008 * L, .008 * L)], np.array([.0275, .0285, .0335, .0285]) * L * fat, flat=[1, 1, .78, .74], n=24, up=(0, 0, 1)),
              tube([[an[0], an[1] + .008 * L, .035 * L], an + (0, .002 * L, .030 * L)], np.array([.031, .032]) * L * fat, n=24),
              tube([heel * (1, 1, 0) + (0, .003 * L, .010 * L), [an[0], -.03 * L, .010 * L], bl * (1, 1, 0) + (0, 0, .010 * L), to * (1, 1, 0) + (0, .004 * L, .010 * L)], np.array([.029, .029, .036, .031]) * L * fat, flat=.34, n=24, up=(0, 0, 1))]
        if loafers:  # cut low, so no shaft round the ankle
            ps[1] = tube([[an[0], an[1] + .008 * L, .030 * L], [an[0], an[1] + .002 * L, .044 * L]], np.array([.029, .027]) * L * fat, n=24)
        if sg < 0:
            for p in ps:
                p.v = mirror(p.v)
                p.f = [f[::-1] for f in p.f]
        o, v = fuse(f"{name} shoe.{s}", ps, [m_shoes], L / 260, steps=5,
                    shape=lambda v: np.stack([v[:, 0], v[:, 1], np.maximum(v[:, 2], .001 * L)], -1))
        kb = smooth(bl[1] + .016 * L, bl[1] - .012 * L, v[:, 1])
        ka = smooth(.066 * L, .098 * L, v[:, 2])
        add(o, {f"toe.{s}": kb * (1 - ka), f"foot.{s}": (1 - kb) * (1 - ka), f"shin.{s}": ka})
        if loafers:
            from mathutils.bvhtree import BVHTree

            skin_shape = BVHTree.FromPolygons([tuple(q) for q in v], [tuple(q.vertices) for q in o.data.polygons])

            def on(x, y, up=.0012, sg=sg, skin_shape=skin_shape):
                """A point on top of the shoe."""
                hit = skin_shape.ray_cast((x * sg * L, y * L, .3 * L), (0, 0, -1))[0]
                return np.array([x * sg * L, y * L, (hit.z if hit else .02 * L) + up * L])

            ax, ay, by, ty = an[0] / L, an[1] / L, bl[1] / L, to[1] / L
            wide = .024 * fat
            u_ = np.linspace(-1, 1, 25)
            seam = tube(np.stack([on(ax + wide * .80 * q, by * .86 + ty * .14 + (ay * .45 + by * .55 - by * .86 - ty * .14) * abs(q) ** 3) for q in u_]), .0016 * L, n=8)
            q_ = np.linspace(-1, 1, 15)
            cy = ay * .42 + by * .58
            strap = grid(np.stack([np.stack([on(ax + wide * 1.02 * q, cy + e, h_) for q in q_]) for e, h_ in ((-.0085, .0002), (-.0075, .0030), (.0075, .0030), (.0085, .0002))]))
            rim_a = np.linspace(0, math.tau, 40)
            rim = tube(np.stack([np.cos(rim_a) * .0262 * fat * sg + ax * sg, ay + .001 + np.sin(rim_a) * .0275 * fat, .050 - .006 * np.sin(rim_a)], -1) * L, .0030 * L, n=8, caps=False)
            low = v[v[:, 2] < .022 * L, :2]  # the sole is the shoe's own outline, a touch wider
            mid_ = (low.min(0) + low.max(0)) / 2
            way = np.linspace(0, math.tau, 72, endpoint=False)
            rays = np.stack([np.cos(way), np.sin(way)], -1)
            reach = ((low - mid_) @ rays.T).max(0)  # support function -> convex outline
            slope = (np.roll(reach, -1) - np.roll(reach, 1)) / (way[1] * 2)
            line = mid_ + rays * reach[:, None] + np.stack([-rays[:, 1], rays[:, 0]], -1) * slope[:, None]
            sole = [np.concatenate([mid_ + (line - mid_) * g_, np.full((72, 1), z_s * L)], 1) for z_s, g_ in ((.0002, 1.0), (.0010, 1.03), (.0075, 1.035), (.0088, .99))]
            sole = grid(np.stack(sole), closed=True, caps=True, mat=1)
            heel_ = ball((ax * sg * L, (ay + .028) * L, .006 * L), np.array([.027 * fat, .026, .010]) * L, 24, 8, mat=1)
            heel_.v[:, 2] = np.clip(heel_.v[:, 2], .0002 * L, .011 * L)
            bits = Part.join([seam, strap, rim, sole, heel_])
            od = build_mesh(f"{name} loafer.{s}", bits, [m_shoes, ensure(f"{name} soles", {"color": "#120c09", "roughness": .55})])
            kb = smooth(bl[1] + .016 * L, bl[1] - .012 * L, bits.v[:, 1])
            add(od, {f"toe.{s}": kb, f"foot.{s}": 1 - kb})
            shank = tube([(ax * sg * L, (ay + .001) * L, .030 * L), (ax * sg * L, (ay + .001) * L, .060 * L), (ax * sg * L, (ay + .002) * L, .125 * L)], np.array([.0215, .0195, .0230]) * L * limb, n=22)
            ok_ = build_mesh(f"{name} ankle.{s}", shank, [m_skin])
            ka = smooth(.050 * L, .085 * L, shank.v[:, 2])
            add(ok_, {f"foot.{s}": 1 - ka, f"shin.{s}": ka})

    # torso garment with sleeves
    slack = {"dress": 1.0, "shirt": 1.06, "sweater": 1.16, "cardigan": 1.15, "coat": 1.14, "jacket": 1.13, "puffer": 1.20}[outfit]
    hemz = {"dress": .60, "shirt": .505, "sweater": .515, "cardigan": .520, "coat": .56, "jacket": .500, "puffer": .505}[outfit]
    sw = a["shoulder"]
    prof = [(hemz, a["hip"] * 1.55 * g, .062 * g), (.60, .080 * g, .057 * g), (.665, .076 * g, .055 * g), (.74, .084 * g, .060 * g), (.81, .090 * (.5 + .5 * g), .059 * g),
            (.865, sw * .86, .050), (.905, sw * .52, .040), (.928, .040, .034)]
    if age == "child" or build == "round":
        prof[1] = (.60, .084 * g, .064 * g)
        prof[2] = (.665, .084 * g, .066 * g)
    if outfit == "dress":
        prof[0] = (.585, prof[1][1], prof[1][2])
    if outfit == "shirt" or knitted or opened:  # clear the trousers
        w_ = (a["hip"] + .056 * limb * 1.22 + .008) / slack
        prof[0] = (hemz, w_, .078 * max(g, limb) / slack)
        prof.append((.565, w_ * .98, .075 * max(g, limb) / slack))
        easy = outfit != "shirt"  # knitwear and jackets fall straighter at the waist
        prof[1] = (.612, max(prof[1][1], w_ * (.88 if easy else .80)), max(prof[1][2], .066))
        if easy:
            prof[2] = (.665, max(prof[2][1], w_ * .76), max(prof[2][2], .060))
    prof = sorted(prof)
    pz = np.array([p[0] for p in prof])
    ts = np.linspace(pz[0], pz[-1], 26)
    wx, wy = (np.interp(ts, pz, [p[i] for p in prof]) * slack for i in (1, 2))
    th = np.linspace(0, math.tau, 40, endpoint=False)
    ring = np.stack([np.stack([np.sign(np.cos(th)) * abs(np.cos(th)) ** .9 * x, np.sin(th) * y * np.where(np.sin(th) < 0, 1.05, .95) + .006, np.full(40, z)], -1)
                     for x, y, z in zip(wx, wy, ts)]) * L
    ps = [grid(ring, closed=True, caps=True)]
    cuff = .90 if sleeve_long else .34
    for sg in (1, -1):
        sp = j["shoulder"]
        e0 = sp + (j["elbow"] - sp) * (cuff / .5 if cuff < .5 else 1)
        if sleeve_long:
            pts = [sp * (.72, 1, 1) + (0, 0, -.004 * L), sp, (sp + j["elbow"]) / 2, j["elbow"], j["elbow"] * .5 + j["wrist"] * .5, j["elbow"] * .06 + j["wrist"] * .94]
            rr = np.array([.032, .035, .034, .030, .027, .0235]) * L * (limb * .6 + .4 * slack) * (1.10 if slack > 1.1 else 1)
        else:
            pts = [sp * (.72, 1, 1), sp + (0, 0, .001 * L), sp * .5 + e0 * .5, e0]
            rr = np.array([.030, .037, .043, .0335]) * L * limb
        p = tube(np.asarray(pts), rr, n=24, up=n)
        if sg < 0:
            p.v = mirror(p.v)
            p.f = [f[::-1] for f in p.f]
        ps.append(p)

    QUILT = .052

    def creases(v):
        z, x = v[:, 2] / L, v[:, 0] / L
        w1 = np.sin(z * 150 + 5 * np.sin(x * 40) + 14 * v[:, 1] / L) * .0022 * gauss((z - .63) / .05) * (outfit != "dress")
        ax = np.stack([abs(v[:, 0]), v[:, 1], v[:, 2]], -1)
        al = (ax - j["shoulder"]) @ d / L
        off = np.linalg.norm(ax - (j["shoulder"] + d * (al * L)[:, None]), axis=1) / L
        on = smooth(.075, .05, off) * smooth(.02, .05, al)
        w2 = np.sin(al * 125 + 2.4 * np.sin(v[:, 1] / L * 55 + 1) + 1.5 * np.sin(v[:, 1] / L * 90 + al * 60)) * (.0026 * gauss((al - .185) / .035) + .0026 * gauss((al - .315) / .028)) * on
        c = np.where((on > .3)[:, None], ax - (j["shoulder"] + d * (al * L)[:, None]), ax * (1, 1, 0)) * np.stack([np.sign(v[:, 0]), np.ones(len(v)), np.ones(len(v))], -1)
        v = v + fg.unit(c) * ((w1 + w2) * L)[:, None]
        if outfit == "puffer":  # rows of padding, sewn down between
            puffed = np.abs(np.sin(np.pi * np.where(on > .5, al + .02, z - .505) / QUILT)) ** .55 - .55
            shell = np.where(on > .5, 1, (1 - smooth(gap(z) + .020, gap(z) + .006, abs(v[:, 0]) / L) * (v[:, 1] < 0)) * smooth(.90, .87, z)) * smooth(.95, .90, z)
            v = v + fg.unit(c) * (puffed * shell * .0085 * L)[:, None]
        if opened:  # the T-shirt lies a finger's width under the open front
            v[:, 1] += .010 * L * open_front(v, .010) * smooth(.905, .87, v[:, 2] / L)
        return v

    def gap(z):
        """Half the width of the jacket's opening, at a height."""
        if outfit == "cardigan":  # a V that starts above the top button
            return np.interp(z, [.800, .812, .925, .935], [-.012, 0, .044, .046])
        if outfit == "puffer":
            return np.interp(z, [.50, .60, .68, .74, .84, .905, .935], [.052, .042, .036, .036, .044, .050, .050])
        return np.interp(z, [.50, .60, .68, .74, .84, .905, .935], [.040, .024, .018, .020, .034, .040, .040])

    def open_front(v, edge=.0001):
        z = v[:, 2] / L
        return smooth(gap(z) + edge, gap(z) - edge, abs(v[:, 0]) / L) * (v[:, 1] < 0) * (z < .945)

    m_tee = tailor.cloth(f"{name} T-shirt", cols["inner"], "rib_knit" if knitted else "jersey") if opened or outfit == "cardigan" else None
    o, v = fuse(f"{name} top", ps, [m_top], L / 210, steps=7, shape=creases)
    if m_tee:  # one skin, two cloths: the edge between them is drawn by the material, sharp at any distance
        inside = np.where((v[:, 1] < 0) & (v[:, 2] < .945 * L), gap(v[:, 2] / L) * L - abs(v[:, 0]), -.1)
        o.data.attributes.new("open_front", "FLOAT", "POINT").data.foreach_set("value", inside)
        tailor.two_cloths(m_top, cols["inner"], "rib_knit" if knitted else "jersey")
    ax_ = np.stack([abs(v[:, 0]), v[:, 1], v[:, 2]], -1) - j["shoulder"]
    al_ = ax_ @ d
    off_ = ax_ - al_[:, None] * d
    side_ = fg.unit(np.cross(d, n))
    is_sleeve = (al_ > .012 * L) & (np.linalg.norm(off_, axis=1) < .075 * L)
    on_top = ~is_sleeve & (v[:, 2] > .872 * L) & (abs(v[:, 0]) > .042 * L)
    reach_ = float(al_.max())
    if outfit == "puffer":  # the seams are where the padding is sewn down
        gap_ = np.where(is_sleeve, al_ / L + .02, v[:, 2] / L - .505) / QUILT
        quilted = (gap_ - np.round(gap_)) * QUILT * L
    sew = lambda d_: quilted if outfit == "puffer" else d_  # noqa: E731
    tailor.lay(o, v, [(is_sleeve, lambda v: (np.arctan2(off_ @ n, off_ @ side_), al_, np.linalg.norm(off_, axis=1), sew(np.sin(np.arctan2(off_ @ n, off_ @ side_)) * np.linalg.norm(off_, axis=1)))),
                      (on_top, lambda v: (v[:, 0] * math.tau / .1, v[:, 1], np.full(len(v), .1 / math.tau), sew(v[:, 1] - .006 * L)) if knitted else (v[:, 1] * math.tau / .1, -abs(v[:, 0]), np.full(len(v), .1 / math.tau), sew(v[:, 1] - .006 * L))),
                      (~is_sleeve & ~on_top, lambda v: (np.arctan2(v[:, 1] - .006 * L, v[:, 0]), v[:, 2], np.hypot(v[:, 0], v[:, 1]), sew(v[:, 1] - .006 * L)))],
               {"band": np.where(is_sleeve, al_ - reach_ + .034 * L, (hemz + .036) * L - v[:, 2])})
    segs = {"spine": ((0, 0, j["waist"]), (0, 0, j["chest"]), .075 * L), "chest": ((0, 0, j["chest"]), (0, 0, j["neck"]), .085 * L), "hips": ((0, 0, .5 * L), (0, 0, j["waist"]), .075 * L)}
    for s in "LR":
        segs[f"upper_arm.{s}"] = (*seg[f"upper_arm.{s}"], .040 * L)
        segs[f"forearm.{s}"] = (*seg[f"forearm.{s}"], .034 * L)
    W = near(v, segs, 6)
    for s, sg in (("L", 1), ("R", -1)):  # shoulder blend follows the sleeve axis
        al = (v * (sg, 1, 1) - j["shoulder"]) @ d / L
        ax = np.linalg.norm(v * (sg, 1, 1) - j["shoulder"] - d * (al * L)[:, None], axis=1) / L
        out = smooth(-.030, .030, al) * smooth(.075, .055, ax) * (v[:, 0] * sg > sw * L * .55)
        W[f"upper_arm.{s}"] = W[f"upper_arm.{s}"] * out
        W[f"forearm.{s}"] = W[f"forearm.{s}"] * out
        for b in ("spine", "chest", "hips"):
            W[b] = W[b] * (1 - smooth(.015, .060, al) * (out > .5))
    add(o, W, 14)
    body_cloth = o, v

    # skirt, coat tails, collar and trims: open cloth lofts
    trims = []

    def loft(rows, mat=0, thick=.004):
        """Cloth shell with an inner side."""
        rows = np.asarray(rows)
        c = rows.mean(1, keepdims=True) * (1, 1, 0)
        out = fg.unit((rows - c) * (1, 1, 0))
        inner = rows - out * thick * L
        return grid(np.concatenate([rows, inner[::-1]]), closed=True, mat=mat)

    if outfit in ("dress", "coat"):
        nn = 120
        th = np.linspace(0, math.tau, nn, endpoint=False)
        z0, z1 = (.632, .245 if age != "child" else .27) if outfit == "dress" else (.60, .33)
        flare = 1.0 if outfit == "dress" else .42
        base = np.array([np.interp(z0, pz, [p[i] for p in prof]) for i in (1, 2)]) * slack * 1.03
        rows = []
        for q in np.linspace(0, 1, 34):
            grow = flare * (.105 * q ** .75 + .045 * q ** 2)
            pl = (.010 if outfit == "dress" else .004) * smooth(0, .5, q) * (1 + q)
            rad = 1 + 0 * th
            wob = pl * np.sin(13 * th + .6 * np.sin(3 * th)) + .4 * pl * np.sin(7 * th + 1.3)
            x, y = np.cos(th) * (base[0] + grow + wob), np.sin(th) * (base[1] + grow + wob) + .006
            rows.append(np.stack([x, y, (z0 - (z0 - z1) * q) * rad + .004 * np.sin(5 * th + .5) * q], -1) * L)
        trims.append(loft(rows, 0))
        if outfit == "dress":  # contrast hem band
            band = np.asarray(rows)[-5:].copy()
            cc = fg.unit(band * (1, 1, 0))
            trims.append(loft(band + cc * .0025 * L, 1, .003))
    if "belt" in extras or outfit in ("dress",):
        z = .622 if outfit == "dress" else .60
        th = np.linspace(0, math.tau, 48, endpoint=False)
        b = [np.interp(z, pz, [p[i] for p in prof]) * slack * 1.07 for i in (1, 2)]
        prof_ = [(-.013, .0), (-.011, .004), (.011, .004), (.013, .0)]
        trims.append(loft([np.stack([np.cos(th) * (b[0] + e), np.sin(th) * (b[1] + e) + .006, np.full(48, z - q)], -1) * L for q, e in prof_], 1))
    if outfit == "jacket" or outfit in ("shirt", "coat", "dress") and not extras & {"scarf", "plaid_scarf"}:  # collar
        part = .78 if outfit == "jacket" else .20
        th = np.linspace(-math.pi / 2 + part, math.pi * 1.5 - part, 40)
        rin, big = nr / L * (1.34 if outfit == "jacket" else 1.16), {"coat": 1.5, "jacket": .72}.get(outfit, 1.0)
        rows = []
        for q, (e, dz) in enumerate([(0, .0), (.002, .013), (.009, .018), (.026 * big, .004), (.036 * big, -.010 * big), (.034 * big, -.012 * big), (.022, .000)]):
            tip = 1 + .25 * (q in (3, 4, 5)) * gauss((abs(th - math.pi / 2) - math.pi + .2) / .5)
            rows.append(np.stack([np.cos(th) * (rin + e * tip) * 1.04, np.sin(th) * (rin + e * tip) + .008, .926 + dz * np.ones(40) - .010 * (np.sin(th) < 0) * -np.sin(th)], -1) * L)
        trims.append(grid(np.asarray(rows), mat=1 if outfit == "dress" else 0))
    if opened or outfit == "cardigan":
        front = lambda x, z: -np.interp(z, ts, wy) * 1.05 * np.sqrt(np.clip(1 - (x / np.interp(z, ts, wx)) ** 2, .05, 1)) + .006  # noqa: E731
        zz_ = np.linspace(.503, .925, 44)

    def strip(mid, half, z, lift=.0030, wave=0.0):
        """A sewn-on band down the front."""
        rows_ = []
        for q, up_ in ((-1, .0002), (-.92, lift), (0, lift * 1.15), (.92, lift), (1, .0002)):
            x_ = mid + q * half + (wave * abs(np.sin(z * 260)) * (q > .5))
            rows_.append(np.stack([x_, front(x_, z) - up_, z], -1) * L)
        return grid(np.stack(rows_))

    if outfit == "cardigan":
        zd = np.linspace(hemz + .002, .814, 150)
        trims.append(strip(0 * zd, .0125, zd, wave=.0028))
        zv = np.linspace(.806, .922, 60)
        for sg in (1, -1):
            band_ = strip(np.maximum(gap(zv), 0) + .0060, .0070, zv, wave=.0024)
            band_.v[:, 0] *= sg
            trims.append(band_)
        for z in np.linspace(.545, .800, 6):
            trims.append(ball(np.array([0, front(0, z) - .0050, z]) * L, np.array([.0066, .0034, .0066]) * L, 18, 10, mat=2))
        th = np.linspace(0, math.tau, 40)
        rin = nr / L * 1.20
        trims.append(tube(np.stack([np.cos(th) * rin, np.sin(th) * rin + .005, .927 + .005 * np.sin(th)], -1) * L, .0062 * L, n=10, caps=False, mat=3))
        ps_ = []
        for sg in (1, -1):
            w_, d_ = j["wrist"], d
            p = tube([w_ - d_ * .034 * L, w_ - d_ * .012 * L, w_ + d_ * .001 * L, w_ + d_ * .004 * L], np.array([.0262, .0282, .0280, .0225]) * L * (limb * .6 + .4 * slack) * 1.10, n=26, up=n)
            if sg < 0:
                p.v, p.f = mirror(p.v), [f[::-1] for f in p.f]
            ps_.append(p)
        cuffs = Part.join(ps_)
        oc = build_mesh(f"{name} cuffs", cuffs, [m_tee])
        box_uv(oc.data, cuffs.v)
        add(oc, {f"forearm.{s_}": (cuffs.v[:, 0] * k_ > 0) * 1.0 for s_, k_ in (("L", 1), ("R", -1))})
    if outfit == "puffer":
        for sg in (1, -1):
            x = gap(zz_)
            trims.append(tube(np.stack([sg * (x + .001), front(x, zz_) - .003, zz_], -1) * L, np.interp(zz_, [.503, .90, .925], [.0085, .0085, .011]) * L, n=12))
            trims.append(tube(np.stack([sg * (x - .0060), front(x, zz_) - .0060, zz_], -1) * L, .0016 * L, n=6, mat=2))  # the zip
            q = np.linspace(0, 1, 9)
            xp, zp = .066 + .016 * q, .640 - .050 * q  # a slanted pocket
            trims.append(tube(np.stack([sg * xp, front(xp, zp) - .006, zp], -1) * L, .0036 * L, n=8))
        th = np.linspace(-math.pi / 2 + .74, math.pi * 1.5 - .74, 60)
        back = smooth(-.6, .9, np.sin(th))
        rise = smooth(-.76, -.25, np.sin(th))  # the ends run down into the front edges
        rin = nr / L * 1.52
        for grow_, up_, fat_ in ((1.0, .004, .0165), (1.22, -.012, .0205)):  # the hood, lying in folds round the neck
            wob = 1 + .10 * back * np.sin(th * 7 + grow_ * 9)
            trims.append(tube(np.stack([np.cos(th) * rin * grow_ * 1.12, np.sin(th) * rin * grow_ + .012 + .010 * back, .926 + up_ + .010 * back - .022 * (1 - rise)], -1) * L, fat_ * wob * (.12 + .50 * rise + .72 * back) * L, flat=.8, n=20))
        bag = ball((0, .078 * L, .880 * L), np.array([.070, .030, .058]) * L, 40, 26)
        bag.v[:, 1] += .004 * L * np.sin(bag.v[:, 0] / L * 90) * np.sin(bag.v[:, 2] / L * 60)
        trims.append(bag)
    if outfit == "jacket":
        for sg in (1, -1):
            x = gap(zz_)
            trims.append(tube(np.stack([sg * x, front(x, zz_) - .0005, zz_], -1) * L, .0050 * L, n=10))  # the turned edge
            zl = np.linspace(.690, .922, 30)  # the lapel, folded back over the chest
            wl = np.interp(zl, [.690, .74, .80, .862, .868, .884, .890, .922], [.001, .014, .027, .036, .024, .022, .031, .020])
            rows = []
            for q, lift in ((0, .0015), (.04, .0060), (.5, .0075), (.96, .0050), (1, .0010)):
                xq = gap(zl) + wl * q
                rows.append(np.stack([sg * xq, front(xq, zl) - lift, zl], -1) * L)
            trims.append(grid(np.stack(rows)))
            xp = np.linspace(.050, .078, 9)  # a pocket
            rows = [np.stack([sg * xp, front(xp, np.full(9, .612 + e)) - lift, np.full(9, .612 + e) + .003 * (xp - .05) / .03], -1) * L for e, lift in ((-.0055, .0005), (-.0050, .0035), (.0050, .0035), (.0055, .0005))]
            trims.append(grid(np.stack(rows)))
        for z in (.665, .605):
            x = gap(np.array(z)) + .008
            trims.append(ball(np.array([x, front(x, z) - .003, z]) * L, np.array([.0058, .0028, .0058]) * L, 12, 8, mat=2))
        th = np.linspace(0, math.tau, 40)
        rin = nr / L * 1.18
        trims.append(tube(np.stack([np.cos(th) * rin, np.sin(th) * rin + .005, .926 + .006 * np.sin(th)], -1) * L, .0052 * L, n=10, caps=False, mat=3))  # the T-shirt's neck band
    if outfit == "sweater":
        th = np.linspace(0, math.tau, 40)
        rin = nr / L * 1.25
        trims.append(tube(np.stack([np.cos(th) * rin, np.sin(th) * rin + .006, np.full(40, .930) + .004 * np.sin(th)], -1) * L, .0125 * L, n=12, caps=False, mat=0))
    if outfit in ("shirt", "coat"):
        for q in np.linspace(.60, .86, 5):
            y = -np.interp(q, ts, wy) * 1.05 + .004
            trims.append(ball((0, y * L, q * L), np.array([.0062, .0030, .0062]) * L, 12, 8, mat=2))
    if extras & {"scarf", "plaid_scarf"}:
        made.append(scarf(name, arm, L, nr, ts, wy, cols["accent"], rng, plaid="plaid_scarf" in extras))
    if trims:
        tp = Part.join(trims)
        o = build_mesh(f"{name} trims", tp, [m_top, m_accent, ensure(f"{name} buttons", {"color": cols.get("buttons", cols["accent"]), "roughness": .3, "coat": .5}), *([m_tee] if m_tee else [])])
        if "top" in fabrics:
            box_uv(o.data, tp.v)
            o.data.attributes.new("seam", "FLOAT", "POINT").data.foreach_set("value", np.ones(len(tp.v)))
        z, x = tp.v[:, 2] / L, tp.v[:, 0] / L
        down = smooth(.56, .36, z) * .92
        lr = smooth(-.055, .055, x)
        ch = smooth(.70, .78, z)
        nkw = smooth(.925, .950, z) * .5
        sp = smooth(.60, .655, z) * (1 - ch)
        hp_ = 1 - np.maximum(down, 0) - ch - sp
        kneew = smooth(.33, .25, z) * .25 * down
        if opened or outfit == "cardigan":  # edges, lapels and pockets move exactly as the cloth they are sewn to
            from mathutils.kdtree import KDTree

            (cloth, at), kd = body_cloth, KDTree(len(body_cloth[1]))
            for i, q in enumerate(at):
                kd.insert(q, i)
            kd.balance()
            near_ = [kd.find(q)[1] for q in tp.v]
            sewn = {g_.name: np.zeros(len(tp.v)) for g_ in cloth.vertex_groups}
            names_ = {g_.index: g_.name for g_ in cloth.vertex_groups}
            for i, q in enumerate(near_):
                for e in cloth.data.vertices[q].groups:
                    sewn[names_[e.group]][i] = e.weight
            add(o, sewn)
        else:
            add(o, {"hips": np.clip(hp_, 0, 1), "spine": sp, "chest": ch * (1 - nkw), "neck": ch * nkw, "thigh.L": (down - kneew) * lr, "thigh.R": (down - kneew) * (1 - lr),
                    "shin.L": kneew * lr, "shin.R": kneew * (1 - lr)})

    # bring the arms down and make that the rest pose
    update()
    for s, sg in (("L", 1), ("R", -1)):
        pb = arm.pose.bones[f"upper_arm.{s}"]
        h = pb.head.copy()
        turn = Matrix.Translation(h) @ Matrix.Rotation(sg * (ARM - math.radians(11)), 4, "Y") @ Matrix.Translation(-h)
        pb.matrix = turn @ pb.matrix
        update()
    for o in made:
        if not any(g_.name.startswith(("upper_arm", "forearm", "hand")) for g_ in o.vertex_groups):
            continue
        select_only(o)
        bpy.ops.object.modifier_apply(modifier="Armature")
        m = o.modifiers.new("Armature", "ARMATURE")
        m.object, m.use_deform_preserve_volume = arm, True
    select_only(arm)
    bpy.ops.object.mode_set(mode="POSE")
    bpy.ops.pose.armature_apply(selected=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    for pb in arm.pose.bones:
        pb.rotation_mode = "XYZ"
    if grown.strands:  # the hairs themselves, riding on their bones
        m_fine = strand_material(f"{name} hair strands", hair_color)
        for g_ in sorted({s.group for s in grown.strands}):
            of = [s for s in grown.strands if s.group == g_]
            k = max(s.pts.shape[1] for s in of)
            pts = np.concatenate([groom.resample(s.pts, k) for s in of])
            o = strand_object(f"{name} strands{' ' + g_ if g_ else ''}", hw(pts), m_fine, .0034 * hh, np.concatenate([s.width for s in of]), np.concatenate([s.tone for s in of]))
            o.parent, o.parent_type, o.parent_bone = arm, "BONE", g_ or "head"
            update()
            o.matrix_world = arm.matrix_world.copy()
            made.append(o)
        bpy.context.scene.render.hair_type = "STRIP"
    arm["kf_character"] = 1
    arm["kf_face"] = face_o.name
    arm["kf_height"] = H
    arm.location = vec3(location)
    arm.rotation_euler.z = math.radians(rotation)
    bpy.context.scene.frame_current = old_active
    update()
    return {"character": name, "height": H, "objects": [o.name for o in made], "bones": len(arm.data.bones),
            "face_controls": [k for k in face_o.data.shape_keys.key_blocks.keys()[1:] if k[0] != "_"], "head_center": [round(float(x), 3) for x in hw((0, 0, .5))],
            "next": "face_set, look_at, speak, walk_to, gesture, perform"}


# ---- the face

EXPRESSIONS = {
    "neutral": {},
    "happy": {"smile": .85, "squint": .30, "brow_up": .25},
    "joy": {"smile": 1.0, "jaw_open": .42, "squint": .45, "brow_up": .55, "upper_up": .25},
    "sad": {"frown": .75, "brow_sad": 1.0, "squint": .25},
    "angry": {"brow_angry": 1.1, "squint": .45, "frown": .40, "upper_up": .15, "press": .3},
    "surprised": {"brow_up": 1.1, "eyes_wide": 1.0, "jaw_open": .42, "round": .30},
    "afraid": {"brow_sad": .9, "brow_up": .6, "eyes_wide": .85, "wide": .45, "jaw_open": .15},
    "disgusted": {"upper_up": .9, "squint": .55, "brow_angry": .55, "frown": .35},
    "thinking": {"brow_up.L": .75, "brow_angry": .25, "squint.R": .35, "press": .25, "smile.R": .20},
    "tender": {"smile": .45, "brow_sad": .45, "squint": .22},
    "determined": {"brow_angry": .65, "press": .55, "squint": .25},
    "wonder": {"brow_up": .8, "eyes_wide": .65, "jaw_open": .20, "smile": .35},
    "mischief": {"smile.L": 1.0, "smile.R": .30, "brow_up.L": .8, "brow_angry": .35, "squint": .3},
    "sleepy": {"blink": .55, "brow_up": .25},
}
MOUTHS = {"smile", "frown", "jaw_open", "wide", "round", "press", "f_lip", "upper_up", "puff", "part", "tongue_up"}


def face_rig(name: str):
    a = obj(name, "ARMATURE")
    if "kf_face" not in a:
        raise ToolError(f"'{name}' has no face. Create it with character_stylized")
    return a


def face_keys(arm) -> dict:
    return {k.name: k for k in obj(arm["kf_face"]).data.shape_keys.key_blocks[1:] if not k.name.startswith("_")}


def spread(values: dict, blocks: dict) -> dict:
    """'smile' drives smile.L and smile.R."""
    out = {}
    for k, v in values.items():
        hits = [k] if k in blocks else [f"{k}.L", f"{k}.R"]
        if hits[0] not in blocks:
            raise ToolError(f"No facial control '{k}'. Available: {', '.join(sorted({b.split('.')[0] for b in blocks}))} (add .L or .R for one side)")
        for h in hits:
            out[h] = max(out.get(h, 0), float(v)) if k != h else float(v)
    return out


@tool("character")
def face_set(character: str, expression: str | None = None, values: dict | None = None, strength: float = 1,
             frame: int | None = None, blend: int = 6) -> dict:
    """Set a facial expression, optionally keyframed so it eases in over `blend` frames before `frame`.

    expression: neutral, happy, joy, sad, angry, surprised, afraid, disgusted, thinking, tender, determined, wonder, mischief, sleepy
    values: individual controls 0-1, e.g. {"smile.L":0.6,"brow_up":0.4,"blink":1}
    """
    arm = face_rig(character)
    blocks = face_keys(arm)
    if expression and expression not in EXPRESSIONS:
        raise ToolError(f"No expression '{expression}'. Available: {', '.join(EXPRESSIONS)}")
    want = dict.fromkeys(blocks, 0.0) if expression else {}
    want |= spread({k: v * strength for k, v in EXPRESSIONS.get(expression or "neutral", {}).items()}, blocks)
    want |= spread(values or {}, blocks)
    s = bpy.context.scene
    now = s.frame_current
    if frame is not None:
        s.frame_set(frame - blend)
        before = {k: blocks[k].value for k in want}
        for k, v in before.items():
            blocks[k].value = v
            key(blocks[k], "value", frame - blend)
    for k, v in want.items():
        blocks[k].value = v
        if frame is not None:
            key(blocks[k], "value", frame)
    if frame is not None:
        s.frame_set(now)
    update()
    return {"character": character, "set": {k: round(v, 2) for k, v in want.items() if v}, "frame": frame}
