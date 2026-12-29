"""Voice and text to timed mouth shapes. Pure numpy: text -> phonemes, audio -> features, Viterbi alignment, coarticulation."""

from __future__ import annotations

import re

import numpy as np

RATE = 100  # analysis frames per second
WEIGHTS = (.3, 3.6)  # trust in the sound against trust in typical durations

# phoneme -> mouth controls. The jaw and the lips are independent, as in a real face.
MOUTH = {
    "sil": {}, "AA": {"jaw_open": .80, "wide": .10}, "AE": {"jaw_open": .66, "wide": .45}, "AH": {"jaw_open": .46},
    "AO": {"jaw_open": .62, "round": .45}, "AW": {"jaw_open": .70, "round": .15}, "AY": {"jaw_open": .72, "wide": .18},
    "EH": {"jaw_open": .46, "wide": .38}, "ER": {"jaw_open": .26, "round": .38}, "EY": {"jaw_open": .36, "wide": .58},
    "IH": {"jaw_open": .27, "wide": .42}, "IY": {"jaw_open": .16, "wide": .74}, "OW": {"jaw_open": .44, "round": .62},
    "OY": {"jaw_open": .48, "round": .62}, "UH": {"jaw_open": .27, "round": .48}, "UW": {"jaw_open": .16, "round": .92},
    "W": {"jaw_open": .06, "round": 1.0}, "R": {"jaw_open": .16, "round": .48}, "Y": {"jaw_open": .12, "wide": .55},
    "L": {"jaw_open": .28, "tongue_up": .85, "wide": .10}, "M": {"press": 1.0}, "B": {"press": 1.0}, "P": {"press": 1.0},
    "F": {"f_lip": .95, "jaw_open": .05}, "V": {"f_lip": .85, "jaw_open": .07}, "TH": {"jaw_open": .15, "tongue_up": .95},
    "S": {"jaw_open": .05, "wide": .32, "upper_up": .15}, "Z": {"jaw_open": .06, "wide": .30, "upper_up": .12},
    "SH": {"jaw_open": .08, "round": .55, "upper_up": .2}, "CH": {"jaw_open": .08, "round": .50, "upper_up": .18},
    "JH": {"jaw_open": .08, "round": .48}, "T": {"jaw_open": .11, "tongue_up": .55, "wide": .10},
    "D": {"jaw_open": .13, "tongue_up": .55, "wide": .08}, "N": {"jaw_open": .13, "tongue_up": .6},
    "K": {"jaw_open": .20}, "G": {"jaw_open": .20}, "NG": {"jaw_open": .20}, "HH": {"jaw_open": .28},
}
VOWELS = {"AA", "AE", "AH", "AO", "AW", "AY", "EH", "ER", "EY", "IH", "IY", "OW", "OY", "UH", "UW"}
CLOSED = {"M", "B", "P", "F", "V"}
# typical durations in seconds, and how strongly each phoneme insists on its shape
DUR = {**dict.fromkeys(VOWELS, .115), "AW": .16, "AY": .16, "OY": .18, "OW": .14, "EY": .135, "IY": .12, "UW": .12, "AH": .07, "IH": .07,
       "S": .105, "SH": .11, "CH": .11, "F": .095, "Z": .08, "V": .06, "TH": .06, "T": .06, "D": .05, "B": .06, "P": .08, "K": .08,
       "G": .06, "M": .07, "N": .06, "NG": .07, "L": .06, "R": .065, "W": .065, "Y": .055, "HH": .055, "JH": .08, "sil": .12}
FIRM = {"M": 1.5, "B": 1.5, "P": 1.5, "F": 1.5, "V": 1.5, "W": 2.0, "SH": 2, "CH": 2, "UW": 2, "TH": 1.6, "S": 1.3, "L": 1.1, "HH": .25,
        "K": .5, "G": .5, "NG": .5, "T": .7, "D": .7, "N": .7}

