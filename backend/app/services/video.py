import json
import shutil
import subprocess
from pathlib import Path

from app.core.config import settings


def ffmpeg_binary() -> str:
    if settings.ffmpeg_path:
        return settings.ffmpeg_path
    for candidate in (
        Path("/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg"),
        Path("/usr/local/opt/ffmpeg-full/bin/ffmpeg"),
    ):
        if candidate.is_file():
            return str(candidate)
    return shutil.which("ffmpeg") or "ffmpeg"


def ffprobe_binary() -> str:
    if settings.ffprobe_path:
        return settings.ffprobe_path
    sibling = Path(ffmpeg_binary()).with_name("ffprobe")
    if sibling.is_file():
        return str(sibling)
    return shutil.which("ffprobe") or "ffprobe"


def run(command: list[str], timeout: int = 3600) -> str:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=True)
        return result.stdout
    except subprocess.TimeoutExpired:
        raise RuntimeError("Processing timed out")
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.strip() or exc.stdout.strip() or "FFmpeg/FFprobe process failed"
        raise RuntimeError(detail)


def probe(path: str) -> dict:
    output = run([
        ffprobe_binary(), "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", path,
    ])
    data = json.loads(output)
    video = next((stream for stream in data["streams"] if stream["codec_type"] == "video"), None)
    return {
        "duration": float(data.get("format", {}).get("duration", 0)),
        "width": video.get("width") if video else None,
        "height": video.get("height") if video else None,
        "format": data.get("format", {}).get("format_name"),
    }


def extract_audio(source: str, destination: str) -> None:
    run([ffmpeg_binary(), "-y", "-i", source, "-vn", "-ac", "1", "-ar", "16000", destination])


def make_thumbnail(source: str, destination: str, timestamp: float = 1.0) -> None:
    run([ffmpeg_binary(), "-y", "-ss", str(timestamp), "-i", source, "-frames:v", "1", "-q:v", "2", destination])
