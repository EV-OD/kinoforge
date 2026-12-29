---
name: character-animation
description: Rigging, posing, IK and believable body motion
---
# Character animation

- `character_create` gives a rigged mannequin facing -Y. For your own mesh: `character_create` with body false, align it, then `armature_bind` (automatic; rigid if that fails).
- Bones: hips spine chest neck head, and shoulder upper_arm forearm hand thigh shin foot with .L / .R.
- On limb bones the X axis bends forward/back. Positive forearm X? Test one bone, render, then commit. Raise an arm sideways with Z: opposite signs on L and R.
- Walks: `walk_cycle` (walk, run, sneak, march). Reach and plant with `pose_ik` on hand.L or foot.R in world coordinates.
- Work pose to pose: key poses with `pose_set` + frame, holding contact poses 2-4 frames, then breakdowns.
- Principles: anticipate opposite to the action (6-10 frames), overshoot and settle, offset chest, arms and head by 2-4 frames so nothing lands together. Arcs, not straight lines.
- Hips lead weight. Never move the arms before the hips.
- Mocap: `import_file` a .bvh, then `animation_transfer` with a bone_map.
- Check with `contact_sheet` using engine_name workbench; it is nearly instant.
