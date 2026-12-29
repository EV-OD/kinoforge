"""Particles, physics, volumes and compositing."""

from __future__ import annotations

from typing import Literal

import bpy
from mathutils import Vector

from ..core.registry import ToolError, tool
from ..core.util import color as rgba
from ..core.util import existing, find, obj, select_only, set_attrs, update, vec3
from .objects import finish

# count, lifetime, speed, random, gravity, size, size_random, brownian, material
PARTICLES = {
    "sparks": (800, 30, 4, 2.0, 1, .02, .6, 0, {"color": "#ffb050", "emission": "#ff8a30", "emission_strength": 40}),
    "snow": (3000, 200, 0, .3, .04, .03, .5, .6, {"color": "#ffffff", "roughness": .9}),
    "rain": (5000, 40, 12, .2, 1, .012, .2, 0, {"color": "#cfe0ee", "transmission": .8, "roughness": .05}),
    "dust": (1500, 250, .05, .1, 0, .008, .8, .4, {"color": "#ffe9c9", "emission": "#ffe9c9", "emission_strength": 2}),
    "confetti": (900, 150, 5, 2.5, .35, .06, .4, 1.2, {"color": "#ec4899", "roughness": .4}),
    "bubbles": (250, 120, .6, .3, -.03, .07, .8, .5, {"color": "#ffffff", "transmission": 1, "roughness": 0, "thin_film": 400}),
    "embers": (400, 120, 1, .6, -.05, .015, .7, 1.5, {"color": "#ff6a20", "emission": "#ff4a10", "emission_strength": 25}),
    "debris": (300, 100, 6, 3, 1, .12, .8, 0, {"color": "#5b544c", "roughness": .9, "bump": .6}),
}


@tool("vfx")
def particles_emit(preset: Literal["sparks", "snow", "rain", "dust", "confetti", "bubbles", "embers", "debris", "custom"],
                   emitter: str | None = None, start: int = 1, end: int = 120, count: int | None = None,
                   size: float | None = None, speed: float | None = None, lifetime: int | None = None,
                   particle: str | None = None, seed: int = 0, settings: dict | None = None) -> dict:
    """Emit particles from an object. Without an emitter, snow/rain fall from a sky plane and others burst from the origin.

    emitter: mesh object to emit from (stays visible)
    end: last emission frame (equal or close to start = one burst)
    size: particle size in metres
    speed: metres/second along surface normals
    particle: object to instance as each particle
    settings: any Blender particle setting, e.g. {"drag_factor":0.2}
    """
    from .materials import assign, ensure

    n, life, spd, rnd, grav, sz, szr, brown, mat = PARTICLES.get(preset, PARTICLES["sparks"])
    weather = preset in ("snow", "rain", "dust")
    if emitter:
        e = obj(emitter, "MESH")
        made = False
    else:
        if weather:
            bpy.ops.mesh.primitive_plane_add(size=20, location=(0, 0, 8 if preset != "dust" else 0))
        else:
            bpy.ops.mesh.primitive_ico_sphere_add(radius=.1, subdivisions=2)
        e = bpy.context.object
        e.name = f"{preset} emitter"
        made = True
        if preset == "dust":
            e.scale.z = 1
    if particle:
        p = obj(particle)
    else:
        if preset == "confetti":
            bpy.ops.mesh.primitive_plane_add(size=1)
        elif preset == "rain":
            bpy.ops.mesh.primitive_cylinder_add(radius=.12, depth=14, vertices=6)
        elif preset == "debris":
            bpy.ops.mesh.primitive_ico_sphere_add(radius=.5, subdivisions=1)
        else:
            bpy.ops.mesh.primitive_ico_sphere_add(radius=.5, subdivisions=2)
        p = bpy.context.object
        p.name = f"{preset} particle"
        p.location = (0, 0, -1000)
        if preset not in ("debris", "confetti"):
            p.data.shade_smooth()
        assign(p, ensure(f"{preset} particle", dict(mat)))
    m = e.modifiers.new(preset, "PARTICLE_SYSTEM")
    ps = m.particle_system
    ps.seed = seed
    st = ps.settings
    st.name = f"{e.name} {preset}"
    st.count = count or n
    st.frame_start, st.frame_end = (start - life if weather else start), max(start, end)
    st.lifetime = lifetime or life
    st.lifetime_random = .3
    st.normal_factor = -(speed if speed is not None else spd) if preset == "rain" else (speed if speed is not None else spd)
    st.factor_random = rnd
    st.brownian_factor = brown
    st.effector_weights.gravity = grav
    st.render_type, st.instance_object = "OBJECT", p
    st.particle_size, st.size_random = size or sz, szr
    if preset in ("debris", "confetti"):
        st.use_rotations, st.rotation_factor_random, st.phase_factor_random = True, 1, 2
        st.angular_velocity_mode, st.angular_velocity_factor = "VELOCITY", 4
        st.use_dynamic_rotation = True
    if preset == "dust":
        st.emit_from = "VOLUME"
        e.scale = (1, 1, 1)
        m2 = e.modifiers.new("Thick", "SOLIDIFY")
        m2.thickness, m2.offset = 8, 1
        while e.modifiers[0].name != "Thick":
            select_only(e)
            bpy.ops.object.modifier_move_up(modifier="Thick")
    if made:
        e.show_instancer_for_render = False
        e.show_instancer_for_viewport = False
    if settings:
        set_attrs(st, settings, "particles")
    s = bpy.context.scene
    ps.point_cache.frame_start, ps.point_cache.frame_end = min(int(st.frame_start), s.frame_start), s.frame_end
    update()
    return {"emitter": e.name, "particle": p.name, "count": st.count}


