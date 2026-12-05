"""Grab screenshots at chosen moments into <work>/img/, by global time (as in transcript.txt / frames.json).

    python grab.py <work dir> <time>=<name> [<time>=<name> ...] [--crop w:h:x:y] [--sheet]

<time> is seconds (75.5) or [HH:]MM:SS; <name> becomes img/<name>.jpg. Use it when the key frames fall in the
middle of an animation or the moment the text talks about lies between two of them. --sheet also writes
img/_check.jpg, all grabbed images side by side, to look at in one Read (delete it before publishing).
"""
import argparse
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import FFMPEG, load_manifest  # noqa: E402


def seconds(s):
    if ":" not in s:
        return float(s)
    v = 0.0
    for part in s.split(":"):
        v = v * 60 + float(part)
    return v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("work")
    ap.add_argument("shots", nargs="+")
    ap.add_argument("--crop")
    ap.add_argument("--sheet", action="store_true")
    a = ap.parse_args()
    segs = load_manifest(a.work)["segments"]
    if not segs:
        sys.exit("no segments registered in %s: run ingest.py first" % a.work)
    img = os.path.join(a.work, "img")
    os.makedirs(img, exist_ok=True)
    made = []
    for shot in a.shots:
        t, name = shot.split("=", 1)
        g = seconds(t)
        seg = [s for s in segs if s["offset"] <= g][-1]
        out = os.path.join(img, name + ".jpg")
        cmd = [FFMPEG, "-v", "error", "-nostdin", "-y", "-ss", "%.2f" % (g - seg["offset"]), "-i", seg["file"],
               "-frames:v", "1", "-q:v", "2"]
        if a.crop:
            cmd += ["-vf", "crop=" + a.crop]
        subprocess.run(cmd + [out], check=True)
        made.append(out)
        print("img/%s.jpg  <- %s" % (name, t))
    if a.sheet and made:
        n = len(made)
        cols = min(n, 4)
        rows = (n + cols - 1) // cols
        ins = []
        for p in made:
            ins += ["-i", p]
        lay = "|".join("%d_%d" % (c * 480, r * 270) for r in range(rows) for c in range(cols))[: None]
        cells = ["%d_%d" % ((i % cols) * 480, (i // cols) * 270) for i in range(n)]
        fc = "".join("[%d]scale=480:270:force_original_aspect_ratio=decrease,pad=480:270[v%d];" % (i, i)
                     for i in range(n))
        fc += "".join("[v%d]" % i for i in range(n)) + "xstack=inputs=%d:layout=%s:fill=black" % (n, "|".join(cells))
        subprocess.run([FFMPEG, "-v", "error", "-nostdin", "-y"] + ins + ["-filter_complex", fc, "-q:v", "4",
                        os.path.join(img, "_check.jpg")], check=True)
        print("img/_check.jpg  (%d images)" % n)


if __name__ == "__main__":
    main()
