"""Voices, casting, sound library and rights. No downloads: a stand-in engine speaks, and Wikimedia is faked."""

import json
import wave

import numpy as np
import pytest

from kinoforge.core import sfx, speech, voices
from kinoforge.core.registry import ToolError


def write(path, x, sr=22050):
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, sr, 0, "NONE", ""))
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


@pytest.fixture
def robot():
    """An engine that hums, and knows when each sound is spoken."""
    calls = []

    def say(text, out, voice, language, speed, style):
        calls.append({"text": text, "voice": voice, "language": language, "speed": speed, "style": style})
        t = np.arange(int(22050 * 1.2)) / 22050
        write(out, sum(np.sin(2 * np.pi * 150 * k * t) / k for k in range(1, 12)) * .05)
        return {"voice": voice or "Bolt", "ipa": [("^", 0, .1), ("m", .1, .3), ("a", .3, .6), (" ", .6, .7), ("m", .7, .9), ("u", .9, 1.2)]}

    voices.engine_def("robot", label="Robot", say=say, voices=lambda: [{"name": "Bolt", "language": "ne-NP", "license": "CC0", "publish": True}, {"name": "Rust", "language": "en-US", "license": "by-nc", "publish": False}],
                      ready=lambda: True, controls=["speed", "emotion", "whisper"], source="test")
    yield calls
    del voices.ENGINES["robot"]


def spectrum(path):
    x, sr = speech.load_wav(path)
    return np.abs(np.fft.rfft(x * np.hanning(len(x)))), np.fft.rfftfreq(len(x), 1 / sr), len(x) / sr


def test_cues():
    text, st = voices.cues("[whispers, sad] I *believe* in you.")
    assert text == "I believe in you." and st["whisper"] == 1 and st["emotion"] == "sad"
    a, b = st["spans"][0]
    assert text[a:b] == "believe"
    with pytest.raises(ToolError, match="Unknown cue"):
        voices.cues("[flarps] hi")


def test_voice_style_and_level(kf, robot, tmp_path):
    r = kf.voice_say(text="[whispers] Hello", engine="robot", voice="Bolt", emotion="wonder", style={"raspy": .5}, path=str(tmp_path / "a.wav"))
    assert r["publish"] is True and r["ignored"] == ["raspy"]
    assert robot[-1]["text"] == "Hello" and robot[-1]["style"]["emotion"] == "surprised"
    quiet = np.abs(speech.load_wav(r["path"])[0]).std()
    loud = np.abs(speech.load_wav(kf.voice_say(text="Hello", engine="robot", path=str(tmp_path / "b.wav"))["path"])[0]).std()
    assert quiet < loud * .6
    for bad in ({"style": {"purple": 1}}, {"emotion": "hungry"}, {"speed": 9}, {"engine": "nope"}):
        with pytest.raises(ToolError):
            kf.voice_say(**{"text": "Hi", "engine": "robot", **bad})


def test_pitch_moves_the_note_and_keeps_the_length(kf, robot, tmp_path):
    base = spectrum(kf.voice_say(text="a", engine="robot", path=str(tmp_path / "a.wav"))["path"])
    for k in ({"pitch": 1.3}, {"size": .77}):
        s, f, d = spectrum(kf.voice_say(text="a", engine="robot", path=str(tmp_path / "b.wav"), **k)["path"])
        assert abs(d - base[2]) < .1
        assert 185 < f[s[f < 260].argmax()] < 205  # 150 Hz raised by 1.3


def test_words_in_other_scripts():
    assert [w for w, _ in speech.words_of("नमस्ते, सानो तारा। के छ?")] == ["नमस्ते", "सानो", "तारा", "के", "छ"]
    assert [p for _, p in speech.words_of("नमस्ते, सानो तारा। के छ?")] == [True, False, True, False, True]
    ph = speech.timed_ipa([("^", 0, .1), ("t", .1, .2), ("aː"[0], .2, .3), ("ː", .3, .4), ("$", .4, .5), ("^", .5, .6), ("k", .6, .7), ("e", .7, .8)], 2)
    assert [(p, w) for p, w, _, _ in ph] == [("sil", -1), ("T", 0), ("AA", 0), ("sil", -1), ("K", 1), ("EY", 1)]
    assert ph[2][3] == .4  # length marks stretch their vowel
    assert not speech.is_english("नमस्ते", None) and speech.is_english("Hello", None) and not speech.is_english("Bonjour", "fr")


