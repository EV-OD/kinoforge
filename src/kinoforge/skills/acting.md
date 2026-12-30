---
name: acting
description: Make characters act: voice to lip sync, stage directions, walking, hands, gaze and expressions
---
# Acting

1. `character_stylized`: pick age, build, hair, outfit, colours. Adjust `face` for a recognisable person (nose, jaw, eye_size, cheeks). Give a cast distinct silhouettes and colours. Hair grows from the skin (crown whorl, parting, sideburns); set its length with `hair_length`, body with `hair_volume`. Facial hair is an extra: `beard`, `goatee`, `moustache` or `stubble`, with `beard_length`; it follows the jaw and lips by itself.
2. `perform` turns plain directions into acting: `walks to the Door, looks at Pip and says "There you are!" while waving`. Name objects, or give (x, y). Steps run in order; `while` runs two together. For exact control pass a list of steps.
3. Then refine with single tools over the same frames: `speak`, `gesture`, `hand_pose`, `face_set`, `look_at`, `walk_to`, `body_action`, `hold_object`, `idle`.
4. `contact_sheet`, then a close-up `render_still` on a stressed word.

Voice
- Best: `speak` with a recording in `audio` and its exact words in `text`. The words are aligned to the sound.
- Audio only works in any language. Text only uses the character's voice from `voice_cast`; see the voice-and-sound skill.
- `video_add_scene` brings the scene's voices into the edit in sync.

Order matters: each tool keys over what is there. Walk or idle first, gestures next, speech after, `look_at` last.
- One idea per moment. Leave 10-20 still frames before and after an important line.
- Eyes lead: look, then turn, then walk.
- Set the emotion before the line starts, and let it fade after.
- Keep `intensity` near 0.8 in close-ups and 1.2 in wide shots.
- Walking on hills or stairs: pass the mesh as `ground`.
- Vary styles: natural, happy, sad, tired, sneaky, confident, old, run. `tweak` changes step, arm swing, lean, sway. Walks are uneven like a person's; `tweak` {"human":0} gives a machine, and `seed` another person.
- Last of all, `spring_bones` lets hair and scarf ends lag, swing and settle.

Surfaces: `material_maps` with a `kind` gives sets, props and costumes real normal and displacement detail. Finish with `tone_map`.
