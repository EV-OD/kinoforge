"""Clothes as they are made: woven and knitted fabric laid round each part of the body, with ribbed bands, seams, stitching and creases."""

import math

import bpy
import numpy as np

from ..core.util import color as rgba
from .materials import ensure, principled
from .surfaces import texture_maps

# how large one repeat is in metres, how deep it looks, how much light the loose fibres catch, how strongly the cloth creases
FABRICS = {"cable_knit": (.10, 1.5, .30, .25), "rib_knit": (.05, 1.4, .30, .1), "jersey": (.05, .8, .12, .9), "denim": (.05, 1.0, .10, .8), "wool_check": (.10, .9, .16, .7), "herringbone": (.05, 1.1, .16, .8),
           "fine_knit": (.026, 1.0, .22, .55), "nylon": (.03, .35, .03, 1.5), "twill": (.03, .5, .08, .8)}
MADE_AS = {"fine_knit": "rib_knit", "nylon": "denim", "twill": "denim"}  # the same pattern, finer


def lay(o, v, charts, extra=None):
    """UVs in metres. charts: [(vertex mask, centre line fn(v) -> (angle, along, radius[, distance to its seam]))], the last one is for everything left.
    Also stores seam (signed distance to the nearest side seam) for the material."""
    me = o.data
    lp = np.zeros(len(me.loops), int)
    me.loops.foreach_get("vertex_index", lp)
    first, tot = np.zeros(len(me.polygons), int), np.zeros(len(me.polygons), int)
    me.polygons.foreach_get("loop_start", first)
    me.polygons.foreach_get("loop_total", tot)
    face = np.repeat(np.arange(len(tot)), tot)
    uv, seam, done = np.zeros((len(lp), 2)), np.zeros(len(v)), np.zeros(len(tot), bool)
    for i, (mask, line) in enumerate(charts):
        a, along, r, *sewn = line(v)
        mine = ~done & (np.bincount(face, mask[lp], len(tot)) * 2 > tot) if i < len(charts) - 1 else ~done
        done |= mine
        on = mine[face]
        ring = max(.1, round(float(np.median(r[mask])) * math.tau / .1) * .1) if mask.any() else .1  # whole repeats round the body
        ref = a[lp[first]][face]
        turn = ref + (a[lp] - ref + math.pi) % math.tau - math.pi
        uv[on] = np.stack([turn / math.tau * ring, along[lp]], -1)[on]
        seam = np.where(mask, sewn[0] if sewn else np.sin(a) * r, seam)
    if not me.uv_layers:
        me.uv_layers.new(name="UVMap")
    me.uv_layers[0].data.foreach_set("uv", uv.ravel())
    for n, x in {"seam": seam, **(extra or {})}.items():
        if n not in me.attributes:
            me.attributes.new(n, "FLOAT", "POINT")
        me.attributes[n].data.foreach_set("value", np.asarray(x, float))


def shades(base, kind):
    """The two thread colours a fabric is made of, as hex."""
    c = np.array(rgba(base, linear=False)[:3])
    lo, hi = {"cable_knit": (.50, 1.22), "rib_knit": (.50, 1.22), "jersey": (.86, 1.02), "denim": (.80, 1.04), "wool_check": (.62, 1.30), "herringbone": (.70, 1.55), "fine_knit": (.60, 1.12), "nylon": (.85, 1.25), "twill": (.90, 1.02)}[kind]
    return ["#" + "".join(f"{int(255 * x):02x}" for x in np.clip(c * k + a, 0, 1)) for k, a in ((lo, 0), (hi, .012))]


