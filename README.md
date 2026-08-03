# Meeting Notes Generator

Record meetings, transcribe audio with OpenAI Whisper, and generate structured meeting notes using your choice of LLM backend. It captures both microphone and system audio simultaneously on Windows via WASAPI loopback, so you get both sides of any virtual meeting. You can also import existing audio or video files for transcription. The app runs as a browser-based web UI with autopilot and manual modes, or as a CLI for scripting and automation.

## Features

- **Audio Recording** — Captures microphone + system audio (WASAPI loopback on Windows)
- **Audio/Video File Import** — Load existing audio or video files; video audio is extracted automatically via ffmpeg
- **Transcription** — Optional, toggled in Settings. Local speech-to-text using OpenAI Whisper (tiny → large models), or online via the OpenAI Whisper API; output is standard `.srt` (SubRip) with timestamps, shown in the web UI and downloadable
- **AI Summarization** — Generates structured meeting notes (key points, action items, decisions, next steps)
- **Multiple LLM Backends** — OpenAI, Google Gemini, Anthropic Claude, AWS Bedrock, Ollama (local), OpenRouter (100+ hosted models)
- **Web UI** — Browser-based interface with autopilot/manual modes, progress tracking, and downloadable outputs
- **Window Screenshot Capture** — Optionally captures periodic screenshots of a selected application window during recording, with a live preview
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
pip install openai              # OpenAI summarization + online (Whisper API) transcription; also used by OpenRouter
pip install google-generativeai # Gemini
pip install anthropic           # Claude
pip install boto3               # AWS Bedrock (IAM auth)
pip install requests            # Bedrock API key / Ollama
```

### Run the Web UI

```bash
python -m meeting_recorder.cli web --port 5050
```

Open http://127.0.0.1:5050 in your browser.

On Windows, if ffmpeg isn't found, refresh your PATH first:
```powershell
$env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User"); python -m meeting_recorder.cli web --port 5050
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

- **Autopilot** — Click record, stop, and the app automatically transcribes (if enabled) and summarizes
- **Manual** — Step through each stage: record → transcribe → summarize, with controls at each step

You can also load an existing audio or video file directly (mp3, wav, mp4, mkv, avi, mov, etc.). Video files have their audio extracted automatically.

Settings (LLM backend, API keys, Whisper model, output directory) are on a separate settings page accessible via the ⚙️ gear icon.

### Transcription

Audio transcription is on by default and toggled on the Settings page (**Enable Audio Transcription**). When enabled, choose a method:

- **Local (Whisper)** — runs OpenAI's Whisper model on-device (tiny → large), no network or API key required
- **Online (OpenAI Whisper API)** — sends audio to OpenAI's hosted Whisper API; requires an OpenAI API key

If transcription is disabled, recording/loading a file just saves the audio — since summarization requires a transcript, it's skipped too. When enabled, output is standard `.srt` (SubRip) text with numbered, timestamped blocks, shown in the Transcript box on the main page and downloadable; a copy is also saved to `meeting_output/transcriptions/<name>.srt` alongside the JSON export.

## LLM Backends

| Backend | Auth | Notes |
|---------|------|-------|
| OpenAI | API key | Configurable model ID and endpoint |
| Gemini | API key | Google Generative AI |
| Claude | API key | Configurable endpoint (Anthropic direct or custom) |
| Bedrock | API key (recommended) or IAM credentials | Uses inference profile IDs (e.g. `us.anthropic.claude-sonnet-4-20250514-v1:0`) |
| Ollama | None (local network) | Configurable host and model |
| OpenRouter | API key | OpenAI-API-compatible; access 100+ hosted models via namespaced IDs (e.g. `openai/gpt-4o-mini`, `anthropic/claude-sonnet-4`, `meta-llama/llama-3.1-70b-instruct`); uses the `openai` package |

