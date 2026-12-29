"""Texture maps: normal, displacement, roughness, ambient occlusion. Generate, apply, bake. Plus tone mapping."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import bpy
import numpy as np

from ..core.registry import ToolError, tool
from ..core.util import color as rgba
from ..core.util import existing, obj, out_path, select_only
from .materials import ensure, principled

Kind = Literal["fabric", "knit", "leather", "skin", "scales", "brick", "cobblestone", "tiles", "roof_tiles", "wood", "bark", "stone", "sand",
               "snow", "hammered_metal", "grass", "paper", "clay"]


def fft_noise(n, beta, rng, stretch=(1, 1)):
    """Seamless fractal noise, 0-1. beta: 1 fine .. 3 broad."""
    fy, fx = np.fft.fftfreq(n)[:, None] * n * stretch[1], np.fft.rfftfreq(n)[None] * n * stretch[0]
    k = np.sqrt(fx ** 2 + fy ** 2)
    k[0, 0] = 1
    a = k ** (-beta) * np.exp(2j * np.pi * rng.random(k.shape))
    a[0, 0] = 0
    z = np.fft.irfft2(a, (n, n))
    lo, hi = np.percentile(z, [.5, 99.5])
    return np.clip((z - lo) / (hi - lo), 0, 1)


def cells(n, c, rng, jitter=.9, squash=1.0, offset=False):
    """Seamless Voronoi: distance to the nearest and second nearest point, and a random value per cell."""
    pj = rng.random((c, c, 2)) * jitter + (1 - jitter) / 2
    val = rng.random((c, c))
    y, x = np.mgrid[0:n, 0:n] / n * c
    d1, d2, ident = np.full((n, n), 9.0), np.full((n, n), 9.0), np.zeros((n, n))
    iy, ix = y.astype(int), x.astype(int)
    for oy in (-1, 0, 1):
        for ox in (-1, 0, 1):
            cy, cx = iy + oy, ix + ox
            p = pj[cy % c, cx % c]
            sh = .5 * (cy % 2) if offset else 0
            d = np.hypot((cx + p[..., 0] + sh - x), (cy + p[..., 1] - y) * squash)
            near = d < d1
            d2 = np.where(near, d1, np.minimum(d2, d))
            ident = np.where(near, val[cy % c, cx % c], ident)
            d1 = np.where(near, d, d1)
    return d1, d2, ident


def sm(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def make(kind: str, n: int, rng):
    """height 0-1, tone 0-1 (mixes the two colours), roughness 0-1, default colours, relief as a share of the tile."""
    y, x = np.mgrid[0:n, 0:n] / n
    f1, f2, f3 = fft_noise(n, 1.0, rng), fft_noise(n, 1.7, rng), fft_noise(n, 2.3, rng)
    tau = 2 * np.pi
    if kind == "fabric":
        k = 40
        warp, weft = abs(np.sin(x * k * np.pi)), abs(np.sin(y * k * np.pi))
        over = (np.floor(x * k) + np.floor(y * k)) % 2
        h = np.where(over > 0, warp ** .6 * (.55 + .45 * weft), weft ** .6 * (.55 + .45 * warp)) * .85 + f1 * .15
        return h, .35 + .5 * h * f2 + .15 * over, .88 - .1 * h, ("#3a4c68", "#7288a8"), .008
    if kind == "knit":
        k = 14
        u, v = (x * k) % 1 - .5, (y * k * 1.0 + abs((x * k) % 1 - .5) * 1.1) % 1
        h = np.sqrt(np.clip(1 - (abs(abs(u) - .24) / .25) ** 2, 0, 1)) * (.45 + .55 * np.sin(v * np.pi) ** .7)
        h = h * .9 + .1 * abs(np.sin((x + y) * 190 * np.pi)) * h
        return h, .25 + .6 * h * (.7 + .3 * f2), .92 - .08 * h, ("#5b2630", "#b8616a"), .022
    if kind == "leather":
        d1, d2, _ = cells(n, 42, rng)
        e = sm(.02, .28, d2 - d1)
        h = e * (.75 + .25 * f2)
        return h, .3 + .4 * h + .3 * f3, .42 + .3 * (1 - h), ("#3b2013", "#7a4a2b"), .006
    if kind == "skin":
        d1, d2, _ = cells(n, 70, rng)
        h = sm(0, .3, d2 - d1) * .7 + .3 * f2
        return h, .5 * f3 + .25 * h + .2, .46 + .16 * f2, ("#c98d6d", "#edbf9f"), .003
    if kind == "scales":
        d1, d2, i = cells(n, 18, rng, .15, 1.0, True)
        h = sm(.03, .35, d2 - d1) * (.7 + .3 * (y * 18 % 1))
        return h, .2 + .5 * i + .3 * h, .32 + .3 * (1 - h), ("#1f4a3a", "#6fae7c"), .02
    if kind in ("brick", "tiles"):
        ny, nx, gap = (8, 4, .055) if kind == "brick" else (6, 6, .04)
        r = np.floor(y * ny)
        u, v = (x * nx + (.5 * (r % 2) if kind == "brick" else 0)), y * ny
        c = np.floor(u) % nx
        tone = rng.random((ny, nx))[r.astype(int) % ny, c.astype(int)]
        du, dv = .5 - abs(u % 1 - .5), .5 - abs(v % 1 - .5)
        wob = (f2 - .5) * (.05 if kind == "brick" else 0)
        e = np.minimum(sm(gap * .3, gap * 1.1, du * ny / nx * (2 if kind == "brick" else 1) + wob), sm(gap * .6, gap * 1.8, dv + wob))
        h = e * (.80 + .2 * tone * (kind == "brick")) - e * (1 - f1) * (.16 if kind == "brick" else .02)
        return np.clip(h, 0, 1), np.where(e > .5, .35 + .5 * tone + .15 * f2, .02), np.where(e > .5, .85 if kind == "brick" else .22, .95), ("#6d6257", "#a8523a") if kind == "brick" else ("#8d8d88", "#dfe6e4"), .03
    if kind == "cobblestone":
        d1, d2, i = cells(n, 9, rng, .55)
        dome = np.clip(1 - (d1 / .72) ** 2, 0, 1) ** .6
        e = sm(.04, .24, d2 - d1)
        h = e * dome * (.75 + .25 * i) * (.88 + .12 * f1) + (1 - e) * f1 * .12
        return h, e * (.3 + .5 * i + .2 * f2), .9 - .25 * e * dome, ("#2f2f33", "#8b8a8c"), .05
    if kind == "roof_tiles":
        ny, nx = 10, 10
        r = np.floor(y * ny)
        u, v = (x * nx + .5 * (r % 2)) % 1 - .5, (y * ny) % 1
        tone = rng.random((ny, nx))[r.astype(int), (np.floor(x * nx + .5 * (r % 2)) % nx).astype(int)]
        edge = v + 1.1 * u ** 2
        h = np.where(edge > .28, .45 + .55 * (1 - (edge - .28)), .35 * (1 - v)) * (1 - sm(.44, .5, abs(u)) * .6)
        return h * (.92 + .08 * f1), .2 + .6 * tone + .2 * f2, .78 + .1 * f2, ("#5a2a22", "#b5583c"), .04
    if kind == "wood":
        g = fft_noise(n, 1.6, rng, (1.0, 16.0)).T
        ring = .5 + .5 * np.sin((x * 9 + f3 * 1.6 + g * .8) * tau)
        plank = np.minimum(x * 4 % 1, 1 - x * 4 % 1)
        e = sm(.005, .03, plank)
        tone = rng.random(4)[np.floor(x * 4).astype(int) % 4]
        h = e * (.72 + .16 * ring + .12 * g)
        return h, e * (.15 + .4 * ring * g + .25 * tone + .2 * g), .62 + .2 * (1 - ring), ("#3f2514", "#a5713f"), .012
    if kind == "bark":
        w = (f3 - .5) * .35
        rd = abs(np.sin((x * 7 + w * 2 + .35 * np.sin(y * tau * 2 + f3 * 5)) * np.pi)) ** .7
        cr = sm(.2, .5, fft_noise(n, 1.5, rng, (4.0, 1.0)))
        h = np.clip(rd * (.55 + .45 * cr) * (.8 + .2 * f1), 0, 1)
        return h, .1 + .75 * h * (.6 + .4 * f2), .93 - .1 * h, ("#22160f", "#7d6046"), .09
    if kind == "stone":
        d1, d2, i = cells(n, 5, rng)
        cr = sm(0, .035, d2 - d1 + (f2 - .5) * .1)
        h = np.clip((.5 * f3 + .35 * f2 + .15 * f1) * (.75 + .25 * cr) + .1 * i, 0, 1)
        return h, .2 + .6 * f3 * f1 + .2 * cr, .85 - .1 * f2, ("#4b4d52", "#a3a39d"), .06
    if kind == "sand":
        w = .5 + .5 * np.sin((y * 11 + (f3 - .5) * 1.8) * tau)
        return .55 * w ** .8 + .25 * f1 + .2 * f3, .35 + .4 * w * f1 + .25 * f1, .93 + 0 * x, ("#b08d5b", "#e8cf9d"), .02
    if kind == "snow":
        return .75 * f3 + .2 * f2 + .05 * f1, .55 + .45 * f3, .55 + .25 * f1, ("#c3d3ea", "#ffffff"), .05
    if kind == "hammered_metal":
        d1, _, i = cells(n, 13, rng)
        h = np.clip((d1 / .75) ** 2, 0, 1) * .8 + .15 * f3
        return h, .4 + .4 * h + .2 * f2, .24 + .2 * f1, ("#6b4a22", "#c99a4e"), .02
    if kind == "grass":
        b = np.maximum(fft_noise(n, .7, rng, (5, 1)), fft_noise(n, .7, rng, (4, 1.4)).T)
        return b * .8 + .2 * f3, .15 + .5 * b * f2 + .35 * f3, .85 + 0 * x, ("#1f3d17", "#7da544"), .05
    if kind == "clay":
        d = fft_noise(n, 1.4, rng, (1, 7))
        return .5 * f3 + .35 * d + .15 * f2, .35 + .4 * f3 + .25 * d, .7 + .2 * f1, ("#9c5b41", "#d89671"), .012
    # paper
    fib = np.maximum(fft_noise(n, 1.1, rng, (1, 6)), fft_noise(n, 1.1, rng, (6, 1)))
    return .6 * fib + .4 * f1, .6 + .4 * f2 * fib, .95 + 0 * x, ("#d8cbb0", "#f6efdf"), .003


def write_png(path: str, a: np.ndarray, srgb=False, deep=False) -> str:
    h, w = a.shape[:2]
    rgb = np.repeat(a[..., None], 3, -1) if a.ndim == 2 else a
    px = np.concatenate([rgb, np.ones((h, w, 1))], -1).astype(np.float32)
    img = bpy.data.images.new("kf_tmp", w, h, float_buffer=deep, is_data=not srgb)
    img.pixels.foreach_set(px.ravel())
    s = bpy.context.scene.render.image_settings
    old = (s.file_format, s.color_depth, s.color_mode) if s.media_type == "IMAGE" else None
    img.filepath_raw, img.file_format = path, "PNG"
    if deep and old:
        s.file_format, s.color_depth, s.color_mode = "PNG", "16", "RGB"
        img.save(filepath=path)
        s.file_format, s.color_depth, s.color_mode = old
    else:
        img.save()
    bpy.data.images.remove(img)
    return path


def normal_of(h, relief):
    """OpenGL-style tangent normal map from a seamless height map; relief = height range / tile width."""
    n = len(h)
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * .5 * n * relief
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * .5 * n * relief
    v = np.stack([-dx, -dy, np.ones_like(h)], -1)
    return v / np.linalg.norm(v, axis=-1, keepdims=True) * .5 + .5


def ao_of(h, relief):
    f = np.fft.rfft2(h)
    n = len(h)
    k2 = np.fft.fftfreq(n)[:, None] ** 2 + np.fft.rfftfreq(n)[None] ** 2
    out = np.zeros_like(h)
    for r in (.006, .02, .05):
        out += np.clip(np.fft.irfft2(f * np.exp(-2 * (np.pi * r * n) ** 2 * k2), (n, n)) - h, 0, 1)
    return np.clip(1 - out * 1.1 * min(1.5, .5 + relief * 20), .15, 1)


@tool("materials")
def texture_maps(kind: Kind, name: str | None = None, size: int = 1024, colors: list[str] | None = None, seed: int = 0,
                 folder: str | None = None, height_map: str | None = None, relief: float | None = None) -> dict:
    """Generate a seamless set of physically based maps as PNGs: color, normal, height (displacement), roughness and ao. Apply them with material_maps.

    colors: [dark, light]; default suits the material
    height_map: build the normal and ao maps from your own greyscale image instead of a generated height
    relief: depth as a share of the tile width, e.g. 0.05
    """
    if not 64 <= size <= 4096:
        raise ToolError("size must be 64-4096")
    h, tone, rough, cols, rel = make(kind, size, np.random.default_rng(seed))
    if height_map:
        img = bpy.data.images.load(existing(height_map))
        img.colorspace_settings.name = "Non-Color"
        img.scale(size, size)
        px = np.empty(size * size * 4, np.float32)
        img.pixels.foreach_get(px)
        bpy.data.images.remove(img)
        h = tone = px.reshape(size, size, 4)[..., :3].mean(-1)
    rel = relief or rel
    a, b = (np.array(rgba(c, linear=False)[:3]) for c in (colors or cols))
    ao = ao_of(h, rel)
    from ..core.paths import user_dir

    d = Path(folder).expanduser().resolve() if folder else user_dir("textures")
    d.mkdir(parents=True, exist_ok=True)
    base = str(d / (name or f"{kind}_{seed}_{size}"))
    col = a + (b - a) * np.clip(tone, 0, 1)[..., None]
    out = {"color": write_png(f"{base}_color.png", col * (.55 + .45 * ao[..., None]), srgb=True), "normal": write_png(f"{base}_normal.png", normal_of(h, rel)),
           "height": write_png(f"{base}_height.png", np.clip(h, 0, 1), deep=True), "roughness": write_png(f"{base}_roughness.png", np.clip(rough, 0, 1)), "ao": write_png(f"{base}_ao.png", ao)}
    return {"maps": out, "relief": rel, "seamless": True}


@tool("materials")
def material_maps(material: str, maps: dict | None = None, kind: Kind | None = None, objects: list[str] | None = None, tile: float = 1,
                  normal_strength: float = 1, displacement: float = 0, projection: Literal["uv", "box"] = "box",
                  colors: list[str] | None = None, subdivide: int = 0, normal_format: Literal["OpenGL", "DirectX"] = "OpenGL") -> dict:
    """Build a full PBR material from texture maps: color, normal, displacement, roughness, metallic, ao. Works in EEVEE and Cycles.

    maps: {"color":"a.png","normal":"n.png","height":"h.png","roughness":"r.png","metallic":"m.png","ao":"ao.png"}
    kind: or generate a seamless set, e.g. brick, cobblestone, wood, knit
    tile: size of one repeat in metres (box) or UV units (uv)
    displacement: real geometric relief in metres (0 = off); needs a dense mesh, see subdivide
    projection: box needs no UVs
    subdivide: add subdivision levels to the objects so displacement has vertices to move
    normal_format: DirectX flips the green channel
    """
    relief = None
    if kind:
        g = texture_maps(kind, colors=colors)
        maps, relief = {**g["maps"], **(maps or {})}, g["relief"]
    if not maps:
        raise ToolError("Give maps or a kind")
    if bad := set(maps) - {"color", "normal", "height", "roughness", "metallic", "ao"}:
        raise ToolError(f"Unknown maps: {', '.join(bad)}. Use color, normal, height, roughness, metallic, ao")
    mat = ensure(material, {})
    nt, b = mat.node_tree, principled(mat)
    for n in [n for n in nt.nodes if n.name.startswith("map ")]:
        nt.nodes.remove(n)

    def node(t, name, **props):
        n = nt.nodes.new(t)
        n.name = f"map {name}"
        for k, v in props.items():
            setattr(n, k, v)
        return n

    co, mp = node("ShaderNodeTexCoord", "coords"), node("ShaderNodeMapping", "tiling")
    nt.links.new(co.outputs["UV" if projection == "uv" else "Object"], mp.inputs[0])
    mp.inputs["Scale"].default_value = (1 / tile,) * 3
    tex = {}
    for k, p in maps.items():
        t = tex[k] = node("ShaderNodeTexImage", k)
        t.image = bpy.data.images.load(existing(p), check_existing=True)
        t.image.colorspace_settings.name = "sRGB" if k == "color" else "Non-Color"
        if projection == "box":
            t.projection, t.projection_blend = "BOX", .2
        nt.links.new(mp.outputs[0], t.inputs[0])
    if "color" in tex:
        src = tex["color"].outputs[0]
        if "ao" in tex and not kind:
            m = node("ShaderNodeMix", "ao mix", data_type="RGBA", blend_type="MULTIPLY")
            m.inputs[0].default_value = .8
            nt.links.new(src, m.inputs[6])
            nt.links.new(tex["ao"].outputs[0], m.inputs[7])
            src = m.outputs[2]
        nt.links.new(src, b.inputs["Base Color"])
    for k, s in (("roughness", "Roughness"), ("metallic", "Metallic")):
        if k in tex:
            nt.links.new(tex[k].outputs[0], b.inputs[s])
    # tangent normal maps need UVs; with box projection the same relief comes from the height map
    if "normal" in tex and (projection == "uv" or "height" not in tex):
        n = node("ShaderNodeNormalMap", "normal map")
        n.inputs["Strength"].default_value = normal_strength
        src = tex["normal"].outputs[0]
        if normal_format == "DirectX":
            sep, inv, com = node("ShaderNodeSeparateColor", "split"), node("ShaderNodeMath", "flip", operation="SUBTRACT"), node("ShaderNodeCombineColor", "join")
            inv.inputs[0].default_value = 1
            nt.links.new(src, sep.inputs[0])
            nt.links.new(sep.outputs[1], inv.inputs[1])
            for i, o in ((0, sep.outputs[0]), (1, inv.outputs[0]), (2, sep.outputs[2])):
                nt.links.new(o, com.inputs[i])
            src = com.outputs[0]
        nt.links.new(src, n.inputs["Color"])
        nt.links.new(n.outputs[0], b.inputs["Normal"])
    elif "height" in tex:
        n = node("ShaderNodeBump", "relief")
        n.inputs["Strength"].default_value = min(1, normal_strength)
        n.inputs["Distance"].default_value = (relief or .03) * tile * max(1, normal_strength)
        nt.links.new(tex["height"].outputs[0], n.inputs["Height"])
        nt.links.new(n.outputs[0], b.inputs["Normal"])
    if displacement:
        if "height" not in tex:
            raise ToolError("Displacement needs a height map")
        d = node("ShaderNodeDisplacement", "displacement")
        d.inputs["Scale"].default_value, d.inputs["Midlevel"].default_value = displacement, .5
        nt.links.new(tex["height"].outputs[0], d.inputs["Height"])
        out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
        nt.links.new(d.outputs[0], out.inputs["Displacement"])
        mat.displacement_method = "BOTH"
        mat.max_vertex_displacement = displacement
    from .materials import assign

    for o in objects or []:
        x = obj(o, "MESH")
        assign(x, mat)
        if subdivide:
            m = x.modifiers.get("Displacement detail") or x.modifiers.new("Displacement detail", "SUBSURF")
            m.subdivision_type, m.levels, m.render_levels = "SIMPLE", subdivide, subdivide
    return {"material": mat.name, "maps": sorted(tex), "displacement": displacement, "assigned": objects or []}


@tool("materials")
def maps_bake(low: str, high: str | None = None, maps: list[Literal["normal", "ao", "roughness", "color", "emission", "height"]] | None = None, size: int = 1024,
              folder: str | None = None, cage: float = 0.03, samples: int = 16, apply: bool = True) -> dict:
    """Bake detail into texture maps with Cycles: from a sculpted high-poly object onto a light one, or an object's own procedural material into images.

    low: object that receives the maps (UVs are made if missing)
    high: detailed source object
    cage: metres to search outwards for the high-poly surface
    apply: connect the baked maps to the low object's material
    """
    lo = obj(low, "MESH")
    maps = maps or ["normal", "ao"]
    s = bpy.context.scene
    old = s.render.engine, s.cycles.samples
    if not lo.data.uv_layers:
        select_only(lo)
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(island_margin=.02)
        bpy.ops.object.mode_set(mode="OBJECT")
    if not lo.data.materials or not lo.data.materials[0]:
        lo.data.materials.append(ensure(f"{low} baked", {}))
    out, files = {"normal": "NORMAL", "ao": "AO", "roughness": "ROUGHNESS", "color": "DIFFUSE", "emission": "EMIT", "height": "EMIT"}, {}
    from ..core.paths import user_dir

    d = Path(folder).expanduser().resolve() if folder else user_dir("textures")
    try:
        s.render.engine, s.cycles.samples = "CYCLES", samples
        for k in maps:
            if k == "height":
                raise ToolError("Bake normal instead, or make a height map with texture_maps")
            img = bpy.data.images.new(f"{low} {k}", size, size, is_data=k != "color")
            targets = []
            for m in lo.data.materials:
                t = m.node_tree.nodes.new("ShaderNodeTexImage")
                t.image, t.name = img, "kf bake"
                m.node_tree.nodes.active = t
                targets.append((m, t))
            if high:
                select_only(obj(high, "MESH"), lo, active=lo)
            else:
                select_only(lo)
            bpy.ops.object.bake(type=out[k], use_selected_to_active=bool(high), cage_extrusion=cage, margin=8, pass_filter={"COLOR"} if k == "color" else set())
            for m, t in targets:
                m.node_tree.nodes.remove(t)
            img.filepath_raw, img.file_format = out_path(str(d / f"{low}_{k}.png")), "PNG"
            img.save()
            files[k] = img.filepath_raw
    finally:
        s.render.engine, s.cycles.samples = old
    if apply:
        material_maps(lo.data.materials[0].name, {k: v for k, v in files.items() if k in ("normal", "ao", "roughness", "color")}, projection="uv")
    return {"object": low, "maps": files}


LOOKS = ("None", "Very Low Contrast", "Low Contrast", "Medium Low Contrast", "Base Contrast", "Medium High Contrast", "High Contrast", "Very High Contrast", "Punchy", "Greyscale", "Golden")


@tool("render")
def tone_map(transform: Literal["AgX", "Filmic", "ACES 2.0", "Khronos PBR Neutral", "Standard"] | None = None, look: str | None = None,
             exposure: float | None = None, gamma: float | None = None, temperature: float | None = None, tint: float | None = None,
             curve: list[list[float]] | None = None, reset: bool = False) -> dict:
    """Control how scene light becomes screen colour: tone mapping curve, contrast look, exposure, white balance and a custom curve.

    transform: AgX (natural highlights), Filmic, ACES 2.0 (punchy), Khronos PBR Neutral (true product colours), Standard (no compression, for 2D)
    look: None, Punchy, Golden, Greyscale, or Very Low ... Very High Contrast
    exposure: stops
    temperature: white balance in Kelvin; 6500 neutral, higher warms the picture
    curve: [[in,out],...] points 0-1, applied before the transform, e.g. [[0,0],[0.25,0.2],[0.75,0.82],[1,1]]
    """
    v = bpy.context.scene.view_settings
    if reset:
        v.view_transform, v.look, v.exposure, v.gamma, v.use_white_balance, v.use_curve_mapping = "AgX", "None", 0, 1, False, False
    if transform:
        try:
            v.view_transform = transform
        except TypeError:
            raise ToolError(f"This Blender build has no '{transform}' transform") from None
        v.look = "None"
    if look:
        for cand in (look, f"{v.view_transform} - {look}"):
            try:
                v.look = cand
                break
            except TypeError:
                continue
        else:
            raise ToolError(f"{v.view_transform} has no look '{look}'. Try: {', '.join(LOOKS)}")
    if exposure is not None:
        v.exposure = exposure
    if gamma is not None:
        v.gamma = gamma
    if temperature or tint is not None:
        v.use_white_balance = True
        if temperature:
            v.white_balance_temperature = temperature
        if tint is not None:
            v.white_balance_tint = tint
    if curve:
        v.use_curve_mapping = True
        c = v.curve_mapping.curves[3]
        while len(c.points) > 2:
            c.points.remove(c.points[1])
        pts = sorted(curve)
        c.points[0].location, c.points[-1].location = pts[0], pts[-1]
        for p in pts[1:-1]:
            c.points.new(*p)
        v.curve_mapping.update()
    return {"transform": v.view_transform, "look": v.look, "exposure": round(v.exposure, 3), "gamma": round(v.gamma, 3),
            "white_balance": round(v.white_balance_temperature) if v.use_white_balance else None, "curve": v.use_curve_mapping}