def test_character_voice_and_exact_lips(kf, robot):
    import bpy

    kf.character_stylized(name="Mira")
    m = "Mira"
    kf.voice_cast(character=m, engine="robot", voice="Bolt", language="ne", speed=1.1, style={"whisper": .2})
    assert kf.voice_cast(character=m)["voice"] == "Bolt"
    r = kf.speak(character=m, text="मा मु", emotion="happy", gestures=False)
    assert robot[-1]["voice"] == "Bolt" and robot[-1]["speed"] == 1.1 and robot[-1]["style"]["emotion"] == "happy" and robot[-1]["style"]["whisper"] == .2
    assert [w["word"] for w in r["words"]] == ["मा", "मु"]
    keys = bpy.data.objects[bpy.data.objects[m]["kf_face"]].data.shape_keys.key_blocks

    def at(t, k):
        bpy.context.scene.frame_set(round(1 + t * bpy.context.scene.render.fps))
        return keys[k].value
    assert at(.2, "press") > .6 > at(.45, "press")  # lips shut on m, open on aa
    assert at(.45, "jaw_open") > at(.2, "jaw_open") + .2 and at(1.05, "round") > .4
    with pytest.raises(ToolError, match="No voice"):
        kf.voice_cast(character=m, engine="robot", voice="Nobody")
    ok = kf.rights_check()
    assert ok["can_publish"] and ok["fine"][0]["what"] == "voice: Bolt"
    kf.speak(character=m, text="Hi", voice="Rust", gestures=False, start=60)
    assert not kf.rights_check()["can_publish"]


def test_style_doses_stay_safe():
    c = voices.zcontrols({"emotion": "happy", "strength": 1, "age": -5, "whisper": 1}, speed=2.5)
    assert c["identity.age"] == -2 and c["delivery.whisper"] == 2 and c["delivery.tempo"] == 2 and c["emotions.happy"] == 2.5
    assert voices.zcontrols({"emotion": "neutral"}) == {}


def test_voice_licences():
    for t, want in {"CC0": True, "CC BY 4.0": True, "CC-BY-SA-4.0 International": True, "http://creativecommons.org/licenses/by-nc-sa/4.0/": False, "See URL": None, "unknown": None, "https://permitted-not.example": None}.items():
        assert voices.may_publish(t) is want, t


def test_sound_library(kf, tmp_path, monkeypatch):
    from kinoforge.tools import audio

    calm = kf.sound_search(query="calm", kind="music")
    assert len(calm) > 5 and all(s["license"] in audio.FREE and s["page"] for s in calm)
    assert all(s["license"] != "by" for s in kf.sound_search(query="", credit_ok=False, limit=99))
    write(tmp_path / "song.wav", np.sin(np.arange(22050 * 2) / 20) * .3)

    def page(i, name, lic):
        return {"pageid": i, "title": f"File:{name}.ogg", "index": i, "imageinfo": [{"url": f"https://x.org/{name}.ogg", "size": 9, "duration": 40, "mime": "application/ogg", "descriptionurl": "https://x.org/p",
                "extmetadata": {"LicenseShortName": {"value": lic}, "Artist": {"value": "<a href='#'>Ann &amp; Co</a>"}}}]}
    pages = [page(1, "Free", "CC BY 4.0"), page(2, "Sharealike", "CC BY-SA 4.0"), page(3, "Old", "Public domain"), page(4, "NC", "CC BY-NC 4.0")]
    monkeypatch.setattr(audio, "ask", lambda url: {"query": {"pages": {str(p["pageid"]): p for p in pages if "pageids" not in url or f"pageids={p['pageid']}&" in url + "&"}}})
    found = kf.sound_search(query="song", source="commons")
    assert [s["title"] for s in found] == ["Free", "Old"] and found[0]["creator"] == "Ann & Co"

    def fetch(url, dst, *a, **k):
        dst.write_bytes((tmp_path / "song.wav").read_bytes())
        return dst
    monkeypatch.setattr(voices, "fetch", fetch)
    r = kf.sound_add(id="commons:1", start=1)
    assert "CC BY 4.0" in r["credit"]
    kf.video_audio_effect(name=r["name"], effect="lowpass")
    c = kf.rights_check()
    assert c["can_publish"] and len(c["credits"]) == 1  # still known after processing
    with pytest.raises(ToolError, match="limits how a film"):
        kf.sound_add(id="commons:2")
    kf.video_add_audio(path=str(tmp_path / "song.wav"))
    assert not kf.rights_check()["can_publish"]
    kf.sound_import(path=str(tmp_path / "song.wav"), title="Mine")
    assert any(s["title"] == "Mine" for s in kf.sound_search(query="mine"))


