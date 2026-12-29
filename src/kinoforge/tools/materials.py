"""Materials, textures and node graphs."""

from __future__ import annotations

import json
from typing import Any, Literal

import bpy

from ..core.plugins import plugins
from ..core.registry import ToolError, tool
from ..core.util import color, existing, find, hex_color, obj, set_attrs

# friendly name -> Principled BSDF socket
SOCKETS = {
    "color": "Base Color", "metallic": "Metallic", "roughness": "Roughness", "ior": "IOR", "alpha": "Alpha",
    "transmission": "Transmission Weight", "coat": "Coat Weight", "coat_roughness": "Coat Roughness",
    "sheen": "Sheen Weight", "subsurface": "Subsurface Weight", "emission": "Emission Color",
    "emission_strength": "Emission Strength", "specular": "Specular IOR Level", "anisotropic": "Anisotropic",
    "thin_film": "Thin Film Thickness", "dispersion": "Transmission Dispersion Scale",
}


def material_presets() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for source, folder in plugins.folders("presets"):
        f = folder / "materials.json"
        if f.exists():
            out.update({k: {**v, "_source": source} for k, v in json.loads(f.read_text()).items()})
    return out


def principled(mat):
    n = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if not n:
        raise ToolError(f"Material '{mat.name}' has no Principled BSDF (custom node graph): edit it with node_graph")
    return n


def apply_params(mat, params: dict) -> None:
    bsdf = principled(mat)
    for k, v in params.items():
        if k.startswith("_") or v is None:
            continue
        if k == "bump":
            nt = mat.node_tree
            noise = nt.nodes.get("kf_noise") or nt.nodes.new("ShaderNodeTexNoise")
            bump = nt.nodes.get("kf_bump") or nt.nodes.new("ShaderNodeBump")
            noise.name, bump.name = "kf_noise", "kf_bump"
            noise.inputs["Scale"].default_value = params.get("bump_scale") or 40
            noise.inputs["Detail"].default_value = 8
            bump.inputs["Strength"].default_value = v
            bump.inputs["Distance"].default_value = 0.02
            nt.links.new(noise.outputs[0], bump.inputs["Height"])
            nt.links.new(bump.outputs[0], bsdf.inputs["Normal"])
            continue
        if k == "bump_scale":
            continue
        if k not in SOCKETS:
            raise ToolError(f"Unknown material setting '{k}'. Available: {', '.join([*SOCKETS, 'bump', 'bump_scale'])}")
        sock = bsdf.inputs[SOCKETS[k]]
        sock.default_value = color(v) if sock.type == "RGBA" else float(v)
    if params.get("emission") is not None and params.get("emission_strength") is None:
        if bsdf.inputs["Emission Strength"].default_value == 0:
            bsdf.inputs["Emission Strength"].default_value = 1
    if (params.get("alpha") or 1) < 1:
        mat.surface_render_method = "BLENDED"
    if params.get("transmission"):
        mat.surface_render_method = "DITHERED"
        mat.use_raytrace_refraction = True
    c = bsdf.inputs["Base Color"].default_value
    mat.diffuse_color = tuple(c)  # solid shading


def values(mat) -> dict | None:
    """Current settings under their friendly names; None for custom graphs."""
    try:
        b = principled(mat)
    except ToolError:
        return None
    return {k: hex_color(b.inputs[s].default_value) if b.inputs[s].type == "RGBA" else round(b.inputs[s].default_value, 4)
            for k, s in SOCKETS.items()}


def ensure(name: str, params: dict | None = None):
    """Existing material, a preset by name, or a new one."""
    mat = bpy.data.materials.get(name)
    if not mat:
        preset = material_presets().get(name.lower().replace(" ", "_"))
        if preset is None and params is None:
            raise ToolError(f"No material or preset '{name}'. Presets: {', '.join(material_presets())}")
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        if preset:
            apply_params(mat, preset)
    if params:
        apply_params(mat, params)
    return mat


def assign(o, material, slot: int | None = None):
    mat = ensure(material) if isinstance(material, str) else material
    if not hasattr(o.data, "materials"):
        raise ToolError(f"A {o.type.lower()} can't hold a material")
    if slot is not None and slot < len(o.data.materials):
        o.data.materials[slot] = mat
    elif slot is not None:
        o.data.materials.append(mat)
    else:
        o.data.materials.clear()
        o.data.materials.append(mat)
    return mat


