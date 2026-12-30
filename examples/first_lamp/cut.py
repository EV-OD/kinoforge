"""Music, effects, title and the final render. Every time is a second from SCRIPT.md."""

from pathlib import Path

import numpy as np

PIANO, TRIUMPH = "a9b3ec2d-e0d6-43df-b3b2-8bd6cf5d96c1", "fcceb955-399f-43a6-9168-014521a108b3"
FONT = "/System/Library/Fonts/Supplemental/Luminari.ttf"
TUNE = (0, 3, 7)  # are you there?


def finish(K, S, out: Path, m: dict, black: list, fps: int, voices: dict, args: list):
    look = "preview" if "rough" in args else "draft" if "draft" in args else "master"
    tag = {"preview": "_rough", "draft": "_draft", "master": ""}[look]
    end = m["END"] / fps
    K.video_setup(width=1280, height=720, fps=fps)
    K.video_add_scene(scene=S.name, start=0, name="Film")
    picture = out / f"picture{tag}.mp4"
    if "remix" in args:  # new sound on the picture that is already there
        K.video_delete(names=["Film"])
        K.video_import(path=str(picture), start=0, name="Film", audio=False)
    else:
        print(K.video_bake_scene(name="Film", path=str(picture), samples={"preview": 3, "draft": 5, "master": 20}[look], quality=look))
    for i, (a, b) in enumerate(black):
        K.video_add_color(color="#000000", start=a, duration=b - a, name=f"Dark {i}")

    at = {k: (m[k] - 1) / fps for k in voices if k in m} | {"n1": 8.3, "n2": 102.0}
    for k in ("n1", "n2"):  # Tara's and Baje's lines are already on the timeline
        K.video_add_audio(path=voices[k][0], start=at[k], volume=1.05, name=f"Voice {k}")
    talk = sorted((t - .25, t + voices[k][1] + .1) for k, t in at.items())

    def music(id_, a, b, vol, trim=0.0, fin=1.2, fout=1.5, duck=.5):
        """Music that steps back whenever somebody speaks."""
        from kinoforge.tools.video import edit_scene

        s = edit_scene().sequence_editor.strips[K.sound_add(id=id_, start=a, volume=vol, duration=b - a, trim_start=trim)["name"]]
        pts = {a: 0, a + fin: 1, b - fout: 1, b: 0}
        for x, y in talk:
            if a + fin < x and y < b - fout:
                pts |= {x: 1, x + .3: duck, y: duck, y + .6: 1}
        last = -1
        for t, v in sorted(pts.items()):
            if t > last:
                last = t
                s.volume = vol * v
                s.keyframe_insert("volume", frame=round(t * fps) + 1)

    def fx(kind, t, vol, seconds=None, seed=0, pitch=0):
        if t + (seconds or 2) > end:  # nothing rings on after the picture
            seconds = round(end - t, 2)
        K.sound_make(kind=kind, seconds=seconds, seed=seed, start=max(0, t), volume=vol, pitch=pitch)

    def tune(kind, times, vol, pitch=0, seconds=None):
        for t, n in zip(times, TUNE):
            fx(kind, t, vol, seconds, pitch=pitch + n)

    def steps(a, b, n, vol, echo=.35, seed=0):
        """Small shoes on wet stone, and the street answering."""
        r = np.random.default_rng(seed)
        for i, t in enumerate(np.linspace(a, b, n)):
            v = vol * r.uniform(.7, 1) * (1 if i % 2 else .85)
            fx("knock", t, v, .18, seed=i % 5, pitch=5 + i % 2)
            fx("tick", t + .01, v * .5, seed=i % 6, pitch=-7)
            if echo:
                fx("knock", t + .19, v * echo, .18, seed=i % 5, pitch=3)

    # ---- three matches
    fx("wind", .4, .30, 8.2)
    for i, (a, b) in enumerate(((1.5, 3.0), (3.9, 4.8), (5.7, 7.4))):
        fx("rip", a - .12, .42, .28, seed=i, pitch=10)
        fx("fire", a, .30, round(b - a, 2), seed=i)
        fx("whoosh", b - .28, .16, .35, seed=i)
        fx("breath", b - .04, .42, .3, seed=i, pitch=4)
    # ---- a hundred lamps
    fx("wind", 8.0, .16, 6.4, seed=2, pitch=-5)
    music(PIANO, 8.0, 14.6, .36, trim=1.5, fin=1.0, fout=.8, duck=.5)
    fx("rustle", 11.0, .16, 1.4)
    tune("bell", (14.7, 15.3, 15.9), .40, -12, 3)
    # ---- home
    fx("wind", 17.2, .10, 18, seed=3)
    steps(17.4, 21.2, 8, .42)
    for t, n in ((17.6, 0), (18.4, 3), (19.2, 7), (20.0, 3), (20.8, 0), (21.6, 6), (22.6, 0), (24.3, 6)):
        fx("pluck", t, .26, 1.4, pitch=n - 12)
    for i, t in enumerate((23.2, 23.5, 23.8)):
        fx("knock", t, .95, seed=i)
        fx("knock", t + .22, .22, seed=i, pitch=-2)
    fx("creak", 24.4, .34, .5, pitch=-3)
    fx("tick", 25.0, .55, pitch=-4)
    # ---- the shutter
    fx("creak", 29.4, .50, .6, seed=2)
    for i in range(3):
        fx("impact", 30.0 + .27 * i, .42 / (1 + 1.8 * i), .5, seed=3)
        fx("knock", 30.0 + .27 * i, .80 / (1 + 1.8 * i), seed=2, pitch=-3)
    # ---- the square
    steps(31.3, 35.2, 8, .36, 0, 4)
    # ---- somebody else
    fx("wind", 35.4, .12, 10, seed=4)
    fx("wind", 45, .12, 10, seed=5)
    music(PIANO, 35.6, 57.0, .30, trim=9, fin=2, fout=1.8, duck=.5)
    fx("rustle", 51.6, .20, .3)
    fx("grind", 51.8, .16, .4, pitch=16)
    fx("tick", 52.25, .25)
    fx("breath", 55.2, .22, .7, pitch=-8)
    fx("wings", 56.2, .24, .8)
    tune("bell", (57.8, 58.1, 58.4), .42)
    # ---- one light
    fx("wings", 61.7, .42, 1.6)
    fx("wings", 63.3, .32, 1.5, seed=1)
    fx("tick", 64.9, .25, pitch=3)
    fx("breath", 65.3, .20, .5, pitch=12)
    fx("bell", 65.6, .50, 3.5, pitch=7)
    for i, t in enumerate((71.4, 71.8, 72.2)):  # iron, and the roofs giving it back
        fx("knock", t, .60, seed=i, pitch=7)
        fx("bell", t, .46, 3.5, pitch=TUNE[i] - 19)
        fx("bell", t + .55, .12, 2.5, pitch=TUNE[i] - 19)
    fx("creak", 76.9, .16, .4, seed=1, pitch=3)
    tune("bell", (77.6, 78.0, 78.4), .30, -5, 3)
    # ---- a hundred lamps
    music(TRIUMPH, 80.4, end, .58, trim=26.6, fin=1.2, fout=1.6, duck=.42)
    r = np.random.default_rng(8)
    for i, t in enumerate(np.sort(84.3 + 6.6 * r.random(46) ** .75)):  # by the end the shutters are applause
        fx("knock", float(t), float(.16 + .16 * r.random()), .25, seed=i % 6, pitch=int(r.integers(-4, 8)))
        if i % 6 == 0:
            fx("creak", float(t) - .1, .14, .35, seed=i % 5, pitch=int(r.integers(-2, 6)))
    for i, t in enumerate((84.9, 86.2, 87.5, 88.8, 90.1)):
        fx("pop", t, .14, seed=i)
    fx("sparkle", 88.6, .16, 2.4)
    fx("breath", 98.4, .20, .7, pitch=-8)
    fx("wind", 100.4, .12, 6, seed=6)
    for t, p in ((104.1, 0), (105.0, -5), (105.7, 7), (106.3, -12)):  # answered from everywhere
        tune("bell", (t, t + .22, t + .44), .15, p, 2.5)

    font = FONT if Path(FONT).exists() else None
    K.video_add_text(text="The First Lamp", start=14.6, duration=2.5, style="title", color="#ffd89a", fade=.7, font=font, size=.12, position=[.5, .52])
    K.video_fade(name="Film", fade_out=1.4)
    K.project_save(path=str(out / f"first_lamp{tag}.blend"))
    print({k: v for k, v in K.rights_check().items() if k != "ok"})
    print(K.render_video(path=str(out / f"first_lamp{tag}.mp4"), source="edit", end=m["END"], quality="good" if look == "master" else "draft", wait=True))
