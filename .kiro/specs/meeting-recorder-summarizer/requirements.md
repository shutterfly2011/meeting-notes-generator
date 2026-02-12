# Requirements Document

## Introduction

This document defines the requirements for a Python-based Meeting Recording and Summarization Program. The system captures desktop audio (microphone and system audio), transcribes recordings using OpenAI Whisper, and generates structured meeting notes with AI-powered summarization. The application provides a CLI interface for controlling recording sessions and managing output.

## Glossary

- **Recorder**: The audio recording component responsible for capturing microphone and system audio streams
- **Transcriber**: The component that converts recorded audio files into timestamped text using OpenAI Whisper
- **Summarizer**: The component that processes transcription text and produces structured meeting notes
- **Meeting_Notes**: The structured output document containing title, date, key points, action items, decisions, and next steps
- **Audio_Chunk**: A segment of audio split from a longer recording to fit within Whisper model processing limits
- **Session**: A single recording period from start to stop, producing one audio file
- **MP3_File**: An MPEG Audio Layer III file used as the audio storage format for compact file size
- **Output_Directory**: The configurable directory where all generated files (recordings, transcriptions, notes) are stored
- **CLI**: The command-line interface through which users interact with the system
- **GUI**: The optional graphical user interface providing visual controls for recording, transcription, and summarization

## Requirements

### Requirement 1: Audio Recording

**User Story:** As a meeting participant, I want to record all desktop audio including microphone and system audio, so that I can capture the full meeting conversation for later transcription.

#### Acceptance Criteria

1. WHEN a user starts a recording session, THE Recorder SHALL capture microphone input audio and save it to an MP3_File
2. WHEN a user starts a recording session, THE Recorder SHALL capture system audio (speakers/application audio) and save it to an MP3_File
3. WHEN recording audio, THE Recorder SHALL use a sample rate of 16kHz, mono channel, and 16-bit depth
4. WHEN a user stops a recording session, THE Recorder SHALL finalize the MP3_File and store it in the Output_Directory
5. IF the selected audio device is unavailable, THEN THE Recorder SHALL return a descriptive error message identifying the missing device
6. IF no audio input is detected for the duration of a session, THEN THE Recorder SHALL produce a valid but silent MP3_File
7. WHILE a recording session is active, THE Recorder SHALL provide a mechanism to query the current recording duration

### Requirement 2: Platform-Specific Audio Capture

**User Story:** As a user on any major desktop operating system, I want the recorder to work on my platform, so that I can use the tool regardless of my OS.

#### Acceptance Criteria

1. WHEN running on Windows, THE Recorder SHALL use WASAPI loopback for system audio capture
2. WHEN running on macOS, THE Recorder SHALL use a virtual audio device (BlackHole) for system audio capture
3. IF the required platform-specific audio backend is not available, THEN THE Recorder SHALL return an error message describing the missing dependency and how to install it

### Requirement 3: Audio Transcription

**User Story:** As a meeting participant, I want to transcribe recorded audio into text, so that I have a searchable written record of the meeting.

#### Acceptance Criteria

1. WHEN a valid MP3_File is provided, THE Transcriber SHALL produce a text transcription of the audio content
2. WHEN transcribing audio, THE Transcriber SHALL generate timestamps for each transcribed segment
3. THE Transcriber SHALL support Whisper model sizes: tiny, base, small, medium, and large
4. WHEN a user specifies a Whisper model size, THE Transcriber SHALL use that model for transcription
5. WHEN no model size is specified, THE Transcriber SHALL default to the "base" model
6. WHEN a recording exceeds the Whisper model processing limit, THE Transcriber SHALL split the audio into Audio_Chunks and transcribe each chunk sequentially
7. WHEN transcribing chunked audio, THE Transcriber SHALL merge chunk transcriptions into a single continuous transcript with correct timestamps
8. THE Transcriber SHALL set the transcription language to English to optimize accuracy for English speech with non-native accents
9. IF a provided audio file is corrupted or in an unsupported format, THEN THE Transcriber SHALL return a descriptive error message
10. WHEN transcribing audio containing non-native English speakers, THE Transcriber SHALL produce accurate transcriptions by leveraging Whisper language model capabilities for accented English speech

