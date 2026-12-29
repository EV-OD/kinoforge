"""Draws the app icon with KinoForge itself: kinoforge run scripts/icon.py"""
from pathlib import Path

root = Path(__file__).resolve().parent.parent
kf.project_new()  # noqa: F821
kf.canvas_2d(background=None, width=1024, height=1024, canvas_width=16)  # noqa: F821
kf.scene_settings(transparent=True)  # noqa: F821
kf.shape_2d(shape="rect", size=[13, 13], radius=2.9, color="#2c2c2e")  # noqa: F821
kf.shape_2d(shape="circle", size=[8.6, 8.6], stroke=0.8, color="#dcdcda", layer=2)  # noqa: F821
kf.shape_2d(shape="rect", size=[10.6, 0.35], color="#8a8a8a", layer=1)  # noqa: F821
kf.shape_2d(shape="rect", size=[0.35, 10.6], color="#8a8a8a", layer=1)  # noqa: F821
import math  # noqa: E402

pts = [[0, 0]] + [[3.9 * math.sin(math.radians(a)), 3.9 * math.cos(math.radians(a))] for a in range(0, 121, 4)]
kf.shape_2d(shape="path", points=pts, color="#f4c430", layer=3)  # noqa: F821
kf.render_still(path=str(root / "scripts/icon.png"))  # noqa: F821
