# Meeting Notes Generator

Record meetings, transcribe audio with OpenAI Whisper, and generate structured meeting notes using your choice of LLM backend. It captures both microphone and system audio simultaneously on Windows via WASAPI loopback, so you get both sides of any virtual meeting. You can also import existing audio or video files for transcription. The app runs as a browser-based web UI with autopilot and manual modes, or as a CLI for scripting and automation.

## Features

- **Audio Recording** — Captures microphone + system audio (WASAPI loopback on Windows)
- **Audio/Video File Import** — Load existing audio or video files; video audio is extracted automatically via ffmpeg
- **Transcription** — Local speech-to-text using OpenAI Whisper (tiny → large models), with timestamped output
- **AI Summarization** — Generates structured meeting notes (key points, action items, decisions, next steps)
- **Multiple LLM Backends** — OpenAI, Google Gemini, Anthropic Claude, AWS Bedrock, Ollama (local)
- **Web UI** — Browser-based interface with autopilot/manual modes, progress tracking, and downloadable outputs
- **CLI** — Command-line interface for all operations
- **Configurable** — Per-backend API keys, model IDs, endpoints; settings persist to JSON

## Quick Start

### Prerequisites

- Python 3.11+
- ffmpeg (required by Whisper and for video audio extraction)
  ```
  winget install Gyan.FFmpeg
  ```

### Install

```bash
git clone https://github.com/shutterfly2011/meeting-notes-generator.git
cd meeting-notes-generator
pip install -r requirements.txt
```

For LLM backends, install the SDK you need:
```bash
pip install openai              # OpenAI
pip install google-generativeai # Gemini
pip install anthropic           # Claude
pip install boto3               # AWS Bedrock (IAM auth)
pip install requests            # Bedrock API key / Ollama
```

### Run the Web UI

```bash
python -m meeting_recorder.cli web --port 5000
```

Open http://127.0.0.1:5000 in your browser.

On Windows, if ffmpeg isn't found, refresh your PATH first:
```powershell
$env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User"); python -m meeting_recorder.cli web --port 5000
```

### CLI Usage

```bash
# Record a meeting
python -m meeting_recorder.cli record --output-dir meeting_output

# Transcribe an audio file
python -m meeting_recorder.cli transcribe path/to/audio.mp3 --model medium

# Summarize a transcription
python -m meeting_recorder.cli summarize path/to/transcription.json --backend bedrock

# Full pipeline: record → transcribe → summarize
python -m meeting_recorder.cli run --model medium --backend bedrock

# Configure settings
python -m meeting_recorder.cli config --backend bedrock --model-size medium
```

## Web UI

The web interface provides two modes:

- **Autopilot** — Click record, stop, and the app automatically transcribes and summarizes
- **Manual** — Step through each stage: record → transcribe → summarize, with controls at each step

You can also load an existing audio or video file directly (mp3, wav, mp4, mkv, avi, mov, etc.). Video files have their audio extracted automatically.

Settings (LLM backend, API keys, Whisper model, output directory) are on a separate settings page accessible via the ⚙️ gear icon.

## LLM Backends

| Backend | Auth | Notes |
|---------|------|-------|
| OpenAI | API key | Configurable model ID and endpoint |
| Gemini | API key | Google Generative AI |
| Claude | API key | Configurable endpoint (Anthropic direct or custom) |
| Bedrock | API key (recommended) or IAM credentials | Uses inference profile IDs (e.g. `us.anthropic.claude-sonnet-4-20250514-v1:0`) |
| Ollama | None (local network) | Configurable host and model |

## Project Structure

```
meeting-notes-generator/
├── meeting_recorder/
│   ├── __init__.py
│   ├── cli.py              # CLI entry point (record, transcribe, summarize, run, config, web)
│   ├── config.py            # AppConfig dataclass with JSON persistence
│   ├── exceptions.py        # Custom exception classes
│   ├── exporter.py          # Markdown export for meeting notes
│   ├── gui.py               # Tkinter GUI (alternative to web UI)
│   ├── models.py            # Data models (TranscriptionResult, MeetingNotes, etc.)
│   ├── recorder.py          # Audio recorder (mic + system audio capture)
│   ├── summarizer.py        # LLM summarization (5 backends)
│   ├── transcriber.py       # Whisper transcription with chunking
│   ├── web.py               # Flask web UI with REST API
│   └── backends/
│       ├── __init__.py      # Platform detection and backend factory
│       ├── base.py          # Abstract AudioBackend interface
│       ├── blackhole.py     # macOS BlackHole audio backend
│       └── wasapi.py        # Windows WASAPI loopback backend (PyAudioWPatch)
├── tests/
│   ├── test_cli.py          # CLI argument parsing tests
│   ├── test_config.py       # Config save/load and model validation tests
│   ├── test_exporter.py     # Markdown export tests
│   ├── test_properties.py   # Property-based tests (Hypothesis)
│   ├── test_recorder.py     # Recorder and backend tests
│   ├── test_summarizer.py   # Summarizer backend routing tests
│   └── test_transcriber.py  # Transcriber initialization and error tests
├── meeting_output/          # Default output directory (recordings, transcriptions, notes)
├── requirements.txt
└── README.md
```

## Output Files

All outputs go to the configured output directory (default: `meeting_output/`):

- `recordings/` — MP3 audio files
- `transcriptions/` — JSON files with timestamped segments
- `notes/` — Markdown meeting summaries

## Tests

```bash
python -m pytest tests/ -v
```

48 tests including 5 property-based tests using Hypothesis.

## License

MIT