# acoustic prototypes: loudness, high-frequency share, voicing, F1/1000, F2/1000 (formants only for voiced sounds)
ACOUSTIC = {
    "sil": (.04, .30, .10, None, None), "AA": (.95, .10, .95, .75, 1.15), "AE": (.92, .14, .95, .72, 1.75), "AH": (.80, .10, .92, .60, 1.25),
    "AO": (.88, .06, .95, .58, .88), "AW": (.92, .09, .95, .68, 1.2), "AY": (.92, .11, .95, .68, 1.5), "EH": (.88, .13, .95, .57, 1.85),
    "ER": (.78, .08, .95, .48, 1.35), "EY": (.84, .13, .95, .46, 2.1), "IH": (.76, .12, .95, .42, 2.0), "IY": (.74, .14, .95, .31, 2.35),
    "OW": (.86, .05, .95, .48, .95), "OY": (.86, .07, .95, .48, 1.2), "UH": (.75, .06, .95, .45, 1.1), "UW": (.68, .04, .95, .33, 1.15),
    "W": (.60, .03, .92, .33, .75), "R": (.62, .06, .92, .40, 1.25), "Y": (.62, .12, .92, .30, 2.2), "L": (.62, .05, .92, .38, 1.15),
    "M": (.48, .04, .92, .28, 1.1), "N": (.48, .05, .92, .30, 1.5), "NG": (.46, .05, .92, .30, 1.5), "B": (.26, .10, .60, None, None),
    "D": (.30, .22, .55, None, None), "G": (.28, .16, .55, None, None), "P": (.16, .35, .12, None, None), "T": (.24, .70, .08, None, None),
    "K": (.22, .45, .08, None, None), "F": (.24, .72, .10, None, None), "V": (.42, .22, .70, None, None), "TH": (.26, .50, .35, None, None),
    "S": (.40, .97, .05, None, None), "Z": (.42, .75, .45, None, None), "SH": (.50, .88, .05, None, None), "CH": (.38, .85, .06, None, None),
    "JH": (.36, .60, .35, None, None), "HH": (.26, .35, .25, None, None),
}

