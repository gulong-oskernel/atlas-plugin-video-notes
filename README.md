# atlas-plugin-video-notes

An independent, open-source plugin for **Atlas** (xpanel) and compatible skill-based agents that provides a unified multi-source video download, local Whisper transcription (GPU when the machine has CUDA, CPU otherwise), key-frame screenshot extraction, and structured note publishing pipeline.

## Supported Sources
- **Douyin (`douyin.com` / `iesdouyin.com`)**: Playwright + system Chrome (`channel="chrome"`), automatic high-DPI QR code capture via `.outbox/` when login cookies expire, cookie persistence under `~/.xpanel/plugins/data/video-notes/cookies.json`.
- **Bilibili (`bilibili.com` / `b23.tv` / `BV...`)**: Powered by `yt-dlp` + `ffmpeg`. Supports **collection / multi-P inspection** (`--inspect-only`), defaults to single-P download (`--no-playlist`) with 720p cap (`--max-height 720`) so long technical lectures don't blow up disk space or time, and saves the full episode directory in the sibling `.json` metadata.
- **Generic / YouTube**: `yt-dlp` fallback adapter for YouTube and other yt-dlp-supported sites.

## Features
- **Zero core coupling**: Discovered dynamically via `~/.xpanel/plugins/installed/video-notes/plugin.json`.
- **Pluggable source adapters**: Unified `scripts/fetch.py` routes URLs to `dl_douyin.py`, `scripts/sources/bilibili.py`, or `scripts/sources/generic.py`.
- **Long-video & collection friendly**:
  - Multi-P / collection inspection without downloading every episode.
  - 720p default cap for clear slide/code readability at smaller file size.
  - Scene-change-only frame extraction recommended for videos > 20 min.
  - Domain glossary support for local Whisper transcription.
- **Reusable Skill**: Bundles `skills/media-pipeline` for both unattended Atlas background tasks and interactive local sessions.

## Installation
```powershell
git clone https://github.com/gulong-oskernel/atlas-plugin-video-notes "$env:USERPROFILE\.xpanel\plugins\installed\video-notes"
powershell -ExecutionPolicy Bypass -File "$env:USERPROFILE\.xpanel\plugins\installed\video-notes\scripts\setup.ps1"
```

## Where things go on each machine
Nothing is tied to one PC. `scripts/config.py` resolves every path, in this order:
1. `~/.xpanel/plugins/data/video-notes/state.json` - this machine's overrides, never synced
   (`tools.ffmpeg`, `asr.python` for an existing Whisper venv, `asr.model`, `asr.device`);
2. the Atlas machine profile `~/.xpanel/machine.json` - storage root, shared cache, CUDA, tool paths;
3. `PATH`.

Videos go to `<storage>/video-notes/video/<platform>`, work dirs to `<storage>/video-notes/work`, Whisper models
to the shared Hugging Face cache `<cache>/huggingface`. Transcription uses `large-v3-turbo` on CUDA and `small`
(int8) on CPU; a CUDA load failure falls back to CPU and is remembered. Run `python scripts/config.py` to see
what this machine resolves to.

## Usage
```powershell
# Inspect a Bilibili video / collection (multi-P or ugc_season) without downloading
& "$env:USERPROFILE\.xpanel\plugins\installed\video-notes\scripts\fetch.ps1" "https://www.bilibili.com/video/BV..." --inspect-only

# Download a Bilibili video (current single episode, max 720p) into <storage>/video-notes/video/bilibili; --out overrides
& "$env:USERPROFILE\.xpanel\plugins\installed\video-notes\scripts\fetch.ps1" "https://www.bilibili.com/video/BV..."

# Download a specific episode from a multi-P or ugc_season collection (e.g. episode 2)
& "$env:USERPROFILE\.xpanel\plugins\installed\video-notes\scripts\fetch.ps1" "https://www.bilibili.com/video/BV..." --page 2

# Download a Douyin video (auto-captures QR to outbox if login expired)
& "$env:USERPROFILE\.xpanel\plugins\installed\video-notes\scripts\fetch.ps1" "https://v.douyin.com/..." --outbox ".\.outbox"
```