@tool("vfx")
def physics_add(object: str, kind: Literal["active", "passive", "cloth", "soft_body", "collision", "remove"],
                mass: float = 1, friction: float = .5, bounce: float = .2, shape: str = "CONVEX_HULL",
                pin_group: str | None = None, start_velocity: list[float] | None = None, settings: dict | None = None) -> dict:
    """Add physics. active = rigid body that falls and collides, passive = immovable collider for rigid bodies, collision = collider for cloth and particles.

    shape: rigid collision shape: BOX, SPHERE, CAPSULE, CONVEX_HULL, MESH
    pin_group: vertex group that holds cloth in place
    start_velocity: metres/second launch for active bodies
    settings: extra properties of the physics settings
    """
    o = obj(object, "MESH")
    s = bpy.context.scene
    select_only(o)
    if kind == "remove":
        if o.rigid_body:
            bpy.ops.rigidbody.object_remove()
        for m in [m for m in o.modifiers if m.type in ("CLOTH", "SOFT_BODY", "COLLISION")]:
            o.modifiers.remove(m)
        return {"object": object, "physics": None}
    if kind in ("active", "passive"):
        if not s.rigidbody_world:
            bpy.ops.rigidbody.world_add()
        if not o.rigid_body:
            bpy.ops.rigidbody.object_add()
        rb = o.rigid_body
        rb.type, rb.mass, rb.friction, rb.restitution, rb.collision_shape = kind.upper(), mass, friction, bounce, shape.upper()
        rb.use_margin, rb.collision_margin = True, .002
        pc = s.rigidbody_world.point_cache
        pc.frame_start, pc.frame_end = s.frame_start, max(s.frame_end, s.frame_start + 1)
        if start_velocity and kind == "active":
            f, fps = s.frame_start, s.render.fps / s.render.fps_base
            p, v = o.location.copy(), Vector(vec3(start_velocity))
            for i in range(3):
                o.location = p + v * i / fps
                o.keyframe_insert("location", frame=f + i)
            rb.kinematic = True
            rb.keyframe_insert("kinematic", frame=f)
            rb.kinematic = False
            rb.keyframe_insert("kinematic", frame=f + 2)
            o.location = p
        if settings:
            set_attrs(rb, settings, "rigid body")
    else:
        m = o.modifiers.new(kind, {"cloth": "CLOTH", "soft_body": "SOFT_BODY", "collision": "COLLISION"}[kind])
        st = m.settings
        if kind == "cloth":
            st.mass, st.quality = mass * .3, 8
            m.collision_settings.use_self_collision = True
            m.point_cache.frame_end = s.frame_end
            if pin_group:
                find(o.vertex_groups, pin_group, "vertex group")
                st.vertex_group_mass = pin_group
        if settings:
            set_attrs(st, settings, kind)
    return {"object": object, "physics": kind}


