# -*- coding: utf-8 -*-
"""Where this plugin keeps things on this machine. Nothing here is hardcoded to one PC.

Each value comes from, in order:
  0. options the user set in Atlas (plugin.json "config"; Atlas writes them to {{PLUGIN_DATA}}/options.json,
     ATLAS_PLUGIN_OPTION_<KEY> overrides) - maxHeight, book, glossary, asrModel
  1. {{PLUGIN_DATA}}/state.json  - this machine's own overrides (never synced), e.g.
       {"tools": {"ffmpeg": "<path>"}, "asr": {"python": "<venv python>", "model": "<name or dir>", "device": "cpu"}}
  2. Atlas's machine profile ~/.xpanel/machine.json (storage root, cache, cuda, tool paths)
  3. probing (PATH)

    python config.py      prints what this machine resolves to (one line per item; MISSING lines say what to do)
    python config.py record step=publish key=BV1xx page=1 note=<note id>
                          appends one line to the task history (history.jsonl)

Stdlib only: it is imported both by the plugin venv and by an external Whisper venv.
"""
import json
import os
import shutil
import sys
from pathlib import Path

PLUGIN_ID = "video-notes"
XPANEL = Path.home() / ".xpanel"
DATA = XPANEL / "plugins" / "data" / PLUGIN_ID          # small state: cookies, state.json
STATE_FILE = DATA / "state.json"
HISTORY = DATA / "history.jsonl"                      # one line per finished or failed step, append only
OPTIONS = DATA / "options.json"                       # written by Atlas from the plugin page; read only here
MANIFEST = Path(__file__).resolve().parent.parent / "plugin.json"


def _read(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8-sig"))
    except OSError:
        return {}
    except ValueError as e:  # a broken override file must not be ignored silently
        print("WARN %s is not valid JSON, ignored (%s)" % (p, e), file=sys.stderr)
        return {}


def profile():
    return _read(os.environ.get("ATLAS_MACHINE") or XPANEL / "machine.json")


def state():
    return _read(STATE_FILE)


def save_state(patch):
    """Merge patch (one level deep) into state.json; written atomically."""
    s = state()
    for k, v in patch.items():
        s[k] = {**s.get(k, {}), **v} if isinstance(v, dict) and isinstance(s.get(k), dict) else v
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, STATE_FILE)


# shortcut: without a machine profile (Atlas older than the profile) big data goes under the home folder,
# which may be on C:; every Atlas since 2026-12-05 writes the profile, so this is only a stopgap.
STORAGE = Path(profile().get("storage") or Path.home() / "data" / "atlas") / PLUGIN_ID
CACHE = Path(os.environ.get("ATLAS_CACHE") or profile().get("cache") or STORAGE.parent / "cache")
os.environ.setdefault("HF_HOME", str(CACHE / "huggingface"))   # Whisper models land in the shared cache
if profile().get("mirrors", {}).get("hf"):
    os.environ.setdefault("HF_ENDPOINT", profile()["mirrors"]["hf"])

VIDEO = STORAGE / "video"      # downloaded videos, one folder per platform; never moved or deleted
WORK = STORAGE / "work"        # one work dir per video or meeting (frames, transcript, doc)
TMP = STORAGE / "tmp"          # bulk scratch (wav); each script cleans its own files
COOKIES = DATA / "cookies.json"

HINT = {
    "ffmpeg": "install it (Windows: winget install Gyan.FFmpeg) or write its path to state.json tools.ffmpeg",
    "ffprobe": "comes with ffmpeg; or write its path to state.json tools.ffprobe",
}


def tool(name):
    """Full path of an external tool, or None."""
    p = state().get("tools", {}).get(name) or profile().get("tools", {}).get(name)
    if p and Path(p).exists():
        return p
    return shutil.which(name)


def need(name):
    """Like tool() but exits with a plain message when it is missing."""
    p = tool(name)
    if not p:
        sys.exit("MISSING %s: %s (%s)" % (name, HINT.get(name, "install it"), STATE_FILE))
    return p


def ffmpeg_dir():
    p = tool("ffmpeg")
    return str(Path(p).parent) if p else ""


def asr():
    """Transcription choice: {python, model, device, compute}. GPU when the machine has CUDA and it has not failed here."""
    a = {**({"model": options().get("asrModel")} if options().get("asrModel") else {}), **state().get("asr", {})}
    cuda = bool(profile().get("cuda")) if profile() else bool(shutil.which("nvidia-smi"))
    device = a.get("device") or ("cuda" if cuda and not a.get("cudaFailed") else "cpu")
    return {
        "python": a.get("python") or "",
        "model": a.get("model") or ("large-v3-turbo" if device == "cuda" else "small"),
        "device": device,
        "compute": "float16" if device == "cuda" else "int8",
    }


def options():
    """User options: plugin.json defaults < options.json (Atlas) < ATLAS_PLUGIN_OPTION_<KEY>."""
    decl = _read(MANIFEST).get("config", {})
    saved = _read(OPTIONS)
    out = {}
    for k, d in decl.items():
        v = os.environ.get("ATLAS_PLUGIN_OPTION_" + k.upper(), saved.get(k, d.get("default", "")))
        if d.get("type") == "number":
            try:
                v = int(v)
            except (TypeError, ValueError):
                v = d.get("default", 0)
        out[k] = v
    return out


def history():
    """All history records, oldest first; a torn last line (crash mid-write) is skipped."""
    out = []
    try:
        lines = HISTORY.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def record(**rec):
    """Append one history line. Paths and ids only: never cookies or note bodies."""
    import time
    rec = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), **{k: v for k, v in rec.items() if v not in (None, "")}}
    DATA.mkdir(parents=True, exist_ok=True)
    with open(HISTORY, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def free_gb(p):
    p = Path(p)
    while not p.exists() and p != p.parent:
        p = p.parent
    try:
        return shutil.disk_usage(p).free / 2**30
    except OSError:
        return -1


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:2] == ["record"]:
        kv = dict(x.split("=", 1) for x in sys.argv[2:] if "=" in x)
        if "page" in kv and kv["page"].isdigit():
            kv["page"] = int(kv["page"])
        kv.setdefault("ok", True)
        print(json.dumps(record(**kv), ensure_ascii=False))
        return
    pr = profile()
    gpu = ", ".join(g.get("name", "") for g in pr.get("gpus", [])) or "none"
    print("CONTEXT machine: profile=%s gpu=%s cuda=%s" % ("ok" if pr else "MISSING (old Atlas?)", gpu, pr.get("cuda")))
    print("CONTEXT storage: %s (%.0f GB free)" % (STORAGE, free_gb(STORAGE)))
    print("CONTEXT cache: %s" % CACHE)
    a = asr()
    print("CONTEXT asr: %s/%s %s python=%s" % (a["device"], a["compute"], a["model"], a["python"] or sys.executable))
    for t in ("ffmpeg", "ffprobe"):
        p = tool(t)
        print("CONTEXT %s: %s" % (t, p) if p else "MISSING %s: %s" % (t, HINT[t]))
    print("CONTEXT state: %s%s" % (STATE_FILE, "" if STATE_FILE.exists() else " (none, defaults)"))
    print("CONTEXT options: " + " ".join("%s=%s" % (k, v if v != "" else "(auto)") for k, v in options().items()))


if __name__ == "__main__":
    main()
