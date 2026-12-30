"""Local HTTP server: editor UI, tool API, viewport frames. Loopback only, token protected."""

from __future__ import annotations

import hmac
import json
import mimetypes
import os
import secrets
import threading
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .core.engine import engine
from .core.jobs import jobs
from .core.paths import PKG, SESSION_FILE, user_dir
from .core.plugins import plugins
from .core.registry import ToolError, registry

MAX_BODY = 64 * 1024 * 1024
_current = None


def current():
    return _current


def scene_state() -> dict:
    """Everything the editor draws. Runs on the engine thread."""
    import bpy

    from .tools.animation import animation_list
    from .tools.extend import macros
    from .tools.materials import material_presets
    from .tools.scene import project_info
    from .tools.video import video_timeline

    s = bpy.context.scene
    info = project_info()
    objs = []
    for o in list(s.objects)[:2000]:
        d = {"n": o.name, "t": o.type, "p": o.parent.name if o.parent else None, "h": o.hide_render,
             "m": [round(x, 5) for row in o.matrix_world for x in row]}
        if o.type in ("MESH", "CURVE", "FONT", "GREASEPENCIL", "META", "VOLUME"):
            bb = o.bound_box
            d["b"] = [round(x, 4) for x in (*bb[0], *bb[6])]
        elif o.type == "CAMERA":
            d["lens"], d["active"] = [o.data.angle_x, o.data.angle_y, o.data.type, o.data.ortho_scale], o == s.camera
        elif o.type == "LIGHT":
            d["light"], d["color"] = o.data.type, [round(c, 2) for c in o.data.color]
        elif o.type == "ARMATURE":
            d["bones"] = [[b.name, *[round(x, 4) for x in (*b.head, *b.tail)]] for b in o.pose.bones]
        objs.append(d)
    del info["objects"]
    info.update(
        rev=engine.rev, items=objs, truncated=len(s.objects) > len(objs), animation=animation_list(), edit=video_timeline(),
        markers=[[m.frame, m.name] for m in s.timeline_markers], jobs=[j.info() for j in jobs.jobs.values()],
        editor=dict(engine.editor), log=engine.log[-60:], undo=[engine._pos, len(engine._undo)],
        material_presets=list(material_presets()),
        presets=[{"name": k, "description": v.get("description", ""), "params": v.get("params", {})} for k, v in macros().items()],
        panels=[{"title": p["title"], "url": f"/plugin/{n}/{p['file']}"} for n, i in plugins.loaded.items() for p in i["panels"]],
        tool_count=len(registry.tools), samples=s.cycles.samples if s.render.engine == "CYCLES" else s.eevee.taa_render_samples,
    )
    return info


def pick(o: list, d: list) -> str | None:
    import bpy
    from mathutils import Vector

    s = bpy.context.scene
    ok, _, _, _, ob, _ = s.ray_cast(bpy.context.evaluated_depsgraph_get(), Vector(o), Vector(d).normalized())
    if ok:
        return ob.original.name
    return None


