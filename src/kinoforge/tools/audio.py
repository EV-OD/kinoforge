"""Voice packs, each character's own voice, and a music and sound library that remembers licences."""

from __future__ import annotations

import json
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Literal

import bpy

from ..core import sfx
from ..core import voices as vo
from ..core.paths import PKG, user_dir
from ..core.registry import ToolError, tool
from ..core.util import existing
from .performance import cast, face_rig, rigged, spoken, voice_say
from .video import video_add_audio

# ---- voices


@tool("audio", mutates=False, main=False)
def voice_pack(action: Literal["list", "install", "remove"] = "list", pack: str | None = None, voices: list[str] | None = None, wait: bool = False) -> list | dict:
    """Voice packs: see what is installed, add one, or remove one. Installing downloads from the makers' own pages.

    pack: zonos3 (most expressive, 43 languages, 2.5 GB, Apple Silicon) or piper (light, about 70 locales including Nepali)
    voices: piper only: voice names, or a language such as ne
    wait: return when finished; otherwise poll with action list
    """
    if action == "list":
        return [{"pack": e["name"], "label": e["label"], "ready": e["ready"](), "size_mb": e["size_mb"], "license": e["license"], "note": e["note"], "controls": e["controls"],
                 "installable": bool(e["install"]), **({"install": vo.INSTALLS[e["name"]]} if e["name"] in vo.INSTALLS else {})} for e in vo.ENGINES.values() if e["name"] != "custom" or e["ready"]()]
    if not pack:
        raise ToolError(f"{action} needs pack")
    if action == "install":
        return vo.install(pack, voices or [], wait)
    e = vo.ENGINES.get(pack)
    if not e or not e["install"] or e["source"] != "builtin":
        raise ToolError(f"'{pack}' is not a removable voice pack")
    if voices:
        for v in voices:
            if v not in {x["name"] for x in e["voices"]()} or pack != "piper":
                raise ToolError(f"No removable voice '{v}' in {pack}")
            for x in (".onnx", ".onnx.json"):
                vo.packs("piper", "voices", v + x).unlink(missing_ok=True)
        return {"removed": voices}
    if vo.INSTALLS.get(pack, {}).get("state") == "installing":
        raise ToolError(f"{pack} is still installing")
    if pack == "zonos3":
        vo.zstop()
    if vo.packs(pack).exists():
        shutil.rmtree(vo.packs(pack))
    vo.INSTALLS.pop(pack, None)
    return {"removed": pack}


@tool("audio", mutates=False, main=False)
def voice_list(engine: str | None = None, language: str | None = None, query: str = "", publishable: bool = False) -> list:
    """Voices to choose from, with language, licence and whether films using them may be shared.

    language: e.g. en, ne, hi-IN
    publishable: only voices whose licence clearly allows sharing
    """
    out = []
    for e in vo.ENGINES.values():
        if (engine and e["name"] != engine) or not e["ready"]():
            continue
        for v in e["voices"]():
            if language and v["language"] != "any" and not v["language"].lower().startswith(language.lower().replace("_", "-")):
                continue
            if query.lower() not in json.dumps(v).lower() or (publishable and not v.get("publish")):
                continue
            out.append({"engine": e["name"], **v})
    if engine and engine not in vo.ENGINES:
        raise ToolError(f"No voice engine '{engine}'. Available: {', '.join(vo.ENGINES)}")
    return out


