#!/usr/bin/env python3
"""Download a Douyin video to local disk."""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import urllib.error
import urllib.request
from pathlib import Path


PLAYWRIGHT_VERSION = "1.58.2"
DEFAULT_WAIT_MS = 12000
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/136.0.0.0 Safari/537.36"
)
DEFAULT_ROOT_DIR = Path(
    os.environ.get(
        "DOUYIN_DOWNLOADER_ROOT",
        str(Path.home() / "Downloads" / "douyin-video-downloader"),
    )
)
DEFAULT_VIDEO_OUTPUT_DIR = DEFAULT_ROOT_DIR / "videos"
DEFAULT_SUBTITLE_OUTPUT_DIR = DEFAULT_ROOT_DIR / "transcripts"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Open a Douyin video page in Chrome via Playwright, capture the detail "
            "payload, and download the chosen media file."
        )
    )
    parser.add_argument("url", help="Douyin video URL or short link")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_VIDEO_OUTPUT_DIR,
        help=(
            "Directory for the downloaded video file. "
            "Defaults to ~/Downloads/douyin-video-downloader/videos."
        ),
    )
    parser.add_argument(
        "--filename",
        help="Optional output filename. Defaults to the video description plus aweme_id.",
    )
    parser.add_argument(
        "--title-subdir",
        action="store_true",
        help="Create a subdirectory from the video title under the output directory.",
    )
    parser.add_argument(
        "--quality",
        choices=["h264", "h265", "watermark"],
        default="h264",
        help="Preferred media source. Defaults to h264.",
    )
    parser.add_argument(
        "--wait-ms",
        type=int,
        default=DEFAULT_WAIT_MS,
        help="How long to wait after page load before reading the detail payload.",
    )
    parser.add_argument(
        "--runtime-dir",
        type=Path,
        default=default_runtime_dir(),
        help="Cache directory for the Playwright runtime.",
    )
    parser.add_argument(
        "--save-metadata",
        action="store_true",
        help="Write the captured aweme payload next to the downloaded mp4.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite the target file if it already exists.",
    )
    parser.add_argument(
        "--extract-subtitles",
        action="store_true",
        help="Generate subtitles after the video is downloaded.",
    )
    parser.add_argument(
        "--subtitle-format",
        choices=["md", "srt", "vtt", "txt", "json"],
        default="md",
        help="Subtitle output format when --extract-subtitles is enabled.",
    )
    parser.add_argument(
        "--subtitle-language",
        default="auto",
        help="Subtitle language code such as zh, en, ja. Defaults to auto.",
    )
    parser.add_argument(
        "--subtitle-model",
        default="mlx-community/whisper-small",
        help="Subtitle model passed to the subtitle extractor.",
    )
    parser.add_argument(
        "--subtitle-word-timestamps",
        action="store_true",
        help="Request word-level timestamps for subtitle extraction when supported.",
    )
    return parser.parse_args()


def default_runtime_dir() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "codex" / "douyin-video-downloader"
    return Path.home() / ".cache" / "codex" / "douyin-video-downloader"


def require_binary(name: str) -> None:
    if shutil.which(name):
        return
    raise SystemExit(f"Missing required binary: {name}")


def ensure_chrome() -> str:
    chrome_app = Path("/Applications/Google Chrome.app")
    if chrome_app.exists():
        return "chrome"
    raise SystemExit("Google Chrome is required at /Applications/Google Chrome.app")


def ensure_playwright_runtime(runtime_dir: Path) -> None:
    runtime_dir.mkdir(parents=True, exist_ok=True)
    package_json = runtime_dir / "package.json"
    node_modules = runtime_dir / "node_modules" / "playwright" / "package.json"
    if node_modules.exists():
        return

    if not package_json.exists():
        run(
            ["npm", "init", "-y"],
            cwd=runtime_dir,
            quiet=True,
        )

    run(
        ["npm", "install", f"playwright@{PLAYWRIGHT_VERSION}"],
        cwd=runtime_dir,
        quiet=False,
    )


