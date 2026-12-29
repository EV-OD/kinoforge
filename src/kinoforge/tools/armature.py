"""Armatures: rigs, skinning, posing, IK, walk cycles."""

from __future__ import annotations

import math
from typing import Literal

import bpy
from mathutils import Matrix, Vector

from ..core.registry import ToolError, tool
from ..core.util import find, link, obj, rad3, select_only, summary, update, vec3
from .animation import animation_loop, fcurves, key, set_interp

# unit-height biped: name -> (parent, head, tail, connected, thickness)
HUMAN = {
    "hips": (None, (0, 0, .53), (0, 0, .60), False, .085),
    "spine": ("hips", (0, 0, .60), (0, 0, .70), True, .08),
    "chest": ("spine", (0, 0, .70), (0, 0, .82), True, .095),
    "neck": ("chest", (0, 0, .82), (0, 0, .87), True, .03),
    "head": ("neck", (0, 0, .87), (0, 0, 1.0), True, .055),
}
for _s, _x in (("L", 1), ("R", -1)):
    HUMAN |= {
        f"shoulder.{_s}": ("chest", (.02 * _x, 0, .81), (.10 * _x, 0, .81), False, .035),
        f"upper_arm.{_s}": (f"shoulder.{_s}", (.10 * _x, 0, .81), (.12 * _x, .008, .64), True, .032),
        f"forearm.{_s}": (f"upper_arm.{_s}", (.12 * _x, .008, .64), (.13 * _x, -.005, .49), True, .026),
        f"hand.{_s}": (f"forearm.{_s}", (.13 * _x, -.005, .49), (.133 * _x, -.01, .41), True, .024),
        f"thigh.{_s}": ("hips", (.05 * _x, 0, .53), (.052 * _x, -.008, .29), False, .05),
        f"shin.{_s}": (f"thigh.{_s}", (.052 * _x, -.008, .29), (.052 * _x, .005, .045), True, .036),
        f"foot.{_s}": (f"shin.{_s}", (.052 * _x, .005, .045), (.052 * _x, -.09, .012), True, .026),
    }


def edit_bones(arm, bones: list[dict]) -> None:
    select_only(arm)
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        eb = arm.data.edit_bones
        for b in bones:
            e = eb.get(b["name"]) or eb.new(b["name"])
            if "head" in b:
                e.head = vec3(b["head"])
            if "tail" in b:
                e.tail = vec3(b["tail"])
            if b.get("parent"):
                p = eb.get(b["parent"])
                if not p:
                    raise ToolError(f"Bone '{b['name']}': parent '{b['parent']}' doesn't exist (list parents first)")
                if "head" not in b:
                    e.head = p.tail
                e.parent = p
                e.use_connect = bool(b.get("connect", False)) and (e.head - p.tail).length < 1e-4
            if "roll" in b:
                e.roll = math.radians(b["roll"])
            if e.length < 1e-5:
                raise ToolError(f"Bone '{b['name']}' has zero length: give it a head and a tail")
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")


@tool("armature")
def armature_create(name: str, bones: list[dict], location: list[float] | None = None) -> dict:
    """Create an armature from a bone list, or add/change bones if it already exists.

    bones: [{"name":"root","head":[0,0,0],"tail":[0,0,1]},{"name":"tip","parent":"root","tail":[0,0,2],"connect":true}]. head defaults to the parent's tail; roll in degrees
    """
    if name in bpy.data.objects:
        o = obj(name, "ARMATURE")
    else:
        o = link(bpy.data.objects.new(name, bpy.data.armatures.new(name)))
        o.location = vec3(location)
        o.show_in_front = True
    edit_bones(o, bones)
    for pb in o.pose.bones:
        pb.rotation_mode = "XYZ"
    return {**summary(o), "bones": [b.name for b in o.data.bones]}


@tool("armature")
def armature_chain(name: str, points: list[list[float]], ik: bool = False) -> dict:
    """Bone chain through points: tails, tentacles, ropes, snakes, fingers.

    ik: add an IK target empty at the tip
    """
    if len(points) < 2:
        raise ToolError("Give at least 2 points")
    bones = [{"name": f"{name}.{i + 1:02d}", "head": points[i], "tail": points[i + 1],
              **({"parent": f"{name}.{i:02d}", "connect": True} if i else {})} for i in range(len(points) - 1)]
    out = armature_create(name, bones)
    if ik:
        out["ik"] = ik_add(name, bones[-1]["name"], chain=len(bones))
    return out