### Requirement 4: Meeting Summarization

**User Story:** As a meeting participant, I want to generate structured meeting notes from a transcription, so that I can quickly review key points without reading the full transcript.

#### Acceptance Criteria

1. WHEN a transcription is provided, THE Summarizer SHALL generate Meeting_Notes containing: meeting title, date, key discussion points, action items, decisions, and next steps
2. WHEN generating Meeting_Notes, THE Summarizer SHALL extract and list all action items mentioned in the transcription
3. WHEN generating Meeting_Notes, THE Summarizer SHALL extract and list all decisions mentioned in the transcription
4. WHEN a transcription contains no identifiable action items, THE Summarizer SHALL produce Meeting_Notes with an empty action items section
5. IF the summarization backend (API or local model) is unavailable, THEN THE Summarizer SHALL return a descriptive error message

### Requirement 5: Meeting Notes Output

**User Story:** As a meeting participant, I want to view and export my meeting notes in a readable format, so that I can share them with colleagues.

#### Acceptance Criteria

1. THE Meeting_Notes SHALL be formatted as a Markdown document
2. WHEN a user requests export, THE system SHALL save the Meeting_Notes to a file in the Output_Directory, or at a user-specified path
3. WHEN exporting Meeting_Notes, THE system SHALL include the full transcription as an appendix section in the output file
4. IF the specified export path is not writable, THEN THE system SHALL return a descriptive error message

### Requirement 6: Command-Line Interface

**User Story:** As a developer, I want to control the recording, transcription, and summarization through a CLI, so that I can integrate it into my workflow and scripts.

#### Acceptance Criteria

1. THE CLI SHALL provide a "record" command that starts and stops a recording Session
2. THE CLI SHALL provide a "transcribe" command that accepts an MP3_File path and produces a transcription
3. THE CLI SHALL provide a "summarize" command that accepts a transcription file path and produces Meeting_Notes
4. THE CLI SHALL provide a "run" command that performs recording, transcription, and summarization in sequence
5. WHEN the "transcribe" command is invoked, THE CLI SHALL accept an optional "--model" argument to select the Whisper model size
6. WHEN any command is executing a long-running operation, THE CLI SHALL display progress information to the user
7. IF a command receives invalid arguments, THEN THE CLI SHALL display a usage message describing the correct arguments
8. THE CLI SHALL accept an "--output-dir" argument to configure the Output_Directory for all generated files
9. WHEN no "--output-dir" argument is provided, THE CLI SHALL default the Output_Directory to a "meeting_output" folder in the current working directory

### Requirement 7: Graphical User Interface (Optional)

**User Story:** As a non-technical user, I want a graphical interface to control recording and view meeting notes, so that I can use the tool without command-line knowledge.

#### Acceptance Criteria

1. WHERE the GUI option is enabled, THE GUI SHALL provide a start/stop button to control recording sessions
2. WHERE the GUI option is enabled, WHILE a recording session is active, THE GUI SHALL display a real-time recording indicator showing elapsed time
3. WHERE the GUI option is enabled, WHEN transcription or summarization is in progress, THE GUI SHALL display a progress indicator
4. WHERE the GUI option is enabled, WHEN Meeting_Notes are generated, THE GUI SHALL display the notes in a readable view
5. WHERE the GUI option is enabled, THE GUI SHALL provide an export button to save Meeting_Notes to a user-selected file path
6. WHERE the GUI option is enabled, THE GUI SHALL provide a settings panel to configure the Output_Directory, Whisper model size, and audio input device
7. WHERE the GUI option is enabled, WHEN settings are changed, THE GUI SHALL persist the configuration for future sessions

### Requirement 8: Transcription Serialization

**User Story:** As a developer, I want transcription data to be saved and loaded from disk, so that I can reuse transcriptions without re-running Whisper.

#### Acceptance Criteria

1. WHEN a transcription is complete, THE Transcriber SHALL serialize the transcription result (text, timestamps, language) to a JSON file
2. WHEN a JSON transcription file is provided, THE Transcriber SHALL deserialize it into a transcription object
3. FOR ALL valid transcription objects, serializing then deserializing SHALL produce an equivalent transcription object (round-trip property)
