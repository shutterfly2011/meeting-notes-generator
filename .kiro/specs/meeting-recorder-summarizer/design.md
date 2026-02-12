# Design Document: Meeting Recording and Summarization Program

## Overview

This document describes the technical design for a Python application that records desktop audio (microphone and system audio), transcribes recordings using OpenAI Whisper, and generates structured meeting notes via AI-powered summarization. The system supports Windows and macOS, provides both CLI and optional GUI interfaces, and stores all outputs (MP3 recordings, JSON transcriptions, Markdown notes) in a configurable output directory.

The application is structured as a set of loosely coupled modules — Recorder, Transcriber, Summarizer, and Exporter — orchestrated by CLI commands or a GUI frontend. Each module operates on well-defined data models and communicates through typed Python dataclasses.

## Architecture

```mermaid
graph TD
    subgraph User Interface
        CLI[CLI - argparse]
        GUI[GUI - tkinter Optional]
    end

    subgraph Core Modules
        REC[Recorder]
        TRANS[Transcriber]
        SUM[Summarizer]
        EXP[Exporter]
    end

    subgraph Platform Layer
        WIN[Windows WASAPI Backend]
        MAC[macOS BlackHole Backend]
    end

    subgraph External Dependencies
        WHISPER[OpenAI Whisper]
        LLM[LLM API / Local Model]
        FFMPEG[ffmpeg]
    end

    CLI --> REC
    CLI --> TRANS
    CLI --> SUM
    CLI --> EXP
    GUI --> REC
    GUI --> TRANS
    GUI --> SUM
    GUI --> EXP

    REC --> WIN
    REC --> MAC
    REC --> MP3[MP3 File]

    TRANS --> WHISPER
    TRANS --> FFMPEG
    TRANS --> JSON[JSON Transcription]

    SUM --> LLM
    SUM --> NOTES[Meeting Notes]

    EXP --> MD[Markdown File]
```

The pipeline flow for a full "run" command:

```mermaid
sequenceDiagram
    participant User
    participant CLI
    participant Recorder
    participant Transcriber
    participant Summarizer
    participant Exporter

    User->>CLI: run --output-dir ./meetings
    CLI->>Recorder: start_recording()
    Note over Recorder: Capturing mic + system audio
    User->>CLI: [Enter to stop]
    CLI->>Recorder: stop_recording()
    Recorder-->>CLI: MP3 file path
    CLI->>Transcriber: transcribe(mp3_path, model="base")
    Transcriber-->>CLI: TranscriptionResult
    CLI->>Summarizer: summarize(transcription)
    Summarizer-->>CLI: MeetingNotes
    CLI->>Exporter: export(notes, transcription, output_dir)
    Exporter-->>CLI: Markdown file path
    CLI-->>User: Done! Notes saved to ./meetings/notes.md
```

## Components and Interfaces

### 1. Recorder Module (`meeting_recorder/recorder.py`)

Responsible for capturing audio from microphone and system audio sources, mixing them, and saving as MP3.

```python
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
import time

@dataclass
class RecorderConfig:
    sample_rate: int = 16000
    channels: int = 1
    bit_depth: int = 16
    output_dir: Path = Path("meeting_output")

class Recorder:
    def __init__(self, config: RecorderConfig):
        """Initialize recorder with platform-specific backend."""
        ...

    def start(self) -> None:
        """Start recording from microphone and system audio."""
        ...

    def stop(self) -> Path:
        """Stop recording and return path to the saved MP3 file."""
        ...

    def get_duration(self) -> float:
        """Return current recording duration in seconds."""
        ...

    @staticmethod
    def detect_platform() -> str:
        """Return 'windows' or 'macos'. Raise error for unsupported platforms."""
        ...

    @staticmethod
    def list_audio_devices() -> list[dict]:
        """List available audio input devices."""
        ...
```

### 2. Platform Audio Backends (`meeting_recorder/backends/`)

Each platform backend implements a common interface for audio capture.

```python
from abc import ABC, abstractmethod
import numpy as np

class AudioBackend(ABC):
    @abstractmethod
    def open_mic_stream(self) -> None:
        """Open microphone capture stream."""
        ...

    @abstractmethod
    def open_system_stream(self) -> None:
        """Open system audio capture stream."""
        ...

    @abstractmethod
    def read_chunk(self) -> np.ndarray:
        """Read a chunk of mixed audio data."""
        ...

    @abstractmethod
    def close(self) -> None:
        """Close all audio streams."""
        ...

class WasapiBackend(AudioBackend):
    """Windows WASAPI loopback implementation."""
    ...

class BlackHoleBackend(AudioBackend):
    """macOS BlackHole virtual audio device implementation."""
    ...
```

