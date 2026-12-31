"""Voice engines. Each runs outside Blender's Python, so heavy models stay optional downloads.

An engine is a dict:
  say(text, out, voice, language, speed, style) writes a WAV to out. May return
      {"voice": the one used, "language": the one spoken, "ipa": [(symbol, start s, end s)] for exact lip sync}
  voices() -> [{"name", "language", "gender"?, "license", "publish": True/False/None, "installed"?}]
  ready() -> bool      install(voices, say_progress) downloads it
  controls: which style keys it understands      publish: may the result be shared?
"""

from __future__ import annotations

import atexit
import json
import math
import os
import platform
import re
import shutil
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

from .paths import PKG, user_dir
from .registry import ToolError

# one vocabulary for every engine; faces use the same emotion names
EMOTIONS = ("neutral", "happy", "joy", "sad", "angry", "afraid", "surprised", "tender", "calm", "proud", "confused", "disgusted", "embarrassed", "relieved")
STYLE = {  # key -> (low end, high end), each -1..1 unless noted
    "age": "-1 child, 1 elderly", "gender": "-1 masculine, 1 feminine", "tone": "-1 deeper, 1 higher", "melody": "-1 flat, 1 sing-song", "whisper": "0-1",
    "shout": "0-1", "lively": "0-1", "chatty": "0-1", "soft": "0-1", "raspy": "0-1", "deep": "0-1", "authority": "0-1", "hesitant": "0-1", "accent": "british, american, scottish, irish, australian, indian, welsh",
}
ENGINES: dict[str, dict] = {}


def engine_def(name: str, **k) -> dict:
    ENGINES[name] = {"name": name, "label": name, "controls": [], "source": "builtin", "license": "", "install": None, "size_mb": 0, "note": "", **k}
    return ENGINES[name]


def packs(*p: str) -> Path:
    return user_dir("packs").joinpath(*p)


def run(cmd: list, timeout=900, **k) -> str:
    try:
        p = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, timeout=timeout, **k)
    except FileNotFoundError:
        raise ToolError(f"'{cmd[0]}' is not installed") from None
    except subprocess.TimeoutExpired:
        raise ToolError(f"{Path(str(cmd[0])).name} did not finish within {timeout}s") from None
    if p.returncode:
        raise ToolError(f"{Path(str(cmd[0])).name} failed: {(p.stderr or p.stdout).strip()[-600:]}")
    return p.stdout


def fetch(url: str, dst: Path, progress: Callable[[float], None] | None = None, limit_mb: float = 4000) -> Path:
    """Download to a side file and move into place, so a broken download never looks finished."""
    if dst.exists() and dst.stat().st_size:
        return dst
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".part")
    for left in (2, 1, 0):  # a busy server says how long to wait
        try:
            return _fetch(url, dst, tmp, progress, limit_mb)
        except urllib.error.HTTPError as e:
            wait = e.headers.get("Retry-After") or "5"
            wait = int(wait) if wait.isdigit() else 5
            if e.code != 429 or not left or wait > 30:
                raise ToolError(f"Could not download {dst.name}: " + ("the server is busy. Try again in a few minutes" if e.code == 429 else f"the server answered {e.code}")) from None
            time.sleep(max(2, wait))
    return dst


def _fetch(url, dst, tmp, progress, limit_mb) -> Path:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "kinoforge (open source film tool)"}), timeout=60) as r, open(tmp, "wb") as f:
            total, got = int(r.headers.get("Content-Length") or 0), 0
            while b := r.read(1 << 20):
                got += len(b)
                if got > limit_mb * 1e6:
                    raise ToolError(f"{dst.name} is larger than {limit_mb:g} MB")
                f.write(b)
                if progress and total:
                    progress(got / total)
        if total and got != total:
            raise ToolError(f"Download of {dst.name} was cut short. Try again")
        tmp.replace(dst)
    except urllib.error.HTTPError:
        raise
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise ToolError(f"Could not download {dst.name}: {getattr(e, 'reason', e)}") from None
    finally:
        tmp.unlink(missing_ok=True)
    return dst


# ---- installs run in the background and report progress

INSTALLS: dict[str, dict] = {}


