"""Layer 4 (xpanel) - put a finished Markdown document with its screenshots into xpanel as a note.

    python publish_xpanel.py <doc.md> --id <note id> --parent <chapter id> [--title T] [--tags a,b] [--dry-run]
                             [--src <video key> [--page N]] [--url http://127.0.0.1:28765]

Each 【图：img/x.jpg】 paragraph: the image is uploaded as an xpanel attachment (POST /api/asset) and the
paragraph becomes ![](asset:<stored name>). The first "# " line is the title unless --title is given.
--id makes it idempotent: running again updates the same note (images are uploaded again).
--parent: the chapter (or section) id of the book the note belongs in - find it with the xpanel MCP
(xpanel_book_place, then xpanel_books / xpanel_book_toc); a note without one is refused by xpanel.
--src: the video's key (BV id, Douyin id, YouTube id; fetch.py prints it as CONTEXT history) - tags the note
src:<key>, so fetch.py on any machine sees the video was already written up, and records the publish step
in the plugin's history (collection progress).
Talks to the xpanel on this machine (no token needed locally); notes sync to the other machines by itself.
"""
import argparse
import base64
import json
import os
import re
import sys
import urllib.request

# the plugin's scripts/config.py (history); not via common.py, which insists on ffmpeg
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "scripts"))
import config  # noqa: E402

PH = re.compile(r"^[ \t]*【图：(.+?)】[ \t]*$", re.M)


def post(url, data):
    req = urllib.request.Request(url, data=json.dumps(data, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json", "X-Actor": "media-pipeline"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("md")
    ap.add_argument("--id", required=True)
    ap.add_argument("--parent", required=True)
    ap.add_argument("--title")
    ap.add_argument("--tags", default="")
    ap.add_argument("--src", default="")
    ap.add_argument("--page", type=int, default=0)
    ap.add_argument("--url", default=os.environ.get("ATLAS_URL") or "http://127.0.0.1:28765")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    md = os.path.abspath(a.md)
    base = os.path.dirname(md)
    text = open(md, encoding="utf-8").read()
    m = re.match(r"^# (.+)\n", text)
    title = a.title or (m.group(1).strip() if m else os.path.basename(base))
    if m:
        text = text[m.end():].lstrip("\n")
    imgs = PH.findall(text)
    missing = [p for p in imgs if not os.path.isfile(os.path.join(base, p))]
    print("%d image(s), %d missing%s" % (len(imgs), len(missing), (": " + ", ".join(missing)) if missing else ""))
    if missing:
        sys.exit(1)
    if a.dry_run:
        print("dry run: would write note %s '%s' under %s" % (a.id, title, a.parent))
        return
    prefix = re.sub(r"[^A-Za-z0-9-]", "", os.path.basename(base))[:40] or "media"

    def up(mo):
        rel = mo.group(1)
        data = base64.b64encode(open(os.path.join(base, rel), "rb").read()).decode()
        name = post(a.url + "/api/asset", {"name": "%s-%s" % (prefix, os.path.basename(rel)), "data": data})["name"]
        print("asset", name)
        return "![](asset:%s)" % name

    body = PH.sub(up, text)
    item = {"id": a.id, "type": "note", "title": title, "body": body, "parentId": a.parent,
            "tags": [t for t in a.tags.split(",") if t] + (["src:" + a.src] if a.src else [])}
    res = post(a.url + "/api/v1/items", [item])
    print(json.dumps(res, ensure_ascii=False)[:600])
    if a.src:
        config.record(step="publish", key=a.src, page=a.page, note=a.id, ok=True)


if __name__ == "__main__":
    main()