### 3. Transcriber Module (`meeting_recorder/transcriber.py`)

Handles audio-to-text conversion using Whisper, including chunking for long recordings and serialization.

```python
from dataclasses import dataclass, field
from pathlib import Path
import json

@dataclass
class TranscriptionSegment:
    start: float
    end: float
    text: str

@dataclass
class TranscriptionResult:
    segments: list[TranscriptionSegment]
    full_text: str
    language: str
    model_size: str

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        ...

    @classmethod
    def from_dict(cls, data: dict) -> "TranscriptionResult":
        """Create from dictionary (JSON deserialization)."""
        ...

    def to_json(self, path: Path) -> None:
        """Serialize to JSON file."""
        ...

    @classmethod
    def from_json(cls, path: Path) -> "TranscriptionResult":
        """Deserialize from JSON file."""
        ...

VALID_MODEL_SIZES = ("tiny", "base", "small", "medium", "large")
DEFAULT_MODEL_SIZE = "base"
CHUNK_DURATION_SECONDS = 1800  # 30 minutes per chunk

class Transcriber:
    def __init__(self, model_size: str = DEFAULT_MODEL_SIZE):
        """Load Whisper model of specified size."""
        ...

    def transcribe(self, audio_path: Path) -> TranscriptionResult:
        """Transcribe an audio file, chunking if necessary."""
        ...

    def _transcribe_chunk(self, audio_path: Path, offset: float) -> list[TranscriptionSegment]:
        """Transcribe a single audio chunk with timestamp offset."""
        ...

    def _split_audio(self, audio_path: Path) -> list[Path]:
        """Split audio into chunks if it exceeds the processing limit."""
        ...
```

### 4. Summarizer Module (`meeting_recorder/summarizer.py`)

Generates structured meeting notes from transcription text using an LLM.

```python
from dataclasses import dataclass, field
from typing import Optional

@dataclass
class MeetingNotes:
    title: str
    date: str
    key_points: list[str]
    action_items: list[str]
    decisions: list[str]
    next_steps: list[str]

class Summarizer:
    def __init__(self, backend: str = "openai"):
        """Initialize summarizer with specified backend (openai, local)."""
        ...

    def summarize(self, transcription: "TranscriptionResult") -> MeetingNotes:
        """Generate meeting notes from transcription."""
        ...

    def _build_prompt(self, text: str) -> str:
        """Build the summarization prompt."""
        ...
```

### 5. Exporter Module (`meeting_recorder/exporter.py`)

Formats and writes meeting notes to Markdown files.

```python
from pathlib import Path

class Exporter:
    @staticmethod
    def to_markdown(notes: "MeetingNotes", transcription: "TranscriptionResult") -> str:
        """Format meeting notes and transcription as a Markdown string."""
        ...

    @staticmethod
    def save(content: str, path: Path) -> Path:
        """Write Markdown content to file. Returns the written path."""
        ...
```

### 6. CLI Module (`meeting_recorder/cli.py`)

Provides the command-line interface using argparse.

```python
import argparse

def create_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser with record, transcribe, summarize, run subcommands."""
    ...

def cmd_record(args: argparse.Namespace) -> None:
    """Handle the 'record' command."""
    ...

def cmd_transcribe(args: argparse.Namespace) -> None:
    """Handle the 'transcribe' command."""
    ...

def cmd_summarize(args: argparse.Namespace) -> None:
    """Handle the 'summarize' command."""
    ...

def cmd_run(args: argparse.Namespace) -> None:
    """Handle the 'run' command (full pipeline)."""
    ...

def main() -> None:
    """Entry point."""
    ...
```

### 7. GUI Module (`meeting_recorder/gui.py`) — Optional

```python
import tkinter as tk
from pathlib import Path

class MeetingRecorderGUI:
    def __init__(self):
        """Initialize the GUI window with controls and settings."""
        ...

    def _create_controls(self) -> None:
        """Create start/stop, progress, and export controls."""
        ...

    def _create_settings_panel(self) -> None:
        """Create settings panel for output dir, model size, audio device."""
        ...

    def _on_record_toggle(self) -> None:
        """Handle start/stop recording button click."""
        ...

    def _on_export(self) -> None:
        """Handle export button click."""
        ...

    def _load_settings(self) -> dict:
        """Load persisted settings from config file."""
        ...

    def _save_settings(self) -> None:
        """Persist current settings to config file."""
        ...

    def run(self) -> None:
        """Start the GUI event loop."""
        ...
```

