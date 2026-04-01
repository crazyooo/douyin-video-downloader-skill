---
name: douyin-video-downloader
description: Download Douyin videos to local disk from `douyin.com/video/...` links or `v.douyin.com/...` short links, and optionally extract subtitles from downloaded videos. Use when Codex needs to save a Douyin video locally, extract a source clip for review, keep a reusable offline copy, or generate local `.md/.srt/.vtt/.txt/.json` subtitles from that video.
---

# Douyin Video Downloader

Download a Douyin video to local disk by opening the page in Chrome through Playwright, extracting the `aweme/detail` payload, and downloading the chosen media URL. On Apple Silicon macOS, the skill can also transcribe the downloaded file into subtitles with `mlx-whisper`.

## Use This Skill

- Accept a Douyin page URL or short link.
- Default to saving videos into `~/Downloads/douyin-video-downloader/videos/` unless the user asks for another directory.
- Default to saving subtitles/transcripts into `~/Downloads/douyin-video-downloader/transcripts/`.
- Set environment variable `DOUYIN_DOWNLOADER_ROOT` to override the default root directory.
- Prefer the bundled script instead of re-deriving the anti-bot flow by hand.
- Prefer `h264` output because it is broadly compatible and avoids the watermark path.
- Use the watermark path only when the user explicitly asks for the watermarked file.
- Use subtitle extraction when the user asks for transcript, captions, or markdown output from the downloaded file.
- Use `--title-subdir` when the user wants one folder per video title.

## Workflow

1. Run the script:

```bash
python3 scripts/download_douyin_video.py "<douyin-url>"
```

2. If the user wants another video directory:

```bash
python3 scripts/download_douyin_video.py "<douyin-url>" --output-dir "/target/path"
```

3. If the user wants a specific filename:

```bash
python3 scripts/download_douyin_video.py "<douyin-url>" --filename "demo.mp4"
```

4. If the user explicitly wants the watermarked version:

```bash
python3 scripts/download_douyin_video.py "<douyin-url>" --quality watermark
```

5. If the user wants subtitles in the same run:

```bash
python3 scripts/download_douyin_video.py "<douyin-url>" --extract-subtitles
```

6. If the user already has the local video and only wants subtitles:

```bash
python3 scripts/extract_douyin_subtitles.py "/path/to/video.mp4"
```

7. If the user wants all outputs grouped under a title-based subdirectory:

```bash
python3 scripts/download_douyin_video.py "<douyin-url>" --title-subdir --save-metadata --extract-subtitles
```

## What The Script Does

- Ensure a local Playwright runtime exists under the user cache directory.
- Launch Chrome headlessly and open the Douyin page so the site can generate fresh anti-bot state.
- Capture the `aweme/v1/web/aweme/detail/` response.
- Extract the best matching media URL from the payload.
- Download the file to disk with a stable filename.
- If requested, extract audio and run `mlx-whisper` to produce local subtitles.

## Output Rules

- Default video output directory: `~/Downloads/douyin-video-downloader/videos`
- Default subtitle/transcript output directory: `~/Downloads/douyin-video-downloader/transcripts`
- Default filename: `{video description} [{aweme_id}].mp4`
- With `--title-subdir`, create `~/Downloads/douyin-video-downloader/videos/{video description} [{aweme_id}]/`
- If the target filename already exists, append ` (1)`, ` (2)`, and so on.
- Use `--save-metadata` if you want a sidecar JSON file for later analysis.
- Subtitle output defaults to the same basename with `.md`.

## Requirements

- `python3`
- `node`
- `npm`
- `Google Chrome`
- Network access
- `ffmpeg`

The first run installs `playwright` into the cache directory. Subtitle extraction also installs `mlx-whisper` into a separate cache-backed virtual environment on first use.

## Failure Handling

- If the page does not expose `aweme/detail`, report that the video may be private, region-limited, or blocked by a new Douyin anti-bot change.
- If Chrome is missing, tell the user to install Chrome or adjust the script.
- If the user gives a non-video Douyin URL, stop and report that this skill currently targets video pages only.
- If subtitle extraction runs on a non-Apple-Silicon machine, stop and report that the transcription path currently targets Apple Silicon macOS.

## Notes

- This skill supports local subtitle extraction, but it does not summarize or analyze the content by itself.
- The script handles both `douyin.com/video/...` and `v.douyin.com/...` links as long as the browser can reach the final video page.
