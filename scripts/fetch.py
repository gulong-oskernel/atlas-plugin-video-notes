# -*- coding: utf-8 -*-
"""Unified video fetcher for atlas-plugin-video-notes.

Routes by URL domain to the appropriate source adapter:
- douyin.com / iesdouyin.com -> sources/douyin.py (Playwright + Chrome + --outbox QR login)
- bilibili.com / b23.tv      -> sources/bilibili.py (yt-dlp, single-P default + collection metadata)
- other URLs                 -> sources/generic.py (yt-dlp fallback)

Uniform output contract on exit code 0:
  OK <bytes> ...
  <absolute path to downloaded .mp4>  (with sibling .json metadata)
"""
import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import config  # noqa: E402


def detect_platform(text: str) -> str:
    low = text.lower()
    if "douyin.com" in low or "iesdouyin.com" in low:
        return "douyin"
    if "bilibili.com" in low or "b23.tv" in low or re.search(r"\bBV[0-9A-Za-z]{10}\b", text):
        return "bilibili"
    return "generic"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("link", help="Video share text or URL (Douyin / Bilibili / YouTube / etc.)")
    ap.add_argument("--out", default="", help="Output root directory")
    ap.add_argument("--cookies", default="", help="Cookie file path (json for Douyin, Netscape txt for Bilibili)")
    ap.add_argument("--outbox", default="", help="Outbox dir for QR login screenshot when needed")
    ap.add_argument("--max-height", type=int, default=720, help="Max video height for Bilibili/generic (default 720)")
    ap.add_argument("--page", type=int, default=0, help="Bilibili multi-P episode number (1-based)")
    ap.add_argument("--inspect-only", action="store_true", help="Only print metadata/collection info without downloading")
    ap.add_argument("--headed", action="store_true", help="Show browser window (Douyin)")
    a = ap.parse_args()

    plat = detect_platform(a.link)
    if plat == "douyin":
        dl = HERE / "dl_douyin.py"
        cmd = [sys.executable, "-u", str(dl), a.link]
        if a.out:
            cmd += ["--out", a.out]
        if a.cookies:
            cmd += ["--cookies", a.cookies]
        if a.outbox:
            cmd += ["--outbox", a.outbox]
        if a.headed:
            cmd += ["--headed"]
        return subprocess.call(cmd)

    if plat == "bilibili":
        from sources.bilibili import download_bilibili
        return download_bilibili(
            a.link,
            out_root=a.out or str(config.VIDEO / "bilibili"),
            cookies_file=a.cookies,
            max_height=a.max_height,
            page=a.page,
            inspect_only=a.inspect_only,
        )

    from sources.generic import download_generic
    return download_generic(
        a.link,
        out_root=a.out or str(config.VIDEO / "other"),
        max_height=a.max_height,
        inspect_only=a.inspect_only,
    )


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
