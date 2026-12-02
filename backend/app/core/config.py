from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    app_name: str = "Clipper"
    database_url: str = f"sqlite:///{ROOT / 'storage' / 'clipper.db'}"
    storage_root: Path = ROOT / "storage"
    upload_dir: Path = storage_root / "uploads"
    project_dir: Path = storage_root / "projects"
    clip_dir: Path = storage_root / "clips"
    export_dir: Path = storage_root / "exports"
    music_dir: Path = storage_root / "music"
    temp_dir: Path = storage_root / "temp"
    whisper_model: str = "base"
    whisper_device: str = "auto"
    whisper_compute_type: str = "auto"
    # Prefer Homebrew's libass-enabled build when present; regular FFmpeg remains supported for non-caption tasks.
    ffmpeg_path: str | None = None
    ffprobe_path: str | None = None
    max_upload_bytes: int = 5 * 1024 * 1024 * 1024
    worker_token: str = "change-me-in-production"

    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")


settings = Settings()
for directory in (
    settings.storage_root,
    settings.upload_dir,
    settings.project_dir,
    settings.clip_dir,
    settings.export_dir,
    settings.music_dir,
    settings.temp_dir,
):
    directory.mkdir(parents=True, exist_ok=True)
