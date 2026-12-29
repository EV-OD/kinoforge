---
name: vfx
description: Particles, simulation, volumes and compositing CG into footage
---
# VFX

- `particles_emit` presets: sparks, snow, rain, dust, confetti, bubbles, embers, debris. A burst has end close to start.
- Destruction: `physics_add` active on pieces, passive on the floor, `force_field` FORCE for a blast, then `physics_bake` before rendering. Always bake simulations.
- Fire, smoke, clouds, fog: `volume_add` is procedural, so no bake. Add a flickering point light inside fire: `animation_noise` on light:<name> energy.
- Explosions are layers: flash (light energy spike 2 frames), fire volume scaled up fast, sparks burst, debris, smoke that lingers, camera shake with `animation_noise` start/end.
- Integrating CG: `comp_background` with the plate, match lens and camera height, `shadow_catcher` floor with cycles, light from the same side as the plate, matching grain last.
- Bloom needs values above 1: emission_strength over 5.
- Custom comps: `node_graph` target "compositor"; nodes "Render" and "Output" are the ends of the chain.
