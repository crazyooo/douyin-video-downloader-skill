#!/usr/bin/env python3
"""Extract subtitles from a local Douyin video."""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path


MLX_WHISPER_VERSION = "0.4.3"
DEFAULT_MODEL = "mlx-community/whisper-small"
DEFAULT_ROOT_DIR = Path(
    os.environ.get(
        "DOUYIN_DOWNLOADER_ROOT",
        str(Path.home() / "Downloads" / "douyin-video-downloader"),
    )
)
DEFAULT_SUBTITLE_OUTPUT_DIR = DEFAULT_ROOT_DIR / "transcripts"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Extract subtitles from a local video file with mlx-whisper on "
            "Apple Silicon macOS."
        )
    )
    parser.add_argument("video_path", type=Path, help="Local video or audio file")
    parser.add_argument(
        "--output",
        type=Path,
        help="Optional subtitle output path. Defaults to the input stem plus subtitle extension.",
    )
    parser.add_argument(
        "--format",
        choices=["md", "srt", "vtt", "txt", "json"],
        default="md",
        help="Subtitle output format. Defaults to md.",
    )
    parser.add_argument(
        "--language",
        default="auto",
        help="Language code such as zh, en, ja. Use auto to let the model decide.",
    )
    parser.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help=(
            "MLX Whisper model name or local path. "
            "Defaults to mlx-community/whisper-small."
        ),
    )
    parser.add_argument(
        "--word-timestamps",
        action="store_true",
        help="Request word-level timestamps in the JSON payload when supported.",
    )
    parser.add_argument(
        "--runtime-dir",
        type=Path,
        default=default_runtime_dir(),
        help="Cache directory for the transcription runtime.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite the output file if it already exists.",
    )
    return parser.parse_args()


def default_runtime_dir() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "codex" / "douyin-video-downloader" / "mlx-whisper"
    return Path.home() / ".cache" / "codex" / "douyin-video-downloader" / "mlx-whisper"


def require_binary(name: str) -> None:
    if shutil.which(name):
        return
    raise SystemExit(f"Missing required binary: {name}")


def ensure_supported_platform() -> None:
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise SystemExit(
            "Subtitle extraction currently supports Apple Silicon macOS only."
        )


def ensure_runtime(runtime_dir: Path) -> Path:
    runtime_dir.mkdir(parents=True, exist_ok=True)
    venv_dir = runtime_dir / "venv"
    python_bin = venv_dir / "bin" / "python3"
    pip_bin = venv_dir / "bin" / "pip"

    if not python_bin.exists():
        subprocess.run([sys.executable, "-m", "venv", str(venv_dir)], check=True)

    check = subprocess.run(
        [str(python_bin), "-c", "import mlx_whisper; print(mlx_whisper.__file__)"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if check.returncode != 0:
        subprocess.run(
            [str(pip_bin), "install", "--upgrade", "pip", "setuptools", "wheel"],
            check=True,
        )
        subprocess.run(
            [str(pip_bin), "install", f"mlx-whisper=={MLX_WHISPER_VERSION}"],
            check=True,
        )

    return python_bin


def build_output_path(video_path: Path, output: Path | None, fmt: str, force: bool) -> Path:
    if output is not None:
        target = output
    else:
        target = DEFAULT_SUBTITLE_OUTPUT_DIR / f"{video_path.stem}.{fmt}"

    target.parent.mkdir(parents=True, exist_ok=True)
    if force or not target.exists():
        return target

    for index in range(1, 1000):
        candidate = target.with_name(f"{target.stem} ({index}){target.suffix}")
        if not candidate.exists():
            return candidate

    raise SystemExit("Unable to determine a free output path for subtitles.")


def extract_audio(video_path: Path) -> Path:
    temp_dir = Path(tempfile.mkdtemp(prefix="douyin-subtitles-"))
    audio_path = temp_dir / "audio.wav"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(video_path),
            "-vn",
            "-acodec",
            "pcm_s16le",
            "-ar",
            "16000",
            "-ac",
            "1",
            str(audio_path),
        ],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return audio_path


def transcribe_audio(
    python_bin: Path,
    audio_path: Path,
    model: str,
    language: str,
    word_timestamps: bool,
) -> dict:
    with tempfile.NamedTemporaryFile(prefix="douyin-subtitles-", suffix=".json", delete=False) as handle:
        output_json = Path(handle.name)

    script = textwrap.dedent(
        f"""\
import json
from pathlib import Path
import mlx_whisper

result = mlx_whisper.transcribe(
    {json.dumps(str(audio_path))},
    path_or_hf_repo={json.dumps(model)},
    language={repr(None if language == "auto" else language)},
    word_timestamps={repr(word_timestamps)},
)
Path({json.dumps(str(output_json))}).write_text(
    json.dumps(result, ensure_ascii=False, indent=2)
)
"""
    )
    env = os.environ.copy()
    # Prefer anonymous access for public model repos to avoid failures from stale tokens.
    env.pop("HF_TOKEN", None)
    env.pop("HUGGINGFACE_HUB_TOKEN", None)
    subprocess.run([str(python_bin), "-c", script], check=True, env=env)
    return json.loads(output_json.read_text())


def format_timestamp(seconds: float, *, srt: bool) -> str:
    milliseconds = max(0, int(round(seconds * 1000)))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    separator = "," if srt else "."
    return f"{hours:02}:{minutes:02}:{secs:02}{separator}{millis:03}"


def render_srt(result: dict) -> str:
    blocks: list[str] = []
    for index, segment in enumerate(result.get("segments", []), start=1):
        blocks.append(
            "\n".join(
                [
                    str(index),
                    f"{format_timestamp(segment['start'], srt=True)} --> {format_timestamp(segment['end'], srt=True)}",
                    str(segment.get("text", "")).strip(),
                ]
            )
        )
    return "\n\n".join(blocks).strip() + "\n"


def render_vtt(result: dict) -> str:
    blocks = ["WEBVTT"]
    for segment in result.get("segments", []):
        blocks.extend(
            [
                "",
                f"{format_timestamp(segment['start'], srt=False)} --> {format_timestamp(segment['end'], srt=False)}",
                str(segment.get("text", "")).strip(),
            ]
        )
    return "\n".join(blocks).strip() + "\n"


def render_txt(result: dict) -> str:
    return str(result.get("text", "")).strip() + "\n"


def render_md(result: dict) -> str:
    text = str(result.get("text", "")).strip()
    return "# 逐字稿\n\n" + text + "\n"


def render_output(result: dict, fmt: str) -> str:
    if fmt == "md":
        return render_md(result)
    if fmt == "srt":
        return render_srt(result)
    if fmt == "vtt":
        return render_vtt(result)
    if fmt == "txt":
        return render_txt(result)
    if fmt == "json":
        return json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    raise SystemExit(f"Unsupported subtitle format: {fmt}")


def main() -> None:
    args = parse_args()
    video_path = args.video_path.expanduser().resolve()
    if not video_path.exists():
        raise SystemExit(f"Input file not found: {video_path}")

    ensure_supported_platform()
    require_binary("ffmpeg")
    require_binary("ffprobe")

    python_bin = ensure_runtime(args.runtime_dir)
    audio_path = extract_audio(video_path)
    result = transcribe_audio(
        python_bin=python_bin,
        audio_path=audio_path,
        model=args.model,
        language=args.language,
        word_timestamps=args.word_timestamps,
    )

    output_path = build_output_path(video_path, args.output, args.format, args.force)
    output_path.write_text(render_output(result, args.format))
    print(f"Saved subtitles to: {output_path}")


if __name__ == "__main__":
    main()