def install(name: str, voices: list[str], wait: bool) -> dict:
    e = ENGINES.get(name)
    if not e or not e["install"]:
        raise ToolError(f"No installable voice pack '{name}'. Available: {', '.join(k for k, v in ENGINES.items() if v['install'])}")
    st = INSTALLS.get(name)
    if st and st["state"] == "installing":
        return st
    st = INSTALLS[name] = {"pack": name, "state": "installing", "step": "starting"}

    def work():
        from .engine import engine

        def say(step):
            if step != st["step"]:
                st["step"] = step
                engine.touch()
        try:
            e["install"](voices, say)
            st.update(state="ready", step="done")
        except Exception as x:  # noqa: BLE001
            st.update(state="failed", step="", error=str(x))
        engine.touch()
    th = threading.Thread(target=work, daemon=True)
    th.start()
    if wait:
        th.join()
        if st["state"] == "failed":
            raise ToolError(st["error"])
    return st


# ---- the computer's own voices

def system_say(text, out, voice, language, speed, style):
    if shutil.which("say"):
        if language and not voice:
            voice = next((v["name"] for v in system_voices() if v["language"].lower().startswith(language.lower().replace("_", "-"))), None)
            if not voice:
                raise ToolError(f"This Mac has no '{language}' voice")
        run(["say", "-o", out, "--data-format=LEI16@22050", "-r", round(172 * speed), *(["-v", voice] if voice else []), "--", text], 120)
    else:
        run([shutil.which("espeak-ng") or "espeak", "-w", out, "-s", round(160 * speed), "-v", voice or (language or "en").lower().replace("_", "-"), "--", text], 120)


_sys: list[dict] = []


def system_voices():
    if not _sys and shutil.which("say"):
        for ln in run(["say", "-v", "?"], 20).splitlines():
            if m := re.match(r"(.+?)\s+([a-z]{2,3}_\w+)\s+#", ln):
                _sys.append({"name": m[1].strip(), "language": m[2].replace("_", "-"), "license": "Apple: personal, non-commercial use", "publish": False})
    elif not _sys and (x := shutil.which("espeak-ng") or shutil.which("espeak")):
        for ln in run([x, "--voices"], 20).splitlines()[1:]:
            c = ln.split()
            if len(c) > 3:
                _sys.append({"name": c[1], "language": c[1], "license": "GPL engine, output is yours", "publish": True})
    return _sys


engine_def("system", label="Computer voice", say=system_say, voices=system_voices, controls=["speed"],
           ready=lambda: bool(shutil.which("say") or shutil.which("espeak-ng") or shutil.which("espeak")),
           license="Apple system voices may not be published" if platform.system() == "Darwin" else "espeak-ng (GPL)",
           note="Drafts only: Apple's licence does not allow sharing them" if platform.system() == "Darwin" else "")


# ---- Piper: small, quick, ~70 locales, and it knows exactly when each sound is spoken

PIPER_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
PIPER_PICK = {"en": "en_US-ljspeech-high", "ne": "ne_NP-chitwan-medium"}  # public domain / CC0 first
PIPER_RUN = """import sys,json,wave
from piper_tts import PiperVoice,SynthesisConfig
a=json.load(sys.stdin); v=PiperVoice.load(a['model'],include_alignments=True)
c=SynthesisConfig(speaker_id=a['speaker'],length_scale=1/a['speed'],noise_scale=a['noise'],noise_w_scale=a['noise_w'])
t,out=0,[]
with wave.open(a['out'],'wb') as w:
    for i,k in enumerate(v.synthesize(a['text'],syn_config=c,include_alignments=True)):
        if not i: w.setnchannels(k.sample_channels); w.setsampwidth(k.sample_width); w.setframerate(k.sample_rate)
        s=t
        for p in (k.phoneme_alignments or []):
            d=p.num_samples/k.sample_rate; out.append([p.phoneme,round(s,4),round(s+d,4)]); s+=d
        w.writeframes(k.audio_int16_bytes); t+=len(k.audio_int16_bytes)/k.sample_width/k.sample_channels/k.sample_rate
print(json.dumps(out))
"""


