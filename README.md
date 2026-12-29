# KinoForge

An animation, VFX and video studio built for AI agents and people alike. It renders with the real EEVEE and Cycles engines, does 2D and 3D, and edits video. Everything the editor can do is a tool that agents, scripts and the command line can call too, on the same live project.

![The editor](docs/editor.jpg)

## Install

**macOS (Apple Silicon, 13 or newer).** Download `KinoForge-macos-arm64.zip` from [Releases](../../releases), unzip and move KinoForge to Applications. The app is not notarised yet, so the first time: right-click it and choose Open, or allow it in System Settings, Privacy & Security.

**Linux (x86_64).** Download `KinoForge-linux-x86_64.tar.gz`, unpack, run `./kinoforge app`. NVIDIA cards are used through OptiX or CUDA once the proprietary driver is installed. If a library is missing: `sudo apt install libxi6 libxkbcommon0 libsm6 libgl1 libegl1 libxxf86vm1 libxfixes3 libxrender1`.

**From source.** With [uv](https://docs.astral.sh/uv/):

```bash
git clone https://github.com/EV-OD/kinoforge && cd kinoforge && uv sync && uv run kinoforge app
```

Intel Macs are not supported, because Blender 5 dropped them.

## Use it with an agent

```bash
claude mcp add kinoforge -- kinoforge mcp
```

If you installed the macOS app, the command is `/Applications/KinoForge.app/Contents/MacOS/kinoforge`; link it once with `sudo ln -s /Applications/KinoForge.app/Contents/MacOS/kinoforge /usr/local/bin/kinoforge` to get the short name. For other clients, `kinoforge mcp-config` prints the JSON. If the editor is open, the agent joins it and you watch it work. `kinoforge mcp --compact` exposes about 16 tools instead of all of them, with search to reach the rest, which saves context.

Agents get rendered images back, contact sheets to judge motion, workflow guides (lighting, character animation, 2D, editing, VFX) as skills, and undo.

## Use it from the command line

Every tool is a command. With `-p` it works on a file; without, on the open editor.

```bash
kinoforge -p shot.blend preset_apply scene_starter
kinoforge -p shot.blend render_still --path frame.png --engine_name eevee
kinoforge tools chroma key
kinoforge help animate
```

## Use it from code

```python
from kinoforge.client import connect
kf = connect()
kf.character_create(name="Hero")
kf.walk_cycle(armature="Hero", style="sneak")
kf.render_video(path="walk.mp4", source="scene")
```

```js
import { kf } from "./kinoforge.mjs"; // src/kinoforge/sdk
await kf.object_add({ shape: "cube", material: "gold" });
```

`kinoforge run` takes `.py`, `.js`, `.ts`, `.sh`, `.rb`, `.lua`, `.go`, `.pl` or any executable.

## What's inside

| Area | Tools for |
|---|---|
| 3D | primitives, meshes, curves, text, modifiers, booleans, scatter, import and export of glTF, FBX, USD, OBJ, Alembic, SVG, BVH, Gaussian splats |
| Look | PBR materials and presets, textures, node graphs, lights, sky, HDRI, cameras, depth of field, camera moves |
| Animation | keyframes on any property, easing, motion presets, paths, shape keys, drivers, noise |
| Characters | rigged humanoid, custom armatures, skinning, posing, IK, walk cycles, mocap transfer |
| 2D | Grease Pencil drawing, flat shapes and text, picture cards, cutout rigs, ink outlines |
| VFX | particles, rigid bodies, cloth, forces, fire, smoke, clouds, ocean, post effects, keying, CG over footage |
| Video | timeline, trim, split, transitions, titles, subtitles, speed, grading, green screen, audio, live 3D shots |
| Engine | any Blender setting, any operator, Python |

## Extend it

You or an agent can add tools, presets, assets, render engines, editor panels and skills. They appear everywhere at once. See [docs/extending.md](docs/extending.md).

## Limits to know about

- No motion tracking tool yet. Blender's tracker needs its own interface; you can open any KinoForge project in Blender.
- Fire, smoke and clouds are procedural volumes, not fluid simulations.
- EEVEE on Linux needs a GPU or a software OpenGL/Vulkan driver, even without a display. Cycles runs on anything.
- Plugins, scripts and the `python` tool run with your user's permissions. Install only code you trust. The editor's server listens on this computer only and needs a per-session token.

## Licence

GPL-3.0-or-later, because it is built on Blender's `bpy` module. Films and images you make are yours. KinoForge is not affiliated with the Blender Foundation.