@tool("vfx")
def vertex_group_set(object: str, name: str, vertices: list[int] | None = None, weight: float = 1,
                     above_z: float | None = None, below_z: float | None = None) -> dict:
    """Make a vertex group (pins for cloth, masks, manual skin weights).

    vertices: indices; or select by height with above_z / below_z (local metres)
    """
    o = obj(object, "MESH")
    g = o.vertex_groups.get(name) or o.vertex_groups.new(name=name)
    idx = vertices if vertices is not None else [
        v.index for v in o.data.vertices
        if (above_z is not None or below_z is not None) and (above_z is None or v.co.z >= above_z)
        and (below_z is None or v.co.z <= below_z)]
    if not idx:
        raise ToolError("No vertices matched")
    g.add(idx, weight, "REPLACE")
    return {"group": name, "vertices": len(idx)}


@tool("vfx")
def force_field(kind: Literal["WIND", "TURBULENCE", "VORTEX", "FORCE", "DRAG", "MAGNET"], strength: float = 5,
                location: list[float] | None = None, rotation: list[float] | None = None, noise: float = 0,
                name: str | None = None) -> dict:
    """Add a force that pushes particles, cloth and rigid bodies. Wind blows along local Z."""
    from ..core.util import rad3

    bpy.ops.object.effector_add(type=kind, location=vec3(location), rotation=rad3(rotation))
    o = bpy.context.object
    o.name = name or kind.title()
    o.field.strength, o.field.noise = strength, noise
    if kind == "TURBULENCE":
        o.field.size = 2
    return finish(o)


@tool("vfx")
def physics_bake(end: int | None = None) -> dict:
    """Bake all simulations so scrubbing and rendering are stable. Run after setting up physics or particles."""
    s = bpy.context.scene
    if s.rigidbody_world:
        s.rigidbody_world.point_cache.frame_end = end or s.frame_end
    bpy.ops.ptcache.free_bake_all()
    bpy.ops.ptcache.bake_all(bake=True)
    return {"baked": [s.frame_start, end or s.frame_end]}


