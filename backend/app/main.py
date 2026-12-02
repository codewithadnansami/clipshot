from contextlib import asynccontextmanager
import uuid
import shutil
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database import Base, engine, get_db
from app.models import Clip, Project
from app.schemas import AnalyzeRequest, ClipUpdate, ManualClipRequest, ProjectCreate
from app.services.security import validate_remote_url
from app.services.youtube import canonical_youtube_url
from app.services.video import ffmpeg_binary, ffprobe_binary, probe, run
from app.workers.jobs import start_analysis, start_render


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    columns = {column["name"] for column in inspect(engine).get_columns("projects")}
    with engine.begin() as connection:
        if "source_status" not in columns:
            connection.execute(text(
                "ALTER TABLE projects ADD COLUMN source_status VARCHAR "
                "NOT NULL DEFAULT 'processing_source_available'"
            ))
        if "source_preview_available" not in columns:
            connection.execute(text(
                "ALTER TABLE projects ADD COLUMN source_preview_available BOOLEAN "
                "NOT NULL DEFAULT 0"
            ))
        if "stage" not in columns:
            connection.execute(text(
                "ALTER TABLE projects ADD COLUMN stage VARCHAR NOT NULL DEFAULT 'idle'"
            ))
        connection.execute(text(
            "UPDATE projects SET source_status = 'processing_source_unavailable' "
            "WHERE source_path IS NULL"
        ))
        interrupted_ids = connection.execute(text(
            "SELECT id FROM projects WHERE status IN ('queued', 'processing')"
        )).scalars().all()
        connection.execute(text(
            "UPDATE projects SET status = 'failed', stage = 'failed', "
            "error = 'Analysis was interrupted by a backend restart. Retry AI analysis.' "
            "WHERE status IN ('queued', 'processing')"
        ))
    for project_id in interrupted_ids:
        (settings.temp_dir / f"{project_id}.wav").unlink(missing_ok=True)
    yield


