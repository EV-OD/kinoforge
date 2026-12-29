"""Extend the studio: tools, presets, assets, plugins, skills, and control of the editor itself."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Literal

from ..core.engine import engine
from ..core.paths import user_dir
from ..core.plugins import plugins
from ..core.registry import ToolError, registry, tool

EXT = {"python": "py", "javascript": "js", "typescript": "ts", "bash": "sh", "ruby": "rb", "lua": "lua", "go": "go", "perl": "pl"}


def slug(s: str) -> str:
    out = re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")
    if not out:
        raise ToolError("Name needs at least one letter or digit")
    return out


@tool("extend", mutates=False, main=False)
def tool_search(query: str = "", category: str = "") -> list:
    """Find tools by keyword or category. Returns names and one-line descriptions."""
    return [{"name": t.name, "category": t.category, "description": t.description.split("\n")[0]}
            for t in registry.search(query, category)]


@tool("extend", mutates=False, main=False)
def tool_describe(name: str) -> dict:
    """Full schema of one tool."""
    return registry.get(name).public()


@tool("extend", main=False)
def batch(calls: list[dict], stop_on_error: bool = True) -> list:
    """Run many tool calls in one go: far faster than calling one by one.

    calls: [{"tool":"object_add","args":{"shape":"cube"}}, ...]
    """
    out: list = []
    for i, c in enumerate(calls):
        try:
            out.append(engine.call(c.get("tool", ""), c.get("args")))
        except ToolError as e:
            if stop_on_error:
                raise ToolError(f"Call {i + 1} ({c.get('tool')}) failed, {i} succeeded: {e}") from None
            out.append({"error": str(e)})
    return out


@tool("extend", mutates=False)
def tool_create(name: str, language: Literal["python", "javascript", "typescript", "bash", "ruby", "lua", "go", "perl"],
                code: str, description: str, params: dict | None = None, required: list[str] | None = None,
                overwrite: bool = False) -> dict:
    """Create a new permanent tool. It appears at once in MCP, CLI, scripts and the editor.

    code: python: the function body, using bpy, kf and its parameters by name, ending in `return ...`. Other languages: a program that reads {"args":{...}} JSON on stdin and prints one JSON line; {"calls":[{"tool":..,"args":..}]} runs tools
    params: JSON-schema properties, e.g. {"count":{"type":"integer","default":5,"description":"copies"}}
    """
    n = slug(name)
    if n in registry.tools and (registry.tools[n].source == "builtin" or not overwrite):
        raise ToolError(f"Tool '{n}' already exists" + ("" if registry.tools[n].source == "builtin" else ": pass overwrite"))
    d = user_dir("plugins", f"tool_{n}")
    params, required = params or {}, required or []
    if language == "python":
        if any(not k.isidentifier() for k in params):
            raise ToolError("Parameter names must be valid identifiers")
        body = "\n".join("    " + line for line in code.splitlines()) or "    pass"
        sig = ", ".join([*required, *(f"{k}={v.get('default')!r}" for k, v in params.items() if k not in required)])
        (d / "tool.py").write_text(
            "import bpy\nfrom kinoforge.core.registry import Tool, registry\nfrom kinoforge.core.engine import engine\n"
            f"from kinoforge.client import Local\n\nkf = Local(engine)\n\n\ndef {n}({sig}):\n{body}\n\n\n"
            f"registry.add(Tool({n!r}, {n}, {description!r}, "
            f"{ {'type': 'object', 'properties': params, 'required': required, 'additionalProperties': False}!r}, "
            f"'custom', True, True, registry.source))\n")
        meta = f'name = "tool_{n}"\nversion = "1"\ndescription = {json.dumps(description)}\nmodule = "tool"\n'
    else:
        f = f"tool.{EXT[language]}"
        (d / f).write_text(code)

        def toml(v):
            if isinstance(v, dict):
                return "{" + ", ".join(f"{json.dumps(k)} = {toml(x)}" for k, x in v.items() if x is not None) + "}"
            return "[" + ", ".join(toml(x) for x in v) + "]" if isinstance(v, list) else json.dumps(v)

        meta = (f'name = "tool_{n}"\nversion = "1"\ndescription = {json.dumps(description)}\n\n[[tools]]\nname = "{n}"\n'
                f'category = "custom"\ndescription = {json.dumps(description)}\ncommand = "{f}"\nparams = {toml(params)}\n'
                f"required = {toml(required)}\n")
    (d / "plugin.toml").write_text(meta)
    info = plugins.load(d)
    if info["error"]:
        shutil.rmtree(d)
        plugins.unload(info["name"])
        raise ToolError(f"Tool did not load: {info['error']}")
    engine.touch()
    return {"tool": n, "path": str(d)}


@tool("extend", mutates=False)
def plugin_manage(action: Literal["list", "reload", "install", "remove", "scaffold"], source: str | None = None) -> Any:
    """Manage plugins: bundles of tools, presets, assets, render engines and editor panels. Plugins run with your permissions, so install only code you trust.

    source: install: a folder or git URL; remove/scaffold: plugin name
    """
    if action == "reload":
        plugins.load_all()
    elif action != "list" and not source:
        raise ToolError(f"{action} needs source")
    elif action == "install":
        if re.match(r"^(https://|git@|ssh://)", source):
            name = slug(source.rstrip("/").removesuffix(".git").rsplit("/", 1)[-1])
            dst = user_dir("plugins") / name
            if dst.exists():
                raise ToolError(f"Plugin '{name}' is already installed")
            p = subprocess.run(["git", "clone", "--depth", "1", "--", source, str(dst)], capture_output=True, text=True)
            if p.returncode:
                raise ToolError(p.stderr.strip())
        else:
            src = Path(source).expanduser().resolve()
            if not (src / "plugin.toml").exists():
                raise ToolError(f"No plugin.toml in {src}")
            dst = user_dir("plugins") / src.name
            if dst.exists():
                raise ToolError(f"Plugin '{src.name}' is already installed")
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns(".git", "node_modules", "__pycache__"))
        if not (dst / "plugin.toml").exists():
            shutil.rmtree(dst)
            raise ToolError("That repository has no plugin.toml at its root")
        plugins.load(dst)
    elif action == "remove":
        info = plugins.loaded.get(source)
        if not info:
            raise ToolError(f"No plugin '{source}'")
        p = Path(info["path"])
        if p.parent != user_dir("plugins"):
            raise ToolError("Only plugins in your user folder can be removed")
        plugins.unload(source)
        shutil.rmtree(p)
    elif action == "scaffold":
        n = slug(source)
        d = user_dir("plugins", n)
        if (d / "plugin.toml").exists():
            raise ToolError(f"{d} already exists")
        (d / "presets").mkdir(exist_ok=True)
        (d / "plugin.toml").write_text(
            f'name = "{n}"\nversion = "0.1.0"\ndescription = "What it does"\nmodule = "tools"\n\n'
            '[[panels]]\ntitle = "My panel"\nfile = "panel.html"\n')
        (d / "tools.py").write_text(
            'import bpy\n\n\ndef register(api):\n    @api.tool("custom")\n'
            f'    def {n}_hello(count: int = 3) -> dict:\n        """Add a row of cubes.\n\n        count: how many\n        """\n'
            '        return [api.call("object_add", {"shape": "cube", "location": [i * 1.5, 0, 0.5]}) for i in range(count)]\n\n'
            '    @api.engine("flat", "Example custom render engine")\n'
            '    def flat(scene, frame, path, width, height):\n'
            '        img = bpy.data.images.new("flat", width, height)\n        img.generated_color = (0.1, 0.3, 0.6, 1)\n'
            '        img.filepath_raw, img.file_format = path, "PNG"\n        img.save()\n        bpy.data.images.remove(img)\n')
        (d / "panel.html").write_text(
            '<!doctype html><link rel="stylesheet" href="/panel.css"><script type="module">\n'
            'import { kf } from "/sdk/kinoforge.mjs";\n'
            f'document.querySelector("button").onclick = () => kf.{n}_hello({{ count: 5 }});\n</script>\n<button>Add 5 cubes</button>\n')
        plugins.load(d)
    engine.touch()
    out = [{k: v for k, v in i.items()} for i in plugins.loaded.values()]
    return {"plugins": out, "engines": list(plugins.engines), "folder": str(user_dir("plugins"))}


# ---- presets: parameterised macros of tool calls

def macros() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for source, folder in plugins.folders("presets"):
        for f in sorted(folder.glob("*.json")):
            if f.name == "materials.json":
                continue
            data = json.loads(f.read_text())
            for m in data if isinstance(data, list) else [data]:
                out[m["name"]] = {**m, "source": source}
    return out


def fill(v: Any, params: dict) -> Any:
    if isinstance(v, str):
        m = re.fullmatch(r"\$\{(\w+)\}", v)
        if m:
            return params[m.group(1)]
        return re.sub(r"\$\{(\w+)\}", lambda m: str(params[m.group(1)]), v)
    if isinstance(v, list):
        return [fill(x, params) for x in v]
    if isinstance(v, dict):
        return {k: fill(x, params) for k, x in v.items()}
    return v


@tool("extend", mutates=False)
def preset_list(kind: Literal["all", "material", "macro"] = "all") -> dict:
    """List presets: materials (use with material_set or any material argument) and macros (lighting rigs, looks, whole scenes)."""
    from .materials import material_presets

    out: dict = {}
    if kind in ("all", "material"):
        out["materials"] = list(material_presets())
    if kind in ("all", "macro"):
        out["macros"] = [{"name": k, "description": v.get("description", ""), "params": v.get("params", {}), "source": v["source"]}
                         for k, v in macros().items()]
    return out


@tool("extend", main=False)
def preset_apply(name: str, params: dict | None = None) -> dict:
    """Run a macro preset.

    params: overrides for the preset's parameters
    """
    m = engine.run(macros).get(name)
    if not m:
        raise ToolError(f"No preset '{name}'. Presets: {', '.join(macros())}")
    p = {**m.get("params", {}), **(params or {})}
    bad = [k for k in params or {} if k not in m.get("params", {})]
    if bad:
        raise ToolError(f"'{name}' has no parameter {', '.join(bad)}. It takes: {', '.join(m.get('params', {})) or 'none'}")
    missing = [k for k, v in p.items() if v is None]
    if missing:
        raise ToolError(f"'{name}' needs: {', '.join(missing)}")
    return {"preset": name, "results": batch(fill(m["steps"], p))}


@tool("extend", mutates=False)
def preset_save(name: str, description: str = "", steps: list[dict] | None = None, params: dict | None = None,
                material: str | None = None) -> dict:
    """Save a reusable preset.

    steps: macro steps [{"tool":..,"args":..}]; write "${param}" where a parameter goes
    params: parameter defaults; null = required
    material: instead of steps, save this scene material's look as a material preset
    """
    n = slug(name)
    d = user_dir("presets")
    if material:
        import bpy

        from ..core.util import find
        from .materials import SOCKETS, principled

        b = principled(find(bpy.data.materials, material, "material"))
        vals = {}
        for k, s in SOCKETS.items():
            v = b.inputs[s].default_value
            vals[k] = [round(x, 4) for x in v][:3] if hasattr(v, "__len__") else round(v, 4)
        f = d / "materials.json"
        data = json.loads(f.read_text()) if f.exists() else {}
        data[n] = vals
        f.write_text(json.dumps(data, indent=1))
        return {"material_preset": n}
    if not steps:
        raise ToolError("Pass steps or material")
    for s in steps:
        registry.get(s.get("tool", ""))
    (d / f"{n}.json").write_text(json.dumps({"name": n, "description": description, "params": params or {}, "steps": steps}, indent=1))
    engine.touch()
    return {"preset": n}


# ---- assets

KINDS = {"model": {".blend", ".glb", ".gltf", ".fbx", ".obj", ".usd", ".usdz", ".usdc", ".stl", ".ply", ".abc", ".spz"},
         "mocap": {".bvh"}, "hdri": {".hdr", ".exr"}, "image": {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"},
         "drawing": {".svg"}, "video": {".mp4", ".mov", ".mkv", ".webm", ".avi"}, "audio": {".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac"},
         "font": {".ttf", ".otf"}}


def asset_kind(p: Path) -> str | None:
    return next((k for k, v in KINDS.items() if p.suffix.lower() in v), None)


@tool("extend", mutates=False, main=False)
def asset_list(kind: str | None = None, contains: str = "") -> list:
    """List library assets.

    kind: model, mocap, hdri, image, drawing, video, audio, font
    """
    out = []
    for source, folder in plugins.folders("assets"):
        for p in sorted(folder.rglob("*")):
            k = asset_kind(p)
            if k and (not kind or k == kind) and contains.lower() in p.name.lower():
                out.append({"name": p.stem, "kind": k, "path": str(p), "source": source})
    return out


@tool("extend", mutates=False, main=False)
def asset_add(path: str, name: str | None = None) -> dict:
    """Copy a file into your asset library so it is available in every project."""
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise ToolError(f"File not found: {p}")
    k = asset_kind(p)
    if not k:
        raise ToolError(f"'{p.suffix}' is not a supported asset type")
    dst = user_dir("assets", k) / f"{slug(name) if name else p.stem}{p.suffix.lower()}"
    if dst.exists():
        raise ToolError(f"Asset '{dst.stem}' already exists")
    shutil.copy2(p, dst)
    return {"name": dst.stem, "kind": k, "path": str(dst)}


@tool("extend")
def asset_use(name: str, location: list[float] | None = None) -> Any:
    """Put a library asset in the project: models are placed, HDRIs light the world, audio and video go to the edit."""
    a = next((x for x in asset_list() if x["name"].lower() == name.lower()), None)
    if not a:
        raise ToolError(f"No asset '{name}'. Available: {', '.join(x['name'] for x in asset_list()[:50]) or 'none'}")
    k, p = a["kind"], a["path"]
    if k in ("model", "mocap", "drawing"):
        return engine.call("import_file", {"path": p, "location": location})
    if k == "hdri":
        return engine.call("world_set", {"hdri": p})
    if k in ("audio", "video"):
        return engine.call("video_add_audio" if k == "audio" else "video_import", {"path": p})
    if k == "image":
        return engine.call("image_plane", {"path": p})
    return a


# ---- skills: know-how for agents

def skills() -> dict[str, dict]:
    out = {}
    for source, folder in plugins.folders("skills"):
        for f in sorted(folder.glob("*.md")):
            t = f.read_text()
            m = re.match(r"---\n(.*?)\n---\n", t, re.S)
            meta = dict(re.findall(r"^(\w+):\s*(.+)$", m.group(1), re.M)) if m else {}
            out[meta.get("name", f.stem)] = {"description": meta.get("description", ""), "body": t[m.end():] if m else t, "source": source}
    return out


@tool("extend", mutates=False, main=False)
def skill_read(name: str | None = None) -> Any:
    """Read a workflow guide (cinematic lighting, character animation, video editing, VFX...). Omit the name to list them.
    Read the matching one before starting creative work."""
    s = skills()
    if not name:
        return [{"name": k, "description": v["description"]} for k, v in s.items()]
    if name not in s:
        raise ToolError(f"No skill '{name}'. Skills: {', '.join(s)}")
    return s[name]["body"]


@tool("extend", mutates=False, main=False)
def skill_save(name: str, description: str, body: str) -> dict:
    """Save a workflow guide you or another agent can follow later."""
    n = slug(name).replace("_", "-")
    p = user_dir("skills") / f"{n}.md"
    p.write_text(f"---\nname: {n}\ndescription: {' '.join(description.split())}\n---\n{body}\n")
    return {"skill": n, "path": str(p)}


# ---- the editor

@tool("editor", mutates=False, main=False)
def editor_get() -> dict:
    """What the user is looking at in the editor: workspace, selected object or strip, shading."""
    return dict(engine.editor)


@tool("editor", mutates=False)
def editor_set(workspace: Literal["scene", "animate", "edit", "script", "tools"] | None = None, select: str | None = None,
               strip: str | None = None, shading: Literal["eevee", "cycles", "workbench"] | None = None,
               camera_view: bool | None = None, frame: int | None = None, message: str | None = None) -> dict:
    """Drive the user's editor: switch workspace, select, change shading, look through the camera, show a message."""
    from ..core.util import obj
    from .scene import frame_set
    from .video import strip as strip_

    if select:
        obj(select)
        engine.editor["selected"] = select
    if strip:
        strip_(strip)
        engine.editor["strip"] = strip
    for k, v in (("workspace", workspace), ("shading", shading), ("camera_view", camera_view)):
        if v is not None:
            engine.editor[k] = v
    if message:
        engine.editor["message"] = {"text": message, "id": engine.rev + 1}
    if frame is not None:
        frame_set(frame)
    engine.touch()
    return dict(engine.editor)
