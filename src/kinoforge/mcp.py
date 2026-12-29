"""MCP server over stdio. Joins the open studio if there is one, so agent and user share a live scene."""

from __future__ import annotations

import base64
import json
import os
import sys
import threading
from pathlib import Path
from typing import Any

from . import __version__
from .core.registry import ToolError

PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
COMPACT = ("tool_search", "tool_describe", "batch", "python", "project_info", "render_still", "contact_sheet", "render_video",
           "render_status", "skill_read", "preset_list", "preset_apply", "editor_get", "editor_set", "undo")
INSTRUCTIONS = """KinoForge is a VFX, animation and video studio running real EEVEE and Cycles. The scene is live and shared with the user's editor.
Start with project_info. Read the matching guide with skill_read before creative work. Prefer batch for many edits.
After visual changes look at the result with render_still (scale 0.5) or contact_sheet for motion, then fix what looks wrong.
3D: metres, Z up, front view looks along +Y, degrees. Animation times are frames; video_* times are seconds.
One scene per shot; cut shots together with video_add_scene, then render_video source "edit".
Anything without a dedicated tool: raw_get/raw_set/raw_describe, operator, node_graph or python. Make repeated work permanent with tool_create, preset_save or skill_save."""


class MCP:
    def __init__(self, backend, compact: bool) -> None:
        self.kf, self.compact = backend, compact
        self.out = os.fdopen(os.dup(1), "w", buffering=1, encoding="utf-8")
        os.dup2(2, 1)  # Blender prints to stdout; that would corrupt the protocol
        self.lock = threading.Lock()
        self.known: set[str] = set()

    def write(self, m: dict) -> None:
        with self.lock:
            self.out.write(json.dumps(m, default=str) + "\n")

    def tools(self) -> list[dict]:
        ts = self.kf.tools()
        if self.compact:
            ts = [t for t in ts if t["name"] in COMPACT]
        self.known = {t["name"] for t in ts}
        out = [{"name": t["name"], "description": t["description"], "inputSchema": t["inputSchema"],
                "annotations": {"readOnlyHint": not t["mutates"] and t["name"] in READ_ONLY,
                                "destructiveHint": t["name"] in DESTRUCTIVE, "openWorldHint": False}} for t in ts]
        if self.compact:
            out.append({"name": "call_tool", "description": "Call any tool found with tool_search.", "inputSchema": {
                "type": "object", "properties": {"tool": {"type": "string"}, "args": {"type": "object"}}, "required": ["tool"]}})
        return out

    def call(self, name: str, args: dict) -> dict:
        if name == "call_tool" and self.compact:
            name, args = args.get("tool", ""), args.get("args") or {}
        try:
            r = self.kf.call(name, args)
        except ToolError as e:
            return {"content": [{"type": "text", "text": str(e)}], "isError": True}
        content: list[dict] = []
        if isinstance(r, dict) and isinstance(r.get("image"), str):
            try:
                p = r["image"]
                if Path(p).suffix.lower() not in (".png", ".jpg", ".jpeg") or Path(p).stat().st_size > 900_000:
                    p = self.kf.call("image_preview", {"path": p, "width": 1280})["image"]
                mime = "image/png" if p.endswith(".png") else "image/jpeg"
                content.append({"type": "image", "data": base64.b64encode(Path(p).read_bytes()).decode(), "mimeType": mime})
            except (OSError, ToolError):
                pass
        content.append({"type": "text", "text": r if isinstance(r, str) else json.dumps(r, default=str)})
        if name in ("tool_create", "plugin_manage"):
            self.write({"jsonrpc": "2.0", "method": "notifications/tools/list_changed"})
        return {"content": content}

    def handle(self, m: dict) -> Any:
        method, p = m["method"], m.get("params") or {}
        if method == "initialize":
            v = p.get("protocolVersion")
            return {"protocolVersion": v if v in PROTOCOLS else PROTOCOLS[0], "instructions": INSTRUCTIONS,
                    "capabilities": {"tools": {"listChanged": True}, "prompts": {}, "resources": {}},
                    "serverInfo": {"name": "kinoforge", "version": __version__}}
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": self.tools()}
        if method == "tools/call":
            return self.call(p["name"], p.get("arguments") or {})
        if method == "prompts/list":
            return {"prompts": [{"name": s["name"], "description": s["description"]} for s in self.kf.call("skill_read", {})]}
        if method == "prompts/get":
            return {"messages": [{"role": "user", "content": {"type": "text", "text": self.kf.call("skill_read", {"name": p["name"]})}}]}
        if method == "resources/list":
            return {"resources": [
                {"uri": "kinoforge://project", "name": "Project overview", "mimeType": "application/json"},
                {"uri": "kinoforge://timeline", "name": "Edit timeline", "mimeType": "application/json"},
                {"uri": "kinoforge://history", "name": "Recent actions", "mimeType": "application/json"}]}
        if method == "resources/templates/list":
            return {"resourceTemplates": []}
        if method == "resources/read":
            t = {"kinoforge://project": "project_info", "kinoforge://timeline": "video_timeline", "kinoforge://history": "history"}.get(p["uri"])
            if not t:
                raise LookupError(f"Unknown resource {p['uri']}")
            return {"contents": [{"uri": p["uri"], "mimeType": "application/json", "text": json.dumps(self.kf.call(t, {}), default=str)}]}
        raise NotImplementedError(method)

    def serve(self) -> None:
        def answer(m: dict) -> None:
            try:
                r = {"result": self.handle(m)}
            except NotImplementedError:
                r = {"error": {"code": -32601, "message": f"Unknown method {m['method']}"}}
            except (KeyError, LookupError, ToolError) as e:
                r = {"error": {"code": -32602, "message": str(e)}}
            except Exception as e:  # noqa: BLE001
                r = {"error": {"code": -32603, "message": f"{type(e).__name__}: {e}"}}
            self.write({"jsonrpc": "2.0", "id": m["id"], **r})

        pending = []
        for line in sys.stdin:
            if not line.strip():
                continue
            try:
                m = json.loads(line)
            except json.JSONDecodeError:
                self.write({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
                continue
            if isinstance(m, dict) and "method" in m and "id" in m:
                t = threading.Thread(target=answer, args=(m,), daemon=True)
                t.start()
                pending = [x for x in pending if x.is_alive()] + [t]
        for t in pending:
            t.join()


READ_ONLY = {"project_info", "object_list", "object_info", "animation_list", "video_timeline", "comp_list", "node_graph_read",
             "pose_get", "preset_list", "asset_list", "tool_search", "tool_describe", "skill_read", "raw_describe",
             "operator_search", "render_status", "engine_list", "history", "editor_get", "image_preview"}
DESTRUCTIVE = {"object_delete", "video_delete", "project_new", "project_open", "python", "script_run", "operator", "plugin_manage",
               "tool_create", "project_save"}