def venv_python(folder: Path) -> Path:
    return folder / "venv" / "bin" / "python"


def make_venv(folder: Path, *req: str):
    py = venv_python(folder)
    if uv := shutil.which("uv"):
        if not py.exists():
            run([uv, "venv", "-q", "--python", "3.12", folder / "venv"])
        run([uv, "pip", "install", "-q", "--python", py, *req])
    else:
        import sys

        if not py.exists():
            run([sys.executable, "-m", "venv", folder / "venv"])
        run([py, "-m", "pip", "install", "-q", *req])


def piper_index() -> dict:
    f = packs("piper", "voices.json")
    return json.loads(f.read_text()) if f.exists() else {}


def may_publish(lic: str) -> bool | None:
    """True when a licence clearly allows sharing the result, False when it clearly does not, None when a person must read it."""
    s = lic.lower()
    if re.search(r"\bby-nc|\bnc\b|non-?commercial|all rights reserved|lessac", s):
        return False
    if re.search(r"\bcc-?0\b|public domain|\bcc[ -]by[ -](sa[ -])?\d|licenses/by(-sa)?/|\bapache\b|\bmit\b", s):
        return True
    return None


def piper_licenses() -> dict:
    """As each voice's model card states it: shipped with KinoForge, plus those read since."""
    f = packs("piper", "licenses.json")
    return json.loads((PKG / "data" / "piper_licenses.json").read_text()) | (json.loads(f.read_text()) if f.exists() else {})


def piper_license(key: str) -> str:
    f = packs("piper", "licenses.json")
    known = piper_licenses()
    if key not in known:
        path = next(iter(piper_index()[key]["files"])).rsplit("/", 1)[0]
        try:
            card = urllib.request.urlopen(PIPER_BASE + path + "/MODEL_CARD", timeout=20).read().decode("utf-8", "replace")
        except OSError:
            return "unknown"
        m = re.search(r"(?im)licen[sc]e:?[ \t]*(\S.*)", card)
        known[key] = m[1].strip() if m else "not stated"
        f.write_text(json.dumps(known, indent=0))
    return known[key]


def piper_voices():
    lic = piper_licenses()
    out = []
    for k, v in piper_index().items():
        n = lic.get(k)
        out.append({"name": k, "language": v["language"]["code"].replace("_", "-"), "language_name": v["language"]["name_english"], "quality": v["quality"],
                    "speakers": v["num_speakers"], "size_mb": round(sum(f["size_bytes"] for f in v["files"].values()) / 1e6),
                    "installed": all(packs("piper", "voices", k + x).exists() for x in (".onnx", ".onnx.json")), "license": n or "unknown", "publish": may_publish(n or "")})
    return out


def piper_install(voices, say):
    d = packs("piper")
    d.mkdir(parents=True, exist_ok=True)
    if not (d / "ok").exists():
        say("installing Piper")
        make_venv(d, "piper-tts[alignment]==1.9.3")
        fetch(PIPER_BASE + "voices.json", d / "voices.json")
        (d / "ok").touch()
    index = piper_index()
    for v in voices or [PIPER_PICK["en"]]:
        v = PIPER_PICK.get(v, v)
        if v not in index:
            raise ToolError(f"No Piper voice '{v}'. voice_list(engine='piper', language=...) shows them")
        piper_license(v)
        for f in index[v]["files"]:
            if f.endswith((".onnx", ".onnx.json")):
                fetch(PIPER_BASE + f, d / "voices" / f.rsplit("/", 1)[1], lambda p, v=v: say(f"downloading {v} {p:.0%}"))


PHONEMIZE = "import sys,json;from piper_tts.phonemize_espeak import EspeakPhonemizer as E;a=json.load(sys.stdin);print(json.dumps(E().phonemize(a['l'],a['t'])))"


def ipa(text: str, language: str) -> list[str] | None:
    """Pronunciation in any language, when Piper's phonemizer is installed."""
    if not packs("piper", "ok").exists():
        return None
    try:
        r = run([venv_python(packs("piper")), "-c", PHONEMIZE], 60, input=json.dumps({"l": {"zh": "cmn"}.get(language[:2], language[:2]), "t": text}))
    except ToolError:
        return None
    return [x for i, s in enumerate(json.loads(r.strip().splitlines()[-1])) for x in ([" "] if i else []) + s]


