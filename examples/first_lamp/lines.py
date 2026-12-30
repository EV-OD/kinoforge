"""Every line of the film. Spoken once with the ZONOS3 voice pack, then reused, so a rebuild always has the same timing."""

import json
import wave
from pathlib import Path

import numpy as np

TARA = dict(voice="Savannah", style={"age": -.8, "tone": .4}, size=.92)
BAJE = dict(voice="Thaddeus", style={"age": .9}, size=1.06, speed=.98)
TELLER = dict(voice="Imogen", style={"age": .4}, speed=.95)

LINES = {
    "n1": ("Our town had a hundred lamps. And everyone was waiting for somebody else to light the first.", "tender", TELLER),
    "t1": ("Why is it so dark?", "sad", TARA),
    "b1": ("They are all waiting, little one. For somebody *else* to go first.", "tender", BAJE),
    "t2": ("Then *you* go first.", "determined", TARA),
    "b2": ("I have no light left.", "sad", BAJE),
    "t3": ("You don't have to.", "tender", TARA),
    "t4": ("Somebody's there!", "joy", TARA),
    "b3": ("There you all are.", "tender", BAJE),
    "n2": ("It only takes one.", "tender", TELLER),
}


def tight(src: Path, dst: Path):
    """Without the quiet before and after, so a line starts on the frame the script gives it."""
    with wave.open(str(src)) as w:
        rate, ch, x = w.getframerate(), w.getnchannels(), np.frombuffer(w.readframes(w.getnframes()), "<i2")
    x = x.reshape(-1, ch)
    on = np.flatnonzero(abs(x.astype(int)).max(1) > 700)
    x = x[max(0, on[0] - rate // 16): on[-1] + rate // 6]
    with wave.open(str(dst), "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(x.tobytes())
    note = Path(f"{src}.json")  # who spoke it, and under which licence
    if note.exists():
        Path(f"{dst}.json").write_text(note.read_text())
    return str(dst), len(x) / rate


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
        out[k] = tight(p, folder / f"{k}_cut.wav")
    return out
