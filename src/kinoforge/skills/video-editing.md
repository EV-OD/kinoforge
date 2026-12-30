---
name: video-editing
description: Cutting, pacing, sound, titles and delivery on the timeline
---
# Video editing

1. `video_setup` first: size and fps (1080x1920 for reels, 1920x1080 for film).
2. Assemble: `video_import` appends clips; `video_add_scene` cuts in 3D/2D scenes live. Check `video_timeline`.
3. Tighten: `video_trim` with ripple, `video_split`, `video_delete` with ripple. Cut on motion. Social: first cut inside 2 s, shots 1-3 s. Film: let a shot live until its information is spent.
4. Transitions: mostly none. `cross` for time passing, `dip` between chapters.
5. Sound: `video_add_audio` music at volume 0.2-0.35 under speech, with fades. Shift audio 5-10 frames across cuts (J and L cuts) with `video_move` with_audio false.
6. Titles: `video_add_text`. Captions: `subtitles_import` with SRT text, style caption for vertical.
7. Grade: match shots first with `video_grade`, then a `grade_*` preset, then `video_adjustment` for grain or vignette over all.
8. Green screen: clip on a channel above the background, `video_effect` chroma_key with the sampled colour; raise amount if edges are green.
9. Review with `contact_sheet` source "edit", then `render_video` quality preview (fastest, right timing and sound), then good.

Trimming only the picture keeps its audio; the sound strip is called "<clip> audio".