Transcription backends are configured separately (see [Transcription](#transcription)) — the LLM backend above is only used for summarization.

## Platform Setup Guide

### Windows

1. Install Python 3.11+ from [python.org](https://www.python.org/downloads/) or via `winget install Python.Python.3.13`.

2. Install ffmpeg (required by Whisper and for video audio extraction):
   ```powershell
   winget install Gyan.FFmpeg
   ```
   After installing, refresh your PATH or restart your terminal:
   ```powershell
   $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")
   ```

3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
   This includes `PyAudioWPatch`, which provides WASAPI loopback for capturing system audio (what's playing through your speakers). No extra audio driver is needed on Windows.

4. If `PyAudioWPatch` fails to capture system audio, the backend falls back to Stereo Mix. You can enable Stereo Mix in Sound Settings → Recording Devices → right-click → Show Disabled Devices → enable Stereo Mix.

### macOS

1. Install Python 3.11+ via [Homebrew](https://brew.sh/) or [python.org](https://www.python.org/downloads/):
   ```bash
   brew install python
   ```

2. Install ffmpeg:
   ```bash
   brew install ffmpeg
   ```

3. Install [BlackHole](https://existential.audio/blackhole/) (virtual audio driver for capturing system audio):
   ```bash
   brew install blackhole-2ch
   ```
   **You must reboot after installing** — the virtual driver won't appear in the
   device list until you do.

   > **Why BlackHole is required on macOS:** unlike Windows (WASAPI loopback),
   > macOS provides no way to capture audio directly from an output device —
   > speakers and headphones have zero input channels. BlackHole is a virtual
   > *input* device that receives the system audio you route into it, which the
   > app can then capture. Your microphone is captured independently and works
   > without BlackHole.

4. Set up a Multi-Output Device so audio plays to your speakers/headphones **and**
   BlackHole at the same time (so you hear the meeting while the app captures it):
   - Open **Audio MIDI Setup** (search in Spotlight)
   - Click the **+** button at the bottom left → **Create Multi-Output Device**
   - Check both your listening device (speakers/headphones) and **BlackHole 2ch**
   - Set **Primary Device** to your real listening device (not BlackHole)
   - Enable **Drift Correction** on the BlackHole row (keeps the two in sync)
   - Right-click the Multi-Output Device → **Use This Device For Sound Output**

   When recording, set the app's **System Audio** source to **BlackHole 2ch** and
   keep your Mac's output on the Multi-Output Device.

   **Changing setups (dock / headphones / speakers):** a Multi-Output Device
   references specific physical devices, so create one named preset per common
   scenario rather than cramming everything into one:
   - `Record – Laptop Speakers` (MacBook speakers + BlackHole)
   - `Record – Dock` (dock/monitor output + BlackHole)
   - `Record – Headphones` (headphones + BlackHole)

   Switch between them quickly by Option-clicking the sound icon in the menu bar.
   This is more reliable than selecting every output in a single device, where a
   disconnected member can cause drift or dropouts.

   > Note: while a Multi-Output Device is your output, the volume keys won't work
   > — adjust volume on the physical device, or switch output back when you're not
   > recording.

5. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
   Note: `PyAudioWPatch` in `requirements.txt` is Windows-only and will be skipped or can be safely ignored on macOS. The app auto-detects your platform and uses the BlackHole backend instead.

6. If you get a `portaudio` error when installing `sounddevice`, install it first:
   ```bash
   brew install portaudio
   ```

## Project Structure

```
meeting-notes-generator/
├── meeting_recorder/
│   ├── __init__.py
│   ├── audio_monitor.py      # Real-time mic/system audio level monitoring
│   ├── cli.py               # CLI entry point (record, transcribe, summarize, run, config, web)
│   ├── config.py            # AppConfig dataclass with JSON persistence
│   ├── exceptions.py        # Custom exception classes
│   ├── exporter.py          # Markdown export for meeting notes
│   ├── models.py            # Data models (TranscriptionResult, MeetingNotes, etc.)
│   ├── recorder.py          # Audio recorder (mic + system audio capture)
│   ├── screenshot.py        # Periodic window screenshot capture
│   ├── summarizer.py        # LLM summarization (5 backends)
│   ├── transcriber.py       # Local (Whisper) and online (OpenAI API) transcription, with chunking
│   ├── web.py               # Flask web UI with REST API
│   └── backends/
│       ├── __init__.py      # Platform detection and backend factory
│       ├── base.py          # Abstract AudioBackend interface
│       ├── blackhole.py     # macOS BlackHole audio backend
│       └── wasapi.py        # Windows WASAPI loopback backend (PyAudioWPatch)
├── meeting_output/          # Default output directory (recordings, transcriptions, notes)
├── requirements.txt
├── run.sh                   # Convenience launcher for the web UI (macOS/Linux)
└── README.md
```

## Output Files

All outputs go to the configured output directory (default: `meeting_output/`):

- `recordings/` — MP3 audio files
- `transcriptions/` — JSON files with timestamped segments, plus `.srt` subtitle files
- `notes/` — Markdown meeting summaries

## License

MIT
