---
name: voice-and-sound
description: Pick and direct voices in any language, find music and effects, and check that a film may be published
---

# Voice and sound

1. `voice_pack` shows what is installed. Best: `voice_pack action=install pack=zonos3` (Apple Silicon, 2.5 GB). Light, and for Nepali: `pack=piper voices=["ne"]`. Installing runs in the background; ask again with action list.
2. `voice_list language=ne publishable=true` finds a voice. Mac system voices are for drafts only.
3. `voice_cast character=Mira voice=Savannah style={"age":-0.7,"tone":0.4}` once per character. `speak` and `perform` then use it.
4. Direct each line, not the character: `speak emotion=tender text="[whispers] I *believe* in you."` The emotion shows on the face and is heard in the voice.

- Cues: whispers, shouts, softly, excited, laughing, crying, nervous, gently, slowly, fast, hesitant, commanding, or an emotion. Stars stress a word.
- Not the right reading? Try `style={"seed":2}` before changing anything else. Combine at most two or three styles.
- `pitch` keeps the same person. `size` changes the body: 0.85 for a small creature, 1.15 for a giant.
- Emotions are subtle in the voice. Pick words, pace and pauses that carry the feeling too.
- Piper gives exact lip sync in its languages. Other voices are aligned to the sound; non-English alignment is best with Piper installed.

## Music and effects

- `sound_search query=calm kind=music` looks in the built-in library. `source=commons` searches Wikimedia Commons. `source=openverse` allows 10 searches a day.
- `sound_add id=... volume=0.3 fade_in=1 fade_out=2`. Keep music 8 to 12 dB under speech.
- `sound_make kind=whoosh start=2.4` makes effects from nothing: whoosh, riser, impact, sparkle, chime, pop, click, wind, rain, ocean, fire, thunder, heartbeat, footsteps, crickets, laser, tick, creak, grind, rip, snap, knock, wings, breath, drop, rustle, rattle, pluck, bell (`pitch` in semitones; bell and pluck can play a tune).
- `sound_import` adds the user's own file and records its licence.

Before a film is shared, run `rights_check`, replace what is not allowed, and put its credits in the film. Clone a voice only with the speaker's permission.