@tool("materials")
def material_set(name: str, objects: list[str] | None = None, preset: str | None = None,
                 color: str | list[float] | None = None, metallic: float | None = None, roughness: float | None = None,
                 emission: str | list[float] | None = None, emission_strength: float | None = None,
                 transmission: float | None = None, alpha: float | None = None, coat: float | None = None,
                 subsurface: float | None = None, bump: float | None = None, bump_scale: float | None = None,
                 more: dict | None = None) -> dict:
    """Create or change a physically based material and optionally assign it.

    preset: start from a preset (see preset_list), then apply the other values
    color: "#rrggbb", a colour name or linear [r,g,b]
    transmission: 1 = glass/liquid
    bump: procedural surface detail 0-1
    more: also ior, specular, sheen, coat_roughness, anisotropic, thin_film, dispersion
    """
    params = {"color": color, "metallic": metallic, "roughness": roughness, "emission": emission,
              "emission_strength": emission_strength, "transmission": transmission, "alpha": alpha, "coat": coat,
              "subsurface": subsurface, "bump": bump, "bump_scale": bump_scale, **(more or {})}
    params = {k: v for k, v in params.items() if v is not None}
    if preset:
        base = material_presets().get(preset.lower().replace(" ", "_"))
        if base is None:
            raise ToolError(f"No material preset '{preset}'. Presets: {', '.join(material_presets())}")
        params = {**base, **params}
    mat = ensure(name, params)
    for n in objects or []:
        assign(obj(n), mat)
    return {"material": mat.name, "assigned": objects or []}


@tool("materials")
def material_texture(material: str, image: str | None = None,
                     channel: Literal["color", "roughness", "metallic", "normal", "emission", "alpha", "bump"] = "color",
                     scale: float = 1, projection: Literal["uv", "box", "object"] = "uv") -> dict:
    """Put an image or a video on a material channel.

    image: path to an image or movie file
    scale: tiling
    projection: box needs no UV map
    """
    mat = ensure(material, {})
    nt, bsdf = mat.node_tree, principled(mat)
    img = bpy.data.images.load(existing(image or ""), check_existing=True)
    if channel not in ("color", "emission"):
        img.colorspace_settings.name = "Non-Color"
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    if img.source == "MOVIE":
        tex.image_user.frame_duration = max(1, img.frame_duration)
        tex.image_user.use_auto_refresh = True
    co, mp = nt.nodes.new("ShaderNodeTexCoord"), nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (scale,) * 3
    if projection == "box":
        tex.projection, tex.projection_blend = "BOX", 0.2
    nt.links.new(co.outputs["UV" if projection == "uv" else "Object"], mp.inputs[0])
    nt.links.new(mp.outputs[0], tex.inputs[0])
    if channel in ("normal", "bump"):
        n = nt.nodes.new("ShaderNodeNormalMap" if channel == "normal" else "ShaderNodeBump")
        nt.links.new(tex.outputs[0], n.inputs["Color" if channel == "normal" else "Height"])
        nt.links.new(n.outputs[0], bsdf.inputs["Normal"])
    elif channel == "alpha":
        nt.links.new(tex.outputs["Alpha" if img.channels == 4 else "Color"], bsdf.inputs["Alpha"])
    else:
        nt.links.new(tex.outputs[0], bsdf.inputs[SOCKETS[channel]])
        if channel == "emission":
            bsdf.inputs["Emission Strength"].default_value = 1
    return {"material": mat.name, "channel": channel, "image": img.name}


@tool("materials")
def material_assign(object: str, material: str, slot: int | None = None, faces: list[int] | None = None) -> dict:
    """Assign a material (or preset by name) to an object, or to some of its faces.

    slot: material slot to fill; omit to replace all
    faces: polygon indices that should use this slot
    """
    o = obj(object)
    if faces and slot is None:
        slot = len(o.data.materials)
    m = assign(o, material, slot)
    for f in faces or []:
        o.data.polygons[f].material_index = slot
    return {"object": object, "material": m.name}


# ---- generic node graphs: shaders, world, compositor, geometry nodes

