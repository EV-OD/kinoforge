"""Background renders. Each runs in its own process on a saved copy, so the studio stays responsive."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from .registry import ToolError


def auto_workers(frames: int) -> int:
    """Two processes keep a GPU busy while the other prepares its next frame; more only fight over it."""
    try:
        gb = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30
    except (ValueError, OSError):
        gb = 8
    return 2 if frames >= 48 and gb >= 15 and (os.cpu_count() or 1) >= 6 else 1


class Job:
    def __init__(self, id_: str, spec: dict, folder: Path) -> None:
        self.id, self.spec, self.folder = id_, spec, folder
        self.state, self.error = "running", ""
        self.total = max(1, (spec["end"] - spec["start"]) // spec.get("step", 1) + 1)
        self.t0, self.t1 = time.time(), 0.0
        self.counts: dict[int, int] = {}
        self.procs: list[subprocess.Popen] = []
        self.file = folder / f"job-{id_}.json"
        self.file.write_text(json.dumps(spec))
        self.log = folder / f"job-{id_}.log"
        self.log.write_text("")
        threading.Thread(target=self._run, daemon=True).start()

    @property
    def done(self) -> int:
        return min(self.total, sum(self.counts.values()))

    def _spawn(self, mode: str, count=True) -> tuple[subprocess.Popen, threading.Thread]:
        p = subprocess.Popen([sys.executable, "-m", "kinoforge.core.worker", str(self.file), mode], stdout=subprocess.PIPE,
                             stderr=open(self.log, "a"), text=True, env=dict(os.environ), bufsize=1)
        self.procs.append(p)
        if self.state == "cancelled":
            p.terminate()
        t = threading.Thread(target=self._watch, args=(p, len(self.procs), count), daemon=True)
        t.start()
        return p, t

    def _watch(self, p, key: int, count: bool) -> None:
        from .engine import engine

        for line in p.stdout:
            if line.startswith("KF:"):
                msg = json.loads(line[3:])
                if count and "done" in msg:
                    self.counts[key] = msg["done"]
                self.error = msg.get("error", self.error)
                engine.touch()

    def _go(self, mode: str, n=1, count=True) -> int:
        made = [self._spawn(mode, count) for _ in range(n)]
        for p, t in made:
            p.wait()
            t.join()
        return max(abs(p.returncode) for p, _ in made)

    def _missing(self) -> list[int]:
        """Chunks with a frame that was never written."""
        from .worker import chunks, frame_file

        return [k for k, fr in enumerate(chunks(self.spec)) if any(not frame_file(self.spec, f).exists() for f in fr)]

    def _run(self) -> None:
        from .engine import engine

        d = self.spec.get("frames")
        if not d:
            code = self._go("all")
        else:
            Path(d).mkdir(parents=True, exist_ok=True)
            code = self._go("frames", self.spec.get("workers", 1))
            if self.state != "cancelled" and (left := self._missing()):  # a worker died: finish its share alone
                self.error = ""
                for k in left:
                    (Path(d) / f"claim-{k}").unlink(missing_ok=True)
                code = self._go("frames")
            if self.state != "cancelled" and not self._missing():
                self.error = ""
                code = self._go("join", count=False)
        self.t1 = time.time()
        if self.state != "cancelled":
            if code and not self.error:
                self.error = self.log.read_text()[-800:] or f"renderer exited with {code}"
            self.state = "failed" if code or self.error else "done"
        if d:
            shutil.rmtree(d, ignore_errors=True)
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
            for p in self.procs:
                if p.poll() is None:
                    p.terminate()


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
