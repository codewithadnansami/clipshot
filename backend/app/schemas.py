from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    title: str = Field(default="Untitled project", max_length=200)
    source_url: str | None = None
    source_type: str = "direct"


class AnalyzeRequest(BaseModel):
    clip_count: int = Field(default=5, ge=1, le=30)
    max_duration: int = Field(default=60, ge=10, le=300)
    aspect_ratio: str = "9:16"
    caption_style: str = "bold"


class ManualClipRequest(BaseModel):
    title: str = "Manual clip"
    start: float = Field(ge=0)
    end: float = Field(gt=0)


class ClipUpdate(BaseModel):
    title: str | None = None
    start: float | None = Field(default=None, ge=0)
    end: float | None = Field(default=None, gt=0)
    edit_settings: dict | None = None
