---
name: nature
description: Jungles, forests, ground, rocks, plants and growing vines that look real and still render fast
---
# Nature

- `plant_create`: fern, broadleaf, bush, grass, tree_trunk, canopy, liana, fallen_leaves, boulder, mushrooms, tree. Make 3 to 5 seeds of a kind, then scatter linked copies: they share one mesh and one material, and every copy gets its own shade.
- `vine_create`: twisted cords with leaves and tendrils along a path. Give `grow_start` and `grow_end` and it creeps along, leaves unfolding behind the tip. For a wrap, send a spiral that sits 1 cm outside the body.
- Ground: `material_maps` kind forest_floor, then `material_layer` moss (where "noise" or "up") and mud for a path (where "paint", a colour attribute called "tint"). Add real unevenness to the mesh, pebbles, leaves and grass at the edges; a flat plane always looks flat.
- Stones, trunks, roofs: `material_layer` with where "up" puts moss, snow or dust on what faces the sky.
- Your own leaf cards: cut the card to the leaf's outline and pass `solid_shadows`. Exact cut-out shadows can make a jungle 20 times slower.
- Depth: mist, darker near leaves in front, bright gaps far away, one shaft of light. End with `comp_effect` bloom around .5 and `tone_map` AgX.
- Life: `spring_bones` on hair and scarves after all other movement is done.
