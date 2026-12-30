"""Plants, cut-out textures, layered materials, growing vines, and movement that isn't mechanical."""

import math

import bpy
import numpy as np
import pytest

from kinoforge.core.registry import ToolError


def verts(o):
    e = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = e.to_mesh()
    v = np.array([p.co for p in me.vertices])
    e.to_mesh_clear()
    return v


@pytest.mark.parametrize("kind", ["fern", "broadleaf", "bush", "grass", "liana", "fallen_leaves", "boulder", "mushrooms", "tree"])
def test_plants(kf, kind):
    r = kf.plant_create(kind=kind, name="P", seed=2)
    o = bpy.data.objects[r["object"]]
    assert np.isfinite(verts(o)).all() and 20 < r["polygons"] < 12000
    assert all(m and m.node_tree for m in o.data.materials) and o.data.uv_layers
    with pytest.raises(ToolError, match="exists"):
        kf.plant_create(kind=kind, name="P")


def test_seeds_give_other_plants(kf):
    a, b, c = (verts(bpy.data.objects[kf.plant_create(kind="bush", name=n, seed=s)["object"]]) for n, s in (("a", 1), ("b", 1), ("c", 2)))
    assert np.allclose(a, b) and not np.allclose(a, c)


@pytest.mark.parametrize("kind", ["leaf", "heart_leaf", "fern", "foliage"])
def test_cutouts_have_an_outline(kf, tmp_path, kind):
    from test_tools import pixels

    r = kf.texture_maps(kind=kind, size=128, folder=str(tmp_path))
    a = pixels(r["maps"]["alpha"])[..., 0]
    assert not r["seamless"] and .1 < (a > .5).mean() < .8 and a[:, 0].max() < .5


@pytest.mark.parametrize("kind", ["bark", "moss", "forest_floor", "mud", "vine"])
def test_new_ground_and_bark_maps_tile(kf, tmp_path, kind):
    from test_tools import pixels

    h = pixels(kf.texture_maps(kind=kind, size=128, folder=str(tmp_path))["maps"]["height"])[..., 0]
    for ax in (0, 1):
        seam = abs(np.take(h, 0, ax) - np.take(h, -1, ax)).mean()
        assert seam < abs(np.diff(h, axis=ax)).mean() * 4


def test_moss_layer_changes_the_material(kf):
    kf.object_add(shape="sphere", name="S")
    kf.material_maps(material="Rock", kind="stone", objects=["S"])
    assert kf.material_layer(material="Rock", kind="moss", where="up")["layer"] == 0
    assert kf.material_layer(material="Rock", kind="mud", where="noise")["layer"] == 1
    nt = bpy.data.materials["Rock"].node_tree
    b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    assert b.inputs["Base Color"].links[0].from_node.name == "layer 1 color mix"
    with pytest.raises(ToolError):
        kf.material_layer(material="Nope", kind="moss")


def test_vine_grows(kf):
    pts = [[.3 * math.cos(t * 9), .3 * math.sin(t * 9), t] for t in np.linspace(0, 1, 40)]
    kf.vine_create(name="V", points=pts, radius=.03, grow_start=10, grow_end=50)
    o, top = bpy.data.objects["V"], []
    for f in (1, 30, 60):
        bpy.context.scene.frame_set(f)
        v = verts(o)
        c = v - v.mean(0)
        top.append((v[:, 2].max(), np.abs(c).sum()))
    # before growing it is folded into its thin core; afterwards it has its full body
    full = np.array([p.co for p in o.data.vertices])
    bpy.context.scene.frame_set(1)
    assert np.linalg.norm(verts(o) - full, axis=1).max() > .02
    bpy.context.scene.frame_set(60)
    assert np.linalg.norm(verts(o) - full, axis=1).max() < 1e-3


def hips(kf, name, human):
    kf.character_stylized(name=name, age="child", hair="pigtails", extras=["scarf"])
    r = kf.walk_to(character=name, to=[[0, -4]], tweak={"human": human, "seed": 3})
    a, p = bpy.data.objects[name], []
    for f in range(r["start"], r["end"] + 1):
        bpy.context.scene.frame_set(f)
        p.append([*(a.matrix_world @ a.pose.bones["hips"].head), *[a.pose.bones[f"foot.{s}"].tail.z for s in "LR"]])
    return r, np.array(p)


def test_human_walk_is_uneven_but_feet_hold(kf):
    r0, stiff = hips(kf, "Robot", 0)
    r1, human = hips(kf, "Girl", 1)
    assert r0["foot_error_m"] < .02 and r1["foot_error_m"] < .02

    def unevenness(p):  # how much one stride differs from the next, in the middle of the walk
        d = np.linalg.norm(np.diff(p[:, :2], axis=0), axis=1)[12:-12]
        return d.std() / d.mean()
    assert unevenness(human) > unevenness(stiff) * 1.1


def test_spring_bones_swing_and_settle(kf):
    kf.character_stylized(name="T", age="child", hair="pigtails", extras=["scarf"])
    r = kf.walk_to(character="T", to=[[0, -3]])
    end = r["end"] + 72
    s = kf.spring_bones(character="T", start=r["start"], end=end)
    assert {"scarf.1", "hair.L"} <= set(s["bones"])
    a, ang = bpy.data.objects["T"], []
    for f in range(r["start"], end + 1):
        bpy.context.scene.frame_set(f)
        ang.append(math.degrees(a.pose.bones["hair.L"].matrix_basis.to_quaternion().angle))
    ang = np.array(ang)
    assert np.isfinite(ang).all() and 2 < np.ptp(ang) < 80
    assert np.ptp(ang[-12:]) < 2  # at rest again
