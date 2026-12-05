# -*- coding: utf-8 -*-
"""Self-check for the task history in fetch.py / config.py (stdlib only, no network):

    python tests/test_history.py
"""
import http.server
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

HOME = tempfile.mkdtemp(prefix="vn-test-")
os.environ["USERPROFILE"] = os.environ["HOME"] = HOME      # config.py reads ~/.xpanel at import
os.environ.pop("ATLAS_MACHINE", None)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import config  # noqa: E402
import fetch  # noqa: E402

assert str(config.DATA).startswith(HOME), config.DATA

# link -> (key, page) without network
assert fetch.link_key("https://www.bilibili.com/video/BV1Bk4y1s72d/?p=2", "bilibili", 0) == ("BV1Bk4y1s72d", 2)
assert fetch.link_key("看这个 https://b23.tv/abc", "bilibili", 3) == ("https://b23.tv/abc", 3)
assert fetch.link_key("https://www.douyin.com/video/7711296877869747482", "douyin", 0) == ("7711296877869747482", 0)
assert fetch.link_key("https://youtu.be/dQw4w9WgXcQ", "generic", 0) == ("dQw4w9WgXcQ", 0)

# a fetched file is found again by request or by key+page; a deleted file is not
video = Path(HOME) / "a.mp4"
video.write_bytes(b"x")
config.record(step="fetch", req="https://b23.tv/abc#0", key="BVx", page=1, video=str(video), coll="9", eps=3, ok=True)
assert fetch.cached("https://b23.tv/abc#0")["key"] == "BVx"
assert fetch.cached("BVx#1")
assert not fetch.cached("BVx#2")
config.record(step="transcribe", video=str(video), ok=True)
config.record(step="publish", key="BVx", page=1, note="note-1", ok=True)
config.record(step="fetch", req="BVy#0", key="BVy", page=2, video=str(video) + ".2", coll="9", eps=3, ok=False)
assert fetch.progress("9") == {1: {"step": "publish", "note": "note-1"}}, fetch.progress("9")
video.unlink()
assert not fetch.cached("BVx#1")

# a torn last line (crash mid-write) does not break reading
with open(config.HISTORY, "a", encoding="utf-8") as f:
    f.write('{"step": "fet')
assert len(config.history()) == 4

# options: plugin.json defaults, overridden by options.json, then by the environment
assert config.options()["maxHeight"] == 720
config.OPTIONS.write_text(json.dumps({"maxHeight": "480", "book": "book-x"}), encoding="utf-8")
assert config.options()["maxHeight"] == 480 and config.options()["book"] == "book-x"
os.environ["ATLAS_PLUGIN_OPTION_MAXHEIGHT"] = "1080"
assert config.options()["maxHeight"] == 1080


# notes on other machines: a fake xpanel answering the tag query; nothing listening -> []
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        ok = "tag=src%3ABVx" in self.path
        body = json.dumps({"items": [{"id": "note-1"}] if ok else []}).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


srv = http.server.HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
fetch.XPANEL_URL = "http://127.0.0.1:%d" % srv.server_port
assert fetch.notes_elsewhere("BVx") == ["note-1"]
srv.shutdown()
srv.server_close()
assert fetch.notes_elsewhere("BVx") == []
__import__("shutil").rmtree(HOME, ignore_errors=True)
print("ok")
