# -*- coding: utf-8 -*-
"""Generic video source adapter using yt-dlp (YouTube, direct links, etc.)."""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402

FFMPEG_DIR = config.ffmpeg_dir()  # "" = let yt-dlp look on PATH


def safe(name: str, n: int = 60) -> str:
    name = re.sub(r'[\\/:*?"<>|\r\n\t#]+', " ", name).strip()
    return re.sub(r"\s+", " ", name)[:n].strip(" .") or "untitled"


def extract_url(raw: str) -> str:
    m = re.search(r"https?://\S+", raw)
    return m.group(0) if m else raw.strip()


def download_generic(raw_link: str, out_root: str = str(config.VIDEO / "other"), max_height: int = 720, inspect_only: bool = False) -> int:
    url = extract_url(raw_link)
    probe = subprocess.run(
        [sys.executable, "-m", "yt_dlp", "--no-warnings", "--no-playlist", "--dump-single-json", url],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=45,
    )
    if probe.returncode != 0:
        print(f"FAIL: generic inspect failed: {(probe.stderr or probe.stdout).strip()[:300]}", flush=True)
        return 2
    d = json.loads(probe.stdout)
    meta = {
        "platform": d.get("extractor_key") or "generic",
        "id": d.get("id") or "",
        "title": d.get("title") or "untitled",
        "uploader": d.get("uploader") or "unknown",
        "duration_s": d.get("duration") or 0,
        "webpage_url": d.get("webpage_url") or url,
    }
    if inspect_only:
        print(json.dumps(meta, ensure_ascii=False, indent=2), flush=True)
        return 0

    out_dir = Path(out_root) / safe(meta["uploader"], 40)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{time.strftime('%Y-%m-%d')}_{safe(meta['title'])}_{safe(meta['id'], 32)}"
    out_mp4 = out_dir / f"{stem}.mp4"
    args = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--no-warnings",
        "--no-playlist",
        "-f",
        f"bestvideo[height<={max_height}]+bestaudio/best[height<={max_height}]/best",
        "--merge-output-format",
        "mp4",
        "-o",
        str(out_mp4),
    ]
    if FFMPEG_DIR:
        args += ["--ffmpeg-location", FFMPEG_DIR]
    args.append(url)
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    if r.returncode != 0 or not out_mp4.is_file():
        print(f"FAIL: generic download failed: {(r.stderr or r.stdout).strip()[-300:]}", flush=True)
        return 4
    out_mp4.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"OK {out_mp4.stat().st_size} bytes max_height={max_height}", flush=True)
    print(out_mp4, flush=True)
    return 0