app = FastAPI(title="Clipper API", version="1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def api_root():
    return {
        "name": "Clipper API",
        "status": "online",
        "frontend": "http://127.0.0.1:5173",
        "documentation": "/docs",
        "health": "/api/system/status",
    }


def require_worker(token: str | None = Header(default=None, alias="X-Worker-Token")):
    if token != settings.worker_token:
        raise HTTPException(401, "Invalid worker token")


def project_dict(project: Project) -> dict:
    return {
        "id": project.id,
        "title": project.title,
        "source_url": project.source_url,
        "source_type": project.source_type,
        "source_status": project.source_status,
        "source_preview_available": project.source_preview_available,
        "status": project.status,
        "stage": project.stage,
        "progress": project.progress,
        "duration": project.duration,
        "width": project.width,
        "height": project.height,
        "transcript": project.transcript,
        "error": project.error,
        "created_at": project.created_at.isoformat(),
        "clips": [clip_dict(clip) for clip in project.clips],
    }


def clip_dict(clip: Clip) -> dict:
    return {
        "id": clip.id,
        "project_id": clip.project_id,
        "title": clip.title,
        "start": clip.start,
        "end": clip.end,
        "score": clip.score,
        "status": clip.status,
        "progress": clip.progress,
        "captions": clip.captions,
        "edit_settings": clip.edit_settings,
        "error": clip.error,
        "created_at": clip.created_at.isoformat(),
    }


@app.get("/api/system/status")
def system_status():
    import shutil as shell
    try:
        from faster_whisper import WhisperModel
        whisper = "installed"
    except ImportError:
        whisper = "missing"
    try:
        import ctranslate2
        cuda = ctranslate2.get_cuda_device_count() > 0
    except ImportError:
        cuda = False
    ffmpeg_available = Path(ffmpeg_binary()).is_file() or bool(shell.which(ffmpeg_binary()))
    captions_available = False
    if ffmpeg_available:
        try:
            filters = run([ffmpeg_binary(), "-hide_banner", "-filters"])
            captions_available = " subtitles " in filters or " ass " in filters
        except RuntimeError:
            captions_available = False
    return {
        "ffmpeg": ffmpeg_available,
        "ffprobe": Path(ffprobe_binary()).is_file() or bool(shell.which(ffprobe_binary())),
        "captions": captions_available,
        "whisper": whisper,
        "whisper_model": settings.whisper_model,
        "cuda": cuda,
        "ollama": bool(shell.which("ollama")),
        "storage": str(settings.storage_root),
        "worker_online": True,
    }


@app.post("/api/projects")
async def create_project(payload: ProjectCreate, db: Session = Depends(get_db)):
    source_url = payload.source_url
    source_type = payload.source_type
    if source_type == "youtube_link" or source_url and ("youtube.com" in source_url.lower() or "youtu.be" in source_url.lower()):
        if not source_url:
            raise HTTPException(400, "source_url is required for YouTube projects")
        try:
            source_url = canonical_youtube_url(source_url)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        source_type = "youtube_link"

    preview_available = False
    source_status = "processing_source_unavailable"
    oembed_data = {}
    if source_type == "youtube_link":
        source_status = "processing_source_unavailable"
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.get(
                    "https://www.youtube.com/oembed",
                    params={"url": source_url, "format": "json"},
                )
                preview_available = response.status_code == 200
                if preview_available:
                    data = response.json()
                    if isinstance(data, dict):
                        oembed_data = data
        except httpx.HTTPError:
            preview_available = False
        except ValueError:
            preview_available = False

    title = payload.title.strip()
    if source_type == "youtube_link" and title in {"", "Untitled project", "YouTube project"}:
        title = str(oembed_data.get("title") or "YouTube project").strip()[:200]

    project = Project(
        id=str(uuid.uuid4()),
        title=title or "YouTube project",
        source_url=source_url,
        source_type=source_type,
        source_status=source_status,
        source_preview_available=preview_available,
        status="linked" if source_type == "youtube_link" else "created",
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return project_dict(project)


@app.post("/api/projects/upload")
async def upload_project(title: str = "Untitled project", file: UploadFile = File(...), db: Session = Depends(get_db)):
    safe_name = Path(file.filename or "video").name.replace(" ", "_")
    allowed_extensions = {".mp4", ".mov", ".mkv", ".webm"}
    allowed_types = {"video/mp4", "video/quicktime", "video/x-matroska", "video/webm"}
    if file.content_type not in allowed_types and Path(safe_name).suffix.lower() not in allowed_extensions:
        raise HTTPException(415, "Allowed formats: MP4, MOV, MKV, and WebM")
    destination = settings.upload_dir / f"{uuid.uuid4()}-{safe_name}"
    size = 0
    with destination.open("wb") as output:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > settings.max_upload_bytes:
                destination.unlink(missing_ok=True)
                raise HTTPException(413, "Upload exceeds the configured maximum size")
            output.write(chunk)

    project = Project(
        id=str(uuid.uuid4()),
        title=title,
        source_type="upload",
        source_status="processing_source_available",
        source_path=str(destination),
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    try:
        metadata = probe(str(destination))
        project.duration = metadata["duration"]
        project.width = metadata["width"]
        project.height = metadata["height"]
        db.commit()
    except RuntimeError as exc:
        project.error = str(exc)
        project.status = "source_ready"
        db.commit()
    return project_dict(project)


@app.post("/api/projects/{project_id}/source/upload")
async def upload_authorized_source(
    project_id: str,
    file: UploadFile = File(...),
    authorized: bool = Form(False),
    db: Session = Depends(get_db),
):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    if not authorized:
        raise HTTPException(403, "Confirm that you own this video or have permission to process it")

    safe_name = Path(file.filename or "video").name.replace(" ", "_")
    allowed_extensions = {".mp4", ".mov", ".mkv", ".webm"}
    allowed_types = {"video/mp4", "video/quicktime", "video/x-matroska", "video/webm"}
    if file.content_type not in allowed_types and Path(safe_name).suffix.lower() not in allowed_extensions:
        raise HTTPException(415, "Allowed formats: MP4, MOV, MKV, and WebM")

    destination = settings.upload_dir / f"{uuid.uuid4()}-{safe_name}"
    size = 0
    with destination.open("wb") as output:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > settings.max_upload_bytes:
                destination.unlink(missing_ok=True)
                raise HTTPException(413, "Upload exceeds the configured maximum size")
            output.write(chunk)

    try:
        metadata = probe(str(destination))
        if not metadata["width"] or not metadata["height"] or metadata["duration"] <= 0:
            raise RuntimeError("The uploaded file does not contain a valid video stream")
    except RuntimeError as exc:
        destination.unlink(missing_ok=True)
        raise HTTPException(415, f"Could not read uploaded video: {exc}") from exc

    old_path = project.source_path
    project.source_path = str(destination)
    project.source_type = "upload"
    project.source_status = "processing_source_available"
    project.duration = metadata["duration"]
    project.width = metadata["width"]
    project.height = metadata["height"]
    project.status = "created"
    project.progress = 0
    project.error = None
    db.commit()
    if old_path and Path(old_path).parent == settings.upload_dir:
        Path(old_path).unlink(missing_ok=True)
    db.refresh(project)
    return project_dict(project)


@app.post("/api/projects/import")
async def import_project(payload: ProjectCreate, db: Session = Depends(get_db)):
    if not payload.source_url:
        raise HTTPException(400, "source_url is required")
    url = payload.source_url.strip()
    if "youtube.com" in url or "youtu.be" in url:
        raise HTTPException(
            400,
            "YouTube imports are not downloaded by this server. Upload an authorized file or use an authorized direct MP4 URL.",
        )
    url = validate_remote_url(url)

    project_id = str(uuid.uuid4())
    destination = settings.upload_dir / f"{project_id}.video"
    downloaded = 0
    try:
        current_url = url
        async with httpx.AsyncClient(follow_redirects=False, timeout=60) as client:
            for redirect_count in range(6):
                current_url = validate_remote_url(current_url)
                async with client.stream("GET", current_url) as response:
                    if response.is_redirect:
                        location = response.headers.get("location")
                        if not location or redirect_count == 5:
                            raise HTTPException(422, "Too many or invalid redirects from video URL")
                        current_url = str(response.url.join(location))
                        continue
                    response.raise_for_status()
                    content_type = response.headers.get("content-type", "").split(";", 1)[0].lower()
                    if content_type.startswith("text/") or content_type in {"application/json", "application/xhtml+xml"}:
                        raise HTTPException(415, "The URL did not return a direct video")
                    content_length = response.headers.get("content-length")
                    if content_length and int(content_length) > settings.max_upload_bytes:
                        raise HTTPException(413, "Remote video exceeds the configured maximum size")
                    with destination.open("wb") as output:
                        async for chunk in response.aiter_bytes(1024 * 1024):
                            downloaded += len(chunk)
                            if downloaded > settings.max_upload_bytes:
                                raise HTTPException(413, "Remote video exceeds the configured maximum size")
                            output.write(chunk)
                    break
            else:
                raise HTTPException(422, "Too many redirects from video URL")
    except HTTPException:
        destination.unlink(missing_ok=True)
        raise
    except httpx.HTTPError as exc:
        destination.unlink(missing_ok=True)
        raise HTTPException(422, f"Could not download source: {exc}")
    except (ValueError, OSError) as exc:
        destination.unlink(missing_ok=True)
        raise HTTPException(422, f"Could not read video source: {exc}") from exc

    try:
        metadata = probe(str(destination))
        if not metadata["width"] or not metadata["height"] or metadata["duration"] <= 0:
            raise RuntimeError("The URL did not return a valid video stream")
    except RuntimeError as exc:
        destination.unlink(missing_ok=True)
        raise HTTPException(415, f"Could not read remote video: {exc}") from exc

    project = Project(
        id=project_id,
        title=payload.title,
        source_url=url,
        source_type="direct",
        source_status="processing_source_available",
        source_path=str(destination),
        duration=metadata["duration"],
        width=metadata["width"],
        height=metadata["height"],
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return project_dict(project)


@app.get("/api/projects")
def list_projects(db: Session = Depends(get_db)):
    projects = db.query(Project).order_by(Project.created_at.desc()).all()
    return [project_dict(project) for project in projects]


@app.get("/api/projects/{project_id}")
def get_project(project_id: str, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    return project_dict(project)


@app.delete("/api/projects/{project_id}")
def delete_project(project_id: str, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    managed_files = []
    if project.source_path:
        managed_files.append((Path(project.source_path), settings.upload_dir))
    for clip in project.clips:
        if clip.export_path:
            managed_files.append((Path(clip.export_path), settings.export_dir))
    db.delete(project)
    db.commit()
    for path, managed_root in managed_files:
        resolved = path.resolve()
        if resolved.is_relative_to(managed_root.resolve()):
            resolved.unlink(missing_ok=True)
    return {"deleted": True}


@app.post("/api/projects/{project_id}/analyze")
def analyze_project(project_id: str, payload: AnalyzeRequest, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    if not project.source_path or not Path(project.source_path).exists():
        raise HTTPException(409, "Processing source unavailable. Upload authorized video to continue.")
    if project.status in {"queued", "processing"}:
        raise HTTPException(409, "Analysis is already running for this project")
    project.status = "queued"
    project.stage = "queued"
    project.progress = 5
    db.commit()
    start_analysis(project_id, payload.clip_count, payload.max_duration, payload.aspect_ratio, payload.caption_style)
    return {"accepted": True, "status": "queued"}


@app.get("/api/projects/{project_id}/status")
def project_status(project_id: str, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    return {
        "status": project.status,
        "stage": project.stage,
        "progress": project.progress,
        "error": project.error,
        "source_status": project.source_status,
        "source_preview_available": project.source_preview_available,
    }


@app.post("/api/clips/automatic")
def create_automatic(project_id: str, db: Session = Depends(get_db)):
    raise HTTPException(400, "Use POST /api/projects/{project_id}/analyze")


@app.post("/api/clips/manual")
def create_manual(project_id: str, payload: ManualClipRequest, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    if not project.source_path or not Path(project.source_path).exists():
        raise HTTPException(409, "Processing source unavailable. Upload authorized video to continue.")
    if payload.end <= payload.start:
        raise HTTPException(400, "End timestamp must be after start timestamp")
    if project.duration and payload.end > project.duration:
        raise HTTPException(400, "End timestamp exceeds source duration")
    captions = [
        segment for segment in (project.transcript or [])
        if segment["end"] >= payload.start and segment["start"] <= payload.end
    ]
    clip = Clip(
        id=str(uuid.uuid4()),
        project_id=project_id,
        title=payload.title,
        start=payload.start,
        end=payload.end,
        captions=captions,
        edit_settings={"aspect_ratio": "9:16", "width": 1080, "height": 1920, "zoom": 1.05, "bitrate": "8M"},
    )
    db.add(clip)
    db.commit()
    db.refresh(clip)
    return clip_dict(clip)


@app.get("/api/clips/{clip_id}")
def get_clip(clip_id: str, db: Session = Depends(get_db)):
    clip = db.get(Clip, clip_id)
    if not clip:
        raise HTTPException(404, "Clip not found")
    return clip_dict(clip)


@app.put("/api/clips/{clip_id}")
def update_clip(clip_id: str, payload: ClipUpdate, db: Session = Depends(get_db)):
    clip = db.get(Clip, clip_id)
    if not clip:
        raise HTTPException(404, "Clip not found")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(clip, key, value)
    clip.status = "edited"
    db.commit()
    db.refresh(clip)
    return clip_dict(clip)


@app.delete("/api/clips/{clip_id}")
def delete_clip(clip_id: str, db: Session = Depends(get_db)):
    clip = db.get(Clip, clip_id)
    if not clip:
        raise HTTPException(404, "Clip not found")
    db.delete(clip)
    db.commit()
    return {"deleted": True}


@app.post("/api/clips/{clip_id}/render")
def render_clip_endpoint(clip_id: str, db: Session = Depends(get_db)):
    clip = db.get(Clip, clip_id)
    if not clip:
        raise HTTPException(404, "Clip not found")
    project = db.get(Project, clip.project_id)
    if not project or not project.source_path or not Path(project.source_path).exists():
        raise HTTPException(409, "Processing source unavailable. Upload authorized video to continue.")
    clip.status = "queued"
    clip.progress = 5
    db.commit()
    start_render(clip_id)
    return {"accepted": True, "status": "queued"}


@app.get("/api/clips/{clip_id}/download")
def download_clip(clip_id: str, db: Session = Depends(get_db)):
    clip = db.get(Clip, clip_id)
    if not clip or not clip.export_path or not Path(clip.export_path).exists():
        raise HTTPException(404, "Rendered clip not found")
    return FileResponse(clip.export_path, media_type="video/mp4", filename=f"{clip.title}.mp4")


@app.get("/api/music")
def music_library():
    files = sorted(settings.music_dir.glob("*"))
    return [{"id": path.stem, "name": path.name} for path in files if path.is_file()]


@app.post("/api/music/upload")
async def upload_music(file: UploadFile = File(...)):
    if not (file.content_type or "").startswith("audio/"):
        raise HTTPException(415, "Only audio files are allowed")
    safe_name = Path(file.filename or "music").name.replace(" ", "_")
    destination = settings.music_dir / f"{uuid.uuid4()}-{safe_name}"
    size = 0
    with destination.open("wb") as output:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > 100 * 1024 * 1024:
                destination.unlink(missing_ok=True)
                raise HTTPException(413, "Music exceeds 100 MB")
            output.write(chunk)
    return {"id": destination.stem, "name": safe_name, "path": str(destination)}


@app.get("/api/templates")
def templates():
    return [
        {"id": "bold", "name": "Bold Center", "caption_style": "bold"},
        {"id": "clean", "name": "Clean Minimal", "caption_style": "clean"},
        {"id": "podcast", "name": "Podcast", "caption_style": "podcast"},
    ]
