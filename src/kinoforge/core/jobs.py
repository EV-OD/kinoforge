"""Background renders. Each runs in its own process on a saved copy, so the studio stays responsive."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from .registry import ToolError


class Job:
    def __init__(self, id_: str, spec: dict, folder: Path) -> None:
        self.id, self.spec, self.folder = id_, spec, folder
        self.state, self.done, self.error = "running", 0, ""
        self.total = max(1, (spec["end"] - spec["start"]) // spec.get("step", 1) + 1)
        self.t0, self.t1 = time.time(), 0.0
        f = folder / f"job-{id_}.json"
        f.write_text(json.dumps(spec))
        self.log = folder / f"job-{id_}.log"
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "kinoforge.core.worker", str(f)],
            stdout=subprocess.PIPE, stderr=open(self.log, "w"), text=True, env=dict(os.environ), bufsize=1,
        )
        threading.Thread(target=self._watch, daemon=True).start()

    def _watch(self) -> None:
        from .engine import engine

        for line in self.proc.stdout:
            if line.startswith("KF:"):
                msg = json.loads(line[3:])
                self.done = msg.get("done", self.done)
                self.error = msg.get("error", self.error)
                engine.touch()
        code = self.proc.wait()
        self.t1 = time.time()
        if self.state != "cancelled":
            self.state = "failed" if code or self.error else "done"
            if code and not self.error:
                self.error = self.log.read_text()[-800:] or f"renderer exited with {code}"
        Path(self.spec["blend"]).unlink(missing_ok=True)
        engine.touch()

    def info(self) -> dict:
        el = (self.t1 or time.time()) - self.t0
        d = {"id": self.id, "state": self.state, "output": self.spec["out"], "frames_done": self.done,
             "frames_total": self.total, "elapsed_s": round(el, 1), "engine": self.spec.get("engine")}
        if self.state == "running" and self.done:
            d["eta_s"] = round(el / self.done * (self.total - self.done), 1)
        if self.error:
            d["error"] = self.error
        return d

    def cancel(self) -> None:
        if self.state == "running":
            self.state = "cancelled"
            self.proc.terminate()


class Jobs:
    def __init__(self) -> None:
        self.jobs: dict[str, Job] = {}

    def start(self, spec: dict, folder: Path) -> Job:
        j = Job(str(len(self.jobs) + 1), spec, folder)
        self.jobs[j.id] = j
        return j

    def get(self, id_: str) -> Job:
        if id_ not in self.jobs:
            raise ToolError(f"No render job '{id_}'. Jobs: {', '.join(self.jobs) or 'none'}")
        return self.jobs[id_]

    def stop_all(self) -> None:
        for j in self.jobs.values():
            j.cancel()


jobs = Jobs()