### 8. Configuration (`meeting_recorder/config.py`)

Shared configuration management.

```python
from dataclasses import dataclass, field
from pathlib import Path
import json

@dataclass
class AppConfig:
    output_dir: Path = Path("meeting_output")
    model_size: str = "base"
    audio_device: Optional[str] = None
    summarizer_backend: str = "openai"

    def save(self, path: Path) -> None:
        """Persist config to JSON file."""
        ...

    @classmethod
    def load(cls, path: Path) -> "AppConfig":
        """Load config from JSON file."""
        ...
```

## Data Models

### TranscriptionSegment
| Field | Type | Description |
|-------|------|-------------|
| start | float | Segment start time in seconds |
| end | float | Segment end time in seconds |
| text | str | Transcribed text for this segment |

### TranscriptionResult
| Field | Type | Description |
|-------|------|-------------|
| segments | list[TranscriptionSegment] | Ordered list of transcription segments |
| full_text | str | Complete transcription text |
| language | str | Detected/set language code (e.g., "en") |
| model_size | str | Whisper model size used |

### MeetingNotes
| Field | Type | Description |
|-------|------|-------------|
| title | str | Meeting title (extracted or generated) |
| date | str | Meeting date (ISO 8601 format) |
| key_points | list[str] | Key discussion points |
| action_items | list[str] | Action items extracted from discussion |
| decisions | list[str] | Decisions made during meeting |
| next_steps | list[str] | Next steps identified |

### AppConfig
| Field | Type | Default | Description |
|-------|------|---------|-------------|
| output_dir | Path | "meeting_output" | Directory for all output files |
| model_size | str | "base" | Whisper model size |
| audio_device | Optional[str] | None | Preferred audio input device |
| summarizer_backend | str | "openai" | Summarization backend |

### File Output Structure

```
{output_dir}/
├── recordings/
│   └── meeting_2024-01-15_143022.mp3
├── transcriptions/
│   └── meeting_2024-01-15_143022.json
└── notes/
    └── meeting_2024-01-15_143022.md
```

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Transcription segment ordering invariant

*For any* TranscriptionResult (whether produced from a single audio file or merged from multiple chunks), every segment must satisfy `start <= end`, and the sequence of segments must be in monotonically non-decreasing order by start time (i.e., `segments[i].start <= segments[i+1].start` for all consecutive pairs).

**Validates: Requirements 3.2, 3.7**

### Property 2: Audio chunking correctness

*For any* audio duration greater than zero and a given chunk duration limit, splitting the audio should produce exactly `ceil(duration / chunk_limit)` chunks, and the sum of all chunk durations should equal the original audio duration (within floating-point tolerance).

**Validates: Requirements 3.6**

### Property 3: MeetingNotes structural completeness

*For any* MeetingNotes object produced by the Summarizer, the object must have a non-empty title, a non-empty date, and all list fields (key_points, action_items, decisions, next_steps) must be present (not None). The lists may be empty but must exist.

**Validates: Requirements 4.1**

### Property 4: Markdown export completeness

*For any* MeetingNotes and TranscriptionResult pair, the Markdown string produced by the Exporter must contain the meeting title, date, all key points, all action items, all decisions, all next steps, and the full transcription text as an appendix.

**Validates: Requirements 5.1, 5.3**

### Property 5: Transcription serialization round-trip

*For any* valid TranscriptionResult object, serializing it to JSON and then deserializing the JSON back should produce a TranscriptionResult that is equivalent to the original (same segments with same start/end/text values, same full_text, same language, same model_size).

**Validates: Requirements 8.3**

## Error Handling

### Recorder Errors

| Error Condition | Behavior | Requirements |
|----------------|----------|--------------|
| Audio device unavailable | Raise `AudioDeviceError` with device name and available alternatives | 1.5 |
| Platform not supported | Raise `UnsupportedPlatformError` with OS name | 2.3 |
| Platform backend missing | Raise `DependencyError` with install instructions (e.g., "Install BlackHole for macOS system audio") | 2.3 |
| No audio detected | Produce valid silent MP3 (not an error) | 1.6 |

### Transcriber Errors

