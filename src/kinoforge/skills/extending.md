---
name: extending
description: Adding tools, presets, assets, engines, panels and skills
---
# Extending KinoForge

- One-off: `python`.
- A tool you want again: `tool_create`. Python bodies can use bpy and `kf.<tool>(...)`. Other languages read JSON on stdin and print one JSON line; print {"calls":[{"tool","args"}]} to act on the scene.
- A look or setup: `preset_save` with steps and ${params}, or material to store a material.
- A bundle (tools + presets + assets + panel + render engine): `plugin_manage` scaffold, edit the files, `plugin_manage` reload.
- Scripts in any language: `script_run`. Node/Deno/Bun: import `$KINOFORGE_SDK/kinoforge.mjs`.
- Know-how: `skill_save`.
