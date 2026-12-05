"""Layer 1 - register video files in a work dir and extract key frames + contact sheets.

    python ingest.py <out dir> <video> [<video> ...] [--scene 0.3] [--gap 3] [--every 0]

Videos are taken in the given order (segments of one recording: pass them sorted). Already-processed
segments are skipped, so it can be run again as new segments arrive.

A frame is kept at the first frame, at a scene change (> --scene) at least --gap s after the last kept
frame, and, if --every N > 0, whenever N s passed without one (talking-head videos change little).
Output: frames/fNNNN.jpg (global order), frames.json [{n, file, seg, t}] with t = global seconds,
sheets/sheet_NN.jpg = 4x3 thumbnails labelled with n, for choosing screenshots by eye.
"""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import FFMPEG, hms, register, save_manifest  # noqa: E402

FONT = "C\\:/Windows/Fonts/arial.ttf"


def extract(video, tmpdir, scene, gap, every):
    sel = "isnan(prev_selected_t)+gt(scene,%s)*gte(t-prev_selected_t,%s)" % (scene, gap)
    if every > 0:
        sel += "+gte(t-prev_selected_t,%s)" % every
    vf = "select='%s',showinfo,scale='min(1600,iw)':-2" % sel
    os.makedirs(tmpdir, exist_ok=True)
    r = subprocess.run([FFMPEG, "-hide_banner", "-nostdin", "-i", video, "-vf", vf, "-fps_mode", "vfr", "-q:v", "3",
                        os.path.join(tmpdir, "%05d.jpg")], capture_output=True, text=True, errors="replace")
    if r.returncode:
        sys.exit("ffmpeg failed on %s:\n%s" % (video, r.stderr[-2000:]))
    times = [float(x) for x in re.findall(r"pts_time:([\d.]+)", r.stderr)]
    files = sorted(glob.glob(os.path.join(tmpdir, "*.jpg")))
    return list(zip(files, times))


def sheets(out, count):
    d = os.path.join(out, "sheets")
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    vf = ("scale=320:180:force_original_aspect_ratio=decrease,pad=320:180:(ow-iw)/2:(oh-ih)/2,"
          "drawtext=fontfile='%s':text='%%{frame_num}':start_number=1:x=6:y=6:fontsize=22:fontcolor=yellow:"
          "box=1:boxcolor=black@0.6,tile=4x3" % FONT)
    subprocess.run([FFMPEG, "-hide_banner", "-nostdin", "-v", "error", "-start_number", "1", "-i",
                    os.path.join(out, "frames", "f%04d.jpg"), "-vf", vf, "-q:v", "4",
                    os.path.join(d, "sheet_%02d.jpg")], check=True)
    return len(glob.glob(os.path.join(d, "*.jpg")))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("videos", nargs="+")
    ap.add_argument("--scene", type=float, default=0.3)
    ap.add_argument("--gap", type=float, default=3)
    ap.add_argument("--every", type=float, default=0)
    a = ap.parse_args()
    out = os.path.abspath(a.out)
    m = register(out, a.videos)
    fdir = os.path.join(out, "frames")
    os.makedirs(fdir, exist_ok=True)
    fj = os.path.join(out, "frames.json")
    frames = json.load(open(fj, encoding="utf-8")) if os.path.exists(fj) else []
    for i, s in enumerate(m["segments"], 1):
        if s["frames"]:
            continue
        tmp = os.path.join(out, "_frames_tmp")
        shutil.rmtree(tmp, ignore_errors=True)
        try:
            got = extract(s["file"], tmp, a.scene, a.gap, a.every)
            for src, t in got:
                n = len(frames) + 1
                name = "f%04d.jpg" % n
                shutil.move(src, os.path.join(fdir, name))
                frames.append({"n": n, "file": "frames/" + name, "seg": i, "t": round(s["offset"] + t, 2),
                               "hms": hms(s["offset"] + t)})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        s["frames"] = True
        save_manifest(out, m)
        with open(fj, "w", encoding="utf-8", newline="\n") as f:
            json.dump(frames, f, ensure_ascii=False, indent=0)
        print("segment %d: %d frames  (%s)" % (i, len(got), os.path.basename(s["file"])), flush=True)
    n = sheets(out, len(frames)) if frames else 0
    print("total %d frames, %d contact sheets -> %s" % (len(frames), n, out))


if __name__ == "__main__":
    main()