COMMON = {k: v.split() for k, v in (x.split("=") for x in """the=DH AH|a=AH|an=AE N|of=AH V|to=T UW|and=AE N D|in=IH N|is=IH Z|you=Y UW|your=Y AO R|i=AY|it=IH T|was=W AH Z|are=AA R|were=W ER|he=HH IY|she=SH IY|we=W IY|me=M IY|be=B IY|my=M AY|by=B AY|they=DH EY|their=DH EH R|there=DH EH R|where=W EH R|what=W AH T|who=HH UW|how=HH AW|why=W AY|when=W EH N|do=D UW|does=D AH Z|done=D AH N|don't=D OW N T|did=D IH D|have=HH AE V|has=HH AE Z|had=HH AE D|one=W AH N|once=W AH N S|two=T UW|three=TH R IY|four=F AO R|five=F AY V|eight=EY T|said=S EH D|says=S EH Z|say=S EY|no=N OW|know=N OW|now=N AW|not=N AA T|so=S OW|go=G OW|going=G OW IH NG|gone=G AO N|come=K AH M|some=S AH M|love=L AH V|live=L IH V|give=G IH V|here=HH IH R|hear=HH IH R|for=F AO R|from=F R AH M|or=AO R|all=AO L|will=W IH L|i'll=AY L|i'm=AY M|you're=Y AO R|we'll=W IY L|it's=IH T S|that's=DH AE T S|let's=L EH T S|can't=K AE N T|would=W UH D|could=K UH D|should=SH UH D|good=G UH D|look=L UH K|book=B UH K|took=T UH K|put=P UH T|any=EH N IY|many=M EH N IY|very=V EH R IY|every=EH V R IY|ever=EH V ER|never=N EH V ER|over=OW V ER|other=AH DH ER|mother=M AH DH ER|father=F AA DH ER|brother=B R AH DH ER|people=P IY P AH L|world=W ER L D|word=W ER D|work=W ER K|water=W AO T ER|great=G R EY T|eye=AY|eyes=AY Z|heart=HH AA R T|light=L AY T|night=N AY T|right=R AY T|bright=B R AY T|high=HH AY|sky=S K AY|star=S T AA R|stars=S T AA R Z|old=OW L D|little=L IH T AH L|only=OW N L IY|again=AH G EH N|away=AH W EY|always=AO L W EY Z|home=HH OW M|hello=HH AH L OW|hi=HH AY|hey=HH EY|yes=Y EH S|please=P L IY Z|thank=TH AE NG K|thanks=TH AE NG K S|sorry=S AA R IY|friend=F R EH N D|friends=F R EH N D Z|think=TH IH NG K|thing=TH IH NG|this=DH IH S|that=DH AE T|these=DH IY Z|those=DH OW Z|then=DH EH N|than=DH AE N|them=DH EH M|though=DH OW|through=TH R UW|enough=IH N AH F|laugh=L AE F|because=B IH K AO Z|before=B IH F AO R|about=AH B AW T|wait=W EY T|way=W EY|day=D EY|today=T AH D EY|tonight=T AH N AY T|tomorrow=T AH M AA R OW|beautiful=B Y UW T AH F AH L|music=M Y UW Z IH K|minute=M IH N AH T|moment=M OW M AH N T|sure=SH UH R|both=B OW TH|most=M OW S T|own=OW N|show=SH OW|snow=S N OW|down=D AW N|town=T AW N|out=AW T|our=AW ER|house=HH AW S|found=F AW N D|lost=L AO S T|keep=K IY P|keeps=K IY P S|warm=W AO R M|cold=K OW L D|wish=W IH SH|story=S T AO R IY|first=F ER S T|move=M UW V|shoe=SH UW|door=D AO R|afraid=AH F R EY D|lantern=L AE N T ER N|small=S M AO L|dark=D AA R K|please=P L IY Z|into=IH N T UW|onto=AA N T UW|been=B IH N|being=B IY IH NG|really=R IH L IY|idea=AY D IY AH|along=AH L AO NG|belong=B IH L AO NG|sun=S AH N|run=R AH N|time=T AY M|life=L AY F|voice=V OY S|human=HH Y UW M AH N|action=AE K SH AH N|something=S AH M TH IH NG|nothing=N AH TH IH NG|everything=EH V R IY TH IH NG|listen=L IH S AH N|walk=W AO K|talk=T AO K|half=HH AE F|island=AY L AH N D|answer=AE N S ER|child=CH AY L D|children=CH IH L D R AH N|woman=W UH M AH N|women=W IH M IH N""".split("|"))}

RULES = [  # longest first; (letters, phonemes, needs)
    ("tion", "SH AH N"), ("sion", "ZH AH N"), ("ture", "CH ER"), ("ough", "OW"), ("augh", "AO"), ("eigh", "EY"), ("tch", "CH"), ("igh", "AY"),
    ("dge", "JH"), ("air", "EH R"), ("ear", "IH R"), ("eer", "IH R"), ("our", "AW R"), ("oor", "AO R"), ("ous", "AH S"), ("sch", "S K"),
    ("ch", "CH"), ("sh", "SH"), ("th", "TH"), ("ph", "F"), ("wh", "W"), ("ck", "K"), ("ng", "NG"), ("qu", "K W"), ("kn", "N"), ("wr", "R"),
    ("ee", "IY"), ("ea", "IY"), ("oo", "UW"), ("ou", "AW"), ("ow", "OW"), ("oa", "OW"), ("ai", "EY"), ("ay", "EY"), ("oi", "OY"), ("oy", "OY"),
    ("au", "AO"), ("aw", "AO"), ("ew", "UW"), ("ue", "UW"), ("ie", "IY"), ("ei", "IY"), ("ey", "IY"), ("ar", "AA R"), ("or", "AO R"),
    ("er", "ER"), ("ir", "ER"), ("ur", "ER"), ("bb", "B"), ("dd", "D"), ("ff", "F"), ("gg", "G"), ("ll", "L"), ("mm", "M"), ("nn", "N"),
    ("pp", "P"), ("rr", "R"), ("ss", "S"), ("tt", "T"), ("zz", "Z"), ("cc", "K"),
]
LETTER = {"a": "AE", "b": "B", "c": "K", "d": "D", "e": "EH", "f": "F", "g": "G", "h": "HH", "i": "IH", "j": "JH", "k": "K", "l": "L",
          "m": "M", "n": "N", "o": "AA", "p": "P", "q": "K", "r": "R", "s": "S", "t": "T", "u": "AH", "v": "V", "w": "W", "x": "K S", "y": "IY", "z": "Z"}
