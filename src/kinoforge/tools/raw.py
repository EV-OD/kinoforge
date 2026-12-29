"""Direct engine access: every Blender property, operator and Python call."""

from __future__ import annotations

import contextlib
import io
import traceback
from pathlib import Path
from typing import Any

import bpy

from ..core.engine import engine
from ..core.plugins import interpreter, run_external
from ..core.registry import ToolError, tool
from ..core.util import existing


def scope() -> dict:
    import math

    import mathutils

    from ..client import Local

    s = bpy.context.scene
    return {"bpy": bpy, "C": bpy.context, "D": bpy.data, "scene": s, "math": math, "mathutils": mathutils,
            "Vector": mathutils.Vector, "kf": Local(engine), "engine": engine}


def simplify(v: Any, depth: int = 0) -> Any:
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, dict):
        return {str(k): simplify(x, depth + 1) for k, x in list(v.items())[:200]}
    if isinstance(v, (list, tuple, set)) or type(v).__name__ in ("Vector", "Euler", "Quaternion", "Color", "bpy_prop_array", "Matrix"):
        return [simplify(x, depth + 1) for x in list(v)[:1000]]
    if type(v).__name__ == "bpy_prop_collection" or hasattr(v, "foreach_get"):
        return [getattr(x, "name", repr(x)) for x in list(v)[:200]]
    if isinstance(v, bpy.types.ID):
        return f"<{type(v).__name__} {v.name}>"
    return repr(v)


def evaluate(path: str) -> Any:
    try:
        return eval(path, scope())  # noqa: S307 - same trust level as the python tool
    except Exception as e:
        raise ToolError(f"Can't read {path}: {type(e).__name__}: {e}") from None


@tool("engine")
def python(code: str) -> dict:
    """Run Python inside the engine with full Blender access. Anything not covered by another tool can be done here.

    code: names available: bpy, C (context), D (data), scene, Vector, math and kf (every tool, e.g. kf.object_add(shape="cube")). Assign to `result` to return a value
    """
    ns = scope()
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            exec(compile(code, "<kinoforge>", "exec"), ns)  # noqa: S102
    except ToolError:
        raise
    except Exception:
        tb = traceback.format_exc().split('File "<kinoforge>"', 1)[-1]
        raise ToolError(f'Script error at{tb}\n{out.getvalue()[-1500:]}'.strip()) from None
    bpy.context.view_layer.update()
    return {"result": simplify(ns.get("result")), "output": out.getvalue()[-8000:]}


@tool("engine", main=False)
def script_run(path: str, args: list[str] | None = None, timeout: float = 600) -> Any:
    """Run a script file in any language: .py (inside the engine), .js .ts .sh .rb .lua .go .pl or any executable.
    Other languages talk to the live scene through KINOFORGE_URL / KINOFORGE_TOKEN (JS SDK: $KINOFORGE_SDK/kinoforge.mjs), or
    simply print {"calls":[{"tool":"object_add","args":{...}}]} as their last line.

    timeout: seconds
    """
    p = Path(existing(path))
    if p.suffix == ".py":
        code = p.read_text()
        head = f"import sys; sys.argv = {[str(p), *(args or [])]!r}; __file__ = {str(p)!r}\n"
        return engine.call("python", {"code": head + code})
    return run_external([*interpreter(p), *(args or [])], {"args": args or []}, p.parent, timeout)


@tool("engine", mutates=False)
def raw_get(path: str) -> Any:
    """Read any engine value by Python path, e.g. "scene.eevee.taa_render_samples" or "D.objects['Cube'].data.vertices[0].co"."""
    return simplify(evaluate(path))