| Error Condition | Behavior | Requirements |
|----------------|----------|--------------|
| Invalid/corrupted audio file | Raise `AudioFileError` with file path and detected issue | 3.9 |
| Invalid model size | Raise `ValueError` listing valid model sizes | 3.3 |
| Whisper model load failure | Raise `ModelLoadError` with model size and system requirements | 3.1 |

### Summarizer Errors

| Error Condition | Behavior | Requirements |
|----------------|----------|--------------|
| LLM API unavailable | Raise `SummarizerBackendError` with backend name and connection details | 4.5 |
| API rate limit / timeout | Raise `SummarizerBackendError` with retry suggestion | 4.5 |

### Exporter Errors

| Error Condition | Behavior | Requirements |
|----------------|----------|--------------|
| Output path not writable | Raise `ExportError` with path and permission details | 5.4 |
| Output directory doesn't exist | Create the directory automatically, raise `ExportError` only if creation fails | 5.2 |

### CLI Errors

| Error Condition | Behavior | Requirements |
|----------------|----------|--------------|
| Invalid arguments | Display argparse usage message and exit with code 1 | 6.7 |
| Missing required file | Display error message with expected file path | 6.2, 6.3 |

All custom exceptions inherit from a base `MeetingRecorderError` class:

```python
class MeetingRecorderError(Exception):
    """Base exception for meeting recorder application."""
    pass

class AudioDeviceError(MeetingRecorderError):
    pass

class UnsupportedPlatformError(MeetingRecorderError):
    pass

class DependencyError(MeetingRecorderError):
    pass

class AudioFileError(MeetingRecorderError):
    pass

class ModelLoadError(MeetingRecorderError):
    pass

class SummarizerBackendError(MeetingRecorderError):
    pass

class ExportError(MeetingRecorderError):
    pass
```

## Testing Strategy

### Dual Testing Approach

The project uses both unit tests and property-based tests for comprehensive coverage:

- **Unit tests**: Verify specific examples, edge cases, error conditions, and integration points
- **Property tests**: Verify universal properties across randomly generated inputs

### Property-Based Testing

**Library**: [Hypothesis](https://hypothesis.readthedocs.io/) — the standard property-based testing library for Python.

**Configuration**:
- Minimum 100 examples per property test (`@settings(max_examples=100)`)
- Each property test is tagged with a comment referencing the design property
- Tag format: `# Feature: meeting-recorder-summarizer, Property N: <property title>`

**Properties to implement**:

| Property | Test Description | Design Reference |
|----------|-----------------|------------------|
| 1 | Generate random TranscriptionResult objects and verify segment ordering invariant | Property 1: Transcription segment ordering invariant |
| 2 | Generate random audio durations and chunk limits, verify chunk count and total duration | Property 2: Audio chunking correctness |
| 3 | Generate random MeetingNotes from Summarizer (mocked LLM), verify structural completeness | Property 3: MeetingNotes structural completeness |
| 4 | Generate random MeetingNotes + TranscriptionResult, export to Markdown, verify all content present | Property 4: Markdown export completeness |
| 5 | Generate random TranscriptionResult, serialize to JSON, deserialize, verify equivalence | Property 5: Transcription serialization round-trip |

### Unit Testing

**Framework**: pytest

**Unit test focus areas**:
- RecorderConfig defaults (sample rate, channels, bit depth) — Req 1.3
- Platform detection returns correct backend — Req 2.1, 2.2
- Error messages for unavailable devices — Req 1.5
- Error messages for missing platform backends — Req 2.3
- Whisper model size validation — Req 3.3, 3.4, 3.5
- Language set to English — Req 3.8
- Corrupted audio file error handling — Req 3.9
- Empty action items edge case — Req 4.4
- Summarizer backend unavailable error — Req 4.5
- File export to correct path — Req 5.2
- Unwritable path error — Req 5.4
- CLI parser recognizes all subcommands — Req 6.1–6.5
- CLI default output directory — Req 6.9
- CLI invalid arguments produce usage message — Req 6.7

### Test File Structure

```
tests/
├── test_recorder.py          # Recorder unit tests (mocked backends)
├── test_transcriber.py        # Transcriber unit + property tests
├── test_summarizer.py         # Summarizer unit tests (mocked LLM)
├── test_exporter.py           # Exporter unit + property tests
├── test_cli.py                # CLI parser tests
├── test_config.py             # AppConfig tests
└── test_properties.py         # All property-based tests in one file
```
