"""Command line. Every tool is a command:

    kinoforge app [project.blend]                 open the editor
    kinoforge serve [project.blend] [--port N]    studio without a window; prints its link
    kinoforge stop                                stop the running studio
    kinoforge mcp                                 MCP server for AI agents
    kinoforge object_add --shape cube --material gold
    kinoforge -p film.blend render_still --path shot.png
    kinoforge run script.py | script.js | script.sh
    kinoforge batch steps.json                    [{"tool":..,"args":..}], "-" reads stdin
    kinoforge tools [search words]                find tools
    kinoforge help object_add                     arguments of a tool
    kinoforge doctor                              check engines and GPU
    kinoforge mcp-config                          config snippet for Claude and other agents

Commands act on the open studio if there is one. With -p they load that file, run and save it,
without needing the studio.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from . import __version__
from .core.registry import ToolError


def boot(project: str | None = None, port: int = 0, advertise: bool = True):
    """Start the engine and server in this process."""
    from . import server
    from .core.engine import engine

    engine.start()
    srv = server.start(port, advertise)
    if project:
        if Path(project).expanduser().exists():
            engine.call("project_open", {"path": project})
        else:
            engine.project = Path(project).expanduser().resolve().with_suffix(".blend")
    return engine, srv


def quiet_stdout():
    """Keep Blender's chatter off stdout so output stays pipeable JSON."""
    out = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
    return out


# their "path" is an engine property or the name of a curve
PATH_IS_NOT_A_FILE = {"raw_get", "raw_set", "raw_describe", "follow_path"}


def self_cmd() -> list[str]:
    return [sys.executable, "-m", "kinoforge"]


def parse_flags(argv: list[str], schema: dict) -> dict:
    props = schema.get("properties", {})
    args: dict = {}
    i = 0
    pos = iter(schema.get("required", []))
    while i < len(argv):
        a = argv[i]
        i += 1
        if a.startswith("--"):
            k, eq, v = a[2:].partition("=")
            k = k.replace("-", "_")
            s = props.get(k, {})
            if not eq:
                nxt = argv[i] if i < len(argv) else None
                if s.get("type") == "boolean" and (nxt is None or nxt.lower() not in ("true", "false")):
                    v = "true"
                elif nxt is None:
                    raise ToolError(f"--{k} needs a value")
                else:
                    v = nxt
                    i += 1
        else:
            k = next((p for p in pos if p not in args), None)
            if not k:
                raise ToolError(f"Unexpected argument '{a}'")
            v, s = a, props.get(k, {})
        t = s.get("type")
        if t in ("array", "object") or t is None:  # no type: a union or any value
            try:
                v = json.loads(v)
            except json.JSONDecodeError:
                if t == "array":  # --location 1,2,3
                    v = [json.loads(x) if x.strip().lstrip("-").replace(".", "", 1).isdigit() else x.strip() for x in v.split(",")]
                elif t == "object":
                    raise ToolError(f"--{k} takes JSON") from None
        args[k] = v
    return args


def usage(t: dict) -> str:
    lines = [f"{t['name']}  ({t['category']})", "", t["description"], ""]
    req = t["inputSchema"].get("required", [])
    for k, s in t["inputSchema"].get("properties", {}).items():
        ty = "|".join(s["enum"]) if "enum" in s else s.get("type") or "|".join(x.get("type", "any") for x in s.get("anyOf", [])) or "any"
        extra = " required" if k in req else f" = {json.dumps(s['default'])}" if "default" in s else ""
        lines.append(f"  --{k} <{ty}>{extra}")
        if s.get("description"):
            lines.append(f"        {s['description']}")
    return "\n".join(lines)


def app(project: str | None, browser: bool) -> None:
    from .client import find_studio

    c = find_studio()
    if not c:
        user_log = open(Path(os.environ.get("TMPDIR", "/tmp")) / "kinoforge.log", "ab")
        child = subprocess.Popen([*self_cmd(), "serve", *([str(Path(project).expanduser().resolve())] if project else [])],
                                 stdout=user_log, stderr=user_log, start_new_session=True)
        for _ in range(600):
            time.sleep(.1)
            c = find_studio()
            if c or child.poll() is not None:
                break
        if not c:
            sys.exit(f"The studio did not start. See {user_log.name}")
    else:
        child = None
        if project:
            c.call("project_open", {"path": str(Path(project).expanduser().resolve())})
    link = f"{c._url}/?token={c._token}"
    webview = None
    if not browser:
        try:
            import webview
        except ImportError:
            pass
    if webview:
        webview.create_window("KinoForge", link, width=1500, height=940, min_size=(960, 600), background_color="#1d1e22")
        webview.start()
        if child:
            child.terminate()
            child.wait(30)
    else:
        import webbrowser

        webbrowser.open(link)
        print(f"KinoForge is open in your browser. Stop it with: kinoforge stop\n{link}")


def serve(project: str | None, port: int) -> None:
    from . import server

    engine, srv = boot(project, port)
    halt = [False]
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: halt.__setitem__(0, True))
    print(srv.link, flush=True)
    engine.pump(lambda: halt[0])
    server.stop()


