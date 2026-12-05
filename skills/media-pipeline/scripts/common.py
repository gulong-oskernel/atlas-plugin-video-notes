"""Shared helpers: tool paths, the work-dir manifest, time formatting.

Work dir layout (one per video or meeting):
    manifest.json      segments in order: file, size, duration, offset (s from the start of the whole)
    frames/            f0001.jpg ... (key frames, global order)  + frames.json
    sheets/            contact sheets, 4x3 frames each, for picking screenshots
    transcript.json    [{seg, start, end, text}] with start/end in global seconds
    transcript.txt     "[HH:MM:SS] text" lines, a "## segment N: <file>" line before each segment
    img/               screenshots chosen for the document (copied from frames/, maybe cropped)
"""
import json
import os
import subprocess
import sys

# paths come from the plugin's scripts/config.py (state.json > Atlas machine profile > PATH), never hardcoded
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "scripts"))
import config  # noqa: E402

FFMPEG = config.need("ffmpeg")
FFPROBE = config.need("ffprobe")
TMP = str(config.TMP)          # bulk scratch (wav); created on demand, always cleaned


def hms(t):
    t = int(t)
    return "%02d:%02d:%02d" % (t // 3600, t % 3600 // 60, t % 60)


def duration(path):
    out = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of",
                          "default=nw=1:nk=1", path], capture_output=True, text=True, check=True).stdout
    return float(out.strip())


def load_manifest(out):
    p = os.path.join(out, "manifest.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return {"segments": []}


def save_manifest(out, m):
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(m, f, ensure_ascii=False, indent=1)


def register(out, files):
    """Add files (in the given order) to the manifest if new; return the manifest.
    A file is identified by absolute path; offsets accumulate in registration order."""
    m = load_manifest(out)
    known = {s["file"] for s in m["segments"]}
    for f in files:
        f = os.path.abspath(f)
        if f in known:
            continue
        off = sum(s["duration"] for s in m["segments"])
        m["segments"].append({"file": f, "size": os.path.getsize(f), "duration": duration(f), "offset": off,
                              "frames": False, "transcribed": False})
        known.add(f)
    save_manifest(out, m)
    return m
