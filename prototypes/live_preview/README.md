# Live preview test

One jungle shot (frames 802 to 922) played in the browser with three.js instead of rendered with EEVEE.
It is a test, not part of the `kinoforge` package.

```bash
uv run kinoforge run prototypes/live_preview/export.py examples/heart_of_the_jungle/out/stage.blend 802 922 prototypes/live_preview/data/in
python3 -m http.server 4790 --bind 127.0.0.1 --directory prototypes/live_preview
```

Then open http://localhost:4790. `data/` is made by the export (about 76 MB) and is not committed.

- `export.py` writes meshes with two lighter versions each, plant positions, textures, and the movement of Tara, the camera, the lamps and the mist for every frame.
- `player.js` draws only the plants the camera sees, and uses the lighter versions far away.
- In the console: `bench()` times a frame, `hold(58)` stops on a frame, `compare()` measures the difference from the film's frame saved as `data/in/ref.png`.
- `vendor/` is three.js r188 (MIT, see `vendor/LICENSE`).

The light level among the plants, contrast and exposure were matched to one film frame (860), so other scenes may need their own values.
Missing: sound, soft shadows between plants, skin glow, depth of field, and more than one character.