@tool("audio")
def voice_cast(character: str, voice: str | None = None, engine: str | None = None, language: str | None = None, speed: float = 1, pitch: float = 1, size: float = 1,
               style: dict | None = None, test_line: str | None = None) -> dict:
    """Give a character a voice of its own. speak and perform use it from then on, and it is saved with the project.

    voice, engine, language, speed, pitch, size, style: as in voice_say, e.g. voice='Savannah', style={"age":-0.6,"lively":0.5}
    test_line: also say this, and return the file
    With nothing but the character it returns the current voice.
    """
    arm = rigged(character).arm
    face_rig(character)
    if (voice, engine, language, speed, pitch, size, style, test_line) == (None, None, None, 1, 1, 1, None, None):
        return {"character": character, **cast(arm)}
    v = {k: x for k, x in dict(voice=voice, engine=engine, language=language, speed=speed, pitch=pitch, size=size).items() if x not in (None, 1)}
    if bad := set(style or {}) - {*vo.STYLE, "strength", "seed"}:
        raise ToolError(f"Unknown style: {', '.join(sorted(bad))}. Available: {', '.join(vo.STYLE)}, strength, seed")
    e = vo.pick(engine, voice, language)
    if voice and e["name"] != "custom" and voice.partition("#")[0].lower() not in {x["name"].lower() for x in e["voices"]()}:
        raise ToolError(f"No voice '{voice}' in {e['label']}. See voice_list")
    arm["kf_voice"] = json.dumps({**v, "style": style or {}})
    out = {"character": character, "engine": e["name"], **cast(arm)}
    if test_line:
        out["test"] = voice_say(test_line, **cast(arm))
    return out


@tool("audio", mutates=False, main=False)
def voice_clone(name: str, recording: str, consent: bool = False) -> dict:
    """Make a ZONOS3 voice from 5 to 60 seconds of clean speech. Only for your own voice, or someone's who agreed to it.

    consent: true when the speaker has given permission for this use
    """
    if not consent:
        raise ToolError("Cloning needs the speaker's permission. Pass consent=true only if they have given it")
    from ..core import speech as sp
    from .performance import save_wav

    n = re.sub(r"[^A-Za-z0-9-]+", "-", name).strip("-")
    if not n:
        raise ToolError("Name needs letters or digits")
    if n.lower() in {v["name"].lower() for v in vo.zonos_voices()}:
        raise ToolError(f"There is already a voice '{n}'")
    x, sr = sp.load_wav(existing(recording))
    if not 5 <= len(x) / sr <= 60:
        raise ToolError(f"The recording is {len(x) / sr:.0f} s long. Use 5 to 60 s of one person speaking")
    save_wav(str(user_dir("voices", "cloned") / f"{n}.wav"), x, sr)
    return {"voice": n, "engine": "zonos3"}


# ---- music and sound effects

COMMONS = "https://commons.wikimedia.org/w/api.php"
OPENVERSE = "https://api.openverse.org/v1/audio/"  # Freesound, Jamendo and more. Without an account: 10 searches a day
FREE = {"cc0": "CC0 (public domain)", "pdm": "Public domain", "by": "CC BY: credit the author"}


def index() -> dict:
    f = user_dir("sounds") / "index.json"
    return json.loads(f.read_text()) if f.exists() else {}


def remember(item: dict):
    d = index()
    d[item["id"]] = item
    f = user_dir("sounds") / "index.json"
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False))
    tmp.replace(f)


def ask(url: str) -> dict:
    who = "Openverse" if url.startswith(OPENVERSE) else "Wikimedia Commons"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "kinoforge (open source film tool)", "Accept": "application/json"}), timeout=25) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise ToolError("Openverse allows 10 searches a day without an account. Use source='commons' or 'library'" if who == "Openverse"
                            else "Wikimedia asks for a pause between searches. Try again in a minute") from None
        raise ToolError(f"{who} answered {e.code}") from None
    except OSError as e:
        raise ToolError(f"{who} can't be reached: {getattr(e, 'reason', e)}. source='library' works offline") from None


def plain(s: str | None) -> str:
    import html

    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def licence(name: str) -> tuple[str, str | None]:
    """A Commons licence name to ours: only those that allow films, changes and commercial use without strings."""
    n = name.lower()
    if m := re.fullmatch(r"cc[ -]by[ -](\d\.\d)(?: \w+)?", n):
        return "by", m[1]
    return ("cc0", None) if n.startswith("cc0") else ("pdm", None) if n.startswith(("public domain", "pdm", "pd")) else (n, None)


