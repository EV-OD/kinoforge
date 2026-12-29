"""Plugins: folders that add tools (Python, or any language over JSON stdio), presets, assets,
render engines and editor panels.

    my-plugin/
      plugin.toml     name, version, description, module, [[tools]], [[panels]]
      tools.py        def register(api): ...
      presets/*.json  assets/*  skills/*.md
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from .paths import PKG, user_dir
from .registry import Tool, ToolError, registry
from .voices import ENGINES, engine_def

INTERPRETERS = {
    ".js": ["node"], ".mjs": ["node"], ".ts": ["node"], ".sh": ["bash"], ".rb": ["ruby"], ".lua": ["lua"],
    ".pl": ["perl"], ".php": ["php"], ".go": ["go", "run"], ".r": ["Rscript"], ".jl": ["julia"],
}


def interpreter(path: Path) -> list[str]:
    if path.suffix == ".py":
        return [sys.executable, str(path)]
    if path.suffix.lower() in INTERPRETERS:
        return [*INTERPRETERS[path.suffix.lower()], str(path)]
    if os.access(path, os.X_OK):
        return [str(path)]
    raise ToolError(f"Don't know how to run '{path.name}'. Make it executable with a #! line, or use: "
                    f".py {' '.join(INTERPRETERS)}")


def child_env() -> dict:
    from ..server import current

    env = dict(os.environ, KINOFORGE_SDK=str(PKG / "sdk"))
    if current():
        env.update(KINOFORGE_URL=current().url, KINOFORGE_TOKEN=current().token)
    return env


def run_external(cmd: list[str], payload: dict, cwd: Path, timeout: float) -> Any:
    """JSON in on stdin, JSON out as the last stdout line. {"calls": [...]} runs tools on the scene."""
    from .engine import engine

    try:
        p = subprocess.run(cmd, input=json.dumps(payload), capture_output=True, text=True, cwd=cwd,
                           env=child_env(), timeout=timeout)
    except FileNotFoundError:
        raise ToolError(f"'{cmd[0]}' is not installed") from None
    except subprocess.TimeoutExpired:
        raise ToolError(f"{cmd[0]} did not finish within {timeout:g}s") from None
    if p.returncode:
        raise ToolError(f"{Path(cmd[-1]).name} exited with {p.returncode}: {(p.stderr or p.stdout)[-1500:].strip()}")
    lines = p.stdout.strip().splitlines()
    try:
        out = json.loads(lines[-1]) if lines else None
    except json.JSONDecodeError:
        return {"output": p.stdout[-6000:]}
    if isinstance(out, dict) and isinstance(out.get("calls"), list):
        out["results"] = [engine.call(c["tool"], c.get("args")) for c in out.pop("calls")]
    return out


class Plugins:
    def __init__(self) -> None:
        self.loaded: dict[str, dict] = {}
        self.engines: dict[str, dict] = {}  # name -> {fn, description, source}

    def roots(self) -> list[Path]:
        extra = [Path(p) for p in os.environ.get("KINOFORGE_PLUGINS", "").split(os.pathsep) if p]
        return [PKG / "plugins", user_dir("plugins"), *extra]

    def load_all(self) -> list[dict]:
        for name in list(self.loaded):
            self.unload(name)
        for root in self.roots():
            if root.is_dir():
                for d in sorted(root.iterdir()):
                    if (d / "plugin.toml").exists():
                        self.load(d)
        return list(self.loaded.values())

    def unload(self, name: str) -> None:
        registry.drop_source(name)
        self.engines = {k: v for k, v in self.engines.items() if v["source"] != name}
        for k in [k for k, v in ENGINES.items() if v["source"] == name]:
            del ENGINES[k]
        self.loaded.pop(name, None)

    def load(self, folder: Path) -> dict:
        """A broken plugin is reported, never fatal."""
        info: dict = {"name": folder.name, "path": str(folder), "error": None, "panels": []}
        try:
            meta = tomllib.loads((folder / "plugin.toml").read_text())
            name = info["name"] = meta.get("name", folder.name)
            self.unload(name)
            info.update(version=meta.get("version", "0"), description=meta.get("description", ""))
            info["panels"] = [{"title": p["title"], "file": p["file"]} for p in meta.get("panels", [])]
            registry.source = name
            if meta.get("module"):
                self._python(folder, name, meta["module"])
            for t in meta.get("tools", []):
                self._external(folder, name, t)
        except Exception as e:  # noqa: BLE001
            registry.drop_source(info["name"])
            info["error"] = f"{type(e).__name__}: {e}"
        finally:
            registry.source = "builtin"
        info["tools"] = [t.name for t in registry.tools.values() if t.source == info["name"]]
        self.loaded[info["name"]] = info
        return info

    def _python(self, folder: Path, name: str, module: str) -> None:
        from .engine import engine

        file = (folder / module).with_suffix(".py")
        spec = importlib.util.spec_from_file_location(f"kinoforge_plugin_{name.replace('-', '_')}", file)
        mod = importlib.util.module_from_spec(spec)
        sys.path.insert(0, str(folder))
        try:
            spec.loader.exec_module(mod)
        finally:
            sys.path.remove(str(folder))
        if hasattr(mod, "register"):
            mod.register(SimpleNamespace(
                tool=registry.tool, call=engine.call, ToolError=ToolError, path=folder,
                engine=lambda ename, description="": lambda fn: self.add_engine(ename, fn, description, name),
                voice_engine=lambda ename, **k: engine_def(ename, source=name, **k),
            ))

    def add_engine(self, ename: str, fn, description: str, source: str):
        """fn(scene_name, frame, filepath, width, height) renders one frame to filepath."""
        self.engines[ename] = {"fn": fn, "description": description, "source": source}
        return fn

    def _external(self, folder: Path, source: str, t: dict) -> None:
        cmd = t["command"]
        argv = [cmd] if isinstance(cmd, str) else list(cmd)
        if len(argv) == 1:
            argv = interpreter(folder / argv[0])
        schema = {"type": "object", "properties": t.get("params", {}), "additionalProperties": False}
        if t.get("required"):
            schema["required"] = t["required"]
        timeout = float(t.get("timeout", 300))

        def fn(**args):
            return run_external(argv, {"tool": t["name"], "args": args}, folder, timeout)

        registry.add(Tool(t["name"], fn, t.get("description", ""), schema, t.get("category", "plugins"),
                          True, False, source))

    def folders(self, kind: str) -> list[tuple[str, Path]]:
        """All places holding presets/assets/skills, lowest priority first."""
        out = [("builtin", PKG / kind)]
        out += [(n, Path(i["path"]) / kind) for n, i in self.loaded.items()]
        out.append(("user", user_dir(kind)))
        return [(n, p) for n, p in out if p.is_dir()]


plugins = Plugins()