LONG = {"a": "EY", "e": "IY", "i": "AY", "o": "OW", "u": "UW", "y": "AY"}
DIGITS = "zero one two three four five six seven eight nine".split()


def word_phonemes(word: str) -> list[str]:
    w = re.sub(r"[^a-z']", "", word.lower())
    if w in COMMON:
        ph = COMMON[w]
    elif w.endswith("s") and w[:-1] in COMMON:
        ph = COMMON[w[:-1]] + ["Z"]
    elif w.endswith("ing") and w[:-3] in COMMON:
        ph = COMMON[w[:-3]] + ["IH", "NG"]
    else:
        w = w.replace("'", "")
        out, i, n = [], 0, len(w)
        while i < n:
            for pat, rep in RULES:
                if w.startswith(pat, i):
                    out += rep.split()
                    i += len(pat)
                    break
            else:
                c = w[i]
                nxt = w[i + 1:i + 3]
                if c == "e" and i == n - 1 and n > 2:
                    pass  # silent
                elif c in LONG and len(nxt) == 2 and nxt[0] not in "aeiouywxr" and nxt[1] == "e" and i + 3 == n:
                    out.append(LONG[c])  # magic e
                elif c == "y" and i == 0:
                    out.append("Y")
                elif c == "y" and n <= 3:
                    out.append("AY")
                elif c == "c" and nxt[:1] in ("e", "i", "y"):
                    out.append("S")
                elif c == "g" and nxt[:1] in ("e", "i") and i:
                    out.append("JH")
                elif c in "aeio" and i == n - 1:
                    out.append({"a": "AH"}.get(c, LONG[c]))
                else:
                    out += LETTER.get(c, "").split()
                i += 1
        ph = out
    return ["TH" if p == "DH" else "SH" if p == "ZH" else p for p in ph]


# letters with their vowel signs: \w alone would cut Devanagari, Tamil, Thai or Arabic words to pieces
LETTERS = r"(?:[^\W_]|[\u0300-\u036f\u064b-\u0652\u0900-\u0963\u0966-\u0dff\u0e31-\u0e3a\u0e47-\u0e4e\u200c\u200d])"


def words_of(text: str) -> list[tuple[str, bool]]:
    """Words, each with whether punctuation (a likely pause) follows it."""
    text = re.sub(r"[0-9]", lambda m: " " + DIGITS[int(m[0])] + " ", text)
    return [(w, bool(p)) for w, p in re.findall(rf"({LETTERS}+(?:['’]{LETTERS}+)*)\s*([,.!?;:…—।॥。、！？，؟،-]*)", text.replace("’", "'"))]


# ---- other languages: IPA, as espeak and Piper write it, to the same mouth shapes