LOCKED = b"""KinoForge is running, but this browser has not been let in yet.

The address alone is not enough: the editor opens only through its private link, so other websites cannot control it.
In a terminal, run this in the KinoForge folder:

    uv run kinoforge app --browser

It opens the editor here. After that, the plain address works in this browser too, until KinoForge restarts.
"""


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: Server

    def log_message(self, *a) -> None:
        pass

    # ---- plumbing
    def send(self, body, status: int = 200, ctype: str = "application/json", headers: dict | None = None) -> None:
        if not isinstance(body, bytes):
            body = json.dumps(body, default=str).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def host_ok(self) -> bool:
        """Blocks DNS rebinding and cross-site requests from web pages."""
        good = {f"127.0.0.1:{self.server.port}", f"localhost:{self.server.port}"}
        origin = self.headers.get("Origin")
        return self.headers.get("Host") in good and (origin is None or origin.removeprefix("http://") in good)

    def authed(self) -> bool:
        got = (self.headers.get("Authorization") or "").removeprefix("Bearer ")
        if not got:
            c = SimpleCookie(self.headers.get("Cookie", "")).get(f"kf{self.server.port}")
            got = c.value if c else ""
        return hmac.compare_digest(got.encode(), self.server.token.encode())

    def handle_one_request(self) -> None:
        try:
            super().handle_one_request()
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def do_GET(self) -> None:
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if not self.host_ok():
            return self.send({"error": "Forbidden host"}, 403)
        if u.path == "/" and "token" in q:
            if not hmac.compare_digest(q["token"].encode(), self.server.token.encode()):
                return self.send(b"This link is from an earlier start of KinoForge.\n\n" + LOCKED, 403, "text/plain; charset=utf-8")
            return self.send(b"", 303, "text/plain", {
                "Location": "/", "Set-Cookie": f"kf{self.server.port}={self.server.token}; HttpOnly; SameSite=Strict; Path=/"})
        if not self.authed():
            return self.send(LOCKED, 401, "text/plain; charset=utf-8")
        self.guard(lambda: self.route_get(u.path, q))

    def do_POST(self) -> None:
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            self.close_connection = True
            return self.send({"error": "Request too large"}, 413)
        raw = self.rfile.read(n)
        if not self.host_ok():
            return self.send({"error": "Forbidden host"}, 403)
        if not self.authed():
            return self.send({"error": "Missing or wrong token"}, 401)
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self.send({"error": "Send application/json"}, 415)
        self.guard(lambda: self.route_post(urlparse(self.path).path, json.loads(raw or b"{}")))

    def guard(self, fn) -> None:
        try:
            fn()
        except ToolError as e:
            self.send({"error": str(e)}, 400)
        except json.JSONDecodeError as e:
            self.send({"error": f"Bad JSON: {e}"}, 400)
        except (BrokenPipeError, ConnectionResetError):
            raise
        except Exception as e:  # noqa: BLE001
            self.send({"error": f"{type(e).__name__}: {e}"}, 500)

    # ---- routes
    def route_get(self, path: str, q: dict) -> None:
        if path == "/api/ping":
            return self.send({"ok": True, "pid": os.getpid()})
        if path == "/api/tools":
            return self.send([t.public() for t in registry.tools.values()])
        if path == "/api/state":  # long poll: answers when something changed
            rev = int(q.get("rev", -1))
            with engine.changed:
                engine.changed.wait_for(lambda: engine.rev != rev, timeout=20)
            if engine.rev == rev:
                return self.send({"rev": rev, "same": True})
            return self.send(engine.run(scene_state))
        if path == "/api/files":  # the editor's open/save dialog
            d = Path(q.get("dir") or Path.home()).expanduser().resolve()
            if not d.is_dir():
                raise ToolError(f"No folder {d}")
            items = []
            for p in sorted(d.iterdir(), key=lambda p: p.name.lower()):
                if not p.name.startswith("."):
                    items.append({"name": p.name, "dir": p.is_dir()})
            return self.send({"dir": str(d), "parent": str(d.parent), "items": items})
        if path == "/media":
            return self.media(Path(q.get("path", "")))
        if path.startswith("/plugin/"):
            _, _, name, *rest = path.split("/")
            info = plugins.loaded.get(name)
            return self.static(Path(info["path"]) if info else PKG / "none", "/".join(rest))
        if path.startswith("/sdk/"):
            return self.static(PKG / "sdk", path[5:])
        return self.static(PKG / "web", "index.html" if path == "/" else path[1:])

    def route_post(self, path: str, b: dict) -> None:
        if path == "/api/call":
            return self.send({"result": engine.call(b.get("tool", ""), b.get("args"))})
        if path == "/api/view":
            from .tools.render import viewport

            p = engine.cache / f"view-{threading.get_ident()}.jpg"
            engine.run(lambda: viewport(b, str(p)))
            data = p.read_bytes()
            p.unlink()
            return self.send(data, ctype="image/jpeg")
        if path == "/api/pick":
            return self.send({"name": engine.run(lambda: pick(b["o"], b["d"]))})
        if path == "/api/select":
            for k in ("selected", "strip", "workspace", "shading", "camera_view"):
                if k in b:
                    engine.editor[k] = b[k]
            return self.send({"ok": True})
        self.send({"error": "Not found"}, 404)

    def static(self, root: Path, rel: str) -> None:
        f = (root / rel).resolve()
        if not f.is_relative_to(root.resolve()) or not f.is_file():
            return self.send({"error": "Not found"}, 404)
        ctype = "text/javascript" if f.suffix in (".js", ".mjs") else mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        # panels from plugins may use inline scripts; the editor itself never does
        csp = {"Content-Security-Policy": "default-src 'self'; img-src 'self' blob: data:; media-src 'self'; style-src 'self' 'unsafe-inline'; frame-src 'self'"}
        self.send(f.read_bytes(), ctype=ctype, headers=csp if root == PKG / "web" else None)

    def media(self, p: Path) -> None:
        """Only files this session produced and the voice and sound library, with ranges so video can seek."""
        p = p.resolve()
        outs = {Path(j.spec["out"]).resolve() for j in jobs.jobs.values()}
        ours = [engine.cache, user_dir("voices"), user_dir("sounds")]
        if not (p in outs or any(p.is_relative_to(d.resolve()) for d in ours)) or not p.is_file():
            return self.send({"error": "Not found"}, 404)
        size = p.stat().st_size
        a, b, status = 0, size - 1, 200
        rng = self.headers.get("Range", "")
        if rng.startswith("bytes=") and size:
            x, _, y = rng[6:].split(",")[0].partition("-")
            a, b = (int(x), min(int(y), size - 1) if y else size - 1) if x else (max(0, size - int(y)), size - 1)
            if a > b:
                return self.send(b"", 416, headers={"Content-Range": f"bytes */{size}"})
            status = 206
        self.send_response(status)
        self.send_header("Content-Type", mimetypes.guess_type(p.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(b - a + 1))
        self.send_header("Accept-Ranges", "bytes")
        if status == 206:
            self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
        self.end_headers()
        with p.open("rb") as f:
            f.seek(a)
            left = b - a + 1
            while left > 0 and (chunk := f.read(min(1 << 18, left))):
                self.wfile.write(chunk)
                left -= len(chunk)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int = 0) -> None:
        super().__init__(("127.0.0.1", port), Handler)
        self.port = self.server_address[1]
        self.token = secrets.token_urlsafe(24)
        self.url = f"http://127.0.0.1:{self.port}"

    @property
    def link(self) -> str:
        return f"{self.url}/?token={self.token}"


def start(port: int = 0, advertise: bool = True) -> Server:
    """Serve in the background. `advertise` lets the CLI, MCP and scripts find this studio."""
    global _current
    srv = _current = Server(port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    if advertise:
        user_dir()
        fd = os.open(SESSION_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"url": srv.url, "token": srv.token, "pid": os.getpid()}, f)
    return srv


def stop() -> None:
    """Shut down, keeping unsaved work in ~/.kinoforge/autosave."""
    jobs.stop_all()
    if engine.dirty:
        import bpy

        d = user_dir("autosave")
        name = f"{engine.project.stem if engine.project else 'untitled'}-{time.strftime('%Y%m%d-%H%M%S')}.blend"
        bpy.ops.wm.save_as_mainfile(filepath=str(d / name), copy=True, compress=True, relative_remap=False)
        for old in sorted(d.glob("*.blend"), key=lambda p: p.stat().st_mtime)[:-10]:
            old.unlink()
    try:
        if json.loads(SESSION_FILE.read_text()).get("pid") == os.getpid():
            SESSION_FILE.unlink()
    except (OSError, ValueError):
        pass