def capsule(name: str, a: Vector, b: Vector, r: float, mat):
    import bmesh

    bm = bmesh.new()
    n = b - a
    ln = n.length
    bmesh.ops.create_uvsphere(bm, u_segments=20, v_segments=12, radius=r)
    for v in bm.verts:
        v.co.z = v.co.z + (ln if v.co.z > 1e-6 else 0)
    bm.transform(Matrix.Translation(a) @ n.to_track_quat("Z", "Y").to_matrix().to_4x4())
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.shade_smooth()
    o = link(bpy.data.objects.new(name, me))
    if mat:
        me.materials.append(mat)
    return o


@tool("armature")
def character_create(name: str = "Human", height: float = 1.8, body: bool = True, color: str | list[float] = "#c9ced6",
                     location: list[float] | None = None, ik: bool = True) -> dict:
    """Create a rigged humanoid ready to pose and animate. Faces -Y (towards the default front view).

    body: include a skinned mannequin mesh; false gives only the rig, to bind your own model
    ik: hand and foot IK controls named <name> IK hand.L etc. (influence starts at 0; pose_ik turns them on)
    """
    bones = [{"name": n, "parent": p, "head": [c * height for c in h], "tail": [c * height for c in t], "connect": c_}
             for n, (p, h, t, c_, _) in HUMAN.items()]
    armature_create(name, bones, location)
    arm = obj(name)
    out = {"armature": name, "bones": list(HUMAN)}
    if body:
        from .materials import ensure

        mat = ensure(f"{name} skin", {"color": color, "roughness": 0.55})
        parts = []
        for n, (_, h, t, _, r) in HUMAN.items():
            if n == "head":  # a skull, not a tube
                h, t = (0, -.005, .915), (0, -.012, .945)
            o = capsule(n, Vector(h) * height, Vector(t) * height, r * height, mat)
            o.vertex_groups.new(name=n).add(range(len(o.data.vertices)), 1, "REPLACE")
            parts.append(o)
        select_only(*parts, active=parts[0])
        bpy.ops.object.join()
        b = parts[0]
        b.name = f"{name} body"
        b.parent = arm
        b.modifiers.new("Armature", "ARMATURE").object = arm
        out["body"] = b.name
    if ik:
        for lim in ("hand", "foot"):
            for s in "LR":
                r = ik_add(name, f"{'forearm' if lim == 'hand' else 'shin'}.{s}", chain=2, target_name=f"{name} IK {lim}.{s}",
                           influence=0)
                out.setdefault("ik_targets", []).append(r["target"])
    update()
    return out


@tool("armature")
def armature_bind(mesh: str, armature: str, method: Literal["automatic", "envelope", "bone", "rigid"] = "automatic",
                  bone: str | None = None) -> dict:
    """Skin a mesh to an armature.

    method: automatic = heat weights (organic); rigid = each vertex follows its nearest bone (robots, props, broken meshes); bone = parent the whole object to one bone
    bone: for method bone
    """
    m, a = obj(mesh), obj(armature, "ARMATURE")
    if method == "bone":
        if not bone:
            raise ToolError("method 'bone' needs a bone name")
        find(a.data.bones, bone, "bone")
        mw = m.matrix_world.copy()
        m.parent, m.parent_type, m.parent_bone = a, "BONE", bone
        update()
        m.matrix_world = mw
        return {"mesh": mesh, "bone": bone}
    obj(mesh, "MESH")
    if method == "rigid":
        update()
        inv = a.matrix_world.inverted() @ m.matrix_world
        segs = [(b.name, b.head_local.copy(), b.tail_local.copy()) for b in a.data.bones if b.use_deform]
        groups = {n: m.vertex_groups.get(n) or m.vertex_groups.new(name=n) for n, _, _ in segs}

        def dist(p, h, t):
            d = t - h
            k = max(0, min(1, (p - h).dot(d) / d.length_squared))
            return (p - (h + d * k)).length

        for v in m.data.vertices:
            p = inv @ v.co
            groups[min(segs, key=lambda s: dist(p, s[1], s[2]))[0]].add([v.index], 1, "REPLACE")
        mw = m.matrix_world.copy()
        m.parent = a
        m.matrix_world = mw
        m.modifiers.new("Armature", "ARMATURE").object = a
    else:
        select_only(m, a, active=a)
        bpy.ops.object.parent_set(type="ARMATURE_AUTO" if method == "automatic" else "ARMATURE_ENVELOPE")
    used = {g.group for v in m.data.vertices for g in v.groups if g.weight > 0}
    if not used and method == "automatic":
        for x in [x for x in m.modifiers if x.type == "ARMATURE"]:
            m.modifiers.remove(x)
        raise ToolError("Automatic weights failed (non-manifold or overlapping mesh). Use method 'rigid', or run "
                        "modifier_add REMESH with apply first.")
    return {"mesh": mesh, "armature": armature, "weighted_groups": len(used)}


