# Live preview

Watch a whole film in the browser, with its sound, before spending hours on the real render.
The scene is drawn live with three.js. EEVEE stays the engine for the finished film.

```bash
F=examples/heart_of_the_jungle; D=prototypes/live_preview/data/jungle; mkdir -p $D
uv run kinoforge run $F/film.py stage                                   # build the scene, if it changed
uv run kinoforge run prototypes/live_preview/export.py $F/out/stage.blend 1 4464 $D
uv run kinoforge run prototypes/live_preview/edit.py $F $F/out/heart_of_the_jungle_rough.blend $F/out/heart_of_the_jungle_rough.mp4 $D
python3 prototypes/live_preview/serve.py                                # then open http://localhost:4790
```

- `export.py` writes the scene: meshes with two lighter versions, textures, and the movement of everything for every frame. About 4 minutes and 144 MB for the jungle film.
- `edit.py` writes what the edit adds: title, black screens, captions, the script of each shot, and the sound from the last finished mix. Run it again after changing the sound.
- `player.js` draws only the plants the camera sees. The sound is the clock, so a slow computer skips pictures and never drifts.
- `serve.py` serves the page on this computer only, and saves the reviewer's verdicts and notes in `data/<film>/review.json`.
- `data/` is not committed. `vendor/` is three.js r188 (MIT, see `vendor/LICENSE`).

Keys: space plays, left and right arrows move a second, `[` and `]` change shot.

In the console, `bench()` times a frame and `compare(frame)` measures the difference from `data/<film>/reference.mp4`, a copy of a rendered picture (optional).

Limits: one character with a skeleton, soft shading between plants is simpler than EEVEE, no wet reflections or skin glow. `edit.py` expects a film folder like the jungle's (`film.py`, `lines.py`, `SCRIPT.md`). Brightness and glow were matched over the jungle film's shots.
