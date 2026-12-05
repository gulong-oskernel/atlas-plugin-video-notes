# -*- coding: utf-8 -*-
"""Bilibili video source adapter (Bilibili Web API + yt-dlp + ffmpeg).

Design choices for Bilibili:
- Never blindly download an entire multi-P or ugc_season collection (could be 20+ hours).
- Always inspect metadata first via Bilibili's public view API (detects BOTH multi-P `pages`
  AND `ugc_season` collections!) plus yt-dlp fallback, and record the full episode directory
  in `<out>.json`.
- Default to downloading ONLY the single episode targeted by the URL (--no-playlist).
- Passing `--page N` resolves either multi-P `?p=N` or the N-th episode in a `ugc_season`
  collection (jumping directly to that episode's BV ID).
- Default max height 720p (crisp enough for slides/code, ~50 MB per 40-min lecture).
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402

FFMPEG_DIR = config.ffmpeg_dir()  # "" = let yt-dlp look on PATH
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def safe(name: str, n: int = 60) -> str:
    name = re.sub(r'[\\/:*?"<>|\r\n\t#]+', " ", name).strip()
    return re.sub(r"\s+", " ", name)[:n].strip(" .") or "untitled"


def extract_url(raw: str) -> str:
    m = re.search(r"https?://\S+", raw)
    return m.group(0) if m else raw.strip()


def extract_bvid(text: str) -> str:
    m = re.search(r"\b(BV[0-9A-Za-z]{10})\b", text)
    return m.group(1) if m else ""


def resolve_b23_if_needed(url: str) -> str:
    if "b23.tv" not in url.lower():
        return url
    try:
        import httpx
        r = httpx.get(url, headers={"User-Agent": UA}, follow_redirects=True, timeout=15)
        return str(r.url)
    except Exception:
        return url


def fetch_view_api(bvid: str) -> dict | None:
    """Query Bilibili's public web-interface/view API for pages & ugc_season."""
    if not bvid:
        return None
    try:
        import httpx
        r = httpx.get(
            f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}",
            headers={"User-Agent": UA, "Referer": "https://www.bilibili.com/"},
            timeout=15,
        )
        payload = r.json()
        if payload.get("code") == 0 and isinstance(payload.get("data"), dict):
            return payload["data"]
    except Exception:
        pass
    return None


def run_ytdlp(args: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    cmd = [sys.executable, "-m", "yt_dlp", "--no-warnings", "--encoding", "utf-8"] + args
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)


def inspect_bilibili(url: str, cookies_file: str = "") -> dict:
    """Fetch single-video + multi-P / ugc_season metadata without downloading media."""
    url = resolve_b23_if_needed(url)
    bvid = extract_bvid(url)
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    req_p = int(qs.get("p", ["1"])[0]) if qs.get("p") and qs["p"][0].isdigit() else 1

    api_data = fetch_view_api(bvid)
    if api_data:
        pages = api_data.get("pages") or []
        season = api_data.get("ugc_season") or None
        episodes = []
        collection_type = "single"
        collection_title = ""
        current_index = 1

        if len(pages) > 1:
            collection_type = "multi_p"
            collection_title = api_data.get("title") or ""
            current_index = min(max(req_p, 1), len(pages))
            for p in pages:
                pnum = p.get("page") or len(episodes) + 1
                episodes.append({
                    "index": pnum,
                    "bvid": bvid,
                    "title": p.get("part") or f"P{pnum}",
                    "duration_s": p.get("duration") or 0,
                    "url": f"https://www.bilibili.com/video/{bvid}/?p={pnum}",
                })
        elif season:
            collection_type = "ugc_season"
            collection_title = season.get("title") or ""
            idx = 0
            for sec in season.get("sections") or []:
                sec_title = sec.get("title") or ""
                for ep in sec.get("episodes") or []:
                    idx += 1
                    ebv = ep.get("bvid") or ""
                    arc = ep.get("arc") or {}
                    if ebv == bvid:
                        current_index = idx
                    episodes.append({
                        "index": idx,
                        "section": sec_title,
                        "bvid": ebv,
                        "title": ep.get("title") or arc.get("title") or f"EP{idx}",
                        "duration_s": arc.get("duration") or ep.get("page", {}).get("duration") or 0,
                        "url": f"https://www.bilibili.com/video/{ebv}/" if ebv else "",
                    })

        pubdate = api_data.get("pubdate") or 0
        upload_date = time.strftime("%Y%m%d", time.localtime(pubdate)) if pubdate else ""
        total_collection_s = sum(e.get("duration_s") or 0 for e in episodes) if episodes else (api_data.get("duration") or 0)
        ep_dur = api_data.get("duration") or 0
        if collection_type == "multi_p" and 1 <= current_index <= len(pages):
            ep_dur = pages[current_index - 1].get("duration") or ep_dur

        return {
            "platform": "bilibili",
            "id": bvid or str(api_data.get("aid") or ""),
            "title": api_data.get("title") or "untitled",
            "uploader": (api_data.get("owner") or {}).get("name") or "unknown",
            "upload_date": upload_date,
            "duration_s": ep_dur,
            "webpage_url": f"https://www.bilibili.com/video/{bvid}/" + (f"?p={req_p}" if len(pages) > 1 else ""),
            "requested_page": current_index,
            "is_collection": collection_type != "single",
            "collection_type": collection_type,
            "collection_title": collection_title,
            "collection_id": bvid if collection_type == "multi_p" else str((season or {}).get("id") or "") if collection_type == "ugc_season" else "",
            "episode_count": len(episodes) if episodes else 1,
            "total_collection_min": round(total_collection_s / 60, 1),
            "episodes": episodes,
            "desc": (api_data.get("desc") or "")[:600],
        }

    # Fallback to yt-dlp metadata if API is unavailable
    base = ["--dump-single-json", "--no-playlist"]
    if cookies_file and os.path.isfile(cookies_file) and cookies_file.endswith(".txt"):
        base += ["--cookies", cookies_file]
    r = run_ytdlp(base + [url], timeout=45)
    if r.returncode != 0:
        raise RuntimeError(f"yt-dlp inspect failed: {(r.stderr or r.stdout).strip()[:400]}")
    single = json.loads(r.stdout)
    return {
        "platform": "bilibili",
        "id": single.get("id") or bvid or "",
        "title": single.get("title") or "untitled",
        "uploader": single.get("uploader") or "unknown",
        "upload_date": single.get("upload_date") or "",
        "duration_s": single.get("duration") or 0,
        "webpage_url": single.get("webpage_url") or url,
        "requested_page": req_p,
        "is_collection": False,
        "collection_type": "single",
        "collection_title": "",
        "episode_count": 1,
        "total_collection_min": round((single.get("duration") or 0) / 60, 1),
        "episodes": [],
        "desc": (single.get("description") or "")[:600],
    }