@tool("armature")
def pose_set(armature: str, bones: dict, frame: int | None = None, relative: bool = False) -> dict:
    """Pose bones, and keyframe them if a frame is given.

    bones: {"upper_arm.L": [0,0,45]} rotation in degrees on the bone's local axes, or {"hips": {"rotation":[..],"location":[..],"scale":[..]}}
    frame: insert keys at this frame
    relative: add to the current pose
    """
    a = obj(armature, "ARMATURE")
    for n, v in bones.items():
        pb = find(a.pose.bones, n, "bone")
        pb.rotation_mode = "XYZ"
        d = v if isinstance(v, dict) else {"rotation": v}
        if "rotation" in d:
            r = rad3(d["rotation"])
            pb.rotation_euler = [x + y for x, y in zip(pb.rotation_euler, r)] if relative else r
        if "location" in d:
            loc = Vector(vec3(d["location"]))
            pb.location = pb.location + loc if relative else loc
        if "scale" in d:
            pb.scale = vec3(d["scale"])
        if frame is not None:
            for k, p in (("rotation", "rotation_euler"), ("location", "location"), ("scale", "scale")):
                if k in d:
                    key(pb, p, frame)
    update()
    return {"armature": armature, "posed": list(bones), "frame": frame}


@tool("armature")
def pose_reset(armature: str, bones: list[str] | None = None, frame: int | None = None) -> dict:
    """Return bones to the rest pose, optionally keyframing it."""
    a = obj(armature, "ARMATURE")
    pbs = [find(a.pose.bones, b, "bone") for b in bones] if bones else list(a.pose.bones)
    for pb in pbs:
        pb.matrix_basis = Matrix()
        if frame is not None:
            key(pb, "rotation_euler", frame)
            key(pb, "location", frame)
    update()
    return {"reset": len(pbs)}


@tool("armature", mutates=False)
def pose_get(armature: str, changed_only: bool = True) -> dict:
    """Read the current pose in the format pose_set takes."""
    out = {}
    for pb in obj(armature, "ARMATURE").pose.bones:
        r = [round(math.degrees(x), 2) for x in pb.rotation_euler]
        loc = [round(x, 4) for x in pb.location]
        if not changed_only or any(r) or any(loc):
            out[pb.name] = {"rotation": r, "location": loc}
    return out


@tool("armature")
def pose_mirror(armature: str, frame: int | None = None) -> dict:
    """Swap the left and right sides of the current pose (.L and .R bones)."""
    a = obj(armature, "ARMATURE")
    old = {pb.name: (pb.rotation_euler.copy(), pb.location.copy()) for pb in a.pose.bones}
    for pb in a.pose.bones:
        n = pb.name
        other = n[:-1] + ("R" if n[-1] == "L" else "L") if n.endswith((".L", ".R")) else n
        if other in old:
            r, loc = old[other]
            pb.rotation_euler = (r.x, -r.y, -r.z)
            pb.location = (-loc.x, loc.y, loc.z)
            if frame is not None:
                key(pb, "rotation_euler", frame)
                key(pb, "location", frame)
    update()
    return {"mirrored": armature}


@tool("armature")
def ik_add(armature: str, bone: str, chain: int = 2, target_name: str | None = None, influence: float = 1) -> dict:
    """Add inverse kinematics: moving the target empty moves the limb.

    bone: last bone of the chain (forearm, shin)
    chain: number of bones to solve
    """
    a = obj(armature, "ARMATURE")
    pb = find(a.pose.bones, bone, "bone")
    update()
    t = link(bpy.data.objects.new(target_name or f"{armature} IK {bone}", None))
    t.empty_display_type, t.empty_display_size = "SPHERE", 0.05
    t.location = a.matrix_world @ pb.tail
    c = pb.constraints.new("IK")
    c.name, c.target, c.chain_count, c.influence = "IK", t, chain, influence
    update()
    return {"bone": bone, "target": t.name}


