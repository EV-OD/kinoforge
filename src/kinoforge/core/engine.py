"""Owns Blender. bpy is not thread safe, so every scene access runs on one thread via a job queue."""

from __future__ import annotations

import atexit
import os
import queue
import shutil
import tempfile
import threading
import time
import traceback
import warnings
from collections.abc import Callable
from concurrent.futures import Future
from pathlib import Path
from typing import Any

from .registry import ToolError, registry

warnings.filterwarnings("ignore", category=DeprecationWarning)

GPU_ORDER = ("OPTIX", "CUDA", "HIP", "ONEAPI", "METAL")
MAX_UNDO = 40


def configure_gpu() -> dict:
    """Pick the fastest Cycles backend available and enable its devices."""
    import bpy

    addon = bpy.context.preferences.addons.get("cycles")
    if not addon:
        return {"backend": "CPU", "devices": []}
    prefs = addon.preferences
    allowed = os.environ.get("KINOFORGE_GPU", "").upper()
    for backend in (allowed,) if allowed else GPU_ORDER:
        if backend in ("CPU", "NONE"):
            break
        try:
            prefs.compute_device_type = backend
            prefs.refresh_devices()
        except TypeError:
            continue  # not compiled in on this platform
        gpus = [d for d in prefs.devices if d.type == backend]
        if gpus:
            for d in prefs.devices:
                d.use = d.type == backend
            return {"backend": backend, "devices": [d.name for d in gpus]}
    prefs.compute_device_type = "NONE"
    return {"backend": "CPU", "devices": []}