def download_bilibili(
    raw_link: str,
    out_root: str = str(config.VIDEO / "bilibili"),
    cookies_file: str = "",
    max_height: int = 720,
    page: int = 0,
    inspect_only: bool = False,
) -> int:
    url = extract_url(raw_link)
    meta = inspect_bilibili(url, cookies_file=cookies_file)

    # If --page N is requested, jump to that episode (supports both multi_p and ugc_season!)
    if page and page > 0 and meta["episodes"]:
        target = next((e for e in meta["episodes"] if e["index"] == page), None)
        if target and target.get("url"):
            url = target["url"]
            if meta["collection_type"] == "ugc_season" and target.get("bvid") != meta["id"]:
                meta = inspect_bilibili(url, cookies_file=cookies_file)
            else:
                meta["requested_page"] = page
                meta["webpage_url"] = url
                if target.get("duration_s"):
                    meta["duration_s"] = target["duration_s"]

    dur_min = round((meta["duration_s"] or 0) / 60, 1)
    print(
        f"INFO platform=bilibili id={meta['id']} duration={dur_min}min "
        f"collection={meta['is_collection']} type={meta['collection_type']} "
        f"ep={meta['requested_page']}/{meta['episode_count']} "
        f"total={meta['total_collection_min']}min title={meta['title']}",
        flush=True,
    )
    if inspect_only:
        print(json.dumps(meta, ensure_ascii=False, indent=2), flush=True)
        return 0

    uploader = safe(meta["uploader"], 40)
    ud = meta["upload_date"]
    date_str = f"{ud[:4]}-{ud[4:6]}-{ud[6:8]}" if len(ud) == 8 else time.strftime("%Y-%m-%d")
    out_dir = Path(out_root) / uploader
    out_dir.mkdir(parents=True, exist_ok=True)
    p_suffix = f"_P{meta['requested_page']}" if meta["collection_type"] == "multi_p" else ""
    stem = f"{date_str}_{safe(meta['title'])}_{safe(meta['id'], 32)}{p_suffix}"
    out_mp4 = out_dir / f"{stem}.mp4"
    out_json = out_dir / f"{stem}.json"

    if out_mp4.is_file() and out_mp4.stat().st_size > 100_000:
        out_json.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"OK {out_mp4.stat().st_size} bytes cached=true", flush=True)
        print(out_mp4, flush=True)
        return 0

    fmt = f"bestvideo[height<={max_height}]+bestaudio/best[height<={max_height}]/best"
    args = [
        "--no-playlist",
        "-f",
        fmt,
        "--merge-output-format",
        "mp4",
        "-o",
        str(out_mp4),
    ]
    if FFMPEG_DIR:
        args += ["--ffmpeg-location", FFMPEG_DIR]
    if cookies_file and os.path.isfile(cookies_file) and cookies_file.endswith(".txt"):
        args += ["--cookies", cookies_file]
    args.append(meta["webpage_url"] or url)

    print(f"downloading bilibili <= {max_height}p...", flush=True)
    r = run_ytdlp(args, timeout=900)
    if r.returncode != 0 or not out_mp4.is_file():
        err = (r.stderr or r.stdout).strip()[-400:]
        print(f"FAIL: bilibili download failed: {err}", flush=True)
        return 4

    out_json.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"OK {out_mp4.stat().st_size} bytes max_height={max_height}", flush=True)
    print(out_mp4, flush=True)
    return 0
