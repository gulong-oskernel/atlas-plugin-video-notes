"""Layer 2 - transcribe the registered segments with local Whisper into one global transcript.

    python transcribe.py <out dir> [<video> ...] [--glossary FILE|TEXT] [--lang zh]

GPU (float16, large-v3-turbo) when the machine profile says CUDA, else CPU (int8, small); state.json asr.*
overrides model / device / python (a machine with its own Whisper venv points asr.python at it and this script
re-executes itself there). If CUDA fails to load it falls back to CPU and records asr.cudaFailed, so the next
run goes straight to CPU. Models download by name into the shared Hugging Face cache (HF_HOME).
New videos given on the command line are registered first (same as ingest.py). Segments already transcribed
are skipped, so it can be re-run as segments arrive. Audio goes to the plugin's tmp dir as a 16 kHz mono wav
and is deleted after.

Each transcribed segment appends a line to the plugin's history.jsonl.
--glossary (default: the plugin option "glossary"): names and terms that occur in the recording (people, products, module names); a file with one
term per line or a literal comma-separated string. It is passed as Whisper's initial prompt and is the
main lever on recognition of proper nouns.
Output: transcript.json [{seg, start, end, text}] (global seconds) and transcript.txt.
"""
import argparse
import json
import os
import subprocess
import sys
import time
import wave

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import FFMPEG, TMP, config, hms, load_manifest, register, save_manifest  # noqa

ASR = config.asr()
if ASR["python"] and os.path.normcase(os.path.abspath(sys.executable)) != os.path.normcase(os.path.abspath(ASR["python"])):
    sys.exit(subprocess.call([ASR["python"], os.path.abspath(__file__)] + sys.argv[1:]))
try:
    import numpy as np
    from faster_whisper import WhisperModel
except ImportError:
    sys.exit("MISSING faster-whisper in %s: run the plugin's scripts/setup.ps1, or point state.json asr.python at a "
             "Python that has it (%s)" % (sys.executable, config.STATE_FILE))

# CUDA libraries from pip wheels (nvidia-cublas-cu12, nvidia-cudnn-cu12) live inside the venv that runs this
NV = os.path.join(sys.prefix, "Lib", "site-packages", "nvidia")
for sub in ("cublas", "cudnn", "cuda_nvrtc"):
    p = os.path.join(NV, sub, "bin")
    if os.path.isdir(p) and hasattr(os, "add_dll_directory"):
        os.environ["PATH"] = p + os.pathsep + os.environ["PATH"]
        os.add_dll_directory(p)


def model_path(name):
    """A local model dir as is; a model name from the HF cache without touching the network (a hub check can hang
    for minutes), downloading only when it is not there yet. Kept apart from loading so a failed download is never
    mistaken for a broken CUDA."""
    if os.path.isdir(name):
        return name
    from faster_whisper.utils import download_model
    try:
        return download_model(name, local_files_only=True)
    except Exception:  # noqa: BLE001 - not cached yet
        print("downloading Whisper model %s into %s" % (name, os.environ.get("HF_HOME")), flush=True)
        return download_model(name)


def load_model():
    """The model per config.asr(); CUDA that fails (old driver, missing libs) falls back to CPU once and for all."""
    a = ASR
    if a["device"] == "cuda":
        path = model_path(a["model"])
        try:
            m = WhisperModel(path, device="cuda", compute_type=a["compute"])
            list(m.transcribe(np.zeros(16000, dtype=np.float32))[0])   # missing cuBLAS/cuDNN only shows up here
            return m, a
        except Exception as e:  # noqa: BLE001 - any CUDA failure means: use the CPU
            why = str(e).splitlines()[0][:200] if str(e) else type(e).__name__
            print("CUDA unusable (%s); falling back to CPU, recorded in %s" % (why, config.STATE_FILE), flush=True)
            config.save_state({"asr": {"cudaFailed": why}})
            a = {**config.asr(), "device": "cpu", "compute": "int8"}
    return WhisperModel(model_path(a["model"]), device="cpu", compute_type=a["compute"]), a


# A simplified-Chinese sentence at the end of the prompt: without it Whisper drifts into traditional characters.
LEAD = "以下是简体中文的会议录音。"


def glossary(arg, lang="zh"):
    lead = LEAD if lang == "zh" else ""
    if not arg:
        return lead or None
    if os.path.isfile(arg):
        terms = [l.strip() for l in open(arg, encoding="utf-8") if l.strip() and not l.startswith("#")]
        # Whisper keeps only the last ~220 tokens of the prompt: keep the glossary short (names and hard terms),
        # and put the lead sentence last so it is never the part that gets cut.
        return "术语：" + "，".join(terms) + "。" + lead
    return arg + lead


def audio(video):
    os.makedirs(TMP, exist_ok=True)
    wav = os.path.join(TMP, "a%d.wav" % os.getpid())
    subprocess.run([FFMPEG, "-v", "error", "-nostdin", "-y", "-i", video, "-vn", "-ac", "1", "-ar", "16000", wav],
                   check=True)
    try:
        with wave.open(wav) as w:
            return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    finally:
        os.remove(wav)


def write_txt(out, m, segs):
    lines = []
    for i, s in enumerate(m["segments"], 1):
        lines.append("## segment %d: %s (starts %s)" % (i, os.path.basename(s["file"]), hms(s["offset"])))
        lines += ["[%s] %s" % (hms(x["start"]), x["text"]) for x in segs if x["seg"] == i]
        lines.append("")
    with open(os.path.join(out, "transcript.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("videos", nargs="*")
    ap.add_argument("--glossary")
    ap.add_argument("--lang", default="zh")
    a = ap.parse_args()
    out = os.path.abspath(a.out)
    m = register(out, a.videos) if a.videos else load_manifest(out)
    todo = [(i, s) for i, s in enumerate(m["segments"], 1) if not s["transcribed"]]
    if not todo:
        print("nothing new to transcribe")
        return
    tj = os.path.join(out, "transcript.json")
    segs = json.load(open(tj, encoding="utf-8")) if os.path.exists(tj) else []
    model, used = load_model()
    print("asr: %s/%s %s" % (used["device"], used["compute"], used["model"]), flush=True)
    prompt = glossary(a.glossary or config.options().get("glossary"), a.lang)
    for i, s in todo:
        t0 = time.time()
        pcm = audio(s["file"])
        res, _ = model.transcribe(pcm, language=a.lang, initial_prompt=prompt, vad_filter=True,
                                  vad_parameters={"min_silence_duration_ms": 500},
                                  condition_on_previous_text=False, beam_size=5)
        segs = [x for x in segs if x["seg"] != i]
        n = 0
        for r in res:
            segs.append({"seg": i, "start": round(s["offset"] + r.start, 2), "end": round(s["offset"] + r.end, 2),
                         "text": r.text.strip()})
            n += 1
        s["transcribed"] = True
        save_manifest(out, m)
        segs.sort(key=lambda x: x["start"])
        with open(tj, "w", encoding="utf-8", newline="\n") as f:
            json.dump(segs, f, ensure_ascii=False, indent=0)
        write_txt(out, m, segs)
        print("segment %d: %.1f min audio, %d lines in %.0f s  (%s)" % (
            i, len(pcm) / 16000 / 60, n, time.time() - t0, os.path.basename(s["file"])), flush=True)
        config.record(step="transcribe", video=os.path.abspath(s["file"]), work=out, device=used["device"],
                      model=used["model"], audio_min=round(len(pcm) / 16000 / 60, 1), secs=round(time.time() - t0), ok=True)
    print("transcript -> %s" % os.path.join(out, "transcript.txt"))


if __name__ == "__main__":
    main()
