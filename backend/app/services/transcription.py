from collections.abc import Callable

from app.core.config import settings


def transcribe(
    audio_path: str,
    progress_callback: Callable[[dict], None] | None = None,
) -> list[dict]:
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise RuntimeError("Faster-Whisper is not installed")

    device = settings.whisper_device
    if device == "auto":
        import ctranslate2
        device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
    compute_type = settings.whisper_compute_type
    if compute_type == "auto":
        compute_type = "float16" if device == "cuda" else "int8"

    model = WhisperModel(settings.whisper_model, device=device, compute_type=compute_type)
    segments, _ = model.transcribe(
        audio_path,
        beam_size=5,
        vad_filter=True,
        word_timestamps=True,
    )
    transcript = []
    for segment in segments:
        item = {
            "start": float(segment.start),
            "end": float(segment.end),
            "text": segment.text.strip(),
            "words": [
                {"start": float(word.start), "end": float(word.end), "text": word.word}
                for word in (segment.words or [])
            ],
        }
        transcript.append(item)
        if progress_callback:
            progress_callback(item)
    return transcript
