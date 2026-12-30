---
name: start-here
description: How to work in KinoForge: conventions, feedback loop, choosing tools
---
# Working in KinoForge

1. `project_info` shows the scene, units, camera and frame range. `editor_get` shows what the user has selected.
2. Block out with `batch`: one call, many steps. Name every object; later calls refer to names.
3. Look. `render_still` scale 0.5 after each visual step, `contact_sheet` for anything that moves. Judge framing, exposure, contact with the ground, clipping. Fix, look again.
4. Final output: `render_video`, then `render_status` with `wait`.

Conventions
- Metres, Z up. The front of things faces -Y; cameras usually sit at negative Y.
- Rotations in degrees. 3D animation in frames. `video_*` tools in seconds.
- Primitives are 1 unit wide with the origin at the centre: a 2 m cube resting on the floor has location z = 1.
- People: `character_stylized`, then `perform` (plain stage directions) or `speak`, `walk_to`, `gesture`, `look_at`. Read the acting skill first.
- Outdoors: `plant_create`, `vine_create`, `material_layer`. Read the nature skill first.
- 2D canvas is 16 units wide, x right, y up; `layer` orders depth.
- Every mutating call is an undo step; `undo` freely.

When no tool fits: `raw_describe` to discover settings, `raw_set` to change them, `operator_search` and `operator` for Blender operators, `node_graph` for shaders, compositing and geometry nodes, `python` for everything else.
Done something twice? Save it: `preset_save` (macro of calls), `tool_create` (new tool in any language), `skill_save` (know-how).