def commons(**q) -> list[dict]:
    d = ask(COMMONS + "?" + urllib.parse.urlencode({"action": "query", "format": "json", "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", **q}))
    out = []
    for p in sorted(d.get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 0)):
        if not p.get("imageinfo") or "midi" in p["imageinfo"][0].get("mime", ""):
            continue
        i = p["imageinfo"][0]
        m = i.get("extmetadata", {})
        lic, ver = licence(plain(m.get("LicenseShortName", {}).get("value")))
        url = i["url"].split("?")[0]
        if i["size"] > 12e6 and "/commons/" in url and not url.endswith(".mp3"):  # Commons keeps an MP3 of every recording
            url = url.replace("/commons/", "/commons/transcoded/", 1) + "/" + url.rsplit("/", 1)[1] + ".mp3"
        out.append({"id": f"commons:{p['pageid']}", "title": re.sub(r"\.\w+$", "", p["title"].removeprefix("File:"))[:120], "creator": plain(m.get("Artist", {}).get("value"))[:80] or "unknown",
                    "license": lic, "seconds": round(i.get("duration") or 0, 1), "from": "Wikimedia Commons", "page": i.get("descriptionshorturl") or i.get("descriptionurl"), "url": url, "version": ver})
    return out


def slim(r: dict) -> dict:
    return {"id": r["id"], "title": (r.get("title") or "untitled")[:120], "creator": r.get("creator") or "unknown", "license": r["license"], "seconds": round((r.get("duration") or 0) / 1000, 1),
            "from": f"{r.get('source')} via Openverse", "page": r.get("foreign_landing_url"), "url": r["url"], "version": r.get("license_version")}


def starter() -> list[dict]:
    return json.loads((PKG / "data" / "sounds.json").read_text())


@tool("audio", mutates=False, main=False)
def sound_search(query: str = "", kind: Literal["any", "music", "effect"] = "any", source: Literal["library", "commons", "openverse"] = "library",
                 credit_ok: bool = True, max_seconds: float | None = None, limit: int = 20) -> list:
    """Find music and sound effects that films may use, also commercial ones.

    query: e.g. 'gentle piano'. The library also knows moods: calm, magic, sad, tense, happy, epic, comedy
    source: library = built-in picks, your own files and downloads (works offline); commons = Wikimedia Commons, much classical music; openverse = Freesound and Jamendo, 10 searches a day
    kind: music (30 s and longer online) or effect
    credit_ok: false leaves out CC BY recordings, which need a credit
    """
    have = index()
    if source == "library":
        words = query.lower().split()
        found = [s for s in {**{s["id"]: s for s in starter()}, **have}.values() if all(w in f"{s['title']} {s['creator']} {s.get('mood', '')} {s.get('kind', '')}".lower() for w in words)]
    elif not query.strip():
        raise ToolError("Give a query to search online")
    elif source == "commons":
        found = commons(generator="search", gsrsearch=f"filetype:audio {query}", gsrnamespace=6, gsrlimit=50)
    else:
        found = [slim(r) for r in ask(OPENVERSE + "?" + urllib.parse.urlencode({"q": query, "license": "cc0,pdm,by" if credit_ok else "cc0,pdm", "page_size": 20})).get("results", [])]
    out = []
    for s in found:
        k = s.get("kind") or ("music" if s["seconds"] >= 30 else "effect")
        if (source != "library" and s["license"] not in FREE) or (s["license"] == "by" and not credit_ok) or kind not in ("any", k) or (max_seconds and s["seconds"] > max_seconds):
            continue
        out.append({**{x: s[x] for x in ("id", "title", "creator", "license", "seconds", "mood", "page", "from") if s.get(x)}, "kind": k, "downloaded": s["id"] in have})
    return out[:limit]


