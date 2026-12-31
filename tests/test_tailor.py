"""Clothes made of real fabric, the jacket, barrel trousers and loafers, the trimmed beard and the undercoat."""

import bpy
import numpy as np
import pytest

from kinoforge.core.registry import ToolError


def values(o, name):
    a = o.data.attributes[name].data
    x = np.zeros(len(a))
    a.foreach_get("value", x)
    return x


def test_jacket_and_trousers(kf):
    kf.character_stylized(name="H", outfit="jacket", fabrics={"top": "herringbone", "bottom": "wool_check"}, extras=["barrel", "loafers", "trimmed"])
    objs = bpy.data.objects
    top = objs["H top"]
    front = values(top, "open_front") > 0
    v = np.array([q.co for q in top.data.vertices])
    assert front.any() and not front.all()
    assert abs(v[front, 0]).max() < .10 and "under" in top.data.materials[0].node_tree.nodes
    assert {"H loafer.L", "H loafer.R", "H ankle.L", "H beard"} <= set(objs.keys())
    trims = objs["H trims"]  # sewn to the cloth: every point follows some bone
    assert all(q.groups for q in trims.data.vertices)
    assert any(n.type == "TEX_IMAGE" for n in objs["H legs"].data.materials[0].node_tree.nodes)


def test_sweater_has_ribbed_bands_and_even_stitches(kf):
    kf.character_stylized(name="K", outfit="sweater", hair="long", fabrics={"top": "cable_knit", "bottom": "denim"})
    o = bpy.data.objects["K top"]
    band = values(o, "band") > 0
    assert .02 < band.mean() < .4
    me = o.data
    uv = np.zeros(len(me.loops) * 2)
    me.uv_layers[0].data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    ratio = []
    for p in list(me.polygons)[::37]:
        q = uv[p.loop_start:p.loop_start + p.loop_total]
        x, y = q[:, 0], q[:, 1]
        ratio.append(abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1))) / 2 / max(p.area, 1e-12))
    assert .5 < np.median(ratio) < 1.6  # the pattern keeps its size on the body


def test_unknown_fabric_is_refused(kf):
    with pytest.raises(ToolError, match="cable_knit"):
        kf.character_stylized(name="X", fabrics={"top": "velvet"})


@pytest.mark.parametrize("kind", ["cable_knit", "rib_knit", "jersey", "denim", "wool_check", "herringbone"])
def test_fabric_maps(kf, kind, tmp_path):
    r = kf.texture_maps(kind=kind, size=256, folder=str(tmp_path))
    assert r["seamless"] and {"color", "normal", "height", "roughness"} <= set(r["maps"])


def test_cardigan_puffer_and_accessories(kf):
    import bpy

    kf.character_stylized(name="Ann", hair="long", outfit="cardigan", fabrics={"top": "fine_knit", "bottom": "twill"}, extras=["wide", "earrings", "tucked", "plaid_scarf", "loafers"])
    kf.character_stylized(name="Bo", outfit="puffer", fabrics={"top": "nylon"}, extras=["trimmed"], location=[1, 0, 0])
    for n in ("Ann cuffs", "Ann earrings", "Ann scarf", "Ann trims", "Bo trims", "Bo beard"):
        assert n in bpy.data.objects, n
    top = bpy.data.objects["Ann top"].data
    seen = [top.vertices[i].co.z for i, a in enumerate(top.attributes["open_front"].data) if a.value > 0]
    assert seen and min(seen) > .75 * 1.72 * .8  # the ribbed top shows only in the V at the neck
    wrist = bpy.data.objects["Ann"].data.bones["hand.L"].head_local
    arm = bpy.data.objects["Ann arm.L"].data
    assert max((v.co - wrist).length for v in arm.vertices) < .35  # no arm left inside the sleeve to poke through
