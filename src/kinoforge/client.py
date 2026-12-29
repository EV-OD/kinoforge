"""Python client. `Local` calls the engine in this process, `Client` talks to a running studio.

    from kinoforge.client import connect
    kf = connect()
    kf.object_add(shape="cube", material="gold")
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from .core.paths import SESSION_FILE
from .core.registry import ToolError


class _Tools:
    def call(self, tool: str, args: dict | None = None) -> Any:
        raise NotImplementedError

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)
        return lambda **kw: self.call(name, kw)


class Local(_Tools):
    def __init__(self, engine) -> None:
        self._engine = engine

    def call(self, tool: str, args: dict | None = None) -> Any:
        return self._engine.call(tool, args)

    def tools(self) -> list[dict]:
        from .core.registry import registry

        return [t.public() for t in registry.tools.values()]


class Client(_Tools):
    def __init__(self, url: str, token: str) -> None:
        self._url, self._token = url, token

    def _req(self, path: str, body: Any = None, timeout: float | None = None) -> Any:
        r = urllib.request.Request(self._url + path, headers={"Authorization": f"Bearer {self._token}", "Content-Type": "application/json"},
                                   data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(r, timeout=timeout) as f:
                return json.load(f)
        except urllib.error.HTTPError as e:
            raise ToolError(json.loads(e.read() or b"{}").get("error", str(e))) from None

    def call(self, tool: str, args: dict | None = None) -> Any:
        return self._req("/api/call", {"tool": tool, "args": args or {}})["result"]

    def tools(self) -> list[dict]:
        return self._req("/api/tools")


def find_studio() -> Client | None:
    """The studio the user has open, if any."""
    url, token = os.environ.get("KINOFORGE_URL"), os.environ.get("KINOFORGE_TOKEN")
    if not url:
        try:
            d = json.loads(SESSION_FILE.read_text())
            url, token = d["url"], d["token"]
        except (OSError, ValueError, KeyError):
            return None
    c = Client(url, token or "")
    try:
        c._req("/api/ping", timeout=2)
        return c
    except (OSError, ToolError, ValueError):
        return None


def connect() -> Client:
    c = find_studio()
    if not c:
        raise ToolError("No studio is running. Start one with: kinoforge app")
    return c
