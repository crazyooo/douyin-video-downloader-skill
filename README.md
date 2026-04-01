# Douyin Video Downloader Skill

A Codex-compatible skill for downloading Douyin videos and extracting transcripts.

- Source links supported: `douyin.com/video/...` and `v.douyin.com/...`
- Video download via Playwright + Chrome
- Optional subtitle extraction via `mlx-whisper` (Apple Silicon macOS)
- Transcript output supports `md`, `srt`, `vtt`, `txt`, `json`

## Quick Start

```bash
python3 scripts/download_douyin_video.py "<douyin-url>"
```

With transcript extraction:

```bash
python3 scripts/download_douyin_video.py "<douyin-url>" --extract-subtitles
```

## Default Output Location

You can customize the root output directory with:

```bash
export DOUYIN_DOWNLOADER_ROOT="/path/to/douyin-video-downloader"
```

If not set, default is:

- `~/Downloads/douyin-video-downloader/videos`
- `~/Downloads/douyin-video-downloader/transcripts`

## Files

- `SKILL.md`: Skill instructions
- `scripts/download_douyin_video.py`: Main downloader
- `scripts/extract_douyin_subtitles.py`: Local transcription tool
- `agents/openai.yaml`: Agent metadata