@tool("audio")
def sound_make(kind: Literal["whoosh", "riser", "impact", "sparkle", "chime", "pop", "click", "wind", "rain", "ocean", "fire", "thunder", "heartbeat", "footsteps", "crickets", "laser",
                             "tick", "creak", "grind", "rip", "snap", "knock", "wings", "breath", "drop", "rustle", "rattle", "pluck", "bell"],
               seconds: float | None = None, seed: int = 0, start: float | None = None, volume: float = 1, pitch: float = 0) -> dict:
    """Generate a sound effect: yours to use anywhere, no licence needed. Ambiences (wind, rain, ocean, fire, crickets) loop without a seam.

    seed: another take
    pitch: semitones up or down, -36 to 24; bell and pluck play tunes this way (bell 0 = A5, pluck 0 = A4)
    start: also place it on the timeline at this second
    """
    if seconds is not None and not .05 <= seconds <= 120:
        raise ToolError("seconds must be between 0.05 and 120")
    if not -36 <= pitch <= 24:
        raise ToolError("pitch must be between -36 and 24 semitones")
    import wave

    i = f"made-{kind}-{seconds or 'std'}-{seed}" + (f"-{pitch:+g}" if pitch else "")
    p = user_dir("sounds") / f"{i}.wav"
    if not p.exists():
        x = sfx.make(kind, seconds, seed, pitch)
        with wave.open(str(p), "wb") as w:
            w.setparams((2, 2, sfx.SR, 0, "NONE", ""))
            w.writeframes((x * 32767).astype("<i2").tobytes())
    with wave.open(str(p)) as w:
        sec = round(w.getnframes() / w.getframerate(), 2)
    s = {"id": i, "title": f"{kind} {seed}" if seed else kind, "creator": "KinoForge", "license": "mine", "seconds": sec, "kind": "effect", "mood": "", "path": str(p)}
    remember(s)
    if start is None:
        return {"id": i, "path": str(p), "seconds": sec}
    return {"id": i, "path": str(p), "seconds": sec, **video_add_audio(str(p), start, volume, name=s["title"])}


def get_sound(id_: str) -> dict:
    s = index().get(id_)
    if s and Path(s["path"]).exists():
        return s
    s = next((x for x in starter() if x["id"] == id_), None)
    if not s:
        if re.fullmatch(r"commons:\d+", id_):
            s = next(iter(commons(pageids=id_[8:])), None)
        elif re.fullmatch(r"[0-9a-f-]{36}", id_):
            s = slim(ask(f"{OPENVERSE}{id_}/"))
        if not s:
            raise ToolError(f"No sound '{id_}'. Use an id from sound_search")
    if s["license"] not in FREE:
        raise ToolError(f"'{s['title']}' is licensed {s['license'].upper()}, which limits how a film can be used")
    if urllib.parse.urlparse(s["url"]).scheme != "https":
        raise ToolError("That sound has no secure download")
    ext = Path(urllib.parse.urlparse(s["url"]).path).suffix.lower()
    name = re.sub(r"[^a-z0-9]+", "-", s["title"].lower()).strip("-")[:50] or "sound"
    p = vo.fetch(s["url"], user_dir("sounds") / f"{name}-{re.sub("[^a-z0-9]", "", id_)[-8:]}{ext if ext in ('.mp3', '.wav', '.ogg', '.oga', '.flac', '.m4a', '.opus') else '.mp3'}", limit_mb=120)
    import aud

    try:
        if not aud.Sound(str(p)).length:
            raise aud.error("empty")
    except aud.error:
        p.unlink(missing_ok=True)
        raise ToolError(f"'{s['title']}' is not readable audio") from None
    s = {**s, "path": str(p), "kind": s.get("kind") or ("music" if s["seconds"] >= 30 else "effect")}
    remember(s)
    return s


