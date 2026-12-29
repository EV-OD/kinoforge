# Extending KinoForge

Your files live in `~/.kinoforge`: `plugins/`, `presets/`, `assets/`, `skills/`. Extra plugin folders can be listed in `KINOFORGE_PLUGINS`.

## A tool, in one call

```bash
kinoforge tool_create --name tower --language python --description "Stack cubes" \
  --params '{"n":{"type":"integer","default":3}}' \
  --code 'for i in range(n): kf.object_add(shape="cube", location=[0,0,i])'
kinoforge tower --n 5
```

Agents call the same `tool_create`. Other languages (JavaScript, TypeScript, Bash, Ruby, Lua, Go, Perl) read `{"tool":..., "args":{...}}` on stdin and print one JSON line. Printing `{"calls":[{"tool":"object_add","args":{...}}]}` runs those tools on the scene.

## A plugin

`kinoforge plugin_manage scaffold --source my_plugin` creates a working example.

```
my_plugin/
  plugin.toml
  tools.py        register(api) adds tools and engines
  panel.html      shown in the editor's Tools page
  presets/*.json  assets/*  skills/*.md
```

```toml
name = "my_plugin"
version = "0.1.0"
description = "What it does"
module = "tools"

[[tools]]                 # a tool in any language
name = "row"
description = "Row of cubes"
command = "row.js"        # or ["my-binary", "--flag"]
params = { n = { type = "integer", default = 3 } }

[[panels]]
title = "My panel"
file = "panel.html"
```

```python
def register(api):
    @api.tool("custom")
    def crates(count: int = 3) -> dict:
        """Add crates.

        count: how many
        """
        return api.call("object_add", {"shape": "cube", "name": "Crate"})

    @api.engine("my_engine", "Shown in engine_list")
    def render(scene, frame, path, width, height):
        ...  # write an image to path
```

Type hints become the schema and docstring lines become the help, in MCP, the command line and the editor's forms. A custom engine works with `render_still --engine_name my_engine`.

Panels load `/panel.css` to match the editor and `/sdk/kinoforge.mjs` to call tools.

Install from a folder or git: `kinoforge plugin_manage install --source https://github.com/you/plugin`.

## Presets

A preset is a list of tool calls with parameters. `null` marks a required one.

```json
{ "name": "hero_light", "description": "One big soft key", "params": { "target": null },
  "steps": [{ "tool": "light_add", "args": { "type": "AREA", "size": 3, "look_at": "${target}" } }] }
```

`presets/materials.json` maps material names to values, e.g. `{"jade": {"color": "#2f8f5b", "subsurface": 0.4}}`.

## Reaching the engine

- `raw_describe "scene.eevee"` lists every setting with ranges and choices; `raw_set` changes one.
- `operator_search` and `operator` cover all Blender operators.
- `node_graph` builds shader, world, compositor and geometry node graphs from JSON.
- `editor_set` drives the editor: workspace, selection, shading, messages to the user.

## Voice engines

A plugin can add a voice engine. It then works in `voice_say`, `voice_cast`, `speak`, `perform` and the editor's Voice window.

```python
def register(api):
    def say(text, out, voice, language, speed, style):
        ...  # write a WAV to `out`
        return {"voice": voice, "language": "en", "ipa": [("h", 0.0, 0.08), ("a", 0.08, 0.3)]}  # all optional; ipa gives exact lip sync

    api.voice_engine("my-voices", label="My voices", say=say, ready=lambda: True, controls=["speed", "emotion"],
                     voices=lambda: [{"name": "Ada", "language": "en-GB", "license": "CC0", "publish": True}])
```

`style` holds `emotion`, `strength`, `seed` and the styles listed in `voice_say`. List the ones you support in `controls`; the editor shows only those. `publish` is `True`, `False` or `None` (a person must read the licence).
