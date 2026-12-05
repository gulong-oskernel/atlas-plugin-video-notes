# -*- coding: utf-8 -*-
"""Download one Douyin video via Playwright (system Chrome preferred) with automatic
QR-code capture to an outbox directory when login cookies are missing or expired.

Exit codes:
  0  Success (last stdout line is the saved mp4 path)
  2  Detail JSON not received (generic timeout)
  3  No video URL in detail (e.g., image post)
  4  Video stream download failed
  5  Blocked by captcha / anti-bot verification (never bypassed)
  6  Login QR code sent to outbox, but timed out waiting for user scan
"""
import argparse
import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path

import httpx
from playwright.async_api import async_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"
)

CAPTCHA_HINTS = (
    "验证码",
    "滑块",
    "安全验证",
    "请完成验证",
    "verifycenter",
    "baxia",
    "secsdk",
)

LOGIN_COOKIE_KEYS = ("sessionid", "sessionid_ss", "passport_auth_status", "sid_tt")


def resolve_id(arg: str) -> str:
    if arg.isdigit():
        return arg
    m = re.search(r"https?://\S+", arg)
    url = m.group(0) if m else arg
    with httpx.Client(follow_redirects=True, timeout=20, headers={"User-Agent": UA}) as c:
        final = str(c.get(url).url)
    m = re.search(r"/(?:video|note)/(\d+)", final) or re.search(r"modal_id=(\d+)", final)
    if not m:
        raise SystemExit(f"cannot find aweme id in {final.split('?')[0]}")
    return m.group(1)


def safe(name: str, n: int = 60) -> str:
    name = re.sub(r'[\\/:*?"<>|\r\n\t#]+', " ", name).strip()
    return re.sub(r"\s+", " ", name)[:n].strip(" .") or "untitled"


def pick_url(video: dict):
    best = None
    for br in video.get("bit_rate") or []:
        urls = (br.get("play_addr") or {}).get("url_list") or []
        if urls and (best is None or br.get("bit_rate", 0) > best[0]):
            best = (br.get("bit_rate", 0), urls, br.get("gear_name"))
    if best:
        return best[1], best[2]
    return (video.get("play_addr") or {}).get("url_list") or [], "play_addr"