@tool("engine")
def raw_set(path: str, value: Any) -> Any:
    """Set any engine property by Python path, e.g. "scene.cycles.max_bounces" = 4.

    value: JSON value; for object/material references pass {"ref": "D.objects['Cube']"}
    """
    owner, _, attr = path.rpartition(".")
    if not owner:
        raise ToolError("Path needs an owner, e.g. scene.render.fps")
    if isinstance(value, dict) and set(value) == {"ref"}:
        value = evaluate(value["ref"])
    try:
        if attr.endswith("]"):
            evaluate(path.rpartition("[")[0])[eval(attr.rpartition("[")[2][:-1])] = value  # noqa: S307
        else:
            o = evaluate(owner)
            if not hasattr(o, attr):
                raise ToolError(f"{owner} has no '{attr}'. Use raw_describe to list settings.")
            setattr(o, attr, value)
    except (TypeError, AttributeError, ValueError) as e:
        raise ToolError(f"Can't set {path}: {e}") from None
    return {path: simplify(evaluate(path))}


@tool("engine", mutates=False)
def raw_describe(path: str, contains: str = "") -> list:
    """List every setting of an engine object: name, type, value, range, choices.

    path: e.g. "scene.eevee", "scene.cycles", "scene.render", "D.materials['Gold']", "scene.view_settings"
    contains: filter by name
    """
    o = evaluate(path)
    if not hasattr(o, "bl_rna"):
        raise ToolError(f"{path} is a plain value: {simplify(o)}")
    out = []
    for p in o.bl_rna.properties:
        if p.identifier == "rna_type" or contains.lower() not in f"{p.identifier} {p.name}".lower():
            continue
        try:
            d = {"name": p.identifier, "type": p.type.lower(), "value": simplify(getattr(o, p.identifier)), "help": p.description}
        except Exception:  # noqa: BLE001 - some getters need UI context
            continue
        if p.is_readonly:
            d["readonly"] = True
        if p.type == "ENUM":
            d["choices"] = [e.identifier for e in p.enum_items]
        elif p.type in ("INT", "FLOAT"):
            d["range"] = [p.soft_min, p.soft_max]
        out.append(d)
    return out


@tool("engine")
def operator(name: str, args: dict | None = None, active: str | None = None, selected: list[str] | None = None,
             mode: str | None = None) -> dict:
    """Run any Blender operator, e.g. name "mesh.bevel" with mode "EDIT" (all geometry is selected on entering edit mode).

    active: object to make active
    selected: objects to select
    mode: OBJECT, EDIT, POSE, SCULPT... entered for the call and left afterwards
    """
    from ..core.util import obj, select_only

    group, _, op = name.removeprefix("bpy.ops.").partition(".")
    fn = getattr(getattr(bpy.ops, group, None), op, None)
    try:
        fn.get_rna_type()
    except Exception:
        raise ToolError(f"No operator '{name}'") from None
    if active or selected:
        sel = [obj(n) for n in selected or [active]]
        select_only(*sel, active=obj(active) if active else sel[-1])
    entered = False
    try:
        if mode and mode != "OBJECT":
            bpy.ops.object.mode_set(mode=mode)
            entered = True
            if mode == "EDIT" and bpy.context.object.type == "MESH":
                bpy.ops.mesh.select_all(action="SELECT")
        res = fn(**(args or {}))
    except TypeError as e:
        props = [p.identifier for p in fn.get_rna_type().properties if p.identifier != "rna_type"]
        raise ToolError(f"{e}. Arguments: {', '.join(props)}") from None
    finally:
        if entered:
            bpy.ops.object.mode_set(mode="OBJECT")
    return {"operator": name, "status": sorted(res)}


@tool("engine", mutates=False)
def operator_search(query: str, limit: int = 40) -> list:
    """Find Blender operators by name, with their arguments."""
    out = []
    for g in dir(bpy.ops):
        for op in dir(getattr(bpy.ops, g)):
            full = f"{g}.{op}"
            if all(w in full for w in query.lower().split()):
                t = getattr(getattr(bpy.ops, g), op).get_rna_type()
                out.append({"name": full, "help": t.description,
                            "args": [p.identifier for p in t.properties if p.identifier != "rna_type"][:25]})
                if len(out) >= limit:
                    return out
    return out
