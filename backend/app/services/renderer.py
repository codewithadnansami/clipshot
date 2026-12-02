from pathlib import Path

from app.core.config import settings as app_settings
from app.services.video import ffmpeg_binary, run


def _escape_ass(text: str) -> str:
    return text.replace("\\", "").replace("{", "").replace("}", "").replace("\n", " ")


def make_ass(
    captions: list[dict],
    width: int = 1080,
    height: int = 1920,
    clip_start: float = 0,
    clip_end: float | None = None,
) -> str:
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 0",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        "Style: Default,Arial,64,&H00FFFFFF,&H00F65C8B,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,3,1,2,70,70,180,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for segment in captions:
        absolute_start = max(float(segment["start"]), clip_start)
        absolute_end = min(float(segment["end"]), clip_end if clip_end is not None else float(segment["end"]))
        if absolute_end <= absolute_start:
            continue
        start = _ass_time(absolute_start - clip_start)
        end = _ass_time(absolute_end - clip_start)
        words = segment.get("words") or [{"text": segment["text"], "start": segment["start"], "end": segment["end"]}]
        karaoke = []
        for word in words:
            word_start = max(float(word["start"]), absolute_start)
            word_end = min(float(word["end"]), absolute_end)
            if word_end <= word_start:
                continue
            duration_cs = max(1, round((word_end - word_start) * 100))
            karaoke.append(f"{{\\kf{duration_cs}}}{_escape_ass(word['text'].strip())}")
        text = " ".join(karaoke) if karaoke else _escape_ass(segment["text"])
        lines.append(f"Dialogue: 0,{start},{end},Default,,0,0,0,,{text}")
    return "\n".join(lines)


def _ass_time(seconds: float) -> str:
    hundredths = int(round(seconds * 100) % 100)
    total = int(seconds)
    minutes, sec = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:d}:{minutes:02d}:{sec:02d}.{hundredths:02d}"


def render_clip(
    source: str,
    output: str,
    start: float,
    end: float,
    settings: dict,
    captions: list[dict],
    progress_callback=None,
) -> None:
    duration = max(0.1, end - start)
    width = settings.get("width", 1080)
    height = settings.get("height", 1920)
    if (width, height) not in {(1080, 1920), (720, 1280), (1920, 1080), (1280, 720)}:
        raise ValueError("Unsupported output dimensions")
    ass_path = str(Path(output).with_suffix(".ass"))
    Path(ass_path).write_text(make_ass(captions, width, height, start, end), encoding="utf-8")

    zoom = min(1.25, max(1.0, float(settings.get("zoom", 1.08))))
    vf = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},"
        f"zoompan=z='1+({zoom}-1)*(0.5-0.5*cos(2*PI*on/120))':"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d=1:s={width}x{height}:fps=30,setsar=1"
    )
    if captions:
        vf += f",subtitles=filename='{ass_path}'"

    music_id = settings.get("music_id")
    music_path = None
    if music_id:
        music_path = next((path for path in app_settings.music_dir.iterdir() if path.is_file() and path.stem == music_id), None)
        if music_path is None:
            raise ValueError("Selected background music no longer exists")

    try:
        if music_path:
            music_volume = min(0.3, max(0.0, float(settings.get("music_volume", 0.12))))
            fade_start = max(0, duration - 2)
            command = [
                ffmpeg_binary(), "-y", "-ss", str(start), "-i", source,
                "-stream_loop", "-1", "-i", str(music_path), "-t", str(duration),
                "-filter_complex",
                f"[0:a]aformat=sample_fmts=fltp:sample_rates=48000[voice];"
                f"[1:a]aformat=sample_fmts=fltp:sample_rates=48000,"
                f"volume={music_volume},afade=t=in:d=1,afade=t=out:st={fade_start}:d=2[music];"
                "[music][voice]sidechaincompress=threshold=0.02:ratio=8:attack=20:release=300[ducked];"
                "[voice][ducked]amix=inputs=2:duration=first:dropout_transition=2[a]",
                "-map", "0:v", "-map", "[a]", "-vf", vf,
                "-c:v", "libx264", "-preset", "medium",
                "-b:v", str(settings.get("bitrate", "8M")), "-c:a", "aac", "-b:a", "192k",
                "-r", "30", "-pix_fmt", "yuv420p", "-movflags", "+faststart", output,
            ]
        else:
            command = [
                ffmpeg_binary(), "-y", "-ss", str(start), "-i", source, "-t", str(duration),
                "-vf", vf, "-c:v", "libx264", "-preset", "medium",
                "-b:v", str(settings.get("bitrate", "8M")), "-c:a", "aac", "-b:a", "192k",
                "-r", "30", "-pix_fmt", "yuv420p", "-movflags", "+faststart", output,
            ]
        run(command, timeout=7200)
    finally:
        Path(ass_path).unlink(missing_ok=True)
