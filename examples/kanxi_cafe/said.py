"""What they say. Spoken once, then reused, so a rebuild always has the same timing. Put your own recording in voice/<key>.wav to replace a line."""

import json
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.append(str(Path(__file__).resolve().parent.parent / "first_lamp"))
from clean import smooth_voice  # noqa: E402
from lines import tight  # noqa: E402

# Real Nepali voices. His is a little rough, so clean.py smooths it and raises it slightly.
HIM = dict(voice="ne_NP-chitwan-medium", engine="piper", language="ne", style={"lively": -.5})
HER = dict(voice="ne_NP-google-medium#4", engine="piper", language="ne", style={"lively": .4})

# key: (Nepali, meaning, speed, who)
LINES = {
    "a": ("कान्छी... यो बाटो पछ्याऊ त।", "Kanxi, follow this path.", .97, HIM),
    "b": ("दुई हजार छब्बीसमा धेरै कुरा भयो। कति राम्रा, कति गाह्रा।", "A lot happened in 2026. Some good, some hard.", .97, HIM),
    "p": ("यो त... सपना जस्तै छ।", "This is like a dream.", 1.3, HER),
    "c": ("तिमीलाई मन पर्ने सबै कुरा यहीँ छ। बर्गर, चकलेट, झरना... अनि म।", "Everything you like is here. Burger, chocolate, waterfall... and me.", 1.0, HIM),
    "q": ("ओहो! बर्गर!", "Oh! A burger!", 1.3, HER),
    "d": ("दुई हजार छब्बीसको, मेरो सबैभन्दा मिठो स्मृति... तिमी हौ।", "My sweetest memory (smriti, her real name) of 2026 is you.", .88, HIM),
    "r": ("मेरो पनि... तिमी नै हौ।", "Mine too... it is you.", 1.3, HER),
    "e": ("दुई हजार सत्ताइसमा, साँच्चिकै यस्तै ठाउँ जाऔँ है?", "In 2027, let's really go to a place like this?", 1.0, HIM),
    "s": ("हुन्छ... जाऔँ।", "Yes... let's go.", 1.3, HER),
    "f": ("नयाँ वर्षको शुभकामना, मेरी स्मृति।", "Happy New Year, my Smriti.", .97, HIM),
}


def utter(K, text, path: Path, speed, who, pause):
    """These voices run straight through '...', so each part is spoken on its own and joined with a real pause."""
    parts, sound = [q.strip() for q in text.split("...") if q.strip()], []
    for i, q in enumerate(parts):
        one = path.with_name(f"{path.stem}_part{i}.wav")
        K.voice_say(text=q if i == len(parts) - 1 else q + ",", path=str(one), speed=speed, **who)
        cut, _ = tight(one, one)
        with wave.open(cut) as w:
            head = w.getparams()
            sound.append(w.readframes(w.getnframes()))
        note = Path(f"{one}.json")
        if note.exists():
            note.replace(f"{path}.json")
        one.unlink()
    with wave.open(str(path), "wb") as w:
        w.setparams(head)
        w.writeframes((b"\0\0" * int(pause * head.framerate)).join(sound))


def level(path, loud=.11):
    """Every line equally loud, whoever says it."""
    with wave.open(str(path)) as w:
        head, x = w.getparams(), np.frombuffer(w.readframes(w.getnframes()), "<i2") / 32768
    q = np.sqrt(np.convolve(x ** 2, np.ones(1200) / 1200, "same"))
    x = x * loud / np.sqrt((x[q > q.max() * .15] ** 2).mean())
    over = abs(x) > .6
    x[over] = np.sign(x[over]) * (.6 + .3 * np.tanh((abs(x[over]) - .6) / .3))
    with wave.open(str(path), "wb") as w:
        w.setparams(head)
        w.writeframes((x * 32767).astype("<i2").tobytes())


def record(K, folder: Path) -> dict:
    """{key: (wav path, seconds)}"""
    folder.mkdir(parents=True, exist_ok=True)
    own = Path(__file__).resolve().parent / "voice"
    out = {}
    for k, (text, _, speed, who) in LINES.items():
        p, note = folder / f"{k}.wav", folder / f"{k}.txt"
        if (own / f"{k}.wav").exists():
            out[k] = tight(own / f"{k}.wav", folder / f"{k}_cut.wav")
            continue
        want = json.dumps([text, speed, who, "pauses"])
        if not p.exists() or not note.exists() or note.read_text() != want:
            utter(K, text, p, speed, who, .5 if k == "d" else .3)
            if who is HIM:
                smooth_voice(p, p, amount=.8, breath=.75, higher=1.05)
            note.write_text(want)
        out[k] = tight(p, folder / f"{k}_cut.wav")
    for path, _ in out.values():
        level(path)
    return out