def mcp(compact: bool, project: str | None) -> None:
    from .client import Local, find_studio
    from .mcp import MCP

    c = None if project else find_studio()
    if c:
        return MCP(c, compact).serve()
    from . import server
    from .core.engine import engine

    m = MCP(Local(engine), compact)  # takes over stdout before Blender loads
    boot(project)
    try:
        engine.host(m.serve)
    finally:
        server.stop()


def mcp_config() -> dict:
    exe = os.environ.get("KINOFORGE_EXE") or shutil.which("kinoforge")
    return {"mcpServers": {"kinoforge": {"command": exe, "args": ["mcp"]} if exe else {"command": sys.executable, "args": ["-m", "kinoforge", "mcp"]}}}


BUILTIN = {"app", "serve", "mcp", "mcp-config", "stop", "doctor", "tools", "help", "batch"}  # "run" hands --help to the script


def main() -> None:
    argv = sys.argv[1:]
    project = None
    if len(argv) > 1 and argv[0] in ("-p", "--project"):
        project, argv = argv[1], argv[2:]
    cmd, rest = (argv[0], argv[1:]) if argv else ("--help", [])
    if cmd in ("-h", "--help") or (cmd == "help" and not rest):
        print(__doc__)
        return
    if cmd in BUILTIN and {"-h", "--help"} & set(rest):
        print("\n".join(x for x in __doc__.splitlines() if x.startswith("    kinoforge " + cmd + " ")) or __doc__)
        return
    if cmd in ("-V", "--version", "version"):
        print(__version__)
        return
    try:
        if cmd == "app":
            files = [a for a in rest if not a.startswith("-")]
            return app(files[0] if files else project, "--browser" in rest)
        if cmd == "serve":
            port = int(rest[rest.index("--port") + 1]) if "--port" in rest else 0
            files = [a for i, a in enumerate(rest) if not a.startswith("-") and (i == 0 or rest[i - 1] != "--port")]
            return serve(files[0] if files else project, port)
        if cmd == "mcp":
            return mcp("--compact" in rest, project)
        if cmd == "mcp-config":
            print(json.dumps(mcp_config(), indent=2))
            return
        if cmd == "stop":
            from .core.paths import HOME, SESSION_FILE

            if not __import__("kinoforge.client", fromlist=["x"]).find_studio():
                print("No studio is running")
                return
            pid = json.loads(SESSION_FILE.read_text())["pid"]
            os.kill(pid, signal.SIGTERM)
            for _ in range(100):  # the next command must not reach a studio that is closing
                time.sleep(.1)
                try:
                    os.kill(pid, 0)
                except OSError:
                    break
            print(f"Stopped. Unsaved work is in {HOME / 'autosave'}")
            return
        out = quiet_stdout()

        def work(kf, is_local: bool):
            if cmd == "doctor":
                return kf.call("engine_list")
            if cmd == "tools":
                if "--json" in rest:
                    return kf.tools()
                found = kf.call("tool_search", {"query": " ".join(rest)})
                return "\n".join(f"{t['category']:12} {t['name']:22} {t['description']}" for t in found) or "No tool matches"
            if cmd == "help":
                return usage(kf.call("tool_describe", {"name": rest[0]}))
            if cmd == "run":
                if not rest:
                    raise ToolError("run needs a script path")
                r = kf.call("script_run", {"path": str(Path(rest[0]).resolve()), "args": rest[1:]})
            elif cmd == "batch":
                src = sys.stdin.read() if not rest or rest[0] == "-" else Path(rest[0]).read_text()
                r = kf.call("batch", {"calls": json.loads(src)})
            elif cmd == "call":
                r = kf.call(rest[0], json.loads(rest[1]) if len(rest) > 1 else {})
            else:
                t = kf.call("tool_describe", {"name": cmd})
                if "--help" in rest or "-h" in rest:
                    return usage(t)
                a = parse_flags(rest, t["inputSchema"])
                for k in ("path", "image", "font", "hdri"):  # relative to the caller, not the studio
                    if k == "path" and t["name"] in PATH_IS_NOT_A_FILE:
                        continue
                    if isinstance(a.get(k), str) and not a[k].startswith("~"):
                        a[k] = str(Path(a[k]).resolve())
                if is_local and t["name"] == "render_video":
                    a["wait"] = True
                r = kf.call(t["name"], a)
            if is_local and project:
                from .core.engine import engine

                if engine.dirty:
                    kf.call("project_save", {})
            return r

        from .client import Local, find_studio

        c = None if project else find_studio()
        if c:
            r = work(c, False)
        else:
            engine, _ = boot(project, advertise=False)
            engine.dirty = False
            r = engine.host(lambda: work(Local(engine), True))
        out.write((r if isinstance(r, str) else json.dumps(r, indent=2, default=str)) + "\n")
        out.flush()
    except ToolError as e:
        sys.exit(f"Error: {e}")
    except (json.JSONDecodeError, FileNotFoundError) as e:
        sys.exit(f"Error: {e}")
