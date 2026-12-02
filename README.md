# Clipper

Clipper is a self-hosted AI video clipping application with a React interface and FastAPI processing backend. It uses local Faster-Whisper transcription, local highlight scoring, and real FFmpeg rendering. No paid AI API is required.

## Features

- Upload MP4, MOV, MKV, and WebM files
- Import authorized direct HTTP(S) video URLs
- Timestamped Faster-Whisper transcription
- Automatic transcript-based highlight ranking
- Manual start/end clip creation
- Vertical/landscape FFmpeg rendering
- Word-timed karaoke ASS captions, animated zoom, center crop, and AAC/H.264 export
- Optional uploaded music with dialogue ducking and fades
- SQLite projects and persistent local exports
- Project, clip, template, system status, and editing views

YouTube links are validated and checked with YouTube's public oEmbed endpoint. If preview is allowed, the official embedded player is shown. A YouTube link does not provide a processing file: this application will not download YouTube streams. To analyze or export a clip, confirm you own the video or have explicit permission, then upload a copy obtained through a method authorized for that video. Authorized direct video URLs and regular video uploads are also supported. YouTube link metadata does not verify ownership or download permission.

## macOS setup

```sh
brew install ffmpeg-full python@3.12
npm install --prefix frontend
python3.12 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements.txt
cp .env.example .env
./scripts/start-dev.sh
```

Open `http://localhost:5173`. The API runs at `http://localhost:8000`. The macOS setup selects Homebrew's `ffmpeg-full` build for its libass subtitle filter when installed.

## Windows setup

1. Install Python 3.12, Node.js 24+, and an FFmpeg build with `libass` support. Add `ffmpeg.exe` and `ffprobe.exe` to `PATH`.
2. Install dependencies from the workspace root:

```powershell
npm install --prefix frontend
py -3.12 -m venv backend/.venv
backend\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
Copy-Item .env.example .env
```

3. Start the API and frontend in separate terminals:

```powershell
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 0.0.0.0 --port 8000
```

```powershell
cd frontend
npm run dev -- --host 0.0.0.0
```

## Docker

```sh
docker compose up --build
```

The frontend is available on port `5173` and the API on `8000`. Docker's CPU fallback is suitable for testing. GPU passthrough is platform-specific and the app still runs with CPU.

## Whisper models

Configure `WHISPER_MODEL` with `tiny`, `base`, `small`, or `medium`. The default is `base` for faster CPU fallback and lower memory use. On a 4 GB GPU, `base` or `small` with `int8`/`float16` are suitable starting points. Set `WHISPER_DEVICE=cpu` to disable GPU use and `WHISPER_COMPUTE_TYPE=int8` for lower memory usage.

The first transcription downloads the configured Faster-Whisper model from Hugging Face. Processing can only continue while the local backend is online.

The backend pins PyAV below version 19 because Faster-Whisper currently uses a decoder option removed in PyAV 19.

Optional Ollama support is reported as a system health value. The built-in transcript scoring fallback is always active and real.

Run focused backend regression checks with:

```sh
cd backend
.venv/bin/python -m unittest discover -s tests -v
```

## Local worker security

Set `WORKER_TOKEN` to a strong random value before exposing a backend beyond localhost. Direct remote URLs are validated and redirects/private addresses are checked. Private IP, loopback, link-local, reserved, and multicast targets are blocked.

For hosted deployment, place the public frontend behind HTTPS and run this backend on an authenticated trusted worker host or private network. Never expose FFmpeg or upload endpoints directly to the public internet.
