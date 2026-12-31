"""Frames, Nepali text, voices and music into one film with ffmpeg alone: light enough to run beside a render, on any computer.

    python3 assemble.py <folder with frames/, text/, voices/, score.wav, marks.json> out.mp4 [scale of the frames, e.g. 2 for half-size ones] [another score]
"""

import json
import subprocess
import sys
from pathlib import Path

from cut import TEXT
from said import LINES

W, out, up = Path(sys.argv[1]), sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 1
FPS, m = 24, json.loads((W / "marks.json").read_text())
end = m["END"] / FPS
cmd = ["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-start_number", "1", "-i", str(W / "frames/%06d.png")]
chain, last, n = [f"[0]scale=1280:720:flags=lanczos,tpad=stop_mode=clone:stop_duration=5,trim=0:{end},fade=in:d=0.5,fade=out:st={end - 1.1}:d=1.1[v0]"], "v0", 1
if up == 1:
    chain[0] = chain[0].replace("scale=1280:720:flags=lanczos,", "")
for k, (_, _, _, _, a, b) in TEXT.items():
    cmd += ["-loop", "1", "-framerate", str(FPS), "-t", f"{b - a}", "-i", str(W / f"text/{k}.png")]
    d, q = (.6, 1.1) if k == "f" else (.6, .6) if k == "hour" else (.2, .2)
    chain.append(f"[{n}]format=rgba,fade=in:d={d}:alpha=1,fade=out:st={b - a - q}:d={q}:alpha=1,setpts=PTS+{a}/TB[t{n}];[{last}][t{n}]overlay=eof_action=pass[v{n}]")
    last, n = f"v{n}", n + 1
cmd += ["-i", str(W / (sys.argv[4] if len(sys.argv) > 4 else "score.wav"))]
mix = [f"[{n}]aresample=48000[a0]"]
for i, k in enumerate(LINES):
    cmd += ["-i", str(W / f"voices/{k}_cut.wav")]
    mix.append(f"[{n + 1 + i}]aresample=48000,aformat=channel_layouts=stereo,volume=1.05,adelay={round((m[k] - 1) / FPS * 1000)}:all=1[a{i + 1}]")
mix.append("".join(f"[a{i}]" for i in range(len(LINES) + 1)) + f"amix={len(LINES) + 1}:normalize=0:duration=first,atrim=0:{end},alimiter=limit=0.8:level=false:attack=3:release=80[a]")
cmd += ["-filter_complex", ";".join(chain + mix), "-map", f"[{last}]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium", "-crf", "17" if up == 1 else "22", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "256k" if up == 1 else "160k", "-t", str(end), "-movflags", "+faststart", out]
subprocess.run(cmd, check=True)
