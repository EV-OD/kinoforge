"""Every line of the film. Spoken once with the ZONOS3 voice pack, then reused, so a rebuild always has the same timing."""

import json
from pathlib import Path

TARA = dict(voice="Savannah", style={"age": -.8, "tone": .4}, size=.92)
STONE = dict(voice="Thaddeus", style={"age": .8, "deep": .3}, size=1.30, speed=.95)
TELLER = dict(voice="Imogen", style={"age": .4}, speed=.92)

LINES = {
    "n1": ("Deep in the old jungle, the lights were going out, one by one.", "tender", TELLER),
    "n2": ("Only the Heart of the Jungle could bring them back.", "tender", TELLER),
    "t1": ("Hold on, Jugnu. Your light is almost gone.", "sad", TARA),
    "t2": ("I'll find the Heart. I *promise*.", "determined", TARA),
    "t3": ("[whispers] Shh. Don't wake them.", "afraid", TARA),
    "t4": ("Oh no! Please, let me go!", "afraid", TARA),
    "t5": ("It's all right. I won't hurt you.", "tender", TARA),
    "t6": ("Don't look down. Don't look down.", "afraid", TARA),
    "g1": ("Who wakes me? Why do you seek the Heart?", "angry", STONE),
    "t7": ("It isn't for me. It's for my *friend*.", "tender", TARA),
    "g2": ("Then pass, little one. Your heart is true.", "tender", STONE),
    "t8": ("The Heart of the Jungle.", "wonder", TARA),
    "t9": ("Jugnu! You're shining!", "joy", TARA),
    "n3": ("And one by one, the lights came home.", "tender", TELLER),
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