CUES = {"whisper": {"whisper": 1}, "shout": {"shout": 1}, "soft": {"soft": .6}, "quiet": {"soft": .8}, "excited": {"emotion": "joy", "lively": .6}, "laugh": {"emotion": "joy"}, "cry": {"emotion": "sad", "hesitant": .4},
        "nervous": {"emotion": "afraid", "hesitant": .4}, "scared": {"emotion": "afraid"}, "gentl": {"emotion": "tender"}, "warm": {"emotion": "tender"}, "slow": {"speed": .8}, "fast": {"speed": 1.25}, "hesita": {"hesitant": .8},
        "flat": {"melody": -.8}, "sing": {"melody": 1}, "command": {"authority": 1}} | {e[:-1] if e in ("angry", "happy") else e: {"emotion": e} for e in EMOTIONS if e != "neutral"}


def cues(text: str) -> tuple[str, dict]:
    """'[whispers, sad] I *believe* in you' -> the plain words, and how to say them."""
    style: dict = {}
    for c in re.findall(r"\[([^\]]+)\]", text):
        for w in re.split(r"[,;]|\band\b", c.lower()):
            hit = next((v for k, v in CUES.items() if w.strip().startswith(k)), None)
            if hit is None:
                raise ToolError(f"Unknown cue '[{w.strip()}]'. Try: whispers, shouts, softly, excited, laughing, crying, nervous, gently, slowly, fast, hesitant, commanding, {', '.join(EMOTIONS[1:])}")
            style.update(hit)
    text = re.sub(r"\s+", " ", re.sub(r"\[[^\]]*\]", " ", text)).strip()
    out, spans = "", []
    for i, part in enumerate(re.split(r"\*([^*]+)\*", text)):
        if i % 2:
            spans.append((len(out), len(out) + len(part)))
        out += part
    return out, style | ({"spans": spans} if spans else {})


def piper_say(text, out, voice, language, speed, style):
    name, _, spk = (voice or "").partition("#")
    have = [v for v in piper_voices() if v["installed"]]
    if not name:
        lang = (language or "en").replace("_", "-").lower()
        fit = sorted((v for v in have if v["language"].lower().startswith(lang)), key=lambda v: (v["publish"] is not True, v["quality"] != "high"))
        if not fit:
            raise ToolError(f"No Piper voice installed for '{lang}'. See voice_list(engine='piper', language='{lang}'), then voice_pack(action='install', pack='piper', voices=[...])")
        name = fit[0]["name"]
    model = packs("piper", "voices", name + ".onnx")
    if not model.exists():
        raise ToolError(f"Piper voice '{name}' is not installed. Use voice_pack(action='install', pack='piper', voices=['{name}'])")
    lively = float(style.get("lively", 0)) + .5 * float(style.get("melody", 0))
    a = {"model": str(model), "text": text, "out": out, "speed": speed, "speaker": int(spk) if spk else None, "noise": min(1, .667 + .3 * lively), "noise_w": min(1, .8 + .2 * lively)}
    r = run([venv_python(packs("piper")), "-c", PIPER_RUN], 180, input=json.dumps(a))
    return {"voice": name, "ipa": json.loads(r.strip().splitlines()[-1])}


engine_def("piper", label="Piper", say=piper_say, voices=piper_voices, install=piper_install, ready=lambda: packs("piper", "ok").exists(), size_mb=450,
           controls=["speed", "lively", "melody"], license="GPL engine; each voice has its own licence", note="Fast, about 70 locales including Nepali, exact lip-sync timing. No emotions")


# ---- ZONOS3-Mini: expressive, 43 languages, half a second a line on an M2