IPA = {"a": "AA", "ɑ": "AA", "ɒ": "AO", "ɐ": "AH", "æ": "AE", "ʌ": "AH", "ə": "AH", "ɔ": "AO", "o": "OW", "ɤ": "AH", "e": "EY", "ɛ": "EH", "ɜ": "ER", "ɝ": "ER", "ɚ": "ER", "i": "IY", "ɪ": "IH", "ɨ": "IH",
       "y": "UW", "ʏ": "UH", "ø": "UH", "œ": "UH", "u": "UW", "ʊ": "UH", "ɯ": "IH", "ʉ": "UW", "w": "W", "ʋ": "V", "ɥ": "W", "j": "Y", "ʎ": "Y", "r": "R", "ɹ": "R", "ɾ": "D", "ɽ": "D", "ɻ": "R", "ʀ": "HH", "ʁ": "HH",
       "l": "L", "ɫ": "L", "ɭ": "L", "ɬ": "L", "m": "M", "n": "N", "ɲ": "N", "ɳ": "N", "ŋ": "NG", "ɴ": "NG", "p": "P", "b": "B", "β": "B", "ɓ": "B", "ɸ": "F", "f": "F", "v": "V", "ⱱ": "V", "θ": "TH", "ð": "TH",
       "t": "T", "ʈ": "T", "d": "D", "ɖ": "D", "ɗ": "D", "s": "S", "z": "Z", "ʃ": "SH", "ʂ": "SH", "ɕ": "SH", "ʒ": "SH", "ʐ": "SH", "ʑ": "SH", "ç": "SH", "c": "CH", "ɟ": "JH", "k": "K", "q": "K", "ɡ": "G", "g": "G", "ɢ": "G",
       "x": "HH", "χ": "HH", "ɣ": "HH", "h": "HH", "ɦ": "HH", "ħ": "HH", "ʔ": "HH", "ʕ": "HH"}
STOPS = set(",.!?;:…।॥。、！？，؟،")