@pytest.mark.parametrize("kind", list(sfx.KINDS))
def test_made_effects(kind):
    y = sfx.make(kind, seed=1)
    assert np.isfinite(y).all() and .7 < np.abs(y).max() <= .81
    assert not np.array_equal(y, sfx.make(kind, seed=2)) or kind in ("chime", "pop", "heartbeat", "laser", "bell", "drop")
    if sfx.KINDS[kind][2]:  # an ambience joins its own start as smoothly as it runs
        assert np.abs(y[0] - y[-1]).max() <= np.abs(np.diff(y, axis=0)).max() * 1.05


def test_pitch_moves_the_note_not_the_length():
    def note(y):
        f = np.abs(np.fft.rfft(y[:, 0] * np.hanning(len(y))))
        return f.argmax() * sfx.SR / len(y)

    a, b = sfx.make("bell"), sfx.make("bell", pitch=-12)
    assert abs(note(a) - 880) < 5 and abs(note(b) - 440) < 5
    assert abs(len(a) - len(b)) < sfx.SR * 1.2  # the room rings on longer, the note itself does not
    assert abs(note(sfx.make("pluck")) - 440) < 8


def test_made_effect_on_timeline(kf):
    r = kf.sound_make(kind="whoosh", start=1)
    assert r["seconds"] > .5 and kf.rights_check()["can_publish"]


def test_sound_only_edit_previews(kf, tmp_path):
    from kinoforge.tools.render import viewport

    kf.sound_make(kind="chime", start=0)
    viewport({"edit": True, "w": 64, "h": 36, "frame": 1}, str(tmp_path / "v.jpg"))
    assert (tmp_path / "v.jpg").stat().st_size
    with pytest.raises(ToolError, match="only sound"):
        kf.render_video(path=str(tmp_path / "x.mp4"))


def test_plugin_voice(kf, tmp_path):
    from kinoforge.core.plugins import plugins

    d = tmp_path / "beeper"
    d.mkdir()
    (d / "plugin.toml").write_text('name = "beeper"\nmodule = "tools"\n')
    (d / "tools.py").write_text("def register(api):\n    api.voice_engine('beep', label='Beep', say=lambda *a: None, voices=list, ready=lambda: True)\n")
    assert not plugins.load(d)["error"]
    assert any(p["pack"] == "beep" for p in kf.voice_pack())
    plugins.unload("beeper")
    assert "beep" not in voices.ENGINES


def test_clone_needs_consent(kf, tmp_path):
    with pytest.raises(ToolError, match="permission"):
        kf.voice_clone(name="Me", recording=str(tmp_path / "x.wav"))


def test_index_survives(kf):
    from kinoforge.core.paths import user_dir

    kf.sound_make(kind="pop")
    assert "made-pop-std-0" in json.loads((user_dir("sounds") / "index.json").read_text())
