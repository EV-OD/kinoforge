"""Nepali text, voices, music, effects and the final file. Every time is a second from SCRIPT.md."""

import subprocess
from pathlib import Path

import said

HERE = Path(__file__).resolve().parent
TEXT = {  # name: (text, size, from the top 0-1, bold, from, to)
    "hour": ("२०२६ को अन्तिम घण्टा", 44, .20, 0, .5, 3.1),
    "a": ("कान्छी, यो बाटो पछ्याऊ त।", 44, .84, 0, 7.2, 9.9),
    "b1": ("२०२६ मा धेरै कुरा भयो।", 44, .84, 0, 10.65, 13.15),
    "b2": ("कति राम्रा, कति गाह्रा।", 44, .84, 0, 13.2, 15.5),
    "p": ("यो त... सपना जस्तै छ।", 44, .84, 0, 37.0, 39.8),
    "c1": ("तिमीलाई मन पर्ने सबै कुरा यहीँ छ:", 44, .84, 0, 45.4, 47.75),
    "c2": ("बर्गर, चकलेट, झरना... अनि म।", 44, .84, 0, 47.8, 51.0),
    "q": ("ओहो! बर्गर!", 44, .84, 0, 52.1, 54.0),
    "d1": ("२०२६ मा, मेरो जीवनमा भएको", 46, .84, 0, 66.1, 69.0),
    "d2": ("सबैभन्दा राम्रो कुरा... तिमी हौ।", 46, .84, 0, 69.05, 71.5),
    "r": ("मेरो पनि... तिमी नै हौ।", 46, .84, 0, 72.6, 74.95),
    "e": ("२०२७ मा, साँच्चिकै यस्तै ठाउँ जाऔँ है?", 44, .84, 0, 80.1, 83.5),
    "s": ("हुन्छ... जाऔँ।", 44, .84, 0, 83.55, 85.5),
    "f": ("नयाँ वर्षको शुभकामना, कान्छी", 74, .26, 1, 86.0, 90),
}


def lettering(folder: Path):
    """Blender does not join Devanagari letters, so macOS draws them once and the pictures are reused."""
    folder.mkdir(parents=True, exist_ok=True)
    src = HERE / "lettering.swift"
    todo = {k: (t, s, y, w) for k, (t, s, y, w, *_) in TEXT.items()} | {"sign": ("कान्छीको क्याफे", 150, -1, 1)}
    for k, v in todo.items():
        p, note = folder / f"{k}.png", folder / f"{k}.txt"
        if not p.exists() or not note.exists() or note.read_text() != repr(v):
            subprocess.run(["swift", str(src), str(p), v[0], str(v[1]), str(v[2]), str(v[3])], check=True)
            note.write_text(repr(v))


def finish(K, S, out: Path, m: dict, fps: int, voices: dict, args: list):
    import bansuri

    from kinoforge.tools.video import edit_scene

    rough = "rough" in args
    K.video_setup(width=1280, height=720, fps=fps)
    picture = out / ("picture_rough.mp4" if rough else "picture.mp4")
    if "remix" in args:
        K.video_import(path=str(picture), start=0, name="Film", audio=False)
    else:
        K.video_add_scene(scene=S.name, start=0, name="Film", dialogue=False)
        print(K.video_bake_scene(name="Film", path=str(picture), samples=3 if rough else 10, quality="preview" if rough else "master"))
    for k, (path, _) in voices.items():
        K.video_add_audio(path=path, start=(m[k] - 1) / fps, volume=1.05, name=f"Voice {k}")
    K.video_add_audio(path=str(bansuri.compose(out / "score.wav", m, fps, voices)), start=0, volume=1.0, name="Score")
    strips = edit_scene().sequence_editor.strips
    for k, (_, _, _, _, a, b) in TEXT.items():
        s = strips[K.video_add_image(path=str(out / "text" / f"{k}.png"), start=a, duration=b - a, name=f"Text {k}")["name"]]
        s.blend_type = "ALPHA_OVER"
        fade = 14 if k in ("hour", "f") else 5
        a, b = round(a * fps) + 1, round(b * fps) + 1
        for f, v in ((a, 0), (a + fade, 1), (b - fade, 1), (b - 1, 0)):
            if k == "f" and f > a + fade:
                continue  # stays until the picture itself fades
            s.blend_alpha = v
            s.keyframe_insert("blend_alpha", frame=f)
    K.video_fade(name="Film", fade_in=.5, fade_out=1.1)
    s = strips["Text f"]
    for f, v in ((m["END"] - 26, 1), (m["END"], 0)):
        s.blend_alpha = v
        s.keyframe_insert("blend_alpha", frame=f)
    name = "kanxi_cafe_rough" if rough else "kanxi_cafe"
    K.project_save(path=str(out / f"{name}.blend"))
    print(K.render_video(path=str(out / f"{name}.mp4"), source="edit", end=m["END"], quality="draft" if rough else "good", wait=True))


__all__ = ["finish", "lettering", "said"]