@tool("armature")
def pose_ik(armature: str, limb: str, location: list[float], frame: int | None = None, influence: float = 1) -> dict:
    """Reach a limb to a world position with IK and optionally keyframe it (place a hand, plant a foot).

    limb: bone holding the IK (forearm.L, shin.R) or hand.L / foot.R
    """
    a = obj(armature, "ARMATURE")
    limb = limb.replace("hand.", "forearm.").replace("foot.", "shin.")
    pb = find(a.pose.bones, limb, "bone")
    c = next((c for c in pb.constraints if c.type == "IK"), None)
    if not c:
        ik_add(armature, limb)
        c = pb.constraints["IK"]
    c.target.location = vec3(location)
    c.influence = influence
    if frame is not None:
        key(c.target, "location", frame)
        key(c, "influence", frame)
    update()
    tip = a.matrix_world @ pb.tail
    return {"limb": limb, "target": c.target.name, "reached": [round(x, 3) for x in tip],
            "error_m": round((tip - Vector(vec3(location))).length, 3)}


@tool("armature")
def walk_cycle(armature: str, start: int = 1, end: int = 120, stride: int = 24, speed: float | None = None,
               style: Literal["walk", "run", "sneak", "march"] = "walk") -> dict:
    """Give a character_create rig a looping locomotion cycle.

    stride: frames per two steps
    speed: metres/second forward travel (0 = on the spot; default suits the style)
    """
    a = obj(armature, "ARMATURE")
    if "thigh.L" not in a.pose.bones:
        raise ToolError("walk_cycle needs a rig made by character_create (or the same bone names)")
    leg, knee, arm_, elbow, lean, bob = {"walk": (26, 45, 24, 18, 3, .02), "run": (42, 85, 45, 85, 12, .05),
                                         "sneak": (22, 60, 12, 50, 22, .015), "march": (48, 80, 45, 12, 0, .03)}[style]
    h = max(b.tail_local.z for b in a.data.bones)
    for n in range(9):
        p = n / 8 * math.tau
        f = start + stride * n / 8
        pose = {"spine": [lean, 5 * math.sin(p), 0], "chest": [0, -9 * math.sin(p), 0],
                "hips": {"rotation": [0, 4 * math.sin(p), 0], "location": [0, bob * h * math.cos(2 * p) - bob * h, 0]}}
        for s, q in (("L", p), ("R", p + math.pi)):
            swing = math.sin(q)
            lift = max(0.0, math.cos(q))  # knee folds while the leg travels forward
            pose[f"thigh.{s}"] = [-(leg * swing) - (leg * .3 * lift), 0, 0]
            pose[f"shin.{s}"] = [4 + knee * lift, 0, 0]
            pose[f"foot.{s}"] = [-10 * swing, 0, 0]
            pose[f"upper_arm.{s}"] = [arm_ * swing, 0, 0]
            pose[f"forearm.{s}"] = [-elbow - 8 * max(0.0, -swing), 0, 0]
        for bn, v in pose.items():
            pb = a.pose.bones[bn]
            pb.rotation_mode = "XYZ"
            d = v if isinstance(v, dict) else {"rotation": v}
            pb.rotation_euler = rad3(d["rotation"])
            key(pb, "rotation_euler", f)
            if "location" in d:
                pb.location = d["location"]
                key(pb, "location", f)
    animation_loop(armature)
    s = bpy.context.scene
    v = speed if speed is not None else {"walk": 1.35, "run": 3.4, "sneak": .6, "march": 1.3}[style]
    if v:
        fwd = a.matrix_world.to_3x3() @ Vector((0, -1, 0))
        p0 = a.location.copy()
        key(a, "location", start)
        a.location = p0 + fwd.normalized() * v * (end - start) / (s.render.fps / s.render.fps_base)
        key(a, "location", end)
        set_interp(a, "location", "LINEAR")
        for fc in fcurves(a):
            if fc.data_path == "location":
                for m in list(fc.modifiers):
                    fc.modifiers.remove(m)
    s.frame_set(s.frame_current)
    return {"armature": armature, "style": style, "frames": [start, end], "speed": v}


@tool("armature")
def animation_transfer(source: str, target: str, bone_map: dict | None = None) -> dict:
    """Copy bone animation (e.g. imported BVH mocap) onto another rig through live rotation constraints.

    bone_map: {"target bone": "source bone"}; same-named bones map automatically
    """
    s, t = obj(source, "ARMATURE"), obj(target, "ARMATURE")
    m = {b.name: b.name for b in t.pose.bones if b.name in s.pose.bones} | (bone_map or {})
    if not m:
        raise ToolError(f"No matching bones. Pass bone_map. Source bones: {', '.join(b.name for b in s.pose.bones)}")
    for tb, sb in m.items():
        find(s.pose.bones, sb, "source bone")
        c = find(t.pose.bones, tb, "bone").constraints.new("COPY_ROTATION")
        c.target, c.subtarget, c.target_space, c.owner_space = s, sb, "LOCAL", "LOCAL"
    update()
    return {"mapped": len(m)}
