# -*- coding: utf-8 -*-
"""Unified video fetcher for atlas-plugin-video-notes.

    python fetch.py <link> [--page N] [--max-height H] [--out DIR]
    python fetch.py <link> --status     print the CONTEXT block only (machine, options, history, next step)

Routes by URL domain to the appropriate source adapter:
- douyin.com / iesdouyin.com -> dl_douyin.py (Playwright + Chrome + --outbox QR login)
- bilibili.com / b23.tv      -> sources/bilibili.py (yt-dlp, single-P default + collection metadata)
- other URLs                 -> sources/generic.py (yt-dlp fallback)

Every run first prints CONTEXT lines, so the caller knows the machine, the options and what was already done
for this link without reading any file. A link fetched before on this machine whose file is still there
returns the existing path from the history at once (no network). Each fetch appends a line to history.jsonl.

Uniform output contract on exit code 0:
  OK <bytes> ...
  <absolute path to downloaded .mp4>  (with sibling .json metadata)
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import config  # noqa: E402

XPANEL_URL = (os.environ.get("ATLAS_URL") or "http://127.0.0.1:28765").rstrip("/")


def detect_platform(text: str) -> str:
    low = text.lower()
    if "douyin.com" in low or "iesdouyin.com" in low:
        return "douyin"
    if "bilibili.com" in low or "b23.tv" in low or re.search(r"\bBV[0-9A-Za-z]{10}\b", text):
        return "bilibili"
    return "generic"


def link_key(link: str, plat: str, page: int) -> tuple:
    """(key, page) worked out from the link alone, no network. key is the video id when the link shows it,
    else the URL itself (a short link), so asking for the same link twice still matches."""
    url = (re.search(r"https?://\S+", link) or re.search(r".+", link.strip())).group(0)
    if plat == "bilibili":
        bv = re.search(r"\b(BV[0-9A-Za-z]{10})\b", link)
        p = re.search(r"[?&]p=(\d+)", link)
        return (bv.group(1) if bv else url), page or (int(p.group(1)) if p else 0)
    if plat == "douyin":
        m = re.search(r"/(?:video|note)/(\d+)|modal_id=(\d+)", link) or re.fullmatch(r"\s*(\d{15,})\s*", link)
        return (next(g for g in m.groups() if g) if m else url), 0
    m = re.search(r"[?&]v=([\w-]{11})|youtu\.be/([\w-]{11})", link)
    return (next(g for g in m.groups() if g) if m else url), 0


def cached(req: str):
    """The newest successful fetch for this request whose video file still exists."""
    for r in reversed(config.history()):
        if r.get("step") == "fetch" and r.get("ok") and req in (r.get("req"), "%s#%s" % (r.get("key"), r.get("page", 0))):
            v = r.get("video")
            if v and Path(v).is_file():
                return r
    return None


def notes_elsewhere(key: str) -> list:
    """Notes in xpanel tagged src:<key> (written on any machine). 1 s timeout; xpanel not running -> []."""
    try:
        q = urllib.parse.urlencode({"tag": "src:" + key, "limit": 5})
        with urllib.request.urlopen("%s/api/v1/items?%s" % (XPANEL_URL, q), timeout=1) as r:
            return [i.get("id") for i in json.load(r).get("items", [])]
    except Exception:  # noqa: BLE001 - offline is normal
        return []


def collection_of(key: str, meta: dict = None) -> dict:
    """{coll, eps, title} from the metadata or from the history of any episode of the same collection."""
    if meta and meta.get("is_collection"):
        return {"coll": meta.get("collection_id") or meta.get("id"), "eps": meta.get("episode_count"),
                "title": meta.get("collection_title")}
    for r in reversed(config.history()):
        if r.get("key") == key and r.get("coll"):
            return {"coll": r["coll"], "eps": r.get("eps"), "title": r.get("collTitle")}
    return {}


def progress(coll: str) -> dict:
    """page -> furthest step reached in a collection: fetch < transcribe < publish (with the note id)."""
    rank = {"fetch": 1, "transcribe": 2, "publish": 3}
    by_video = {r["video"]: r for r in config.history() if r.get("step") == "fetch" and r.get("ok") and r.get("coll") == coll}
    done = {}
    for r in config.history():
        if not r.get("ok"):
            continue
        f = by_video.get(r.get("video")) or (r if r.get("coll") == coll else None)
        if not f and r.get("step") == "publish":
            f = next((x for x in by_video.values() if x.get("key") == r.get("key") and x.get("page") == r.get("page")), None)
        if not f or rank.get(r.get("step"), 0) < rank.get(done.get(f.get("page"), {}).get("step"), 0):
            continue
        done[f.get("page")] = {"step": r["step"], "note": r.get("note")}
    return done


def context(link: str, plat: str, key: str, page: int, meta: dict = None, asked: int = 0) -> None:
    pr = config.profile()
    gpu = ", ".join("%s %dG" % (g.get("name", "").replace("NVIDIA GeForce ", ""), (g.get("memTotal") or 0) // 1024)
                    for g in pr.get("gpus", [])) or "none"
    a = config.asr()
    ff = "ok" if config.tool("ffmpeg") else "MISSING"
    print("CONTEXT machine: %s gpu=%s asr=%s/%s ffmpeg=%s storage=%s (%.0f GB free)" % (
        pr.get("os", sys.platform), gpu, a["device"], a["model"], ff, config.STORAGE, config.free_gb(config.STORAGE)))
    print("CONTEXT options: " + " ".join("%s=%s" % (k, v if v != "" else "(auto)") for k, v in config.options().items()))
    hit = cached("%s#%s" % (key, page))
    c = collection_of(hit.get("key") if hit else key, meta)
    parts = [key]
    if c.get("coll"):
        done = progress(c["coll"])
        parts.append("collection %s eps%s" % (c.get("eps") or "?", (" " + c["title"]) if c.get("title") else ""))
        parts.append("done " + (", ".join("p%s %s%s" % (p, d["step"], (" (note %s)" % d["note"]) if d.get("note") else "")
                                         for p, d in sorted(done.items(), key=lambda x: x[0] or 0)) or "none"))
    # --page wins; else what was fetched or what Bilibili says (a ?p= on a season link is ignored there)
    this = "p%s" % (asked or (hit or {}).get("page") or (meta or {}).get("requested_page") or page or 1)
    parts.append("this link = %s, %s" % (this, "fetched -> %s" % hit["video"] if hit else "not fetched"))
    notes = notes_elsewhere(hit.get("key") if hit else key)
    if notes:
        parts.append("notes already in xpanel: " + ", ".join(notes))
    print("CONTEXT history: " + "; ".join(parts))
    nxt = "already written (%s); ask before redoing" % notes[0] if notes else \
          "ingest -> transcribe -> write -> publish" if hit else "fetch -> ingest -> transcribe -> write -> publish"
    print("CONTEXT next: " + nxt, flush=True)


class Tee:
    """Echo an adapter's output and keep it, to pick out the downloaded path."""
    def __init__(self, out):
        self.out, self.text = out, []

    def write(self, t):
        self.text.append(t)
        return self.out.write(t)

    def flush(self):
        self.out.flush()


