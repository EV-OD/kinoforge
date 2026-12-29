"""Render process entry point: python -m kinoforge.core.worker job.json"""

from __future__ import annotations

import json
import os
import sys


def main() -> None:
    spec = json.loads(open(sys.argv[1]).read())
    out = os.fdopen(os.dup(1), "w", buffering=1)
    os.dup2(2, 1)  # Blender chatters on stdout; keep the protocol channel clean

    def say(**m):
        out.write("KF:" + json.dumps(m) + "\n")

    import bpy

    from kinoforge.core.engine import configure_gpu

    bpy.ops.wm.open_mainfile(filepath=spec["blend"], load_ui=False)
    configure_gpu()
    s = bpy.data.scenes[spec["scene"]]
    bpy.context.window.scene = s
    s.frame_start, s.frame_end, s.frame_step = spec["start"], spec["end"], spec.get("step", 1)
    s.render.filepath = spec["out"]
    s.render.use_overwrite = True
    n = [0]

    def tick(*_):
        n[0] += 1
        say(done=n[0])

    bpy.app.handlers.render_write.append(tick)
    try:
        bpy.ops.render.render(animation=True, scene=s.name)
    except Exception as e:  # noqa: BLE001
        say(error=str(e))
        sys.exit(1)


if __name__ == "__main__":
    main()
