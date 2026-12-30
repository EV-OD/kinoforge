"""Pack what the edit adds on top of the picture: black screens, title, captions, sound, and the script of every shot.

    kinoforge run prototypes/live_preview/edit.py film_folder edited.blend finished.mp4 out_folder

The sound is taken from the finished film's own mix, so it is exactly what the film will have.
"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import bpy

film, blend, movie, out = Path(sys.argv[1]), sys.argv[2], sys.argv[3], Path(sys.argv[4])
bpy.ops.wm.open_mainfile(filepath=blend)
sc = next(s for s in bpy.data.scenes if s.sequence_editor and len(s.sequence_editor.strips_all) > 5)
fps = sc.render.fps
strips = list(sc.sequence_editor.strips_all)
dark, titles, voices = [0.0] * sc.frame_end, [], {}
act = sc.animation_data and sc.animation_data.action
curves = {c.data_path: c for la in act.layers for st in la.strips for bag in st.channelbags for c in bag.fcurves} if act else {}


def alpha(q, f):
    c = curves.get(f'sequence_editor.strips_all["{q.name}"].blend_alpha')
    return round(c.evaluate(f) if c else q.blend_alpha, 3)


for f in range(1, sc.frame_end + 1):  # how black the picture is, frame by frame
    for q in strips:
        if q.frame_final_start <= f < q.frame_final_end and q.type in ("COLOR", "MOVIE", "SCENE"):
            dark[f - 1] = max(dark[f - 1], alpha(q, f) if q.type == "COLOR" else 1 - alpha(q, f))
for q in strips:
    if q.type == "TEXT":
        al = [alpha(q, f) for f in range(q.frame_final_start, q.frame_final_end)]
        titles.append({"text": q.text, "from": q.frame_final_start - 1, "alpha": al, "x": q.location[0], "y": q.location[1], "size": q.font_size / sc.render.resolution_y, "color": [round(c, 3) for c in q.color[:3]]})
    elif q.type == "SOUND" and q.name.startswith("Voice "):
        voices[q.name[6:]] = q.frame_final_start - 1

sys.path.insert(0, str(film.resolve()))
import lines  # noqa: E402

for k, t in re.findall(r'^say\("(\w+)", T\(([\d.]+)\)', (film / "film.py").read_text(), re.M):
    voices[k] = round(float(t) * fps)
who = {id(lines.TELLER): "Narrator", id(lines.STONE): "Guardian"}
captions = []
for k, f in sorted(voices.items(), key=lambda q: q[1]):
    text, _, how = lines.LINES[k]
    note = film / "out" / "voices" / f"{k}.wav"
    import wave

    with wave.open(str(note)) as w:
        n = round(w.getnframes() / w.getframerate() * fps)
    captions.append({"from": f, "to": f + n + 8, "who": who.get(id(how), "Tara"), "text": re.sub(r"\[.*?\]\s*|\*", "", text)})

script = []
for part in re.split(r"^### ", (film / "SCRIPT.md").read_text(), flags=re.M)[1:]:
    head, _, body = part.partition("\n")
    body = re.split(r"^(?:---|## )", body, flags=re.M)[0]
    script.append({"title": head.split(" · ")[-1].strip(), "parts": [[a, " ".join(b.split()).replace("**", "")] for a, b in re.findall(r"^\*\*(\w[\w ]*)\.\*\*\s*(.+?)(?=^\*\*\w[\w ]*\.\*\*|\Z)", body, re.M | re.S)]})

if shutil.which("afconvert"):  # macOS
    subprocess.run(["afconvert", movie, "-o", str(out / "sound.m4a"), "-f", "m4af", "-d", "aac", "-b", "160000"], check=True)
else:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", movie, "-vn", "-c:a", "aac", "-b:a", "160k", str(out / "sound.m4a")], check=True)
(out / "edit.json").write_text(json.dumps({"title": script and (film / "SCRIPT.md").read_text().split("\n")[0].lstrip("# "), "dark": dark, "titles": titles, "captions": captions, "script": script}))
print(len(script), "shots,", len(captions), "lines,", titles, [(c["from"], c["to"], c["who"], c["text"]) for c in captions])