def run_adapter(a, plat) -> tuple:
    """Run the adapter for plat; returns (exit code, all printed output)."""
    if plat == "douyin":
        cmd = [sys.executable, "-u", str(HERE / "dl_douyin.py"), a.link]
        for flag, v in (("--out", a.out), ("--cookies", a.cookies), ("--outbox", a.outbox)):
            if v:
                cmd += [flag, v]
        if a.headed:
            cmd += ["--headed"]
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
        lines = []
        for line in p.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            lines.append(line)
        return p.wait(), "".join(lines)
    tee = Tee(sys.stdout)
    sys.stdout = tee
    try:
        if plat == "bilibili":
            from sources.bilibili import download_bilibili
            code = download_bilibili(a.link, out_root=a.out or str(config.VIDEO / "bilibili"), cookies_file=a.cookies,
                                     max_height=a.max_height, page=a.page, inspect_only=a.inspect_only)
        else:
            from sources.generic import download_generic
            code = download_generic(a.link, out_root=a.out or str(config.VIDEO / "other"),
                                    max_height=a.max_height, inspect_only=a.inspect_only)
    finally:
        sys.stdout = tee.out
    return code, "".join(tee.text)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("link", help="Video share text or URL (Douyin / Bilibili / YouTube / etc.)")
    ap.add_argument("--out", default="", help="Output root directory")
    ap.add_argument("--cookies", default="", help="Cookie file path (json for Douyin, Netscape txt for Bilibili)")
    ap.add_argument("--outbox", default="", help="Outbox dir for QR login screenshot when needed")
    ap.add_argument("--max-height", type=int, default=0, help="Max video height for Bilibili/generic (default: option maxHeight)")
    ap.add_argument("--page", type=int, default=0, help="Bilibili multi-P episode number (1-based)")
    ap.add_argument("--inspect-only", action="store_true", help="Only print metadata/collection info without downloading")
    ap.add_argument("--status", action="store_true", help="Only print the CONTEXT lines (no download)")
    ap.add_argument("--force", action="store_true", help="Download again even if the history has it")
    ap.add_argument("--headed", action="store_true", help="Show browser window (Douyin)")
    a = ap.parse_args()
    a.max_height = a.max_height or config.options().get("maxHeight") or 720

    plat = detect_platform(a.link)
    key, page = link_key(a.link, plat, a.page)
    req = "%s#%s" % (key, page)
    meta = None
    if a.status and plat == "bilibili" and not cached(req):
        try:  # one API call: tells whether the link is part of a collection
            from sources.bilibili import extract_url, inspect_bilibili
            meta = inspect_bilibili(extract_url(a.link))
        except Exception as e:  # noqa: BLE001
            print("WARN collection info unavailable: %s" % e)
    context(a.link, plat, key, page, meta, a.page)
    if a.status:
        return 0

    hit = None if a.force or a.inspect_only else cached(req)
    if hit:
        print("OK %s bytes cached=history" % hit.get("bytes", Path(hit["video"]).stat().st_size), flush=True)
        print(hit["video"], flush=True)
        return 0

    t0 = time.time()
    code, out = run_adapter(a, plat)
    if a.inspect_only:
        return code
    video = next((l.strip() for l in reversed(out.splitlines()) if l.strip().lower().endswith(".mp4") and Path(l.strip()).is_file()), "")
    m = {}
    if video:
        try:
            m = json.loads(Path(video).with_suffix(".json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    c = collection_of(key, m)
    config.record(step="fetch", platform=plat, req=req, key=m.get("id") or m.get("aweme_id") or key,
                  page=m.get("requested_page") or page, title=(m.get("title") or m.get("desc") or "")[:80],
                  video=video, bytes=Path(video).stat().st_size if video else None, secs=round(time.time() - t0),
                  coll=c.get("coll"), eps=c.get("eps"), collTitle=c.get("title"), ok=code == 0 and bool(video),
                  code=code or None)
    return code


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
