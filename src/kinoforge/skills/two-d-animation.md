---
name: two-d-animation
description: 2D motion graphics, hand-drawn frames and cutout animation
---
# 2D animation

Start with `canvas_2d`. The frame is 16 x 9 units centred on 0,0.

- Motion graphics: `shape_2d`, `text_2d`, `image_plane` plus `motion_preset` or `animate`. Limit to 3 colours. Stagger elements by 3-6 frames; ease out on entry (EXPO), ease in on exit.
- Hand drawn: `draw` strokes; a new `frame` starts a new drawing that holds until the next. Animate on twos (every 2nd frame) at 24 fps. Put fills on drawing_layer "Fill" and lines on "Lines". `draw_effect` boil gives living lines, build draws on.
- Cutout: `image_plane` or `shape_2d` per body part, then `rig_2d` or parent parts and rotate them.
- 2D over 3D: `line_art` outlines a 3D scene; Grease Pencil and meshes can share a scene.
- `import_file` accepts SVG.
- 2D positions animate on location [x, depth, y]: keep the middle value unchanged.
