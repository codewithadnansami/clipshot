import threading
import uuid
from pathlib import Path

from app.core.config import settings
from app.database import SessionLocal
from app.models import Clip, Project
from app.services.highlights import select_segments
from app.services.renderer import render_clip
from app.services.transcription import transcribe
from app.services.video import extract_audio, probe

_ANALYSIS_LOCK = threading.Lock()

def analyze_project(project_id: str, clip_count: int, max_duration: int, aspect_ratio: str, caption_style: str) -> None:
    with _ANALYSIS_LOCK:
        _analyze_project(project_id, clip_count, max_duration, aspect_ratio, caption_style)


def _analyze_project(project_id: str, clip_count: int, max_duration: int, aspect_ratio: str, caption_style: str) -> None:
    db = SessionLocal()
    try:
        project = db.get(Project, project_id)
        if not project or not project.source_path:
            return
        project.status = "processing"
        project.stage = "checking_video"
        project.progress = 10
        project.error = None
        db.commit()

        metadata = probe(project.source_path)
        project.duration = metadata["duration"]
        project.width = metadata["width"]
        project.height = metadata["height"]
        project.stage = "extracting_audio"
        project.progress = 25
        db.commit()

        audio_path = settings.temp_dir / f"{project.id}.wav"
        try:
            extract_audio(project.source_path, str(audio_path))
            project.stage = "transcribing"
            project.progress = 45
            db.commit()
            partial_transcript = []
            last_progress = 44

            def on_segment(segment: dict) -> None:
                nonlocal last_progress
                partial_transcript.append(segment)
                duration = project.duration or metadata["duration"]
                progress = min(69, 45 + int(segment["end"] / duration * 24)) if duration else 45
                if progress > last_progress or len(partial_transcript) % 20 == 0:
                    project.transcript = list(partial_transcript)
                    project.progress = progress
                    db.commit()
                    last_progress = progress

            transcript = transcribe(str(audio_path), progress_callback=on_segment)
        finally:
            audio_path.unlink(missing_ok=True)
        project.transcript = transcript
        project.stage = "selecting_highlights"
        project.progress = 70
        db.commit()

        selected = select_segments(transcript, clip_count, max_duration, metadata["duration"])
        for index, item in enumerate(selected, start=1):
            clip = Clip(
                id=str(uuid.uuid4()),
                project_id=project.id,
                title=f"{project.title} - Clip {index}",
                start=item["start"],
                end=item["end"],
                score=item["score"],
                captions=[
                    segment for segment in transcript
                    if segment["end"] >= item["start"] and segment["start"] <= item["end"]
                ],
                edit_settings={
                    "aspect_ratio": aspect_ratio,
                    "caption_style": caption_style,
                    "width": 1080 if aspect_ratio == "9:16" else 1920,
                    "height": 1920 if aspect_ratio == "9:16" else 1080,
                    "zoom": 1.08,
                    "music_volume": 0.12,
                    "bitrate": "8M",
                },
            )
            db.add(clip)
        project.status = "completed"
        project.stage = "completed"
        project.progress = 100
        db.commit()
    except Exception as exc:
        project = db.get(Project, project_id)
        if project:
            project.status = "failed"
            project.stage = "failed"
            project.error = str(exc)
            db.commit()
    finally:
        db.close()


def start_analysis(project_id: str, clip_count: int, max_duration: int, aspect_ratio: str, caption_style: str) -> None:
    threading.Thread(
        target=analyze_project,
        args=(project_id, clip_count, max_duration, aspect_ratio, caption_style),
        daemon=True,
    ).start()


def render_clip_job(clip_id: str) -> None:
    db = SessionLocal()
    try:
        clip = db.get(Clip, clip_id)
        project = db.get(Project, clip.project_id)
        clip.status = "rendering"
        clip.progress = 10
        clip.error = None
        db.commit()

        output = str(Path(__file__).resolve().parents[3] / "storage" / "exports" / f"{clip.id}.mp4")
        settings = clip.edit_settings or {}
        render_clip(
            project.source_path,
            output,
            clip.start,
            clip.end,
            settings,
            clip.captions or [],
        )
        clip.export_path = output
        clip.status = "ready"
        clip.progress = 100
        db.commit()
    except Exception as exc:
        clip = db.get(Clip, clip_id)
        if clip:
            clip.status = "failed"
            clip.error = str(exc)
            db.commit()
    finally:
        db.close()


def start_render(clip_id: str) -> None:
    threading.Thread(target=render_clip_job, args=(clip_id,), daemon=True).start()
