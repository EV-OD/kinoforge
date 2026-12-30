"""Pack a built scene, one shot or a whole film, for the browser player.

    kinoforge run prototypes/live_preview/export.py stage.blend first_frame last_frame out_folder

Writes scene.json (what is where, when), data.bin (all numbers) and the texture pictures.
"""
import json
import math
import sys
import time
from pathlib import Path

import bpy
import numpy as np
from mathutils.kdtree import KDTree

src, f0, f1, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), Path(sys.argv[4])
T0 = time.time()
bpy.ops.wm.open_mainfile(filepath=src)
S = bpy.context.scene
S.frame_set(f0)
out.mkdir(parents=True, exist_ok=True)
FR = range(f0, f1 + 1)
blob, size = [], 0


def put(a):
    """Append an array to the binary file; returns [byte offset, count, type]."""
    global size
    a = np.ascontiguousarray(a)
    b = a.tobytes()
    b += b"\0" * (-len(b) % 4)
    r = [size, int(a.size), a.dtype.name]
    blob.append(b)
    size += len(b)
    return r


def mat4(m):
    return np.array(m, np.float32).T.ravel()  # column order, as three.js wants it


# ---- materials
images = {}


def picture(im, data=False):
    if im.name in images:
        return images[im.name]
    name = f"t{len(images)}.jpg"
    c = im.copy()
    w = 512 if data else 1024
    if c.size[0] > w:
        c.scale(w, w)
    c.file_format = "JPEG"
    c.filepath_raw = str(out / name)
    c.save(quality=88)
    bpy.data.images.remove(c)
    images[im.name] = name
    return images[im.name]


