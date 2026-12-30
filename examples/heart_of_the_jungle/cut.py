"""Music, effects, titles and the final render. Every time is a second from SCRIPT.md."""

from pathlib import Path

import numpy as np

PIANO, STEALTH, DRUMS = "a9b3ec2d-e0d6-43df-b3b2-8bd6cf5d96c1", "283c5f8d-80fb-4f4f-9082-a8ad7354ecd7", "039a3c32-de76-4c97-880c-43342a819df7"
DREAD, BOX, SPACE = "4f19eb05-a7bd-4ada-973a-d865a91158df", "0ce4ed41-6112-455f-85bb-a8a64ce98e15", "39fcfcd1-89ad-41ce-8dac-718d1328195a"
TRIUMPH = "fcceb955-399f-43a6-9168-014521a108b3"
FONT = "/System/Library/Fonts/Supplemental/Luminari.ttf"
TUNE = (0, 3, 7)  # tap, tap, tap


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
    elif "sound" not in args:
        print(K.video_bake_scene(name="Film", path=str(picture), samples={"preview": 3, "draft": 5, "master": 20}[look], quality=look))
    for i, (a, b) in enumerate(black):
        K.video_add_color(color="#000000", start=a, duration=b - a, name=f"Dark {i}")
    K.video_fade(name="Dark 0", fade_out=.7)

    at = {k: (m[k] - 1) / fps for k in voices if k in m} | {"n1": 20.4, "n2": 182.2}
    for k, t in at.items():
        if k[0] != "t":  # Tara's own lines are already on the timeline
            K.video_add_audio(path=voices[k][0], start=t, volume=1.35 if k[0] == "g" else 1.05, name=f"Voice {k}")
    talk = sorted((t - .25, t + voices[k][1] + .1) for k, t in at.items())

    def music(id_, a, b, vol, trim=0.0, fin=1.2, fout=1.5, duck=.5):
        """Music that steps back whenever somebody speaks."""
        r = K.sound_add(id=id_, start=a, volume=vol, duration=b - a, trim_start=trim)
        s = S_edit().sequence_editor.strips[r["name"]]
        pts = {a: 0, a + fin: 1, b - fout: 1, b: 0}
        for x, y in talk:
            if a + fin < x and y < b - fout:
                pts |= {x: 1, x + .3: duck, y: duck, y + .6: 1}
        last = -1
        for t, v in sorted(pts.items()):
            if t <= last:
                continue
            last = t
            s.volume = vol * v
            s.keyframe_insert("volume", frame=round(t * fps) + 1)

    def fx(kind, t, vol, seconds=None, seed=0, pitch=0):
        K.sound_make(kind=kind, seconds=seconds, seed=seed, start=max(0, t), volume=vol, pitch=pitch)

    def tune(kind, times, vol, pitch=0, seconds=None):
        for t, n in zip(times, TUNE):
            fx(kind, t, vol, seconds, pitch=pitch + n)

    def steps(a, b, n, vol, seed=0):
        """Feet in wet leaves, no two alike."""
        r = np.random.default_rng(seed)
        for i, t in enumerate(np.linspace(a, b, n)):
            fx("rustle", t + r.uniform(-.03, .03), vol * r.uniform(.6, 1) * (1 if i % 2 else .8), .22, seed=i % 5)
            fx("knock", t, vol * .30, .2, seed=i % 5)

    # ---- the lights go out
    for i, stop in enumerate((3.8, 4.6, 5.2, 7.0)):  # with every light, one cricket falls silent
        fx("crickets", 0, .11, stop, seed=i + 1)
        if i < 3:
            fx("tick", stop, .5, seed=i)
    fx("bell", 1.5, .34, 5, pitch=-24)
    fx("wind", 5.6, .42, 2.8)
    fx("riser", 6.0, .16, 2.4)
    for t in np.arange(6.0, 7.0, .25):
        fx("tick", t, .4, seed=int(t * 4) % 6)
    fx("rattle", 7.0, .55, 1.4)
    for a, b in ((9.2, 9.98), (10.14, 10.98), (11.12, 11.6)):
        fx("wings", a, .34, round(b - a, 2))
    fx("rustle", 12.85, .35, .2)
    for t in (14.4, 14.7, 15.0):
        fx("tick", t, .45, pitch=-12)
    tune("bell", (15.8, 16.1, 16.4), .42)
    tune("bell", (17.6, 18.3, 19.0), .40, -24, 4)
    music(PIANO, 20.0, 33.6, .42, trim=1.5, fin=1.5, fout=1.2, duck=.45)
    fx("wind", 20.4, .10, 13)
    fx("crickets", 20.6, .05, 12, seed=2)
    fx("breath", 24.4, .40, 2.2, pitch=-7)
    fx("rustle", 24.6, .30, 2)
    fx("bell", 29.6, .22, pitch=0)
    fx("bell", 32.4, .34, 4, pitch=-29)
    # ---- the plants that snap
    steps(33.6, 38.0, 8, .55)
    fx("breath", 36.2, .30, .3, pitch=5)
    fx("tick", 37.6, .20)
    fx("wind", 33.4, .10, 12)
    music(STEALTH, 38.4, 45.2, .70, fin=.6, fout=.4)
    fx("bell", 39.0, .24)
    fx("creak", 40.4, .50, 1.1)
    fx("bell", 41.4, .18)
    fx("creak", 42.4, .45, .7, seed=1, pitch=2)
    fx("creak", 42.75, .45, .7, seed=2, pitch=-2)
    fx("bell", 43.8, .16)
    fx("drop", 44.0, .55)
    fx("bell", 46.3, .25, .12)
    fx("breath", 46.8, .50, 1.6, pitch=-14)
    fx("breath", 50.75, .60, .72, pitch=-8)
    fx("snap", 51.48, .95)
    fx("impact", 51.48, .55, .9)
    for i in range(6):
        fx("creak", 52.0 + .03 * i, .22, .5, seed=i, pitch=i - 3)
    music(DRUMS, 52.2, 58.45, .95, fin=.05, fout=.05)
    steps(52.9, 57.4, 16, .45, 3)
    for i, t in enumerate((53.6, 54.5, 55.4, 56.3)):
        fx("whoosh", t - .3, .35, .4, seed=i)
        fx("snap", t - .02, .80, seed=i + 1, pitch=-i)
    fx("breath", 57.0, .75, .75, pitch=-12)
    fx("rustle", 57.6, .75, .9, seed=7)
    fx("snap", 58.38, .55, seed=6, pitch=-5)
    fx("creak", 59.0, .28, .9, seed=5, pitch=7)
    fx("rip", 60.0, .75)
    steps(60.5, 61.6, 6, .4, 5)
    for i, t in enumerate((60.8, 61.15, 61.6)):
        fx("creak", t, .25, .25, seed=i, pitch=-5)
    # ---- the vines
    for i, t in enumerate((62.1, 62.8, 63.5, 64.3, 65.2)):
        fx("breath", t, .34 - .045 * i, .55 + .1 * i, seed=i, pitch=4)
    fx("bell", 65.0, .18)
    fx("rustle", 65.8, .22, 1)
    music(DREAD, 65.8, 80.1, .30, fin=2.0, fout=.3, duck=.6)
    fx("rustle", 66.8, .45, 3.2, seed=1)
    fx("creak", 68.8, .30, 1.2, seed=3, pitch=9)
    fx("creak", 70.6, .55, .6, seed=1, pitch=-2)
    fx("breath", 70.75, .40, .3, pitch=6)
    for i, t in enumerate((71.8, 73.4, 75.0, 76.3, 77.6, 78.8)):  # each answer half a tone higher
        fx("creak", t, .55, .6, seed=1, pitch=i - 1)
        fx("rustle", t, .30, .7, seed=i)
    fx("heartbeat", 74.0, .34, 6.0)
    fx("bell", 79.4, .22, pitch=-1)
    fx("heartbeat", 80.0, .45, 3.5)
    fx("heartbeat", 84.3, .35, 1.2)
    fx("breath", 82.4, .40, 1.3, pitch=2)
    music(BOX, 86.4, 95.2, 1.1, trim=.2, fin=1.4, fout=1.0)
    for t in (87.8, 88.1, 88.4):
        fx("tick", t, .45, pitch=-12)
    tune("bell", (89.8, 90.1, 90.4), .45, -17)
    fx("rustle", 91.0, .50, 3.2, seed=3)
    fx("breath", 91.0, .30, 1.6)
    fx("pluck", 94.0, .30, pitch=12)
    # ---- the falling stones
    fx("wind", 94.6, .30, 12)
    fx("wind", 97.6, .34, 12, seed=2, pitch=-12)
    fx("wind", 106, .30, 11.8, seed=3)
    steps(95.5, 96.7, 3, .45, 6)
    fx("rustle", 96.8, .50, .5, seed=4, pitch=-6)
    fx("breath", 96.85, .40, .3, pitch=6)
    fx("tick", 99.9, .5, pitch=-5)
    fx("tick", 100.25, .3, pitch=-3)
    fx("grind", 103.3, .25, 1.0, pitch=-8)
    fx("grind", 105.0, .45, .9)
    fx("breath", 105.1, .32, .3, pitch=6)
    fx("wings", 106.8, .30, .8)
    for t in np.arange(108, 114.4, 1.0):  # one slow stroke a second
        fx("knock", t, .42, seed=1, pitch=-5)
    for i, t in enumerate((109.9, 111.3, 112.6, 113.9)):
        fx("impact", t, .45, .7, seed=30 + i)
        fx("grind", t + .05, .30, .9, seed=i, pitch=-3)
    fx("snap", 113.9, .45, pitch=-7)
    fx("grind", 114.45, .55, 1.4, seed=9)
    fx("impact", 115.48, .70, 1.0, seed=4)
    fx("breath", 115.55, .45, .35, pitch=3)
    for i, t in enumerate((116.0, 116.5)):
        fx("tick", t, .4, pitch=-9 - i)
    fx("bell", 119.2, .16, pitch=0)
    # ---- the guardian
    for i, t in enumerate((120.3, 121.0, 121.85, 122.5)):
        fx("rustle", t, .5 if i % 2 else .3, .3 if i % 2 else .5, seed=i)
    fx("crickets", 120, .05, 5, seed=6)
    music(DREAD, 123.0, 137.4, .30, trim=40, fin=1.5, fout=.5, duck=.7)
    fx("breath", 123.0, .30, 1.1, pitch=-24)
    fx("breath", 124.0, .45, 1.4, pitch=-24, seed=1)
    fx("grind", 126.0, .85, 2.7, pitch=-9)
    fx("thunder", 126.0, .50, 2.8)
    fx("impact", 128.6, .45, 1.2, seed=8)
    for i, t in enumerate((128.8, 129.1, 129.35, 129.8)):
        fx("tick", t, .35 - .06 * i, seed=i, pitch=-10 + i)
    fx("rustle", 130.6, .22, 4)
    fx("bell", 141.5, .30, 3)
    fx("breath", 142.4, .40, .6, pitch=-18)
    tune("knock", (146.2, 146.6, 147.0), .95, -4)
    tune("bell", (146.2, 146.6, 147.0), .16, -29)
    fx("grind", 147.4, .55, 1.5, seed=3, pitch=-7)
    # ---- the heart, asleep
    for i, t in enumerate((148.7, 149.6, 150.5, 151.4, 152.3)):
        fx("knock", t, .30 - .03 * i, .5, seed=i, pitch=7)
    music(SPACE, 150.2, 151.35, 2.4, trim=48, fin=.7, fout=.12)
    for t in (154.2, 154.5, 154.8):
        fx("tick", t, .42, pitch=-12)
    for t in (156.6, 156.9, 157.2):
        fx("tick", t, .26, pitch=-12)
    fx("tick", 162.4, .40, pitch=5)
    fx("heartbeat", 168.4, .95, .8, pitch=-4)
    # ---- the lights come home
    tune("bell", (170.0, 170.5, 171.0), .50, -24, 3)
    tune("bell", (171.6, 171.9, 172.2), .45)
    fx("riser", 171.8, .30, 1.4)
    music(TRIUMPH, 172.6, 183.6, .62, trim=43.4, fin=.5, fout=2.2, duck=.45)
    fx("impact", 173.2, .45, 2.2, seed=5)
    for i, n in enumerate((0, 3, 5, 7, 10, 12, 15, 17, 19)):  # a string for every root
        fx("pluck", 173.2 + .1 * i, .30, pitch=n - 5)
    fx("rattle", 177.2, .30, 1.6, seed=2)
    fx("sparkle", 177.6, .25, 3, seed=3)
    fx("wings", 179.0, .22, .7)
    for t in (179.8, 180.0, 180.2):
        fx("tick", t, .35, pitch=-7)
    tune("bell", (179.8, 180.0, 180.2), .22)
    fx("wings", 181.4, .20, 1.2)
    music(PIANO, 181.8, end, .34, trim=1.5, fin=1.2, fout=1.4, duck=.6)
    for i, t in enumerate((182.0, 182.5, 183.0, 183.5, 184.0)):  # and one by one they come back
        fx("crickets", t, .11, round(end - t, 2), seed=i + 1)

    font = FONT if Path(FONT).exists() else None
    K.video_add_text(text="The Heart of the Jungle", start=17.6, duration=2.6, style="title", color="#ffe9b8", fade=.8, font=font, size=.115, position=[.5, .52])
    K.video_fade(name="Film", fade_out=1.0)
    K.project_save(path=str(out / f"heart_of_the_jungle{tag}.blend"))
    r = K.rights_check()
    print({k: v for k, v in r.items() if k != "ok"})
    if "sound" not in args:
        print(K.render_video(path=str(out / f"heart_of_the_jungle{tag}.mp4"), source="edit", quality="good" if look == "master" else "draft", wait=True))


def S_edit():
    from kinoforge.tools.video import edit_scene

    return edit_scene()