@tool("audio", mutates=False, main=False)
def sound_get(ids: list[str]) -> list:
    """Download sounds from sound_search to your library without placing them. sound_add does this by itself."""
    out = []
    for i in ids:
        try:
            s = get_sound(i)
            out.append({"id": i, "title": s["title"], "path": s["path"]})
        except ToolError as e:
            out.append({"id": i, "error": str(e)})
    if out and all("error" in o for o in out):
        raise ToolError(out[0]["error"])
    return out


@tool("audio", mutates=False, main=False)
def sound_import(path: str, title: str | None = None, kind: Literal["music", "effect"] = "music", creator: str = "me", license: Literal["mine", "cc0", "by", "other"] = "mine",
                 mood: str = "", page: str | None = None) -> dict:
    """Add your own file to the sound library, with its licence, so credits and the rights check know about it."""
    import hashlib

    src = Path(existing(path))
    i = hashlib.sha1(src.read_bytes()).hexdigest()[:12]
    dst = user_dir("sounds") / f"{re.sub(r'[^A-Za-z0-9]+', '-', src.stem)[:50]}-{i[:8]}{src.suffix.lower()}"
    if not dst.exists():
        shutil.copy2(src, dst)
    from .performance import wav_seconds

    s = {"id": i, "title": title or src.stem, "creator": creator, "license": license, "seconds": round(wav_seconds(str(dst)), 1), "kind": kind, "mood": mood, "page": page, "path": str(dst)}
    remember(s)
    return s


@tool("audio")
def sound_add(id: str, start: float = 0, volume: float = 1, duration: float | None = None, trim_start: float = 0, fade_in: float = 0, fade_out: float = 0,
              loop_to_end: bool = False) -> dict:
    """Put a sound or music track from sound_search on the timeline, downloading it first if needed."""
    s = get_sound(id)
    r = video_add_audio(s["path"], start, volume, None, s["title"][:50], trim_start, duration, fade_in, fade_out, loop_to_end)
    return {**r, "license": s["license"], **({"credit": credit(s)} if s["license"] == "by" else {})}


def credit(s: dict) -> str:
    v = s.get("version") or "4.0"
    return f"\"{s['title']}\" by {s['creator']}, CC BY {v} (https://creativecommons.org/licenses/by/{v}/)" + (f", {s['page']}" if s.get("page") else "")


@tool("audio", mutates=False)
def rights_check() -> dict:
    """Before publishing: which voices and sounds in this project may be shared, which may not, and the credits to show.

    It reads the licences the sources state; it cannot prove that an uploader told the truth.
    """
    paths: dict[str, str] = {}
    for sc in bpy.data.scenes:
        for a in json.loads(sc.get("kf_audio", "[]")):
            paths[a["path"]] = "dialogue"
        for s in sc.sequence_editor.strips_all if sc.sequence_editor else []:
            if s.type == "SOUND" and s.sound:
                paths.setdefault(bpy.path.abspath(s.sound.filepath), s.name)
    lib = {str(Path(s["path"]).resolve()): s for s in index().values()}
    ok, blocked, unknown, credits = [], [], [], []
    for p, name in paths.items():
        while Path(p + ".from").exists():
            p = Path(p + ".from").read_text()
        if m := spoken(p):
            row = {"what": f"voice: {m.get('voice') or m['engine']}", "line": m["text"][:60], "license": m["license"]}
            (ok if m["publish"] else blocked if m["publish"] is False else unknown).append(row)
        elif s := lib.get(str(Path(p).resolve())):
            row = {"what": s["title"], "license": {**FREE, "mine": "yours"}.get(s["license"], "you noted: check it")}
            (ok if s["license"] in (*FREE, "mine") else unknown).append(row)
            if s["license"] == "by":
                credits.append(credit(s))
        else:
            unknown.append({"what": name, "file": p, "license": "not recorded; use sound_import to note it"})
    return {"can_publish": not blocked and not unknown, "fine": ok, "not_allowed": blocked, "check_yourself": unknown, "credits": credits}