def run(cmd: list[str], cwd: Path | None = None, quiet: bool = False) -> subprocess.CompletedProcess[str]:
    if quiet:
        return subprocess.run(
            cmd,
            cwd=cwd,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    return subprocess.run(cmd, cwd=cwd, check=True, text=True)


def capture_aweme_payload(url: str, wait_ms: int, runtime_dir: Path, chrome_channel: str) -> dict:
    with tempfile.NamedTemporaryFile(prefix="douyin-detail-", suffix=".json", delete=False) as handle:
        output_path = Path(handle.name)

    node_script = textwrap.dedent(
        f"""
        const fs = require('fs');
        const {{ chromium }} = require('playwright');

        (async () => {{
          const browser = await chromium.launch({{
            channel: {json.dumps(chrome_channel)},
            headless: true,
            args: ['--disable-blink-features=AutomationControlled']
          }});
          const context = await browser.newContext({{
            userAgent: {json.dumps(USER_AGENT)}
          }});
          const page = await context.newPage();
          const result = {{
            detail: null,
            pageUrl: null,
            pageTitle: null,
            videoElements: []
          }};

          page.on('response', async (resp) => {{
            const responseUrl = resp.url();
            if (result.detail || !responseUrl.includes('/aweme/v1/web/aweme/detail/')) {{
              return;
            }}
            try {{
              result.detail = await resp.json();
            }} catch (error) {{
              result.detailError = String(error);
            }}
          }});

          try {{
            const detailResponsePromise = page.waitForResponse(
              (resp) => resp.url().includes('/aweme/v1/web/aweme/detail/'),
              {{ timeout: 90000 }}
            ).catch(() => null);
            await page.goto({json.dumps(url)}, {{
              waitUntil: 'domcontentloaded',
              timeout: 120000
            }});
            const detailResponse = await detailResponsePromise;
            if (!result.detail && detailResponse) {{
              try {{
                result.detail = await detailResponse.json();
              }} catch (error) {{
                result.detailError = String(error);
              }}
            }}
            await page.waitForTimeout({int(wait_ms)});
            result.pageUrl = page.url();
            result.pageTitle = await page.title();
            result.videoElements = await page.evaluate(() =>
              Array.from(document.querySelectorAll('video')).map((video) => ({{
                src: video.currentSrc || video.src || '',
                poster: video.poster || ''
              }}))
            );
          }} finally {{
            await browser.close();
          }}

          fs.writeFileSync({json.dumps(str(output_path))}, JSON.stringify(result, null, 2));
          if (!result.detail) {{
            process.exit(2);
          }}
        }})();
        """
    )

    try:
        subprocess.run(
            ["node", "-e", node_script],
            cwd=runtime_dir,
            check=True,
            text=True,
        )
    except subprocess.CalledProcessError as exc:
        payload = {}
        if output_path.exists():
            try:
                payload = json.loads(output_path.read_text())
            except json.JSONDecodeError:
                payload = {}
        detail_error = payload.get("detailError")
        page_url = payload.get("pageUrl")
        raise SystemExit(
            "Failed to capture the Douyin detail payload. "
            f"page_url={page_url or 'unknown'} detail_error={detail_error or 'none'}"
        ) from exc

    return json.loads(output_path.read_text())


def select_media_url(aweme_detail: dict, quality: str) -> str:
    video = aweme_detail.get("video", {})

    if quality == "watermark":
        url = first_url(video.get("download_addr"))
        if url:
            return url
        raise SystemExit("The Douyin payload does not expose a watermark download address.")

    if quality == "h264":
        for key in ("play_addr_h264", "play_addr"):
            url = first_url(video.get(key))
            if url:
                return url

    if quality == "h265":
        for key in ("play_addr_265", "play_addr"):
            url = first_url(video.get(key))
            if url:
                return url

    raise SystemExit(f"No usable media URL found for quality={quality}.")


def first_url(node: dict | None) -> str | None:
    if not isinstance(node, dict):
        return None
    urls = node.get("url_list") or []
    for item in urls:
        if isinstance(item, str) and item.startswith("http"):
            return item
    return None


def sanitize_filename(raw: str) -> str:
    value = re.sub(r'[\\/:*?"<>|\r\n]+', "_", raw).strip()
    value = re.sub(r"\s+", " ", value)
    value = value.rstrip(" .")
    return value[:180] or "douyin-video"


def build_output_path(output_dir: Path, filename: str, force: bool) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / filename
    if force or not target.exists():
        return target

    stem = target.stem
    suffix = target.suffix
    for index in range(1, 1000):
        candidate = output_dir / f"{stem} ({index}){suffix}"
        if not candidate.exists():
            return candidate

    raise SystemExit("Unable to find a free output filename.")


def resolve_output_dir(base_output_dir: Path, aweme_detail: dict, title_subdir: bool) -> Path:
    if not title_subdir:
        base_output_dir.mkdir(parents=True, exist_ok=True)
        return base_output_dir

    description = aweme_detail.get("desc") or aweme_detail.get("aweme_id") or "douyin-video"
    aweme_id = aweme_detail.get("aweme_id", "unknown")
    folder_name = f"{sanitize_filename(description)} [{aweme_id}]"
    target_dir = base_output_dir / folder_name
    target_dir.mkdir(parents=True, exist_ok=True)
    return target_dir


def download_file(url: str, destination: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request) as response, destination.open("wb") as handle:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                handle.write(chunk)
    except urllib.error.URLError as exc:
        if destination.exists():
            destination.unlink(missing_ok=True)
        raise SystemExit(f"Download failed: {exc}") from exc


def save_metadata(destination: Path, payload: dict) -> Path:
    metadata_path = destination.with_suffix(".json")
    metadata_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    return metadata_path


def maybe_extract_subtitles(args: argparse.Namespace, destination: Path) -> None:
    if not args.extract_subtitles:
        return

    subtitle_script = Path(__file__).with_name("extract_douyin_subtitles.py")
    subtitle_output = DEFAULT_SUBTITLE_OUTPUT_DIR / f"{destination.stem}.{args.subtitle_format}"
    cmd = [
        sys.executable,
        str(subtitle_script),
        str(destination),
        "--output",
        str(subtitle_output),
        "--format",
        args.subtitle_format,
        "--language",
        args.subtitle_language,
        "--model",
        args.subtitle_model,
        "--force",
    ]
    if args.subtitle_word_timestamps:
        cmd.append("--word-timestamps")

    subprocess.run(cmd, check=True)


def main() -> None:
    args = parse_args()

    require_binary("python3")
    require_binary("node")
    require_binary("npm")
    chrome_channel = ensure_chrome()
    ensure_playwright_runtime(args.runtime_dir)

    payload = capture_aweme_payload(args.url, args.wait_ms, args.runtime_dir, chrome_channel)
    detail = payload.get("detail", {})
    aweme_detail = detail.get("aweme_detail")
    if not isinstance(aweme_detail, dict):
        raise SystemExit("Douyin page loaded but no aweme_detail payload was captured.")

    media_url = select_media_url(aweme_detail, args.quality)
    description = aweme_detail.get("desc") or aweme_detail.get("aweme_id") or "douyin-video"
    aweme_id = aweme_detail.get("aweme_id", "unknown")
    output_dir = resolve_output_dir(args.output_dir, aweme_detail, args.title_subdir)
    base_name = args.filename or f"{sanitize_filename(description)} [{aweme_id}].mp4"
    if not base_name.lower().endswith(".mp4"):
        base_name += ".mp4"

    destination = build_output_path(output_dir, base_name, args.force)
    download_file(media_url, destination)

    print(f"Saved video to: {destination}")
    if args.save_metadata:
        metadata_path = save_metadata(destination, payload)
        print(f"Saved metadata to: {metadata_path}")
    maybe_extract_subtitles(args, destination)


if __name__ == "__main__":
    main()