ZREV = "9d9dfaae33f8b8303f22966e7b047fb976f261b2"
ZFILES = ("backbone-ptq", "zac-keep2", "spk-encoder", "steer")
ZLANG = {"en": "en_us", "fr": "fr_fr", "pt": "pt_br", "zh": "cmn"}
# our words -> steering doses at full strength, inside the ranges its makers measured as safe
ZMOOD = {"happy": {"emotions.happy": 2.5}, "joy": {"emotions.happy": 3, "mood.arousal": 1}, "sad": {"emotions.sad": 5}, "angry": {"emotions.angry": 3}, "afraid": {"emotions.scared": 8},
         "surprised": {"emotions.surprised": 3}, "tender": {"emotions.adoring": 2, "texture.soft": 1.5}, "calm": {"emotions.serene": 4}, "proud": {"emotions.proud": 3},
         "confused": {"emotions.confused": 2}, "disgusted": {"emotions.disgusted": 3}, "embarrassed": {"emotions.embarrassed": 3}, "relieved": {"emotions.relieved": 3}, "neutral": {}}
ZSTYLE = {"age": ("identity.age", 2), "gender": ("identity.gender", 2), "tone": ("pitch.pitch", 2), "melody": ("pitch.pitch_range", 2), "whisper": ("delivery.whisper", 2), "shout": ("delivery.loud", 2),
          "lively": ("expressive.expressive", 6), "chatty": ("delivery.conversational", 4), "soft": ("texture.soft", 4), "raspy": ("texture.raspy", 4), "deep": ("texture.deep", 4),
          "authority": ("texture.authoritative", 4), "hesitant": ("disfluency.disfluent", 8)}
_z: dict = {"proc": None, "url": None, "used": 0.0, "lock": threading.Lock()}


def zcontrols(style: dict, speed: float = 1) -> dict:
    c: dict = {}
    if abs(speed - 1) > .02:  # measured by its makers: -1 is 1.45x longer, +2 is 0.63x
        c["delivery.tempo"] = max(-2.0, min(2.0, math.log(speed) / (.231 if speed > 1 else .372)))
    k = float(style.get("strength", 1))
    for a, b in ZMOOD.get(style.get("emotion") or "neutral", {}).items():
        c[a] = b * k
    for key, (d, full) in ZSTYLE.items():
        if style.get(key):
            c[d] = c.get(d, 0) + max(-1.0, min(1.0, float(style[key]))) * full
    if style.get("accent"):
        a = f"accents_en.{style['accent']}"
        if style["accent"] not in STYLE["accent"].split(", "):
            raise ToolError(f"No accent '{style['accent']}'. Available: {STYLE['accent']}")
        c[a] = 1.5
    return {a: round(v, 3) for a, v in c.items() if v}


def zreq(path: str, body: dict | None = None, timeout=180) -> bytes:
    r = urllib.request.Request(_z["url"] + path, json.dumps(body).encode() if body else None, {"Content-Type": "application/json"})
    try:
        return urllib.request.urlopen(r, timeout=timeout).read()
    except urllib.error.HTTPError as e:
        raise ToolError(f"ZONOS3: {e.read().decode('utf-8', 'replace')[:300]}") from None
    except OSError as e:
        raise ToolError(f"ZONOS3 server did not answer: {e}") from None


def zstop():
    p, _z["proc"] = _z["proc"], None
    if p:
        _z["url"] = None
        p.terminate()
        try:
            p.wait(8)
        except subprocess.TimeoutExpired:
            p.kill()


atexit.register(zstop)


def zstart():
    """Start the model server when a line is needed; it stops after ten idle minutes and frees its memory."""
    _z["used"] = time.time()
    if url := os.environ.get("KINOFORGE_ZONOS_URL"):
        _z["url"] = url.rstrip("/")
        return
    if _z["proc"] and _z["proc"].poll() is None:
        return
    d = packs("zonos3")
    if not (d / "ok").exists():
        raise ToolError("ZONOS3 is not installed. Use voice_pack(action='install', pack='zonos3')")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    log = d / "server.log"
    _z["proc"] = subprocess.Popen([d / "src/.venv/bin/python", "-m", "zonos3_mlx", d / "gguf/backbone-ptq.gguf", "--host", "127.0.0.1", "--port", str(port),
                                   "--tts-default-voices-dir", d / "src/assets/default_voices"], cwd=d / "src", stdout=open(log, "w"), stderr=subprocess.STDOUT)
    _z["url"] = f"http://127.0.0.1:{port}"
    for _ in range(240):
        if _z["proc"].poll() is not None:
            _z["proc"] = None
            raise ToolError(f"ZONOS3 stopped while starting: {log.read_text()[-500:]}")
        try:
            urllib.request.urlopen(_z["url"] + "/v2/speakers", timeout=2).read()
            break
        except OSError:
            time.sleep(.25)
    else:
        zstop()
        raise ToolError("ZONOS3 did not start within a minute")

    def idle(p=_z["proc"]):
        while p.poll() is None:
            time.sleep(20)
            with _z["lock"]:
                if _z["proc"] is p and time.time() - _z["used"] > 600:
                    zstop()
    threading.Thread(target=idle, daemon=True).start()


