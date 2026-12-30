"""Every line of the film. Spoken once with the ZONOS3 voice pack, then reused, so a rebuild always has the same timing."""

import json
from pathlib import Path

TARA = dict(voice="Savannah", style={"age": -.8, "tone": .4}, size=.92)
STONE = dict(voice="Thaddeus", style={"age": .8, "deep": .3}, size=1.30, speed=.95)
TELLER = dict(voice="Imogen", style={"age": .4}, speed=.92)

LINES = {
    "n1": ("When the Heart of the Jungle falls asleep, the lights go out. One by one.", "tender", TELLER),
    "t1": ("Hold on, Jugnu. Hold on.", "sad", TARA),
    "t2": ("I've got you.", "determined", TARA),
    "t3": ("[whispers] Shh.", "afraid", TARA),
    "t4": ("Let go! Let me *go!*", "afraid", dict(TARA, speed=1.15)),
    "t5": ("All right. I'll stop.", "sad", TARA),
    "t6": ("Don't look down.", "afraid", TARA),
    "g1": ("All who come here, come to take.", "angry", STONE),
    "t7": ("I didn't come to take. He's just so *tired*.", "sad", dict(TARA, speed=1.12)),
    "g2": ("Then open your hands, little one.", "tender", STONE),
    "t8": ("Jugnu?", "sad", TARA),
    "t9": ("You can let go now.", "tender", TARA),
    "t10": ("There you are!", "joy", TARA),
    "n2": ("And one by one, the lights came home.", "tender", TELLER),
}


def record(K, folder: Path) -> dict:
    """{key: (wav path, seconds)}"""
    folder.mkdir(parents=True, exist_ok=True)
    out = {}
    for k, (text, emotion, how) in LINES.items():
        p, note = folder / f"{k}.wav", folder / f"{k}.txt"
        want = json.dumps([text, emotion, how])
        if not p.exists() or not note.exists() or note.read_text() != want:
            K.voice_say(text=text, path=str(p), emotion=emotion, engine="zonos3", **how)
            note.write_text(want)
        import wave
        with wave.open(str(p)) as w:
            out[k] = (str(p), w.getnframes() / w.getframerate())
    return out
