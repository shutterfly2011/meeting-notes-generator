# Implementation Plan: Meeting Recording and Summarization Program

## Overview

Incremental implementation of the meeting recorder-summarizer in Python. Each task builds on the previous, starting with data models and core logic, then layering on modules, CLI, and optional GUI. Property-based tests validate correctness properties from the design document.

## Tasks

- [x] 1. Set up project structure and dependencies
  - Create `meeting_recorder/` package with `__init__.py`
  - Create `meeting_recorder/exceptions.py` with the custom exception hierarchy (`MeetingRecorderError`, `AudioDeviceError`, `UnsupportedPlatformError`, `DependencyError`, `AudioFileError`, `ModelLoadError`, `SummarizerBackendError`, `ExportError`)
  - Create `pyproject.toml` or `requirements.txt` with dependencies: `sounddevice`, `pydub`, `openai-whisper`, `hypothesis`, `pytest`, `numpy`
  - Create `tests/` directory with `__init__.py`
  - _Requirements: All_

- [x] 2. Implement data models and configuration
  - [x] 2.1 Create data models (`meeting_recorder/models.py`)
    - Implement `TranscriptionSegment`, `TranscriptionResult`, and `MeetingNotes` dataclasses
    - Implement `to_dict()` and `from_dict()` methods on `TranscriptionResult`
    - Implement `to_json()` and `from_json()` serialization methods on `TranscriptionResult`
    - _Requirements: 3.2, 8.1, 8.2, 8.3_

  - [x]* 2.2 Write property test: Transcription serialization round-trip
    - **Property 5: Transcription serialization round-trip**
    - Generate random `TranscriptionResult` objects using Hypothesis, serialize to JSON, deserialize, and verify equivalence
    - Use `@settings(max_examples=100)`
    - **Validates: Requirements 8.3**

  - [x] 2.3 Implement `AppConfig` (`meeting_recorder/config.py`)
    - Implement `AppConfig` dataclass with defaults (output_dir, model_size, audio_device, summarizer_backend)
    - Implement `save()` and `load()` methods for JSON persistence
    - _Requirements: 6.8, 6.9, 7.6, 7.7_

  - [x]* 2.4 Write unit tests for data models and config
    - Test `RecorderConfig` defaults (16kHz, mono, 16-bit)
    - Test `AppConfig` save/load round-trip
    - Test `TranscriptionResult.from_dict()` with invalid data raises appropriate errors
    - _Requirements: 1.3, 6.9_

- [x] 3. Implement Transcriber module
  - [x] 3.1 Implement audio chunking logic (`meeting_recorder/transcriber.py`)
    - Implement `_split_audio()` method that splits audio files exceeding `CHUNK_DURATION_SECONDS`
    - Implement `_merge_segments()` to combine chunk transcriptions with correct timestamp offsets
    - Define `VALID_MODEL_SIZES` and `DEFAULT_MODEL_SIZE` constants
    - _Requirements: 3.3, 3.5, 3.6, 3.7_

  - [x]* 3.2 Write property test: Audio chunking correctness
    - **Property 2: Audio chunking correctness**
    - Generate random audio durations and chunk limits, verify `ceil(duration / chunk_limit)` chunks and total duration preservation
    - Use `@settings(max_examples=100)`
    - **Validates: Requirements 3.6**

  - [x]* 3.3 Write property test: Transcription segment ordering invariant
    - **Property 1: Transcription segment ordering invariant**
    - Generate random lists of `TranscriptionSegment` from multiple chunks, merge them, and verify `start <= end` per segment and monotonically non-decreasing start times
    - Use `@settings(max_examples=100)`
    - **Validates: Requirements 3.2, 3.7**

  - [x] 3.4 Implement Whisper transcription (`meeting_recorder/transcriber.py`)
    - Implement `Transcriber.__init__()` to load Whisper model by size
    - Implement `transcribe()` method: load audio, chunk if needed, call Whisper with `language="en"`, merge results
    - Implement `_transcribe_chunk()` for single chunk processing
    - _Requirements: 3.1, 3.4, 3.8, 3.10_

  - [x]* 3.5 Write unit tests for Transcriber
    - Test model size validation (valid sizes accepted, invalid rejected with `ValueError`)
    - Test default model size is "base"
    - Test language is set to "en"
    - Test corrupted audio file raises `AudioFileError`
    - _Requirements: 3.3, 3.4, 3.5, 3.8, 3.9_