def weave(nt, kind, base, b, band=None, seams=False):
    """Wire a fabric into a Principled node. band: attribute above zero where ribbing takes over."""
    N, L = nt.nodes.new, nt.links.new
    tile, deep, fuzz, crease = FABRICS[kind]

    def math_(op, *xs):
        n = N("ShaderNodeMath")
        n.operation = op
        for s, x in zip(n.inputs, xs):
            if isinstance(x, (int, float)):
                s.default_value = x
            else:
                L(x, s)
        return n.outputs[0]

    def mix(f, a, c, kind_="RGBA", blend="MIX"):
        n = N("ShaderNodeMix")
        n.data_type, n.blend_type = kind_, blend
        for s, x in ((n.inputs[0], f), (n.inputs[6], a), (n.inputs[7], c)):
            if isinstance(x, (int, float, tuple)):
                s.default_value = x
            else:
                L(x, s)
        return n.outputs[2]

    def attr(name):
        n = N("ShaderNodeAttribute")
        n.attribute_name = name
        return n

    coord = N("ShaderNodeTexCoord").outputs["UV"]

    def maps(k):
        m, mp, out = texture_maps(MADE_AS.get(k, k), colors=shades(base, k))["maps"], N("ShaderNodeMapping"), {}
        mp.inputs["Scale"].default_value = (1 / FABRICS[k][0],) * 3
        L(coord, mp.inputs[0])
        for q in ("color", "normal", "roughness"):
            t = out[q] = N("ShaderNodeTexImage")
            t.image = bpy.data.images.load(m[q], check_existing=True)
            t.image.colorspace_settings.name = "sRGB" if q == "color" else "Non-Color"
            L(mp.outputs[0], t.inputs[0])
        return {q: t.outputs[0] for q, t in out.items()}

    t = maps(kind)
    if band:
        rib = maps("rib_knit")
        on = math_("GREATER_THAN", attr(band).outputs["Fac"], 0)
        t = {q: mix(on, t[q], rib[q]) for q in t}
    rest = attr("rest").outputs["Vector"]
    big = N("ShaderNodeTexNoise")  # worn and washed: never quite one shade
    big.inputs["Scale"].default_value, big.inputs["Detail"].default_value = 11, 4
    L(rest, big.inputs["Vector"])
    shade = N("ShaderNodeMapRange")
    shade.inputs[1].default_value, shade.inputs[2].default_value, shade.inputs[3].default_value, shade.inputs[4].default_value = .3, .7, .84, 1.08
    L(big.outputs[0], shade.inputs[0])
    hs = N("ShaderNodeHueSaturation")
    L(t["color"], hs.inputs["Color"])
    L(shade.outputs[0], hs.inputs["Value"])
    col, height = hs.outputs[0], None
    if seams:  # a sewn valley with a line of thread on each side
        d = math_("ABSOLUTE", attr("seam").outputs["Fac"])
        sep = N("ShaderNodeSeparateXYZ")
        L(coord, sep.inputs[0])
        valley = math_("SUBTRACT", 1, math_("MINIMUM", math_("DIVIDE", d, .0022), 1))
        dash = math_("LESS_THAN", math_("FRACT", math_("DIVIDE", sep.outputs[1], .0075)), .62)
        thread = math_("MULTIPLY", dash, math_("LESS_THAN", math_("ABSOLUTE", math_("SUBTRACT", d, .0052)), .0008))
        col = mix(math_("MULTIPLY", valley, .55), col, (0, 0, 0, 1))
        light = np.clip(np.array(rgba(base)[:3]) * (.62 if max(rgba(base)[:3]) > .5 else 2.2) + (.012 if max(rgba(base)[:3]) < .5 else 0), 0, 1)
        col = mix(thread, col, (*light, 1))
        height = math_("SUBTRACT", math_("MULTIPLY", thread, .5), valley)
    L(col, b.inputs["Base Color"])
    L(t["roughness"], b.inputs["Roughness"])
    nm = N("ShaderNodeNormalMap")
    nm.inputs["Strength"].default_value = deep
    L(t["normal"], nm.inputs["Color"])
    # creases: long soft folds that run across the pull of the cloth
    mp, w = N("ShaderNodeMapping"), N("ShaderNodeTexNoise")
    mp.inputs["Scale"].default_value, mp.inputs["Rotation"].default_value = (5.5, 5.5, 13), (0, .45, .2)
    w.inputs["Scale"].default_value, w.inputs["Detail"].default_value, w.inputs["Distortion"].default_value = 1, 2.5, .9
    L(rest, mp.inputs[0])
    L(mp.outputs[0], w.inputs["Vector"])
    fold = math_("POWER", math_("SUBTRACT", 1, math_("ABSOLUTE", math_("SUBTRACT", math_("MULTIPLY", w.outputs[0], 2), 1))), 3)
    where = N("ShaderNodeTexNoise")  # cloth gathers in places and lies smooth between them
    where.inputs["Scale"].default_value = 7
    L(rest, where.inputs["Vector"])
    some = N("ShaderNodeMapRange")
    some.inputs[1].default_value, some.inputs[2].default_value = .44, .64
    L(where.outputs[0], some.inputs[0])
    fold = math_("MULTIPLY", fold, some.outputs[0])
    normal = nm.outputs[0]
    for h, strength, dist in ((fold, crease * .55, .010), (height, .8, .0016)):
        if h is None:
            continue
        bp = N("ShaderNodeBump")
        bp.inputs["Strength"].default_value, bp.inputs["Distance"].default_value = strength, dist
        L(h, bp.inputs["Height"])
        L(normal, bp.inputs["Normal"])
        normal = bp.outputs[0]
    L(normal, b.inputs["Normal"])
    b.inputs["Sheen Weight"].default_value, b.inputs["Sheen Roughness"].default_value, b.inputs["Specular IOR Level"].default_value = fuzz, .45, .22
    if kind == "nylon":  # a smooth shell that catches the light along every fold
        rough = N("ShaderNodeMath")
        rough.operation, rough.inputs[1].default_value = "MULTIPLY", .82
        L(t["roughness"], rough.inputs[0])
        L(rough.outputs[0], b.inputs["Roughness"])
        b.inputs["Specular IOR Level"].default_value = .34
    b.inputs["Sheen Tint"].default_value = (*np.minimum(np.array(rgba(base)[:3]) * 1.5 + .06, 1), 1)
    return b


def cloth(name, base, kind, band=None, seams=False):
    mat = bpy.data.materials.get(name)
    if mat:
        return mat
    mat = ensure(name, {"color": base, "roughness": .85})
    weave(mat.node_tree, kind, base, principled(mat), band, seams)
    return mat


def two_cloths(top, colour, kind="jersey"):
    """Show a second cloth wherever the mesh's open_front value is above zero: an edge that stays sharp at any distance."""
    nt = top.node_tree
    if "under" in nt.nodes:
        return
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    was = out.inputs[0].links[0].from_socket
    at, step, mix, b = (nt.nodes.new(t) for t in ("ShaderNodeAttribute", "ShaderNodeMath", "ShaderNodeMixShader", "ShaderNodeBsdfPrincipled"))
    b.name, at.attribute_name, step.operation, step.inputs[1].default_value = "under", "open_front", "GREATER_THAN", 0
    weave(nt, kind, colour, b)
    for a, c in ((at.outputs["Fac"], step.inputs[0]), (step.outputs[0], mix.inputs[0]), (was, mix.inputs[1]), (b.outputs[0], mix.inputs[2]), (mix.outputs[0], out.inputs[0])):
        nt.links.new(a, c)