def timed_ipa(spoken: list, n_words: int) -> list[tuple[str, int, float, float]]:
    """Timed IPA from an engine to timed phonemes: exact, so nothing has to be guessed from the sound."""
    out: list = []
    w, gap = -1, True
    for sym, s, e in spoken:
        p = IPA.get(sym[:1])
        if sym in STOPS or sym in ("", " ", "^", "$", "_"):
            gap |= sym in (" ", "^", "$")
            p = "sil"
        if p is None:  # stress and length marks belong to the sound before them
            if out:
                out[-1][3] = e
            continue
        if p == "sil" and out and out[-1][0] == "sil":
            out[-1][3] = e
            continue
        if p != "sil" and gap:
            w, gap = w + 1, False
        out.append([p, -1 if p == "sil" else w, s, e])
    k = max(1, w + 1)
    return [(p, i if i < 0 else min(n_words - 1, i * n_words // k if k != n_words else i), s, e) for p, i, s, e in out if e > s]


def ipa_sequence(symbols: list[str], text: str):
    """Untimed IPA to an alignment sequence like sequence()."""
    words = [w for w, _ in words_of(text)]
    ph = timed_ipa([(c, i, i + 1) for i, c in enumerate(symbols)], len(words))
    seq = [("sil", -1, True)]
    for p, w, _, _ in ph:
        if p != "sil" or seq[-1][0] != "sil":
            if p != "sil" and seq[-1][0] != "sil" and seq[-1][1] != w:
                seq.append(("sil", -1, True))
            seq.append((p, w, p == "sil"))
    if seq[-1][0] != "sil":
        seq.append(("sil", -1, True))
    return seq, words


def is_english(text: str, language: str | None) -> bool:
    return language.lower().startswith("en") if language else not re.search(r"[^\W\d_a-zA-Zàâçéèêëïñôöûü]", text)


# ---- audio

def load_wav(path: str):
    """Mono float samples; anything Blender can decode is read through aud."""
    import aud

    s = aud.Sound(path)
    sr = int(s.specs[0])
    return np.asarray(s.data(), float).mean(axis=1), sr


def features(x, sr: int) -> dict:
    """Per-frame loudness, brightness, voicing, pitch and first two formants."""
    if sr > 16500:  # 16 kHz is plenty for speech
        n = int(len(x) * 16000 / sr)
        spec = np.fft.rfft(x)
        x, sr = np.fft.irfft(spec[: n // 2 + 1], n) * (n / len(x)), 16000
    hop, win = sr // RATE, int(sr * .030)
    n = max(1, 1 + (len(x) - 1) // hop)
    pad = np.concatenate([np.zeros(win // 2), x, np.zeros(win + hop)])
    fr = pad[np.arange(n)[:, None] * hop + np.arange(win)[None]]
    w = fr * np.hanning(win)
    rms = np.sqrt((w ** 2).mean(1)) + 1e-9
    top = np.percentile(rms, 97)
    db = 20 * np.log10(rms / top)
    loud = np.clip((db + 45) / 45, 0, 1.1)
    sp = abs(np.fft.rfft(w, 1024)) ** 2
    f = np.fft.rfftfreq(1024, 1 / sr)
    hf = sp[:, f > 2800].sum(1) / (sp.sum(1) + 1e-12)
    ac = np.fft.irfft(abs(np.fft.rfft(w, 2048)) ** 2)[:, : sr // 70]
    ac = ac / (ac[:, :1] + 1e-12)
    lo = sr // 420
    lag = ac[:, lo:].argmax(1) + lo
    voiced = np.clip(ac[np.arange(n), lag] * 1.35, 0, 1) * (loud > .15)
    pitch = np.where(voiced > .5, sr / lag, 0.0)
    f1, f2 = np.zeros(n), np.zeros(n)
    order = 12
    pre = np.concatenate([x[:1], x[1:] - .95 * x[:-1]])
    pad2 = np.concatenate([np.zeros(win // 2), pre, np.zeros(win + hop)])
    fw = pad2[np.arange(n)[:, None] * hop + np.arange(win)[None]] * np.hamming(win)
    r = np.fft.irfft(abs(np.fft.rfft(fw, 2048)) ** 2)[:, : order + 1]
    idx = np.nonzero(voiced > .5)[0]
    if len(idx):
        R = r[idx][:, abs(np.arange(order)[:, None] - np.arange(order)[None])] + np.eye(order) * (r[idx][:, :1, None] * 1e-3 + 1e-12)
        a = np.linalg.solve(R, r[idx][:, 1:, None])[..., 0]
        comp = np.zeros((len(idx), order, order))  # companion matrices: all roots in one call
        comp[:, 0] = a
        comp[:, np.arange(1, order), np.arange(order - 1)] = 1
        z = np.linalg.eigvals(comp)
        for i, row in zip(idx, z):
            fq = np.angle(row) * sr / (2 * np.pi)
            bw = -np.log(np.abs(row) + 1e-9) * sr / np.pi
            c = np.sort(fq[(fq > 180) & (fq < 3400) & (bw < 500)])
            if len(c):
                f1[i] = c[0] / 1000
                f2[i] = (c[1] if len(c) > 1 else c[0] * 2.5) / 1000
    return {"loud": loud, "hf": hf, "voiced": voiced, "pitch": pitch, "f1": f1, "f2": f2, "n": n}


def scores(ft: dict, phones: list[str]):
    """Log-likelihood of each phoneme in every frame, normalised for the speaker's own formant range."""
    v = (ft["f1"] > 0) & (ft["loud"] > .5)
    k1 = np.clip(.50 / np.median(ft["f1"][v]), .7, 1.4) if v.sum() > 10 else 1
    k2 = np.clip(1.50 / np.median(ft["f2"][v]), .7, 1.4) if v.sum() > 10 else 1
    out = np.zeros((ft["n"], len(phones)))
    for j, p in enumerate(phones):
        e, h, vo, f1, f2 = ACOUSTIC[p]
        s = -((ft["loud"] - e) / (.14 if p == "sil" else .24)) ** 2 - ((ft["hf"] - h) / .26) ** 2 * (0 if p == "sil" else 1) - ((ft["voiced"] - vo) / .38) ** 2
        if f1:
            has = ft["f1"] > 0
            s -= np.where(has, ((ft["f1"] * k1 - f1) / .16) ** 2 * .7 + ((ft["f2"] * k2 - f2) / .42) ** 2 * .7, 2.0)
        out[:, j] = np.maximum(s, -14)
    # a sudden change in sound is where phonemes meet
    return out


def align(ft: dict, seq: list[tuple[str, int, bool]]) -> list[tuple[str, int, float, float]]:
    """Forced alignment. seq: (phoneme, word index, optional). Returns (phoneme, word, start s, end s)."""
    n, m = ft["n"], len(seq)
    names = sorted({p for p, _, _ in seq})
    sc = scores(ft, names)
    S = sc[:, [names.index(p) for p, _, _ in seq]] * WEIGHTS[0]
    # semi-Markov Viterbi: explicit durations stop phonemes from collapsing or stretching
    cum = np.vstack([np.zeros((1, m)), np.cumsum(S, 0)])
    speech = (ft["loud"] > .30).sum()
    planned = sum(DUR[p] for p, _, _ in seq if p != "sil") * RATE
    tempo = np.clip(speech / max(planned, 1), .5, 2.5)
    best = np.full((m + 1, n + 1), -1e18)
    back = np.zeros((m + 1, n + 1), int)
    best[0, 0] = 0
    for j, (p, _, opt) in enumerate(seq):
        if p == "sil":
            ds = np.arange(0 if opt else 1, n + 1) if j in (0, m - 1) else np.arange(0 if opt else 1, 220)
            pr = np.where(ds == 0, 0, -.8) - .000 * ds
        else:
            mean = DUR[p] * RATE * tempo
            ds = np.arange(2, int(max(10, mean * 4.2)))
            pr = -WEIGHTS[1] * np.log(ds / mean) ** 2
        cur, bk = best[j + 1], back[j + 1]
        for d, q in zip(ds, pr):
            if d > n:
                break
            c = best[j, : n + 1 - d] + cum[d:, j] - cum[: n + 1 - d, j] + q
            t = cur[d:]
            hit = c > t
            t[hit] = c[hit]
            bk[d:][hit] = d
    t, out = n, []
    if best[m, n] < -1e17:  # more words than audio: spread them evenly
        tot = sum(DUR[p] for p, _, _ in seq)
        x = 0.0
        for p, w, _ in seq:
            d = DUR[p] / tot * n / RATE
            out.append((p, w, x, x + d))
            x += d
        return out
    for j in range(m, 0, -1):
        d = back[j, t]
        if d:
            out.append((seq[j - 1][0], seq[j - 1][1], (t - d) / RATE, t / RATE))
        t -= d
    return out[::-1]


def sequence(text: str):
    seq, words = [("sil", -1, True)], []
    ws = words_of(text)
    for i, (w, _) in enumerate(ws):
        words.append(w)
        seq += [(p, i, False) for p in word_phonemes(w)]
        if i < len(ws) - 1:
            seq.append(("sil", -1, True))
    seq.append(("sil", -1, True))
    return seq, words


def recognise(ft: dict) -> list[tuple[str, int, float, float]]:
    """No transcript: the most likely run of mouth-relevant sounds from the audio alone."""
    names = ["sil", "AA", "AE", "AH", "AO", "EH", "IH", "IY", "OW", "UW", "ER", "M", "N", "S", "SH", "F", "T", "D", "L", "W", "V"]
    S = scores(ft, names)
    n, m = S.shape
    sw = 5.0
    best, back = S[0].copy(), np.zeros((n, m), int)
    for t in range(1, n):
        j = int(best.argmax())
        stay, jump = best, best[j] - sw
        back[t] = np.where(stay >= jump, np.arange(m), j)
        best = np.maximum(stay, jump) + S[t]
    path = [int(best.argmax())]
    for t in range(n - 1, 0, -1):
        path.append(back[t][path[-1]])
    path = path[::-1]
    out, s = [], 0
    for t in range(1, n + 1):
        if t == n or path[t] != path[s]:
            out.append((names[path[s]], -1, s / RATE, t / RATE))
            s = t
    return out


def plan_text(text: str, wpm=165) -> list[tuple[str, int, float, float]]:
    """Timing without audio, for silent or placeholder dialogue."""
    k = 165 / wpm
    out, t = [("sil", -1, 0.0, .08)], .08
    for i, (w, pause) in enumerate(words_of(text)):
        for p in word_phonemes(w):
            d = DUR[p] * k
            out.append((p, i, t, t + d))
            t += d
        gap = .30 * k if pause else .02 * k
        out.append(("sil", -1, t, t + gap))
        t += gap
    return out


def mouth_curves(ph: list, fps: float, loud=None, intensity=1.0) -> dict[str, np.ndarray]:
    """Blend phonemes into smooth control curves with coarticulation: shapes start before their sound and overlap,
    and closures (m, b, p, f, v) always win."""
    dur = max(e for *_, e in ph) + .25
    t = np.arange(int(dur * fps) + 1) / fps
    names = ["jaw_open", "wide", "round", "press", "f_lip", "tongue_up", "upper_up"]
    num, den = {k: np.zeros_like(t) for k in names}, {k: np.full_like(t, 1e-4) for k in names}
    for p, _, s, e in ph:
        if p == "sil" and e - s < .05:
            continue
        shape = MOUTH[p]
        firm = FIRM.get(p, 1.0 if p != "sil" else .9)
        lead = .045 if p != "sil" else .0  # lips move ahead of the voice
        s1 = s - lead
        for k in names:
            wk = firm * (.55 if k not in shape and p != "sil" and firm < 2 else 1)
            if k in ("round", "wide") and p not in VOWELS and firm < 1.2:
                wk *= .3  # neutral consonants take the lip shape of their neighbours
            rate = 34 if p in CLOSED else 15 if k == "jaw_open" else 19  # closures are quick, vowels linger
            out = np.maximum(np.maximum(s1 - t, t - e), 0)
            w = wk * np.exp(-out * rate * 1.5)
            num[k] += w * w * shape.get(k, 0)
            den[k] += w * w
    c = {k: num[k] / den[k] for k in names}
    if loud is not None:
        amp = np.interp(t, np.arange(len(loud)) / RATE, np.convolve(loud, np.ones(9) / 9, "same"))
        c["jaw_open"] *= .55 + .62 * np.clip(amp, 0, 1.1)
    for p, _, s, e in ph:  # a lip closure must actually close on at least one frame
        if p in CLOSED:
            k = "f_lip" if p in "FV" else "press"
            w = np.exp(-((t - (s + e) / 2) / max(.028, .55 / fps)) ** 2)
            c["jaw_open"] *= 1 - w * .97
            c["wide"] *= 1 - .6 * w
            c["round"] *= 1 - .4 * w
            c["upper_up"] *= 1 - w
            c[k] = np.maximum(c[k], w * MOUTH[p][k])
    for k in ("jaw_open", "wide", "round", "upper_up"):
        c[k] *= intensity
    return c | {"_t": t}


def accents(ft: dict | None, ph: list, words: list[str]) -> list[dict]:
    """Stressed moments: where a speaker's brows, head and hands would hit."""
    small = set("a an the of to and in is it was are be on at as or if we he she they you i my me so do that this for with but his her its your our".split())
    spans: dict[int, list] = {}
    for p, w, s, e in ph:
        if w >= 0:
            a = spans.setdefault(w, [s, e, s])
            a[1] = e
            if p in VOWELS and a[2] == a[0]:
                a[2] = s
    out = []
    for w, (s, e, v) in spans.items():
        score = .35 if words[w].lower() in small else .75
        score += min(.3, (e - s) * .5)
        if ft is not None:
            a, b = int(s * RATE), max(int(s * RATE) + 1, int(e * RATE))
            pit, all_p = ft["pitch"][a:b], ft["pitch"][ft["pitch"] > 0]
            if len(all_p) > 5 and (pit > 0).any():
                score += .5 * float(np.clip((np.median(pit[pit > 0]) / np.median(all_p) - 1) * 3, -.5, 1))
            score += .4 * float(ft["loud"][a:b].max() - .8)
        out.append({"word": words[w], "start": s, "end": e, "time": v, "score": round(float(score), 3)})
    return out
