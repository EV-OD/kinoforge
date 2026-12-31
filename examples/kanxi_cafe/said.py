"""What they say. Spoken once, then reused, so a rebuild always has the same timing. Put your own recording in voice/<key>.wav to replace a line."""

import json
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent / "first_lamp"))
from lines import tight  # noqa: E402

# Warm Hindi voices reading Nepali: the engine has no Nepali of its own, and both languages are written with the same letters.
HIM = dict(voice="Arjun", engine="zonos3", language="hi", emotion="tender", style={"soft": .4})
HER = dict(voice="Ananya", engine="zonos3", language="hi", style={"soft": .4})

# key: (Nepali, meaning, speed, who and how)
LINES = {
    "a": ("कान्छी... यो बाटो पछ्याऊ त।", "Kanxi, follow this path.", 1, HIM),
    "b": ("दुई हजार छब्बीसमा धेरै कुरा भयो। कति राम्रा, कति गाह्रा।", "A lot happened in 2026. Some good, some hard.", 1, HIM),
    "p": ("यो त... सपना जस्तै छ।", "This is like a dream.", 1, HER | {"emotion": "tender"}),
    "c": ("तिमीलाई मन पर्ने सबै कुरा यहीँ छ। बर्गर, चकलेट, झरना... अनि म।", "Everything you like is here. Burger, chocolate, waterfall... and me.", 1.05, HIM),
    "q": ("ओहो! बर्गर!", "Oh! A burger!", 1, HER | {"emotion": "joy"}),
    "d": ("दुई हजार छब्बीसमा, मेरो जीवनमा भएको सबैभन्दा राम्रो कुरा... तिमी हौ।", "The best thing that happened to me in 2026 is you.", 1, HIM),
    "r": ("मेरो पनि... तिमी नै हौ।", "Mine too... it is you.", 1, HER | {"emotion": "tender"}),
    "e": ("दुई हजार सत्ताइसमा, साँच्चिकै यस्तै ठाउँ जाऔँ है?", "In 2027, let's really go to a place like this?", 1.08, HIM),
    "s": ("हुन्छ... जाऔँ।", "Yes... let's go.", 1, HER | {"emotion": "happy"}),
    "f": ("नयाँ वर्षको शुभकामना, कान्छी।", "Happy New Year, Kanxi.", 1, HIM),
}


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
        want = json.dumps([text, speed, who])
        if not p.exists() or not note.exists() or note.read_text() != want:
            K.voice_say(text=text, path=str(p), speed=speed, **who)
            note.write_text(want)
        out[k] = tight(p, folder / f"{k}_cut.wav")
    return out