def tree_for(target: str):
    kind, _, name = target.partition(":")
    if kind == "material":
        return ensure(name, {}).node_tree
    if kind == "world":
        return bpy.context.scene.world.node_tree
    if kind == "compositor":
        from .vfx import comp_tree

        return comp_tree()
    if kind == "geometry":
        o = obj(name)
        # by name: auto-smooth is a geometry nodes modifier too, sharing one group between objects
        m = o.modifiers.get("GeometryNodes") or o.modifiers.new("GeometryNodes", "NODES")
        if not m.node_group:
            ng = bpy.data.node_groups.new(f"{name} nodes", "GeometryNodeTree")
            ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
            ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
            i, out = ng.nodes.new("NodeGroupInput"), ng.nodes.new("NodeGroupOutput")
            i.name, out.name = "Input", "Output"
            ng.links.new(i.outputs[0], out.inputs[0])
            m.node_group = ng
        return m.node_group
    if kind == "group":
        return find(bpy.data.node_groups, name, "node group")
    raise ToolError("target must be material:<name>, world, compositor, geometry:<object> or group:<name>")


def sock(coll, key: str, node: str):
    if key.isdigit() and int(key) < len(coll):
        return coll[int(key)]
    s = next((s for s in coll if s.name.lower() == key.lower() and s.enabled), None)
    if not s:
        names = ", ".join(f"{i}:{s.name}" for i, s in enumerate(coll) if s.enabled)
        raise ToolError(f"Node '{node}' has no socket '{key}'. Sockets: {names}")
    return s


def set_socket(s, v: Any) -> None:
    if s.type == "RGBA":
        v = color(v)
    elif s.type in ("OBJECT", "MATERIAL", "COLLECTION", "IMAGE") and isinstance(v, str):
        v = find({"OBJECT": bpy.data.objects, "MATERIAL": bpy.data.materials, "COLLECTION": bpy.data.collections,
                  "IMAGE": bpy.data.images}[s.type], v, s.type.lower())
    elif s.type == "INT":
        v = int(v)
    s.default_value = v


@tool("materials")
def node_graph(target: str, nodes: list[dict] | None = None, links: list[list[str]] | None = None,
               clear: bool = False, remove: list[str] | None = None) -> dict:
    """Build or edit any node graph: shaders, world, compositor or geometry nodes. Full control over look and VFX.

    target: material:<name>, world, compositor, geometry:<object> or group:<name>
    nodes: [{"name":"Noise","type":"ShaderNodeTexNoise","inputs":{"Scale":8},"props":{"noise_dimensions":"4D"}}]; an existing name is updated
    links: [["Noise.Color","Principled BSDF.Base Color"]], sockets by name or index
    clear: remove all nodes first
    remove: node names to delete
    """
    nt = tree_for(target)
    if clear:
        nt.nodes.clear()
    for n in remove or []:
        nt.nodes.remove(find(nt.nodes, n, "node"))
    for i, d in enumerate(nodes or []):
        n = nt.nodes.get(d.get("name", ""))
        if not n:
            if "type" not in d:
                raise ToolError(f"Node {d} needs a type")
            try:
                n = nt.nodes.new(d["type"])
            except RuntimeError as e:
                raise ToolError(f"Can't add node type '{d['type']}' to this graph: {e}") from None
            n.name = n.label = d.get("name", n.name)
            n.location = (i * 220 - 800, 0)
        set_attrs(n, d.get("props", {}), n.name)
        for k, v in d.get("inputs", {}).items():
            set_socket(sock(n.inputs, k, n.name), v)
    for a, b in links or []:
        (na, _, sa), (nb, _, sb) = a.rpartition("."), b.rpartition(".")
        src, dst = find(nt.nodes, na, "node"), find(nt.nodes, nb, "node")
        nt.links.new(sock(src.outputs, sa, na), sock(dst.inputs, sb, nb))
    return node_graph_read(target)


@tool("materials", mutates=False)
def node_graph_read(target: str) -> dict:
    """Read a node graph: nodes, sockets with values, and links.

    target: material:<name>, world, compositor, geometry:<object> or group:<name>
    """
    def val(s):
        v = getattr(s, "default_value", None)
        if hasattr(v, "name"):
            return v.name
        if v is not None and not isinstance(v, (str, int, float, bool)):
            return [round(x, 4) for x in v]
        return round(v, 4) if isinstance(v, float) else v

    nt = tree_for(target)
    return {
        "nodes": [{"name": n.name, "type": n.bl_idname,
                   "inputs": {f"{i}:{s.name}": val(s) for i, s in enumerate(n.inputs) if s.enabled and not s.is_linked},
                   "outputs": [s.name for s in n.outputs if s.enabled]} for n in nt.nodes],
        "links": [[f"{x.from_node.name}.{x.from_socket.name}", f"{x.to_node.name}.{x.to_socket.name}"]
                  for x in nt.links],
    }