def principled(m):
    return next((n for n in m.node_tree.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled"), None) if m and m.node_tree else None


def ramp_of(sock):
    """[[position, r, g, b]...] when a colour ramp drives this socket."""
    n = sock.links[0].from_node if sock.links else None
    return [[e.position, *list(e.color)[:3]] for e in n.color_ramp.elements] if n and n.bl_idname == "ShaderNodeValToRGB" else None


def material(m):
    b = principled(m)
    if m and m.node_tree and "beam" in m.node_tree.nodes:
        return {"name": m.name, "beam": list(m.node_tree.nodes["beam"].inputs[0].default_value)[:3], "power": m.node_tree.nodes["power"].outputs[0].default_value, "nofog": True}
    d = {"name": m.name if m else "none", "color": [.5, .5, .5], "rough": .7}
    if not b:
        em = next((n for n in m.node_tree.nodes if n.bl_idname == "ShaderNodeEmission"), None) if m and m.node_tree else None
        if em:
            d["color"], d["emit"] = [0, 0, 0], [x * em.inputs[1].default_value for x in list(em.inputs[0].default_value)[:3]]
        return d
    d["color"] = [round(x, 4) for x in list(b.inputs["Base Color"].default_value)[:3]]
    if not b.inputs["Roughness"].links:
        d["rough"] = round(b.inputs["Roughness"].default_value, 3)
    k = b.inputs["Emission Strength"].default_value
    if k > 0:
        d["emit"] = [x * k for x in list(b.inputs["Emission Color"].default_value)[:3]]
    rp = ramp_of(b.inputs["Emission Color"])
    if rp and any(n.bl_idname == "ShaderNodeLayerWeight" for n in m.node_tree.nodes):
        d["rim"], d["emit"] = rp, [k] * 3  # colour depends on how much the surface faces us
    elif rp:
        d["core"], d["emit"] = rp, [k] * 3  # colour depends on the distance from a point
        mp = next(n for n in m.node_tree.nodes if n.bl_idname == "ShaderNodeMapping")
        d["core_at"], d["core_scale"] = list(mp.inputs["Location"].default_value), list(mp.inputs["Scale"].default_value)
    if not any(n.type == "GROUP" and n.node_tree and n.node_tree.name == "Jungle mist" for n in m.node_tree.nodes):
        d["nofog"] = True
    if b.inputs["Alpha"].default_value < 1 and not b.inputs["Alpha"].links:
        d["alpha"] = b.inputs["Alpha"].default_value
    if b.inputs["Transmission Weight"].default_value > .3:
        d["glass"] = True
    layers = []
    for n in m.node_tree.nodes:  # each layer is a set of maps: colour first, then normal
        if n.bl_idname == "ShaderNodeTexImage" and n.image and n.inputs["Vector"].links:
            mp = n.inputs["Vector"].links[0].from_node
            name = n.image.name
            if mp.bl_idname != "ShaderNodeMapping":
                continue
            sc = list(mp.inputs["Scale"].default_value)
            key = (n.projection, round(sc[0], 3))
            lay = next((q for q in layers if q["key"] == key), None)
            if not lay:
                lay = {"key": key, "box": n.projection == "BOX", "scale": round(sc[0], 4)}
                layers.append(lay)
            if n.image.colorspace_settings.name == "sRGB" and "map" not in lay:
                lay["map"] = picture(n.image)
            elif "_normal" in name and "normal" not in lay:
                lay["normal"] = picture(n.image, True)
            elif "_alpha" in name and n.outputs[0].links:
                lay["alpha"] = picture(n.image, True)
    for q in layers:
        q.pop("key")
    d["layers"] = [q for q in layers if "map" in q][:3]
    for i, q in enumerate(d["layers"][1:]):  # where moss or leaves cover the base: painted, or on whatever faces up
        N = m.node_tree.nodes
        ch = N.get(f"layer {i} channels")
        side = next((x.from_socket.name for x in m.node_tree.links if ch and x.from_node == ch and x.to_node.name == f"layer {i} ragged"), None)
        rg = N[f"layer {i} mask"].inputs
        q["mask"] = {"noise": N[f"layer {i} patches"].inputs["Scale"].default_value, "from": rg[1].default_value, "to": rg[2].default_value, "paint": side}
        d["paint"] = d.get("paint") or bool(side)
    if not d["layers"] and b.inputs["Base Color"].links:
        d["bake"] = True
    hs = next((n for n in m.node_tree.nodes if n.bl_idname == "ShaderNodeHueSaturation"), None)
    if hs and not hs.inputs["Value"].links:
        d["tint"] = [round(hs.inputs[q].default_value, 3) for q in ("Hue", "Saturation", "Value")]
    d["leaf"] = any(n.bl_idname == "ShaderNodeBsdfTranslucent" for n in m.node_tree.nodes)
    return d


mats, matdefs = {}, []


def mat_id(m):
    k = m.name if m else ""
    if k not in mats:
        mats[k] = len(matdefs)
        matdefs.append(material(m))
    return mats[k]


# ---- meshes

def baked(ob):
    """Colours of painted-by-nodes materials, as one colour per vertex."""
    me = ob.data
    if any(sl.material and matdefs[mat_id(sl.material)].get("paint") for sl in ob.material_slots):
        a = me.color_attributes.active_color
        q = np.empty(len(a.data) * 4, np.float32)
        a.data.foreach_get("color", q)
        q = q.reshape(-1, 4)[:, :3]
        if a.domain == "CORNER":
            vi = np.empty(len(me.loops), np.int32)
            me.loops.foreach_get("vertex_index", vi)
            v = np.zeros((len(me.vertices), 3), np.float32)
            v[vi] = q
            q = v
        return q
    if not any(sl.material and matdefs[mat_id(sl.material)].get("bake") for sl in ob.material_slots):
        return None
    a = me.color_attributes.get("live") or me.color_attributes.new("live", "FLOAT_COLOR", "POINT")
    me.color_attributes.active_color = a
    bpy.ops.object.select_all(action="DESELECT")
    ob.hide_set(False)
    ob.hide_render = ob.hide_viewport = False
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.bake(type="DIFFUSE", pass_filter={"COLOR"}, target="VERTEX_COLORS")
    c = np.empty(len(me.vertices) * 4, np.float32)
    me.color_attributes["live"].data.foreach_get("color", c)
    return c.reshape(-1, 4)[:, :3]


def corners(me):
    """Triangles with one vertex per distinct position, normal and UV."""
    me.calc_loop_triangles()
    nt = len(me.loop_triangles)
    li, vi, mi = np.empty(nt * 3, np.int32), np.empty(len(me.loops), np.int32), np.empty(nt, np.int32)
    me.loop_triangles.foreach_get("loops", li)
    me.loop_triangles.foreach_get("material_index", mi)
    me.loops.foreach_get("vertex_index", vi)
    nor = np.empty(len(me.loops) * 3, np.float32)
    me.corner_normals.foreach_get("vector", nor)
    nor = np.clip(np.round(nor.reshape(-1, 3) * 127), -127, 127).astype(np.int8)
    uv = np.zeros((len(me.loops), 2), np.float32)
    if me.uv_layers:
        q = np.empty(len(me.loops) * 2, np.float32)
        me.uv_layers[0].data.foreach_get("uv", q)
        uv = q.reshape(-1, 2)
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    key = np.concatenate([vi[:, None], nor.astype(np.int32), np.round(uv * 4096).astype(np.int32)], 1)
    key = np.ascontiguousarray(key).view(np.dtype((np.void, key.dtype.itemsize * key.shape[1]))).ravel()
    _, first, inv = np.unique(key, return_index=True, return_inverse=True)
    return {"v": vi[first], "pos": co.reshape(-1, 3)[vi[first]], "nor": nor[first], "uv": uv[first], "tri": inv.ravel()[li].reshape(-1, 3).astype(np.uint32), "mat": mi}


def pack(c, slots, color=None, extra=None):
    """One entry: shared vertices, and an index range per material."""
    order = np.argsort(c["mat"], kind="stable")
    tri, mt = c["tri"][order], c["mat"][order]
    groups = []
    for m in np.unique(mt):
        w = np.nonzero(mt == m)[0]
        groups.append([int(w[0] * 3), int(len(w) * 3), slots[min(m, len(slots) - 1)] if slots else mat_id(None)])
    n4 = np.zeros((len(c["nor"]), 4), np.int8)
    n4[:, :3] = c["nor"]
    lo, hi = c["pos"].min(0), c["pos"].max(0)
    mid = (lo + hi) / 2
    d = {"pos": put(c["pos"].astype(np.float32)), "nor": put(n4), "uv": put(c["uv"]), "index": put(tri.astype(np.uint32)), "groups": groups,
         "tris": len(tri), "mid": [float(x) for x in mid], "rad": float(np.linalg.norm(c["pos"] - mid, axis=1).max())}
    if color is not None:
        q = np.ones((len(c["v"]), 4), np.float32)
        q[:, :3] = color
        d["color"] = put((np.clip(q, 0, 1) ** .5 * 255).astype(np.uint8))  # square root keeps the darks
    d.update(extra or {})
    return d


bpy.context.scene.render.engine = "CYCLES"
S.cycles.samples, S.cycles.device, S.cycles.use_denoising = 1, "CPU", False
S.render.bake.margin = 0
temp = bpy.data.collections.new("live")
S.collection.children.link(temp)
meshes, mesh_ids, twins = [], {}, {}


def lookup(me):
    t = KDTree(len(me.vertices))
    for v in me.vertices:
        t.insert(v.co, v.index)
    t.balance()
    return t


def tiles(c, cell):
    """Cut big ground into squares, so most of it can be skipped."""
    q = np.floor(c["pos"][c["tri"]].mean(1)[:, :2] / cell).astype(int)
    _, k = np.unique(q, axis=0, return_inverse=True)
    for t in range(k.max() + 1):
        tr = c["tri"][k.ravel() == t]
        u, inv = np.unique(tr, return_inverse=True)
        yield {**{n: c[n][u] for n in ("v", "pos", "nor", "uv")}, "tri": inv.reshape(-1, 3), "mat": c["mat"][k.ravel() == t]}


def scenery(ob, whole=False):
    """Entries for one mesh used by plants, stones or ground: full, and lighter versions for far away."""
    k = ob.data.name if not ob.modifiers else ob.original.name
    if k in mesh_ids:
        return mesh_ids[k]
    me = bpy.data.meshes.new_from_object(ob, preserve_all_data_layers=True, depsgraph=bpy.context.evaluated_depsgraph_get())
    if not len(me.polygons):
        mesh_ids[k] = []
        return []
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    same = (len(me.polygons), np.round(co, 4).tobytes(), tuple(m.name if m else "" for m in me.materials))
    if same in twins:
        mesh_ids[k] = twins[same]
        return twins[same]
    t = bpy.data.objects.new("live " + k, me)
    temp.objects.link(t)
    slots = [mat_id(m) for m in me.materials]
    col = baked(t)
    c = corners(me)
    ids = []
    if len(c["tri"]) > 60000 and not whole:
        for part in tiles(c, 7.0):
            meshes.append({"name": k, "lods": [pack(part, slots, None if col is None else col[part["v"]])]})
            ids.append(len(meshes) - 1)
    else:
        lods = [pack(c, slots, None if col is None else col[c["v"]])]
        tree = None
        for ratio in () if whole else (.30, .08):
            if len(c["tri"]) * ratio < 24:
                break
            t.modifiers.clear()
            d = t.modifiers.new("d", "DECIMATE")
            d.ratio = ratio
            bpy.context.view_layer.update()
            dg = bpy.context.evaluated_depsgraph_get()
            lm = bpy.data.meshes.new_from_object(t.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
            if len(lm.polygons) < 8:
                break
            lc = corners(lm)
            lcol = None
            if col is not None:
                tree = tree or lookup(me)  # the lighter mesh takes the colour of the nearest original point
                lcol = col[[tree.find(q)[1] for q in lc["pos"]]]
            lods.append(pack(lc, slots, lcol))
        meshes.append({"name": k, "lods": lods})
        ids.append(len(meshes) - 1)
    mesh_ids[k] = twins[same] = ids
    return ids


# ---- what stands still
hero = next((o for o in S.objects if o.type == "ARMATURE" and o.get("kf_character")), None)
sets = [o for o in S.objects if o.instance_type == "COLLECTION"]
for o in sets:
    o.hide_viewport = o.hide_render = False
bpy.context.view_layer.update()
raw = []
for i in bpy.context.evaluated_depsgraph_get().object_instances:
    o = i.object
    if i.is_instance and o.type == "MESH":
        raw.append((o.original, i.parent.original.name if i.parent else "", mat4(i.matrix_world)))
groups = {}
for o, owner, m in raw:
    groups.setdefault((o.name, owner), []).append(m)
insts = {}
for (n, owner), ms in groups.items():
    o = bpy.data.objects[n]
    for mid in scenery(o.evaluated_get(bpy.context.evaluated_depsgraph_get())):
        insts.setdefault((mid, owner), []).extend(ms)
instances = [{"mesh": k[0], "set": k[1], "m": put(np.stack(v)), "n": len(v)} for k, v in insts.items()]
print("scenery", len(meshes), "meshes", sum(x["n"] for x in instances), "copies", round(time.time() - T0, 1), "s")
for o in sets:  # their places are known now; without them time runs much faster
    o.hide_viewport = True

# ---- what moves, glows and grows, frame by frame
TYPES = ("MESH", "CURVE")
cand = [o for o in S.objects if o.type in TYPES and o.instance_type == "NONE" and o.parent != hero and o.name.split()[0] != "live"]
growers = {o.name: None for o in cand if o.type == "CURVE" or ("Growth" in o.modifiers and o.modifiers["Growth"].node_group.animation_data)}
mv = {o.name: [None, []] for o in cand}  # first frame seen, matrices since then
gv = {n: [] for n in growers}
lamps = [o for o in S.objects if o.type == "LIGHT"]
arm_frames, keys_frames, cams, lights_f, set_f, fog, skies = [], [], [], [], [], [], []
bones = [b.name for b in hero.data.bones]
rest = {b.name: b.matrix_local.inverted() for b in hero.data.bones}
face = bpy.data.objects[hero["kf_face"]]
for o in S.objects:
    if o.parent == hero and o != face:
        o.hide_viewport = True  # only the bones matter here
kb = face.data.shape_keys.key_blocks
fogn = bpy.data.node_groups.get("Jungle mist")
wn = S.world.node_tree.nodes.get("sky")
glows = [m for m in bpy.data.materials if m.node_tree and m.users and m.node_tree.animation_data and (principled(m) or "beam" in m.node_tree.nodes)]
gl_f = {m.name: [] for m in glows}
ZERO = np.zeros(12, np.float32)


def m34(m):
    return np.array(m, np.float32)[:3].T.ravel()  # the last row is always 0 0 0 1


def focus(cam):
    """Distance that is sharp, and how fast things blur away from it (part of the picture height)."""
    d = cam.data.dof
    if not d.use_dof:
        return [0, 0]
    dist = d.focus_distance
    if d.focus_object:
        t = d.focus_object
        w = t.matrix_world @ t.pose.bones[d.focus_subtarget].matrix if d.focus_subtarget and t.pose else t.matrix_world
        dist = -(cam.matrix_world.inverted() @ w.translation).z
    f = cam.data.lens / 1000
    return [dist, f * f / (d.aperture_fstop * max(dist - f, .01)) / (cam.data.sensor_width / 1000 * 9 / 16)]


def hide_curve(o):  # a set hidden in the viewport no longer updates, so its own curve is asked
    act = o.animation_data and o.animation_data.action
    return next((c for la in act.layers for st in la.strips for bag in st.channelbags for c in bag.fcurves if c.data_path == "hide_render"), None) if act else None


set_hide = {o.name: hide_curve(o) for o in sets}
tick = time.time()
for f in FR:
    S.frame_set(f)
    for o in cand:
        q = mv[o.name]
        if o.hide_render:
            if q[0] is not None:
                q[1].append(ZERO)
            continue
        m = m34(o.matrix_world)
        if q[0] is None:
            if not m[:9].any():
                continue
            q[0] = f - f0
        q[1].append(m)
    for n in gv:
        o = bpy.data.objects[n]
        gv[n].append(o.data.bevel_factor_end if o.type == "CURVE" else o.modifiers["Growth"].node_group.nodes["grow"].outputs[0].default_value)
    for m in glows:
        if "beam" in m.node_tree.nodes:
            gl_f[m.name].append([m.node_tree.nodes["power"].outputs[0].default_value] * 6)
        else:
            b = principled(m)
            k, e = b.inputs["Emission Strength"].default_value, b.inputs["Emission Color"]
            gl_f[m.name].append([*([k] * 3 if e.links else [x * k for x in list(e.default_value)[:3]]), *list(b.inputs["Base Color"].default_value)[:3]])
    arm_frames.append(np.concatenate([m34(hero.matrix_world @ hero.pose.bones[b].matrix @ rest[b]) for b in bones]))
    keys_frames.append([k.value for k in kb[1:]])
    cam = S.camera
    cams.append([*map(float, mat4(cam.matrix_world)), 2 * math.atan(cam.data.sensor_width / 2 / cam.data.lens * 9 / 16), *focus(cam)])
    lights_f.append([[*map(float, mat4(q.matrix_world)), *[c * (0 if q.hide_render else q.data.energy) for c in q.data.color]] for q in lamps])
    set_f.append(next((n for n, c in set_hide.items() if not (c and c.evaluate(f) > .5)), ""))
    if fogn:
        n = fogn.nodes
        fog.append([n["density"].outputs[0].default_value, *list(n["low"].outputs[0].default_value)[:3], *list(n["high"].outputs[0].default_value)[:3]])
    if wn:
        skies.append([*list(wn.inputs[6].default_value)[:3], *list(wn.inputs[7].default_value)[:3]])
print("frames", len(FR), round(time.time() - tick, 1), "s")

cuts = sorted((m.frame, m.name.removeprefix("Cam "), m.camera) for m in S.timeline_markers if m.camera)
shots = [{"name": n, "from": max(a, f0) - f0, "to": min(cuts[i + 1][0] if i + 1 < len(cuts) else f1 + 1, f1 + 1) - f0} for i, (a, n, _) in enumerate(cuts)]
shots = [x for x in shots if x["to"] > x["from"]]
for x in shots:
    x["set"] = set_f[(x["from"] + x["to"]) // 2]


def seen(name):
    """The stretch of film in which a thing is on screen, as {from, n, m}."""
    a, ms = mv[name]
    if a is None:
        return None
    k = len(ms)
    while k and not ms[k - 1][:9].any():
        k -= 1
    if not k:
        return None
    fr = np.stack(ms[:k])
    still = np.abs(fr - fr[:1]).max() < 1e-5
    return {"from": a, "to": a + k, "m": put(fr[:1] if still else fr), "n": 1 if still else k}


moving, growing = [], []
for o in cand:
    if o.name in growers or o.type != "MESH":
        continue
    w = seen(o.name)
    if w:
        for mid in scenery(o.evaluated_get(bpy.context.evaluated_depsgraph_get()), whole=True):
            moving.append({"mesh": mid, "shadow": bool(o.visible_shadow), **w})
for n in growers:
    o, w = bpy.data.objects[n], seen(n)
    if not w:
        continue
    if o.type == "CURVE":
        o.data.animation_data_clear()
        o.data.bevel_factor_end = 1
        bpy.context.view_layer.update()
        me = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get()))
        pts = np.array([p.co[:3] for p in o.data.splines[0].points])
        fine = np.linspace(0, len(pts) - 1, len(pts) * 6)
        line = np.stack([np.interp(fine, np.arange(len(pts)), pts[:, i]) for i in range(3)], 1)
        tree = KDTree(len(line))
        for i, p in enumerate(line):
            tree.insert(p, i)
        tree.balance()
        near = np.array([tree.find(v.co)[1] for v in me.vertices])
        along, core, soft = (near / (len(line) - 1)).astype(np.float32), line[near].astype(np.float32), .012
    else:
        me = o.data.copy()
        along, core = np.empty(len(me.vertices), np.float32), np.empty(len(me.vertices) * 3, np.float32)
        me.attributes["along"].data.foreach_get("value", along)
        me.attributes["core"].data.foreach_get("vector", core)
        core, soft = core.reshape(-1, 3), .10
    c = corners(me)
    growing.append({**pack(c, [mat_id(m) for m in me.materials], None, {"along": put(along[c["v"]]), "core": put(core[c["v"]])}), "soft": soft, "grow": put(np.array(gv[n], np.float32)), "shadow": bool(o.visible_shadow), **w})
print("moving", len(moving), "growing", len(growing), round(time.time() - T0, 1), "s")

# ---- the character
char = []
for o in S.objects:
    if o.parent == hero:
        o.hide_viewport = False
S.frame_set(f0)
Hm = hero.matrix_world.inverted()
used = [i for i in range(len(kb) - 1) if max(k[i] for k in keys_frames) > .002]
for o in [q for q in S.objects if q.parent == hero and q.type == "MESH" and not q.hide_render]:
    me = o.data
    slots = [mat_id(m) for m in me.materials]
    if me.shape_keys:
        base = np.empty(len(me.vertices) * 3, np.float32)
        me.shape_keys.key_blocks[0].data.foreach_get("co", base)
    names = [g.name for g in o.vertex_groups]
    W, J = np.zeros((len(me.vertices), 4), np.float32), np.zeros((len(me.vertices), 4), np.uint8)
    for v in me.vertices:
        g = sorted(((x.weight, x.group) for x in v.groups if names[x.group] in rest), reverse=True)[:4]
        for i, (w, q) in enumerate(g):
            W[v.index, i], J[v.index, i] = w, bones.index(names[q])
    W /= np.maximum(W.sum(1, keepdims=True), 1e-6)
    t = bpy.data.objects.new("live c", me.copy())  # bake on an unposed copy
    if t.data.shape_keys:
        t.shape_key_clear()
        t.data.vertices.foreach_set("co", base)
    temp.objects.link(t)
    col = baked(t)
    c = corners(t.data)
    off = np.array(Hm @ o.matrix_world)
    c["pos"] = (c["pos"] @ off[:3, :3].T + off[:3, 3]).astype(np.float32)
    ex = {"joint": put(J[c["v"]]), "weight": put((W[c["v"]] * 255).round().astype(np.uint8)), "name": o.name}
    if o == face:
        ex["morphs"] = []
        for i in used:
            d = np.empty(len(me.vertices) * 3, np.float32)
            kb[i + 1].data.foreach_get("co", d)
            ex["morphs"].append(put((d - base).reshape(-1, 3)[c["v"]].astype(np.float32)))
        ex["morph_values"] = put(np.array([[k[i] for i in used] for k in keys_frames], np.float32))
    char.append(pack(c, slots, None if col is None else col[c["v"]], ex))
for o in [q for q in S.objects if q.parent == hero and q.type == "CURVES"]:  # hairs as flat ribbons
    n = len(o.data.curves)
    k = len(o.data.points) // n
    p, r, tn = np.empty(n * k * 3, np.float32), np.empty(n * k, np.float32), np.full(n, .5, np.float32)
    o.data.attributes["position"].data.foreach_get("vector", p)
    o.data.attributes["radius"].data.foreach_get("value", r)
    if "tone" in o.data.attributes:
        o.data.attributes["tone"].data.foreach_get("value", tn)
    p, r = p.reshape(n, k, 3), r.reshape(n, k)
    pick = np.arange(0, n, 2)
    ks = np.linspace(0, k - 1, 7).round().astype(int)
    p, r, tn = p[pick][:, ks], r[pick][:, ks] * 1.9, tn[pick]
    mw = np.array(rest[o.parent_bone].inverted() @ hero.pose.bones[o.parent_bone].matrix.inverted() @ Hm @ o.matrix_world)
    p = p @ mw[:3, :3].T + mw[:3, 3]
    tan = np.gradient(p, axis=1)
    tan /= np.linalg.norm(tan, axis=2, keepdims=True) + 1e-9
    mid = p[:, :1].mean((0, 1)) if o.parent_bone == "head" else p.mean((0, 1))
    outw = p - mid
    outw -= tan * (outw * tan).sum(2, keepdims=True)
    outw /= np.linalg.norm(outw, axis=2, keepdims=True) + 1e-9
    side = np.cross(tan, outw)
    v = np.stack([p - side * r[..., None], p + side * r[..., None]], 2).reshape(-1, 3).astype(np.float32)
    nn = np.repeat(outw[:, :, None] + 0, 2, 2)
    nn[:, :, 0] -= side * .5
    nn[:, :, 1] += side * .5
    nn = (nn / np.linalg.norm(nn, axis=3, keepdims=True) * 127).reshape(-1, 3).astype(np.int8)
    m = len(pick)
    a = (np.arange(m)[:, None] * 14 + np.arange(6)[None] * 2).ravel()
    tri = np.concatenate([np.stack([a, a + 1, a + 3], 1), np.stack([a, a + 3, a + 2], 1)]).astype(np.uint32)
    mt = o.data.materials[0]
    ramp = next(q for q in mt.node_tree.nodes if q.bl_idname == "ShaderNodeMix" and q.data_type == "RGBA" and q.inputs[7].links == () or (q.bl_idname == "ShaderNodeMix" and not q.inputs[7].links))
    lo, hi = (np.array(ramp.inputs[q].default_value[:3]) for q in (6, 7))
    al = np.interp(np.linspace(0, 1, 7), [0, .45, 1], [.5, 1, 1])
    co = ((lo + (hi - lo) * tn[:, None])[:, None] * al[None, :, None])[:, :, None].repeat(2, 2).reshape(-1, 3)
    J = np.zeros((len(v), 4), np.uint8)
    J[:, 0] = bones.index(o.parent_bone)
    W = np.zeros((len(v), 4), np.uint8)
    W[:, 0] = 255
    mid_ = mat_id(mt)
    matdefs[mid_].update(bake=True, rough=.5, hair=True)
    char.append(pack({"v": np.arange(len(v)), "pos": v, "nor": nn, "uv": np.zeros((len(v), 2), np.float32), "tri": tri, "mat": np.zeros(len(tri), int)}, [mid_], co, {"joint": put(J), "weight": put(W), "name": o.name}))
print("character", len(char), "parts", sum(c["tris"] for c in char), "triangles", round(time.time() - T0, 1), "s")

doc = {"fps": S.render.fps, "frames": len(FR), "first": f0, "shots": shots, "materials": matdefs, "meshes": meshes, "instances": instances, "moving": moving, "growing": growing,
       "character": char, "bones": len(bones), "bone_frames": put(np.stack(arm_frames)), "camera": put(np.array(cams, np.float32)), "fog": put(np.array(fog, np.float32)),
       "sky": put(np.array(skies, np.float32)), "glows": {str(mats[n]): put(np.array(v, np.float32)) for n, v in gl_f.items() if n in mats},
       "lights": [{"name": q.name, "type": q.data.type, "shadow": bool(q.data.use_shadow)} for q in lamps],
       "light_frames": put(np.array(lights_f, np.float32)), "exposure": S.view_settings.exposure}
(out / "data.bin").write_bytes(b"".join(blob))
(out / "scene.json").write_text(json.dumps(doc, default=float))
print("DONE", round(size / 1e6, 1), "MB data,", len(images), "pictures,", round(time.time() - T0, 1), "s")