class Engine:
    def __init__(self) -> None:
        self.jobs: queue.Queue = queue.Queue()
        self.thread: threading.Thread | None = None
        self.project: Path | None = None
        self.dirty = False
        self.gpu: dict = {}
        self.cache = Path()
        self._undo: list[Path] = []
        self._pos = -1
        self._depth = 0
        self._seq = 0
        self._snap_cost = 0.0
        self._snap_at = 0.0
        # change feed for the editor
        self.rev = 0
        self.changed = threading.Condition()
        self.log: list[dict] = []
        # what the editor shows; agents can read and drive it
        self.editor: dict = {"workspace": "scene", "selected": None, "strip": None, "shading": "eevee"}

    # ---- lifecycle
    def start(self) -> None:
        if self.thread:
            return
        self.thread = threading.current_thread()
        self.cache = Path(tempfile.mkdtemp(prefix="kinoforge-"))
        atexit.register(shutil.rmtree, self.cache, True)
        self.gpu = configure_gpu()
        self.load_tools()
        self.reset()

    def load_tools(self) -> None:
        import importlib

        for m in ("scene", "objects", "materials", "surfaces", "lighting", "nature", "animation", "armature", "character", "performance", "draw2d", "vfx",
                  "video", "audio", "render", "raw", "extend"):
            importlib.import_module(f"kinoforge.tools.{m}")
        from .plugins import plugins

        plugins.load_all()

    def reset(self, keep_undo: bool = False) -> None:
        """Empty project with sane studio defaults."""
        import bpy

        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.gpu = configure_gpu()
        s = bpy.context.scene
        s.name = "Scene"
        s.render.engine = "BLENDER_EEVEE"
        s.render.resolution_x, s.render.resolution_y = 1920, 1080
        s.render.fps = 24
        s.frame_start, s.frame_end = 1, 120
        s.eevee.use_raytracing = True
        s.eevee.taa_render_samples = 32
        s.cycles.samples = 128
        s.cycles.adaptive_threshold = .03  # a third faster than .01, and the denoiser hides the difference
        s.cycles.use_denoising = True
        s.cycles.device = "GPU" if self.gpu["devices"] else "CPU"
        s.cycles.denoising_use_gpu = bool(self.gpu["devices"])  # on the CPU it can take as long as the render
        if not s.world:
            s.world = bpy.data.worlds.new("World")
        self.project = None
        self.dirty = False
        self.editor.update(selected=None, strip=None)
        if not keep_undo:
            self.clear_undo()

    # ---- threading
    def run(self, fn: Callable[[], Any], timeout: float | None = None) -> Any:
        """Run fn on the engine thread and return its result."""
        if threading.current_thread() is self.thread:
            return fn()
        f: Future = Future()
        self.jobs.put((fn, f))
        return f.result(timeout)

    def pump(self, until: Callable[[], bool]) -> None:
        """Process jobs on the current (engine) thread until told to stop."""
        while not until():
            try:
                fn, f = self.jobs.get(timeout=0.05)
            except queue.Empty:
                continue
            if not f.set_running_or_notify_cancel():
                continue
            try:
                f.set_result(fn())
            except BaseException as e:  # noqa: BLE001 - delivered to the waiting caller
                f.set_exception(e)

    def host(self, fn: Callable[[], Any]) -> Any:
        """Run fn on a worker while this thread serves the engine."""
        box: dict = {}

        def work() -> None:
            try:
                box["r"] = fn()
            except BaseException as e:  # noqa: BLE001
                box["e"] = e

        t = threading.Thread(target=work, daemon=True)
        t.start()
        self.pump(lambda: not t.is_alive())
        if "e" in box:
            raise box["e"]
        return box.get("r")

    # ---- tool calls
    def call(self, name: str, args: dict | None = None) -> Any:
        t = registry.get(name)
        a = registry.validate(t, args)
        if t.main:
            return self.run(lambda: self._exec(t, a))
        if threading.current_thread() is self.thread:
            # an external tool may call back into the engine: keep serving it while we wait
            return self.host(lambda: self._guard(t, a))
        return self._guard(t, a)

    def _guard(self, t, a: dict) -> Any:
        try:
            return t.fn(**a)
        except ToolError:
            raise
        except Exception as e:
            tb = traceback.extract_tb(e.__traceback__)[-1]
            msg = str(e).strip().removeprefix("Error: ")
            raise ToolError(f"{t.name}: {type(e).__name__}: {msg} ({Path(tb.filename).name}:{tb.lineno})") from e

    def _exec(self, t, a: dict) -> Any:
        if not t.mutates:
            return self._guard(t, a)
        outer = self._depth == 0
        self._depth += 1
        started = time.time()
        ok = False
        try:
            result = self._guard(t, a)
            ok = True
            return result
        finally:
            self._depth -= 1
            if outer:
                self.dirty = True
                if ok:
                    self.snapshot(t.name)
                self.touch({"tool": t.name, "args": a, "ok": ok, "ms": int((time.time() - started) * 1000)})

    def touch(self, entry: dict | None = None) -> None:
        with self.changed:
            self.rev += 1
            if entry:
                self.log.append({"rev": self.rev, "t": time.time(), **entry})
                del self.log[:-300]
            self.changed.notify_all()

    # ---- undo: whole-file snapshots survive anything a script or operator does
    def clear_undo(self) -> None:
        for p in self._undo:
            p.unlink(missing_ok=True)
        self._undo, self._pos = [], -1
        self.snapshot("start", force=True)

    def snapshot(self, label: str, force: bool = False) -> None:
        import bpy

        now = time.time()
        # heavy scenes: cap snapshotting at roughly 5% of wall time
        if not force and self._snap_cost > 0.4 and now - self._snap_at < self._snap_cost * 20:
            return
        self._seq += 1
        p = self.cache / f"undo-{self._seq}.blend"
        bpy.ops.wm.save_as_mainfile(filepath=str(p), copy=True, compress=False, relative_remap=False)
        self._snap_cost, self._snap_at = time.time() - now, time.time()
        for old in self._undo[self._pos + 1:]:
            old.unlink(missing_ok=True)
        self._undo = self._undo[: self._pos + 1] + [p]
        while len(self._undo) > MAX_UNDO:
            self._undo.pop(0).unlink(missing_ok=True)
        self._pos = len(self._undo) - 1

    def step(self, delta: int) -> dict:
        import bpy

        pos = self._pos + delta
        if not 0 <= pos < len(self._undo):
            raise ToolError("Nothing to undo." if delta < 0 else "Nothing to redo.")
        bpy.ops.wm.open_mainfile(filepath=str(self._undo[pos]), load_ui=False)
        self._pos = pos
        self.dirty = True
        self.touch({"tool": "undo" if delta < 0 else "redo", "args": {}, "ok": True, "ms": 0})
        return {"undo_left": pos, "redo_left": len(self._undo) - 1 - pos}


engine = Engine()
