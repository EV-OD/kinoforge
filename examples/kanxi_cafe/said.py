"""What he says. Spoken once, then reused, so a rebuild always has the same timing. Put your own recording in voice/<key>.wav to replace a line."""

import json
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent / "first_lamp"))
from lines import tight  # noqa: E402

HIM = dict(voice="ne_NP-chitwan-medium", engine="piper", language="ne")

# key: (Nepali, meaning, speed)
LINES = {
    "a": ("कान्छी, यो बाटो पछ्याऊ त।", "Kanxi, follow this path.", .92),
    "b": ("दुई हजार छब्बीसमा धेरै कुरा भयो। कति राम्रा, कति गाह्रा।", "A lot happened in 2026. Some good, some hard.", .92),
    "c": ("तिमीलाई मन पर्ने सबै कुरा यहीँ छ। बर्गर, चकलेट, झरना... अनि म।", "Everything you like is here. Burger, chocolate, waterfall... and me.", .95),
    "d": ("दुई हजार छब्बीसमा, मेरो जीवनमा भएको सबैभन्दा राम्रो कुरा... तिमी हौ।", "The best thing that happened to me in 2026 is you.", .86),
    "e": ("दुई हजार सत्ताइसमा, साँच्चिकै यस्तै ठाउँ जाऔँ है?", "In 2027, let's really go to a place like this?", .92),
    "f": ("नयाँ वर्षको शुभकामना, कान्छी।", "Happy New Year, Kanxi.", .88),
}


def record(K, folder: Path) -> dict:
    """{key: (wav path, seconds)}"""
    folder.mkdir(parents=True, exist_ok=True)
    own = Path(__file__).resolve().parent / "voice"
    out = {}
    for k, (text, _, speed) in LINES.items():
        p, note = folder / f"{k}.wav", folder / f"{k}.txt"
        if (own / f"{k}.wav").exists():
            out[k] = tight(own / f"{k}.wav", folder / f"{k}_cut.wav")
            continue
        want = json.dumps([text, speed, HIM])
        if not p.exists() or not note.exists() or note.read_text() != want:
            K.voice_say(text=text, path=str(p), speed=speed, **HIM)
            note.write_text(want)
        out[k] = tight(p, folder / f"{k}_cut.wav")
    return out