@tool("vfx")
def volume_add(kind: Literal["fog", "fire", "smoke", "clouds", "god_rays"], location: list[float] | None = None,
               size: list[float] | None = None, density: float | None = None, color: str | list[float] | None = None,
               speed: float = 1, name: str | None = None) -> dict:
    """Add an animated procedural volume. No simulation bake needed, so it is instant and loops forever.

    size: box dimensions in metres
    speed: animation speed
    """
    dflt = {"fog": ((30, 30, 8), .02), "fire": ((2, 2, 3), 1.5), "smoke": ((2, 2, 5), 3), "clouds": ((40, 40, 6), .5),
            "god_rays": ((20, 20, 10), .04)}[kind]
    sz, dens = vec3(size, dflt[0]), density if density is not None else dflt[1]
    loc = Vector(vec3(location, (0, 0, dflt[0][2] / 2)))
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.object
    o.name, o.scale, o.display_type = name or kind.replace("_", " ").title(), sz, "WIRE"
    m = bpy.data.materials.new(o.name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    new, ln = nt.nodes.new, nt.links.new
    out, vol = new("ShaderNodeOutputMaterial"), new("ShaderNodeVolumePrincipled")
    ln(vol.outputs[0], out.inputs["Volume"])
    vol.inputs["Color"].default_value = rgba(color or {"fire": "#1a1410", "smoke": "#55585c"}.get(kind, "#e8edf2"))
    vol.inputs["Density"].default_value = dens
    vol.inputs["Anisotropy"].default_value = .6 if kind == "god_rays" else .2
    fps = bpy.context.scene.render.fps
    if kind in ("fire", "smoke", "clouds"):
        co, mp, no = new("ShaderNodeTexCoord"), new("ShaderNodeMapping"), new("ShaderNodeTexNoise")
        no.noise_dimensions = "4D"
        no.inputs["Detail"].default_value, no.inputs["Roughness"].default_value = 6, .6
        no.inputs["Scale"].default_value = {"fire": 4.5, "smoke": 4, "clouds": 4}[kind]
        no.inputs["Distortion"].default_value = .4
        ln(co.outputs["Generated"], mp.inputs[0])
        mp.inputs["Scale"].default_value = (1, 1, .45 if kind != "clouds" else .2)
        ln(mp.outputs[0], no.inputs["Vector"])
        rise = mp.inputs["Location"].driver_add("default_value", 2 if kind != "clouds" else 0).driver
        rise.expression = f"-frame*{(.55 if kind == 'fire' else .2 if kind == 'smoke' else .02) * speed / fps:.5f}"
        no.inputs["W"].driver_add("default_value").driver.expression = f"frame*{.4 * speed / fps:.5f}"
        sep = new("ShaderNodeSeparateXYZ")
        ln(co.outputs["Generated"], sep.inputs[0])

        def math_(op, a, b=None, clamp=False):
            n = new("ShaderNodeMath")
            n.operation, n.use_clamp = op, clamp
            for i, v in enumerate((a, b)):
                if v is None:
                    continue
                if isinstance(v, (int, float)):
                    n.inputs[i].default_value = v
                else:
                    ln(v, n.inputs[i])
            return n.outputs[0]

        x, y, z = sep.outputs
        r = math_("SQRT", math_("ADD", math_("POWER", math_("SUBTRACT", x, .5), 2), math_("POWER", math_("SUBTRACT", y, .5), 2)))
        if kind == "clouds":
            fall = math_("SUBTRACT", 1, math_("MULTIPLY", math_("ABSOLUTE", math_("SUBTRACT", z, .5)), 2), True)
            body = math_("MULTIPLY", math_("SUBTRACT", no.outputs[0], .5, True), math_("MULTIPLY", fall, 5))
        else:
            # turbulence bends the column more the higher it rises, then eats it away
            wob = math_("MULTIPLY", math_("SUBTRACT", no.outputs[0], .5), math_("ADD", .25, math_("MULTIPLY", z, 1.3 if kind == "fire" else .9)))
            rr = math_("ADD", r, wob)
            if kind == "fire":
                width = math_("MULTIPLY", math_("POWER", math_("SUBTRACT", 1, z, True), .7), math_("ADD", .16, math_("MULTIPLY", math_("MULTIPLY", z, 3, True), .1)))
            else:
                width = math_("ADD", .1, math_("MULTIPLY", z, .24))
            core = math_("DIVIDE", math_("SUBTRACT", width, rr), .2 if kind == "fire" else .3, True)
            top = math_("MULTIPLY", math_("SUBTRACT", 1, math_("POWER", z, 3), True), math_("MULTIPLY", z, 25, True))
            edge = math_("MULTIPLY", math_("SUBTRACT", .5, r), 12, True)
            body = math_("MULTIPLY", math_("MULTIPLY", core, top), edge)
        ln(math_("MULTIPLY", body, dens), vol.inputs["Density"])
        if kind == "fire":
            ramp = new("ShaderNodeValToRGB")
            cr = ramp.color_ramp
            cr.elements[0].position, cr.elements[0].color = .02, (0, 0, 0, 1)
            cr.elements[1].position, cr.elements[1].color = 1, (1, .75, .3, 1)
            cr.elements.new(.18).color = (.7, .04, .003, 1)
            cr.elements.new(.5).color = (1, .22, .02, 1)
            ln(body, ramp.inputs[0])
            ln(ramp.outputs[0], vol.inputs["Emission Color"])
            ln(math_("MULTIPLY", body, 9), vol.inputs["Emission Strength"])
    o.data.materials.append(m)
    s = bpy.context.scene
    s.eevee.use_volumetric_shadows = kind in ("god_rays", "clouds", "smoke")
    s.eevee.volumetric_tile_size, s.eevee.volumetric_samples = "2" if kind in ("fire", "smoke") else "4", 128
    return finish(o)


@tool("vfx")
def ocean_add(size: float = 50, wave_height: float = 1, choppiness: float = 1, wind: float = 20, foam: bool = True,
              color: str | list[float] = "#04232e", name: str = "Ocean", start: int = 1, end: int = 240) -> dict:
    """Add an animated ocean surface."""
    from .materials import assign, ensure

    bpy.ops.mesh.primitive_plane_add(size=1)
    o = bpy.context.object
    o.name = name
    m = o.modifiers.new("Ocean", "OCEAN")
    m.geometry_mode, m.spatial_size, m.resolution, m.viewport_resolution = "GENERATE", int(size), 14, 10
    m.wave_scale, m.choppiness, m.wind_velocity = wave_height, choppiness, wind
    m.use_foam = foam
    if foam:
        m.foam_layer_name = "foam"
    s = bpy.context.scene
    fps = s.render.fps / s.render.fps_base
    for f in (start, end):
        m.time = f / fps
        m.keyframe_insert("time", frame=f)
    from .animation import set_interp

    set_interp(m, "time", "LINEAR")
    o.data.shade_smooth()
    mat = assign(o, ensure(f"{name} water", {"color": color, "roughness": .06, "ior": 1.33, "specular": .5}))
    if foam:
        nt = mat.node_tree
        a, mix = nt.nodes.new("ShaderNodeAttribute"), nt.nodes.new("ShaderNodeMix")
        a.attribute_name, mix.data_type = "foam", "RGBA"
        mix.inputs[6].default_value, mix.inputs[7].default_value = rgba(color), (.9, .95, 1, 1)
        nt.links.new(a.outputs["Fac"], mix.inputs[0])
        nt.links.new(mix.outputs[2], nt.nodes["Principled BSDF"].inputs["Base Color"])
    return finish(o)


# ---- compositor

def comp_tree():
    s = bpy.context.scene
    ng = s.compositing_node_group
    if not ng:
        ng = bpy.data.node_groups.new(f"{s.name} comp", "CompositorNodeTree")
        ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
        rl, out = ng.nodes.new("CompositorNodeRLayers"), ng.nodes.new("NodeGroupOutput")
        rl.name, rl.scene, out.name = "Render", s, "Output"
        rl.location, out.location = (-600, 0), (1200, 0)
        ng.links.new(rl.outputs["Image"], out.inputs[0])
        s.compositing_node_group = ng
    s.render.use_compositing = True
    return ng


def effect_nodes(ng, kind: str, amount: float | None, color, size: float | None, src, tag: str):
    """Append one effect after socket `src`; returns the new output socket."""
    made = []

    def add(t, **inputs):
        n = ng.nodes.new(t)
        n.name = n.label = f"{tag}.{len(made)}"
        made.append(n)
        n.location = (src.node.location.x + 200 * len(made), 0)
        for k, v in inputs.items():
            s = next(s for s in n.inputs if s.name == k.replace("_", " ") and s.enabled)
            s.default_value = v
        return n

    def mixer(blend, fac, a, b):
        n = add("ShaderNodeMix")
        n.data_type, n.blend_type = "RGBA", blend
        if hasattr(fac, "links"):
            ng.links.new(fac, n.inputs[0])
        else:
            n.inputs[0].default_value = fac
        for s, i in ((a, 6), (b, 7)):
            if isinstance(s, tuple):
                n.inputs[i].default_value = s
            else:
                ng.links.new(s, n.inputs[i])
        return n.outputs[2]

    def px(value, target):
        """Drive a pixel size from a fraction of frame width, so previews match full-size renders."""
        r = add("CompositorNodeRelativeToPixel")
        r.data_type, r.reference_dimension = "FLOAT", "X"
        next(s for s in r.inputs if s.name == "Value" and s.enabled).default_value = value
        ng.links.new(src, r.inputs["Image"])
        ng.links.new(next(s for s in r.outputs if s.enabled), target)

    k = amount
    if kind in ("bloom", "streaks", "ghosts", "star"):
        n = add("CompositorNodeGlare", Type={"bloom": "Bloom", "streaks": "Streaks", "ghosts": "Ghosts", "star": "Simple Star"}[kind],
                Strength=k if k is not None else .5, Size=size if size is not None else .6)
        n.inputs["Threshold"].default_value = 1
        if color is not None:
            n.inputs["Tint"].default_value = rgba(color)
    elif kind in ("lens_distortion", "chromatic_aberration"):
        n = add("CompositorNodeLensdist")
        if kind == "lens_distortion":
            n.inputs["Distortion"].default_value, n.inputs["Fit"].default_value = k if k is not None else .05, True
        else:
            n.inputs["Dispersion"].default_value = k if k is not None else .02
    elif kind == "vignette":
        el = add("CompositorNodeEllipseMask")
        w = size if size is not None else .85
        el.inputs["Size"].default_value = (w, w)
        b = add("CompositorNodeBlur")
        px(.18, b.inputs["Size"])
        ng.links.new(el.outputs[0], b.inputs["Image"])
        inv = add("ShaderNodeMath")
        inv.operation = "MULTIPLY_ADD"
        inv.inputs[1].default_value, inv.inputs[2].default_value = -(k if k is not None else .6), k if k is not None else .6
        ng.links.new(b.outputs[0], inv.inputs[0])
        return mixer("MULTIPLY", inv.outputs[0], src, rgba(color or "black"))
    elif kind == "grain":
        co, no = add("CompositorNodeImageCoordinates"), add("ShaderNodeTexWhiteNoise")
        rl = ng.nodes.get("Render")
        ng.links.new(rl.outputs[0] if rl else src, co.inputs[0])
        no.noise_dimensions = "4D"
        ng.links.new(next(s for s in co.outputs if s.name == "Pixel"), no.inputs["Vector"])
        no.inputs["W"].driver_add("default_value").driver.expression = "frame*0.731"
        g = k if k is not None else .15
        m = add("ShaderNodeMath")  # gain around 1, safe on HDR highlights
        m.operation = "MULTIPLY_ADD"
        m.inputs[1].default_value, m.inputs[2].default_value = g, 1 - g / 2
        ng.links.new(no.outputs["Value"], m.inputs[0])
        return mixer("MULTIPLY", 1, src, m.outputs[0])
    elif kind == "color_balance":
        n = add("CompositorNodeColorBalance")
        n.inputs["Factor"].default_value = k if k is not None else 1
    elif kind == "teal_orange":
        n = add("CompositorNodeColorBalance")
        n.inputs["Factor"].default_value = k if k is not None else .7
        for nm, c in (("Lift", (.92, 1.0, 1.05, 1)), ("Gain", (1.1, 1.01, .9, 1))):
            next(s for s in n.inputs if s.name == nm and s.type == "RGBA").default_value = c
    elif kind == "saturation":
        n = add("CompositorNodeHueSat", Saturation=k if k is not None else 1.2)
    elif kind == "contrast":
        n = add("CompositorNodeBrightContrast", Contrast=k if k is not None else .1)
    elif kind == "exposure":
        n = add("CompositorNodeExposure", Exposure=k if k is not None else .5)
    elif kind == "blur":
        n = add("CompositorNodeBlur")
        px((k if k is not None else 10) / 1920, n.inputs["Size"])
    elif kind == "sharpen":
        n = add("CompositorNodeFilter", Type="Box Sharpen", Factor=k if k is not None else .3)
    elif kind == "pixelate":
        n = add("CompositorNodePixelate")
        px((k or 8) / 1920, n.inputs["Size"])
    elif kind == "painterly":
        n = add("CompositorNodeKuwahara")
        px((k or 8) / 1920, n.inputs["Size"])
    elif kind == "posterize":
        n = add("CompositorNodePosterize", Steps=k or 6)
    elif kind == "denoise":
        n = add("CompositorNodeDenoise")
    elif kind == "tint":
        return mixer("MULTIPLY", k if k is not None else .5, src, rgba(color or "orange"))
    elif kind == "chroma_key":
        n = add("CompositorNodeKeying")
        n.inputs["Key Color"].default_value = rgba(color or "#00b140")
        n.inputs["Tolerance"].default_value = k if k is not None else .1
        n.inputs["Black Level"].default_value, n.inputs["White Level"].default_value = .1, .85
        n.inputs["Feather Size"].default_value = int(size or 1)
    else:
        raise ToolError(f"Unknown effect {kind}")
    ng.links.new(src, n.inputs[0])
    return n.outputs[0]


Effect = Literal["bloom", "streaks", "ghosts", "star", "lens_distortion", "chromatic_aberration", "vignette", "grain",
                 "color_balance", "teal_orange", "saturation", "contrast", "exposure", "blur", "sharpen", "pixelate",
                 "painterly", "posterize", "denoise", "tint", "chroma_key"]


@tool("compositing")
def comp_effect(effect: Effect, amount: float | None = None, color: str | list[float] | None = None,
                size: float | None = None) -> dict:
    """Add a post effect to the end of the current scene's compositing chain. Use node_graph target "compositor" for custom graphs.

    amount: strength in the effect's natural unit (blur, pixelate, painterly: pixels at 1920 wide); omit for a tasteful default
    color: tint or key colour
    size: glow spread 0-1, or vignette opening
    """
    ng = comp_tree()
    out = ng.nodes.get("Output")
    if not out or not out.inputs[0].is_linked:
        raise ToolError("The compositor has a custom graph without an 'Output' node: use node_graph")
    src = out.inputs[0].links[0].from_socket
    i = 1 + max([int(n.name.split(":")[0][2:]) for n in ng.nodes if n.name.startswith("fx")], default=0)
    ng.links.new(effect_nodes(ng, effect, amount, color, size, src, f"fx{i}:{effect}"), out.inputs[0])
    return comp_list()


@tool("compositing", mutates=False)
def comp_list() -> dict:
    """List the current scene's post effects in order."""
    ng = bpy.context.scene.compositing_node_group
    names = {n.name.split(".")[0] for n in ng.nodes if n.name.startswith("fx")} if ng else set()
    return {"effects": sorted(names, key=lambda n: int(n[2:].split(":")[0]))}


@tool("compositing")
def comp_clear() -> dict:
    """Remove all post effects."""
    s = bpy.context.scene
    ng = s.compositing_node_group
    s.compositing_node_group = None
    if ng and not ng.users:
        bpy.data.node_groups.remove(ng)
    return {"effects": []}


@tool("compositing")
def comp_background(image: str | None = None, color: str | list[float] | None = None) -> dict:
    """Composite the render over footage, a picture or a colour (renders the scene with alpha). For CG over live action.

    image: image or video path
    """
    s = bpy.context.scene
    s.render.film_transparent = True
    ng = comp_tree()
    out = ng.nodes["Output"]
    src = out.inputs[0].links[0].from_socket
    ov = ng.nodes.new("CompositorNodeAlphaOver")
    ov.name = "background"
    if image:
        img = bpy.data.images.load(existing(image), check_existing=True)
        n, sc = ng.nodes.new("CompositorNodeImage"), ng.nodes.new("CompositorNodeScale")
        n.image, n.name = img, "background image"
        if img.source == "MOVIE":
            n.frame_duration, n.use_auto_refresh = max(1, img.frame_duration), True
        sc.inputs["Type"].default_value, sc.inputs["Frame Type"].default_value = "Render Size", "Crop"
        ng.links.new(n.outputs[0], sc.inputs[0])
        ng.links.new(sc.outputs[0], ov.inputs["Background"])
    else:
        ov.inputs["Background"].default_value = rgba(color or "black")
    ng.links.new(src, ov.inputs["Foreground"])
    ng.links.new(ov.outputs[0], out.inputs[0])
    return {"background": image or color}


@tool("compositing")
def shadow_catcher(object: str, enable: bool = True) -> dict:
    """Make an object invisible except for the shadows it receives, to ground CG on footage (Cycles only)."""
    obj(object).is_shadow_catcher = enable
    return {"object": object, "shadow_catcher": enable, "note": "Render with cycles to see it"}