ZLOC = {"English": "en-US", "French": "fr-FR", "German": "de-DE", "Hindi": "hi-IN", "Italian": "it-IT", "Korean": "ko-KR", "Mandarin Chinese": "zh-CN", "Portuguese": "pt-BR", "Spanish": "es-ES", "Telugu": "te-IN"}


def zonos_voices():
    root = packs("zonos3", "src/assets/default_voices")
    out = []
    for f in sorted(root.rglob("*.embedding.npy")) if root.exists() else []:
        n = f.name.removesuffix(".embedding.npy")
        g = re.search(r"_([MF])_\d", n)
        kind = re.search(r"_\w\w-(\w+?)_", n)
        loc = ZLOC.get(f.parent.name, "en-US")
        out.append({"name": n.split("_")[0], "language": "en-GB" if "British" in n else "en-IE" if "Irish" in n else loc, "gender": g[1] if g else "F" if "Female" in n else "M",
                    "character": {"announcervoice": "announcer", "asrm": "ASMR"}.get(kind[1], kind[1]) if kind else "", "installed": True, "license": "Apache-2.0", "publish": True})
    for f in sorted(user_dir("voices", "cloned").glob("*.wav")):
        out.append({"name": f.stem, "language": "any", "character": "cloned", "installed": True, "license": "yours: needs the speaker's consent", "publish": None})
    return out


def zonos_install(voices, say):
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise ToolError("The ZONOS3 pack is for Apple Silicon Macs. On Linux run Zyphra's own server (github.com/Zyphra/ZONOS3-Mini) and set KINOFORGE_ZONOS_URL to its address")
    for x in ("git", "uv"):
        if not shutil.which(x):
            raise ToolError(f"ZONOS3 needs '{x}' to install. See " + ("https://docs.astral.sh/uv/" if x == "uv" else "xcode-select --install"))
    d = packs("zonos3")
    src = d / "src"
    if not (src / ".git").exists():
        say("downloading the ZONOS3 runtime")
        src.mkdir(parents=True, exist_ok=True)
        run(["git", "init", "-q", src])
        run(["git", "-C", src, "fetch", "-q", "--depth", "1", "https://github.com/Zyphra/ZONOS3-Mini", ZREV])
        run(["git", "-C", src, "checkout", "-q", ZREV])
    run(["git", "-C", src, "submodule", "update", "-q", "--init", "--depth", "1", "third_party/fusealign-multilingual"])
    say("installing the ZONOS3 runtime")
    run(["uv", "sync", "-q", "--locked", "--package", "zonos3-mlx", "--group", "phonemize"], 1800, cwd=src)
    for f in ZFILES:
        fetch(f"https://huggingface.co/Zyphra/ZONOS3-Mini/resolve/main/gguf/{f}.gguf", d / "gguf" / f"{f}.gguf", lambda p, f=f: say(f"downloading {f} {p:.0%}"))
    (d / "ok").touch()