- [x] 4. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 5. Implement Recorder module
  - [x] 5.1 Implement platform detection and audio backend interface (`meeting_recorder/backends/__init__.py`, `meeting_recorder/backends/base.py`)
    - Implement `AudioBackend` abstract base class with `open_mic_stream()`, `open_system_stream()`, `read_chunk()`, `close()`
    - Implement `detect_platform()` and backend factory function
    - _Requirements: 2.1, 2.2, 2.3_

  - [x] 5.2 Implement Windows WASAPI backend (`meeting_recorder/backends/wasapi.py`)
    - Implement `WasapiBackend` using sounddevice with WASAPI loopback for system audio
    - _Requirements: 2.1_

  - [x] 5.3 Implement macOS BlackHole backend (`meeting_recorder/backends/blackhole.py`)
    - Implement `BlackHoleBackend` using sounddevice with BlackHole virtual device
    - _Requirements: 2.2_

  - [x] 5.4 Implement Recorder class (`meeting_recorder/recorder.py`)
    - Implement `start()`, `stop()`, `get_duration()` methods
    - Mix microphone and system audio streams
    - Save output as MP3 using pydub, store in `output_dir/recordings/`
    - Handle unavailable device with `AudioDeviceError`
    - Handle silent audio (produce valid silent MP3)
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7_

  - [x]* 5.5 Write unit tests for Recorder and backends
    - Test `detect_platform()` returns correct backend type (mock `sys.platform`)
    - Test unavailable device raises `AudioDeviceError` with device name
    - Test missing backend raises `DependencyError` with install instructions
    - Test `get_duration()` returns elapsed time
    - Test output file is stored in configured output directory
    - _Requirements: 1.4, 1.5, 2.1, 2.2, 2.3_

- [x] 6. Implement Summarizer module
  - [x] 6.1 Implement Summarizer (`meeting_recorder/summarizer.py`)
    - Implement `Summarizer.__init__()` with backend selection
    - Implement `summarize()` method that calls LLM and parses response into `MeetingNotes`
    - Implement `_build_prompt()` with structured prompt for extracting title, date, key points, action items, decisions, next steps
    - Handle unavailable backend with `SummarizerBackendError`
    - Handle empty action items (return MeetingNotes with empty list)
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5_

  - [x]* 6.2 Write property test: MeetingNotes structural completeness
    - **Property 3: MeetingNotes structural completeness**
    - Generate random transcriptions, pass through Summarizer (with mocked LLM), verify output has non-empty title, non-empty date, and all list fields present
    - Use `@settings(max_examples=100)`
    - **Validates: Requirements 4.1**

  - [x]* 6.3 Write unit tests for Summarizer
    - Test backend unavailable raises `SummarizerBackendError`
    - Test transcription with no action items produces empty action_items list
    - _Requirements: 4.4, 4.5_

- [x] 7. Implement Exporter module
  - [x] 7.1 Implement Exporter (`meeting_recorder/exporter.py`)
    - Implement `to_markdown()` that formats MeetingNotes as Markdown with title, date, sections for key points, action items, decisions, next steps, and a transcription appendix
    - Implement `save()` that writes to file, creating directories as needed
    - Handle unwritable paths with `ExportError`
    - _Requirements: 5.1, 5.2, 5.3, 5.4_

  - [x]* 7.2 Write property test: Markdown export completeness
    - **Property 4: Markdown export completeness**
    - Generate random MeetingNotes and TranscriptionResult, export to Markdown, verify the output contains title, date, all key points, all action items, all decisions, all next steps, and full transcription text
    - Use `@settings(max_examples=100)`
    - **Validates: Requirements 5.1, 5.3**

  - [x]* 7.3 Write unit tests for Exporter
    - Test file is saved to correct path in output directory
    - Test unwritable path raises `ExportError`
    - _Requirements: 5.2, 5.4_

- [x] 8. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 9. Implement CLI
  - [x] 9.1 Implement CLI parser and commands (`meeting_recorder/cli.py`)
    - Implement `create_parser()` with subcommands: `record`, `transcribe`, `summarize`, `run`
    - Add `--model` argument to `transcribe` and `run` subcommands
    - Add `--output-dir` argument to all subcommands with default "meeting_output"
    - Implement `cmd_record()`, `cmd_transcribe()`, `cmd_summarize()`, `cmd_run()` wiring to core modules
    - Add progress display using print statements for long-running operations
    - Implement `main()` entry point
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7, 6.8, 6.9_

  - [x]* 9.2 Write unit tests for CLI
    - Test parser recognizes all four subcommands
    - Test `--model` argument accepts valid model sizes
    - Test `--output-dir` defaults to "meeting_output"
    - Test invalid arguments produce usage message (SystemExit)
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.7, 6.8, 6.9_

- [x] 10. Implement GUI (Optional)
  - [x] 10.1 Implement GUI (`meeting_recorder/gui.py`)
    - Implement `MeetingRecorderGUI` with tkinter
    - Create start/stop recording button with real-time elapsed time indicator
    - Create progress indicator for transcription/summarization
    - Create meeting notes display area
    - Create export button with file dialog
    - Create settings panel (output directory, model size, audio device selection)
    - Implement settings persistence using `AppConfig.save()` / `AppConfig.load()`
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7_

- [x] 11. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties using Hypothesis
- Unit tests validate specific examples and edge cases using pytest
- The GUI (task 10) is optional and can be deferred