def load_cookies(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_cookies(path: Path, cookie_list: list) -> dict:
    merged = {}
    for c in cookie_list:
        dom = c.get("domain", "")
        if "douyin.com" in dom and c.get("name") and c.get("value"):
            merged[c["name"]] = c["value"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    return merged


async def detect_captcha(page) -> bool:
    try:
        title = (await page.title()) or ""
        if any(h in title.lower() for h in ("验证", "captcha", "verify")):
            return True
        has_iframe = await page.locator("iframe[src*='verify'], iframe[src*='captcha'], #captcha_container").count()
        if has_iframe > 0:
            return True
        body_text = await page.evaluate("() => (document.body && document.body.innerText || '').slice(0, 1200)")
        low = body_text.lower()
        # Only flag captcha when it's not merely a standard login modal
        if any(h in low for h in ("向右滑动", "完成拼图", "安全验证", "请点击图中")):
            return True
    except Exception:
        pass
    return False


async def capture_login_qr(page, outbox: Path) -> bool:
    """Try to reveal and capture a crisp login QR code screenshot into outbox/qr.png."""
    outbox.mkdir(parents=True, exist_ok=True)
    qr_path = outbox / "qr.png"
    txt_path = outbox / "qr.txt"

    # Try clicking login button if login modal isn't open yet
    qr_selectors = [
        "img[aria-label*='二维码']",
        "img[alt*='二维码']",
        "[class*='qrcode'] img",
        "[class*='qrcode'] canvas",
        "[id*='login'] img[src^='data:image']",
        "[class*='login'] img[src^='data:image']",
        "img[src*='qrcode']",
    ]

    async def find_qr():
        for sel in qr_selectors:
            loc = page.locator(sel).first
            try:
                if await loc.is_visible(timeout=500):
                    box = await loc.bounding_box()
                    if not box or box["width"] < 80 or box["height"] < 80:
                        continue
                    # For <img>, make sure the QR bitmap is actually loaded (not a blank placeholder)
                    tag = await loc.evaluate("el => el.tagName.toLowerCase()")
                    if tag == "img":
                        ready = await loc.evaluate(
                            "el => Boolean(el.complete && el.naturalWidth >= 100 && (el.src || '').length > 40)"
                        )
                        if not ready:
                            continue
                    return loc, box
            except Exception:
                continue
        return None, None

    async def wait_qr(timeout_s=12):
        end = time.time() + timeout_s
        while time.time() < end:
            l, b = await find_qr()
            if l and b:
                return l, b
            await page.wait_for_timeout(600)
        return None, None

    loc, box = await wait_qr(5)
    if not loc:
        # Click login button to open the QR modal
        for btn_sel in ("button:has-text('登录')", "[class*='login']:has-text('登录')", "text=扫码登录"):
            try:
                b = page.locator(btn_sel).first
                if await b.is_visible(timeout=1000):
                    await b.click(timeout=3000)
                    break
            except Exception:
                continue
        loc, box = await wait_qr(12)

    if loc and box:
        # Pad slightly around the QR code so the scanner has a clean white border
        pad = 24
        clip = {
            "x": max(0, box["x"] - pad),
            "y": max(0, box["y"] - pad),
            "width": box["width"] + pad * 2,
            "height": box["height"] + pad * 2,
        }
        await page.screenshot(path=str(qr_path), clip=clip)
    else:
        # Fallback: capture the login modal or center region
        modal_captured = False
        for m_sel in ("[class*='login-modal']", "[id*='login']", "[role='dialog']"):
            try:
                m = page.locator(m_sel).first
                if await m.is_visible(timeout=800):
                    await m.screenshot(path=str(qr_path))
                    modal_captured = True
                    break
            except Exception:
                continue
        if not modal_captured:
            await page.screenshot(path=str(qr_path), clip={"x": 320, "y": 100, "width": 640, "height": 600})

    txt_path.write_text(
        "抖音登录已过期，请用抖音 App 扫码登录；扫完后后台会自动保存 Cookie 并继续下载。",
        encoding="utf-8",
    )
    print(f"QR_SENT {qr_path}", flush=True)
    return True


async def launch_browser(p, headed: bool, channel: str):
    args = ["--disable-blink-features=AutomationControlled"]
    if channel and channel != "chromium":
        try:
            return await p.chromium.launch(headless=not headed, channel=channel, args=args)
        except Exception as e:
            print(f"warn: channel={channel} unavailable ({e}), falling back to bundled chromium", flush=True)
    return await p.chromium.launch(headless=not headed, args=args)


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("link", help="Douyin share link, video URL, or aweme_id")
    ap.add_argument("--headed", action="store_true", help="Show browser window")
    ap.add_argument("--channel", default="chrome", help="Playwright channel: chrome, msedge, or chromium")
    ap.add_argument("--out", default=str(config.VIDEO / "douyin"))
    ap.add_argument("--cookies", default=str(config.COOKIES))
    ap.add_argument("--outbox", default="", help="Outbox dir for qr.png + qr.txt when login expired")
    ap.add_argument("--wait", type=int, default=25, help="Seconds to wait for aweme/detail")
    ap.add_argument("--login-wait", type=int, default=180, help="Seconds to wait for user QR scan")
    a = ap.parse_args()

    aweme_id = resolve_id(a.link)
    cookie_path = Path(a.cookies)
    cookies = load_cookies(cookie_path)
    initial_auth = {k: cookies.get(k) for k in LOGIN_COOKIE_KEYS if cookies.get(k)}
    found = {}

    async with async_playwright() as p:
        browser = await launch_browser(p, a.headed, a.channel)
        try:
            ctx = await browser.new_context(
                user_agent=UA,
                viewport={"width": 1280, "height": 800},
                device_scale_factor=2,
            )
            if cookies:
                await ctx.add_cookies(
                    [
                        {"name": k, "value": str(v), "domain": ".douyin.com", "path": "/"}
                        for k, v in cookies.items()
                        if v
                    ]
                )
            page = await ctx.new_page()

            async def on_response(resp):
                if "/aweme/v1/web/aweme/detail/" in resp.url and "detail" not in found:
                    try:
                        d = (await resp.json()).get("aweme_detail")
                        if d and str(d.get("aweme_id")) == aweme_id:
                            found["detail"] = d
                    except Exception:
                        pass

            page.on("response", on_response)
            video_url = f"https://www.douyin.com/video/{aweme_id}"
            await page.goto(video_url, wait_until="domcontentloaded", timeout=60000)

            deadline = time.time() + a.wait
            while "detail" not in found and time.time() < deadline:
                await page.wait_for_timeout(500)

            if "detail" not in found:
                if await detect_captcha(page):
                    print("BLOCKED: captcha/verification required; please run with --headed manually", flush=True)
                    return 5

                if a.outbox:
                    await capture_login_qr(page, Path(a.outbox))
                    login_deadline = time.time() + a.login_wait
                    logged_in = False
                    while time.time() < login_deadline:
                        if "detail" in found:
                            logged_in = True
                            break
                        cur = await ctx.cookies("https://www.douyin.com")
                        cur_map = {c["name"]: c["value"] for c in cur if c.get("value")}
                        cur_auth = {k: cur_map.get(k) for k in LOGIN_COOKIE_KEYS if cur_map.get(k)}
                        if cur_auth and cur_auth != initial_auth:
                            logged_in = True
                            break
                        await page.wait_for_timeout(1500)

                    if not logged_in:
                        print("BLOCKED: timed out waiting for Douyin QR login", flush=True)
                        return 6

                    cur = await ctx.cookies("https://www.douyin.com")
                    save_cookies(cookie_path, cur)
                    print(f"LOGIN_OK cookies saved -> {cookie_path}", flush=True)

                    if "detail" not in found:
                        await page.goto(video_url, wait_until="domcontentloaded", timeout=60000)
                        d2 = time.time() + a.wait
                        while "detail" not in found and time.time() < d2:
                            await page.wait_for_timeout(500)

            if "detail" not in found:
                if await detect_captcha(page):
                    print("BLOCKED: captcha/verification required; please run with --headed manually", flush=True)
                    return 5
                print("FAIL: page did not return aweme detail; title:", await page.title(), flush=True)
                return 2

            # Refresh cookies on every successful fetch to keep session warm
            try:
                cur = await ctx.cookies("https://www.douyin.com")
                if cur:
                    save_cookies(cookie_path, cur)
            except Exception:
                pass

            d = found["detail"]
            urls, gear = pick_url(d.get("video") or {})
            if not urls:
                print("FAIL: no video url in detail (image post?)", flush=True)
                return 3

            author = safe((d.get("author") or {}).get("nickname") or "unknown", 40)
            date = time.strftime("%Y-%m-%d", time.localtime(d.get("create_time") or time.time()))
            out_dir = Path(a.out) / author
            out_dir.mkdir(parents=True, exist_ok=True)
            out = out_dir / f"{date}_{safe(d.get('desc') or '')}_{aweme_id}.mp4"

            body = None
            for idx, u in enumerate(urls, 1):
                try:
                    print(f"downloading mirror {idx}/{len(urls)}...", flush=True)
                    r = await ctx.request.get(u, headers={"Referer": "https://www.douyin.com/"}, timeout=30000)
                    if r.ok:
                        body = await r.body()
                        if len(body) > 100_000:
                            break
                except Exception as e:
                    print(f"warn: mirror {idx} failed ({e})", flush=True)
            if not body or len(body) <= 100_000:
                print("FAIL: video url did not return a file", flush=True)
                return 4

            out.write_bytes(body)
            out.with_suffix(".json").write_text(
                json.dumps(
                    {
                        "aweme_id": aweme_id,
                        "desc": d.get("desc"),
                        "author": (d.get("author") or {}).get("nickname"),
                        "create_time": d.get("create_time"),
                        "duration_ms": (d.get("video") or {}).get("duration"),
                        "gear": gear,
                        "statistics": d.get("statistics"),
                    },
                    ensure_ascii=False,
                    indent=1,
                ),
                encoding="utf-8",
            )
            print(f"OK {len(body)} bytes gear={gear}", flush=True)
            print(out, flush=True)
            return 0
        finally:
            await browser.close()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(asyncio.run(main()))