def zonos_say(text, out, voice, language, speed, style):
    import base64

    with _z["lock"]:
        zstart()
        lang = (language or "").replace("-", "_").lower()
        known = {v["name"].lower(): v for v in zonos_voices()}
        v = known.get((voice or "").lower())
        if voice and not v:
            raise ToolError(f"No ZONOS3 voice '{voice}'. Available: {', '.join(x['name'] for x in known.values())}")
        if not v:
            v = next((x for x in known.values() if lang and not lang.startswith("en") and x["language"].lower().startswith(lang[:2])), known.get("savannah"))
        if not lang:
            lang = (v or {"language": "en-US"})["language"].replace("-", "_").lower() if (v or {}).get("character") != "cloned" else "en"
        caps = _z.setdefault("langs", json.loads(zreq("/v2/capabilities"))["text_norm_languages"])
        code = lang if lang in caps else ZLANG.get(lang[:2], lang[:2])
        if code not in caps:
            raise ToolError(f"ZONOS3 does not speak '{language}'. It knows: {', '.join(caps)}" + (". Piper has a Nepali voice" if lang.startswith("ne") else ""))
        body = {"text": text, "stream": False, "format": "wav", "language": code, "seed": int(style.get("seed", 0)), "speaker_mode": "embedding"}
        if v and v.get("character") == "cloned":
            f = user_dir("voices", "cloned") / f"{v['name']}.wav"
            body.update(speaker_audio_base64=base64.b64encode(f.read_bytes()).decode(), speaker_audio_name=f.name)
        else:
            ids = {s["label"].split()[0].lower(): s["id"] for s in json.loads(zreq("/v2/speakers"))["speakers"]}
            body["speaker_embedding_id"] = ids[(v or {"name": "Savannah"})["name"].lower()]
        body["controls"] = zcontrols(style, speed) or None
        body["control_spans"] = [{"start": a, "end": b, "controls": {"emphasis_nv_nodur.emphasis": 4.5} | ({} if style.get("whisper") else {"mood.arousal": 1.1})} for a, b in style.get("spans", [])] or None
        Path(out).write_bytes(zreq("/v2/generate", body))
        _z["used"] = time.time()
        return {"voice": (v or {"name": "Savannah"})["name"], "language": code}


engine_def("zonos3", label="ZONOS3-Mini", say=zonos_say, voices=zonos_voices, install=zonos_install, size_mb=2500, license="Apache-2.0",
           ready=lambda: bool(os.environ.get("KINOFORGE_ZONOS_URL")) or packs("zonos3", "ok").exists(), controls=["speed", "emotion", "emphasis", *STYLE],
           note="Most expressive: emotions, age, whisper, accents, 43 languages, voice cloning")


# ---- any command

def custom_say(text, out, voice, language, speed, style):
    import shlex

    run([a.format(text=text, out=out, voice=voice or "", language=language or "", speed=speed) for a in shlex.split(os.environ["KINOFORGE_TTS"])], 180)


engine_def("custom", label="Your command", say=custom_say, voices=list, ready=lambda: bool(os.environ.get("KINOFORGE_TTS")), license="yours to check", note="KINOFORGE_TTS with {text} {out} {voice} {language} {speed}")


def pick(name: str | None, voice: str | None, language: str | None) -> dict:
    """The engine to use: the one named, else whichever owns the voice, else the best one installed that speaks the language."""
    if name:
        if name not in ENGINES:
            raise ToolError(f"No voice engine '{name}'. Available: {', '.join(ENGINES)}")
        e = ENGINES[name]
        if not e["ready"]():
            raise ToolError(f"Voice engine '{name}' is not set up. " + (f"Use voice_pack(action='install', pack='{name}')" if e["install"] else e["note"]))
        return e
    if os.environ.get("KINOFORGE_TTS"):
        return ENGINES["custom"]
    extra = [k for k, v in ENGINES.items() if v["source"] != "builtin"]
    ready = [ENGINES[n] for n in ("zonos3", *extra, "piper", "system") if n in ENGINES and ENGINES[n]["ready"]()]
    if not ready:
        raise ToolError("No speech engine found. Use voice_pack(action='install', pack='piper'), or pass recorded audio to speak")
    if voice:
        for e in ready:
            if any(v["name"].lower() == voice.partition("#")[0].lower() for v in e["voices"]()):
                return e
        return next((e for e in ready if e["name"] == "system"), ready[0])
    if language:
        lang = language.lower()[:2]
        for e in ready:
            if any(v["language"].lower().startswith(lang) and v.get("installed", True) for v in e["voices"]()):
                return e
    return ready[0]
