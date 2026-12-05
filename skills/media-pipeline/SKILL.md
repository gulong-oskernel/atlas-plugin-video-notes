---
name: media-pipeline
description: Turn a Douyin or online video into an illustrated Markdown/HTML article and xpanel note in layers - (0) download via Playwright with automatic QR login, (1) ingest key frames + contact sheets, (2) transcribe with local Whisper (GPU if the machine has CUDA, else CPU), (3) rewrite into an illustrated article with grabbed key frames, (4) render local HTML and publish to xpanel.
---

# Media Pipeline (Video to Illustrated Note)

Run all scripts with the plugin venv (`<plugin>\.venv\Scripts\python.exe`, written `PY` below); `transcribe.py` switches to another Whisper venv by itself when this machine's state.json says so. Never move, rename, or delete downloaded source videos.

Where things are on this machine (storage, ffmpeg, GPU or CPU): `PY <plugin>/scripts/config.py`. Paths come from the Atlas machine profile, never from this file.

Store durable work directories under the plugin storage (`<storage>\work\<YYYY-MM-DD>-<short-name>\`), not in temp folders.

## Layers

| Layer | Command | Output |
|---|---|---|
| 0 download | `PY <plugin>/scripts/fetch.py "<url>" [--outbox <dir>]` | `<storage>\video\<platform>\...\<title>.mp4` + `.json` (auto-captures login QR to `<outbox>/qr.png` if cookies expired; exit 5 = captcha blocked) |
| 1 ingest | `PY scripts/ingest.py <work> <video> [--every 15]` | `frames/fNNNN.jpg`, `frames.json`, `sheets/sheet_NN.jpg` (4x3 numbered thumbnails) |
| 2 transcribe | `PY scripts/transcribe.py <work> [--glossary <file or "a,b,c">]` | `transcript.txt` (`[HH:MM:SS] text`), `transcript.json` |
| 3 write & grab | `PY scripts/grab.py <work> 75=diagram 1:58=summary --sheet` | `<work>/doc.md` with `【图：img/x.jpg】` placeholders, images in `<work>/img/` |
| 3b local page | `PY scripts/render.py <work>/doc.md` | `<work>/doc.html` for standalone reading |
| 4 publish | `PY scripts/publish_xpanel.py <work>/doc.md --id <note-id> --parent <chapter-id> --title "<title>" --tags "抖音,文章"` | xpanel note with uploaded image attachments |

## Practical Tips
- Use `--every 15` for talking-head or animated explainers where hard scene cuts are rare; then use `grab.py` to capture the crispest frame of each key slide.
- Transcript timestamps often lead the visual slide by 1–2 seconds; inspect contact sheets (`sheets/`) to pick clean frames.
- Keep `--glossary` concise (~40–50 proper nouns) so Whisper keeps the simplified-Chinese prompt intact.
- Ignore Whisper silence hallucinations (e.g., generic "subscribe/thanks" lines) and drop in-video promotional filler when rewriting into a structured article.
- On Windows, run commands with Chinese titles/tags from PowerShell (not Git Bash) to avoid argument encoding issues.
