"""Music, effects, titles and the final render."""

from pathlib import Path

import bpy

PIANO, STEALTH, DRUMS = "a9b3ec2d-e0d6-43df-b3b2-8bd6cf5d96c1", "283c5f8d-80fb-4f4f-9082-a8ad7354ecd7", "039a3c32-de76-4c97-880c-43342a819df7"
DREAD, BOX, SPACE = "4f19eb05-a7bd-4ada-973a-d865a91158df", "0ce4ed41-6112-455f-85bb-a8a64ce98e15", "39fcfcd1-89ad-41ce-8dac-718d1328195a"
TRIUMPH = "fcceb955-399f-43a6-9168-014521a108b3"
FONT = "/System/Library/Fonts/Supplemental/Luminari.ttf"


def finish(K, S, out: Path, m: dict, fps: int, voices: dict, args: list):
    look = "preview" if "rough" in args else "draft" if "draft" in args else "master"
    tag = {"preview": "_rough", "draft": "_draft", "master": ""}[look]
    end = m["END"] / fps
    T = {k: v / fps for k, v in m.items() if isinstance(v, (int, float))}
    K.video_setup(width=1280, height=720, fps=fps)
    K.video_add_scene(scene=S.name, start=0, name="Film")
    picture = out / f"picture{tag}.mp4"
    if "remix" in args:  # new sound on the picture that is already there
        K.video_delete(names=["Film"])
        K.video_import(path=str(picture), start=0, name="Film", audio=False)
    elif "sound" not in args:
        print(K.video_bake_scene(name="Film", path=str(picture), samples={"preview": 3, "draft": 5, "master": 20}[look], quality=look))
    for k in ("n1", "n2", "n3"):
        K.video_add_audio(path=voices[k][0], start=T[k], volume=1.05, name=f"Teller {k}")
    for k in ("g1", "g2"):
        K.video_add_audio(path=voices[k][0], start=T[k], volume=1.35, name=f"Guardian {k}")
    talk = sorted((T[k] - .25, T[k] + voices[k][1] + .1) for k in voices)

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

    def fx(kind, at, vol, seconds=None, seed=0):
        K.sound_make(kind=kind, seconds=seconds, seed=seed, start=max(0, at), volume=vol)

    music(PIANO, 0, T["sneak"] + 1.0, .62, trim=1.5, fin=1.5, fout=2.5)
    music(STEALTH, T["sneak"] - .5, T["bite"] - .1, .75, fin=1.0, fout=.3, duck=.7)
    music(DRUMS, T["bite"] + .35, T["breath"] + 1.2, .95, fin=.1, fout=1.2)
    music(DREAD, T["ankles"] - .5, T["eyes_shut"] + .3, .9, fin=.8, fout=1.2, duck=.7)
    music(BOX, T["eyes_shut"] + .2, T["chasm"] + .8, 1.5, trim=.2, fin=.8, fout=1.6, duck=.75)
    music(DREAD, T["chasm"] - .2, T["jumps"] + .6, .7, trim=20, fin=1, fout=.8, duck=.7)
    music(DRUMS, T["jumps"] + .1, T["landed"] + .4, .95, trim=48.0, fin=.2, fout=.6)
    music(DREAD, T["wakes"], T["open"], .30, trim=40, fin=1.5, fout=2, duck=.55)
    music(SPACE, T["open"] - .5, T["burst"] + .4, 3.2, trim=48, fin=2.5, fout=.5, duck=.7)
    music(TRIUMPH, T["burst"], end, .62, trim=54.6 - (end - T["burst"]), fin=.05, fout=1.8, duck=.42)

    for a, b, v in ((0, T["sneak"], .10), (T["breath"], T["chasm"], .09), (T["wakes"], T["wake"], .10)):
        for i in range(int((b - a) // 12) + 1):
            if b - a - 12 * i > .5:
                fx("crickets", a + 12 * i, v, seconds=round(min(12, b - a - 12 * i), 2))
    fx("wind", T["chasm"], .32, seconds=round(T["wakes"] - T["chasm"], 2))
    fx("wind", 0, .10, seconds=12)
    # the snapping plants
    fx("heartbeat", T["lunge"] - 2.2, .55)
    fx("whoosh", T["bite"] - .32, .7, seed=1)
    fx("impact", T["bite"] - .02, .6, seconds=1.1)
    fx("click", T["bite"], .8)
    for i in (0, 2, 3, 4, 5):
        fx("whoosh", T[f"snap{i}"] - .28, .35, seed=i + 2)
        fx("click", T[f"snap{i}"], .8, seed=i)
        fx("impact", T[f"snap{i}"], .35, seconds=.8, seed=i)
    # the vines
    for i, d in enumerate((0, .7, 1.5, 2.3)):
        fx("whoosh", T["ankles"] + d, .28, seconds=1.3, seed=20 + i)
    fx("heartbeat", T["caught"], .5)
    fx("sparkle", T["free"], .28, seconds=2.6)
    fx("whoosh", T["free"] + .4, .22, seconds=1.8, seed=9)
    # the stones
    for i, h in enumerate(m["hops"]):
        fx("impact", h / fps, .32, seconds=.7, seed=30 + i)
        if i:
            fx("thunder", h / fps - .35, .20, seconds=1.8, seed=i)
    # the guardian
    fx("thunder", T["wake"] - .2, .42, seconds=3.6)
    fx("impact", T["up"], .45, seconds=1.2)
    fx("thunder", T["open"], .34, seconds=3.2, seed=4)
    fx("chime", T["open"] + 1.4, .3)
    # the heart
    fx("sparkle", T["grove"] + .6, .20, seconds=3)
    fx("chime", T["gift"] + .5, .25, seed=2)
    fx("riser", T["touch"] - 1.7, .4, seconds=1.8)
    fx("impact", T["burst"], .6, seconds=2.5, seed=5)
    fx("sparkle", T["burst"] + .2, .42, seconds=5, seed=3)
    fx("chime", T["burst"] + .1, .45, seed=1)

    font = FONT if Path(FONT).exists() else None
    K.video_add_text(text="The Heart of the Jungle", start=.7, duration=3.7, style="title", color="#ffe9b8", fade=.8, font=font, size=.115, position=[.5, .60])
    K.video_add_text(text="The End", start=end - 4.6, duration=4.4, style="title", color="#fff1c9", fade=.9, font=font, size=.12, position=[.5, .68])
    K.video_fade(name="Film", fade_in=.8, fade_out=1.3)
    K.project_save(path=str(out / f"heart_of_the_jungle{tag}.blend"))
    r = K.rights_check()
    print({k: v for k, v in r.items() if k != "ok"})
    if "sound" not in args:
        print(K.render_video(path=str(out / f"heart_of_the_jungle{tag}.mp4"), source="edit", quality="good" if look == "master" else "draft", wait=True))


def S_edit():
    from kinoforge.tools.video import edit_scene

    return edit_scene()


_ = bpy
