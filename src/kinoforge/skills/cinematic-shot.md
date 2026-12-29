---
name: cinematic-shot
description: Lighting, lens, composition and grading for film-looking 3D shots
---
# Cinematic shot

- Lens tells the story: 24-28 mm for scale, 35-50 natural, 85+ intimate. Move the camera, not the lens.
- Put the camera at subject eye level or lower for weight. Subject off-centre, looking into space.
- One motivated key light. Fill at a quarter of the key or less. A rim separates subject from background. Start from `light_three_point`, `light_noir`, `light_golden_hour` or `light_neon_night`.
- Contrast colour temperature: warm key (3200-4500 K) against cool ambience.
- Depth: something in the foreground, `camera_set` focus on the subject with fstop 1.8-2.8, a little `volume_add` fog.
- Surfaces need variation: use material presets, `bump`, small `bevel` on hard edges (0.01-0.03).
- Moves should be slow. `camera_move` dolly_in with 0.5-1.5 m over 4-5 s; layer `handheld` at 0.3-0.6.
- Finish with `look_cinematic`. Exposure via `scene_settings` exposure, not by blasting lights.
- EEVEE for iterations. Switch to cycles for glass, caustics, heavy indirect light; 128-256 samples with denoising is enough.
