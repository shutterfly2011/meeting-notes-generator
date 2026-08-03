"""Audio transcription module using OpenAI Whisper."""

import math
import tempfile
from pathlib import Path
from typing import Optional

from pydub import AudioSegment

from meeting_recorder.exceptions import AudioFileError, ModelLoadError
from meeting_recorder.models import TranscriptionResult, TranscriptionSegment

VALID_MODEL_SIZES = ("tiny", "base", "small", "medium", "large")
DEFAULT_MODEL_SIZE = "base"
CHUNK_DURATION_SECONDS = 1800  # 30 minutes per chunk


def _split_audio(audio_path: Path, chunk_duration_s: int = CHUNK_DURATION_SECONDS) -> list[Path]:
    """Split an audio file into chunks if it exceeds chunk_duration_s.

    Returns a list of paths to chunk files. If the audio is shorter than
    the chunk limit, returns a single-element list with the original path.
    """
    try:
        audio = AudioSegment.from_file(str(audio_path))
    except Exception as e:
        raise AudioFileError(f"Cannot read audio file '{audio_path}': {e}") from e

    duration_ms = len(audio)
    chunk_limit_ms = chunk_duration_s * 1000

    if duration_ms <= chunk_limit_ms:
        return [audio_path]

    chunks: list[Path] = []
    num_chunks = math.ceil(duration_ms / chunk_limit_ms)
    tmp_dir = Path(tempfile.mkdtemp(prefix="meeting_chunks_"))

    for i in range(num_chunks):
        start_ms = i * chunk_limit_ms
        end_ms = min((i + 1) * chunk_limit_ms, duration_ms)
        chunk = audio[start_ms:end_ms]
        chunk_path = tmp_dir / f"chunk_{i:04d}.mp3"
        chunk.export(str(chunk_path), format="mp3")
        chunks.append(chunk_path)

    return chunks


def _merge_segments(
    chunk_segments: list[list[TranscriptionSegment]],
    chunk_offsets: list[float],
) -> list[TranscriptionSegment]:
    """Merge transcription segments from multiple chunks with correct timestamp offsets.

    Each chunk's segments get their timestamps shifted by the corresponding offset.
    The result is a flat list of segments in chronological order.
    """
    merged: list[TranscriptionSegment] = []
    for segments, offset in zip(chunk_segments, chunk_offsets):
        for seg in segments:
            merged.append(
                TranscriptionSegment(
                    start=seg.start + offset,
                    end=seg.end + offset,
                    text=seg.text,
                )
            )
    return merged


class Transcriber:
    """Transcribes audio files using OpenAI Whisper."""

    def __init__(self, model_size: str = DEFAULT_MODEL_SIZE):
        """Load Whisper model of specified size.

        Args:
            model_size: One of 'tiny', 'base', 'small', 'medium', 'large'.

        Raises:
            ValueError: If model_size is not valid.
            ModelLoadError: If the model fails to load.
        """
        if model_size not in VALID_MODEL_SIZES:
            raise ValueError(
                f"Invalid model size '{model_size}'. "
                f"Valid sizes: {', '.join(VALID_MODEL_SIZES)}"
            )
        self.model_size = model_size
        self._model = None  # Lazy-loaded on first transcribe call

    def is_model_cached(self) -> bool:
        """Check if the Whisper model is already downloaded locally."""
        if self._model is not None:
            return True
        try:
            import os
            # Whisper caches models in ~/.cache/whisper/ by default
            # or in the XDG_CACHE_HOME/whisper/ directory
            cache_dir = os.path.join(
                os.getenv("XDG_CACHE_HOME", os.path.join(os.path.expanduser("~"), ".cache")),
                "whisper",
            )
            model_file = os.path.join(cache_dir, f"{self.model_size}.pt")
            return os.path.exists(model_file)
        except Exception:
            return False

    def ensure_model(self) -> None:
        """Download and load the Whisper model if not already loaded."""
        self._ensure_model()

    def _ensure_model(self) -> None:
        """Load the Whisper model if not already loaded."""
        if self._model is not None:
            return
        try:
            import whisper
            self._model = whisper.load_model(self.model_size)
        except Exception as e:
            raise ModelLoadError(
                f"Failed to load Whisper model '{self.model_size}': {e}"
            ) from e

    def transcribe(self, audio_path: Path) -> TranscriptionResult:
        """Transcribe an audio file, chunking if necessary.

        Args:
            audio_path: Path to the audio file.

        Returns:
            TranscriptionResult with segments, full text, language, and model size.

        Raises:
            AudioFileError: If the audio file cannot be read.
            ModelLoadError: If the Whisper model fails to load.
        """
        if not audio_path.exists():
            raise AudioFileError(f"Audio file not found: '{audio_path}'")

        self._ensure_model()

        chunk_paths = _split_audio(audio_path)
        chunk_segments: list[list[TranscriptionSegment]] = []
        chunk_offsets: list[float] = []
        current_offset = 0.0

        for chunk_path in chunk_paths:
            segments = self._transcribe_chunk(chunk_path, current_offset)
            chunk_segments.append(segments)
            chunk_offsets.append(0.0)  # offset already applied in _transcribe_chunk

            # Calculate offset for next chunk
            try:
                audio = AudioSegment.from_file(str(chunk_path))
                current_offset += len(audio) / 1000.0
            except Exception:
                pass

        # Merge all segments (offsets already applied)
        all_segments: list[TranscriptionSegment] = []
        for segs in chunk_segments:
            all_segments.extend(segs)

        full_text = " ".join(seg.text.strip() for seg in all_segments)

        return TranscriptionResult(
            segments=all_segments,
            full_text=full_text,
            language="en",
            model_size=self.model_size,
        )

    def _transcribe_chunk(
        self, audio_path: Path, offset: float
    ) -> list[TranscriptionSegment]:
        """Transcribe a single audio chunk with timestamp offset.

        Args:
            audio_path: Path to the audio chunk.
            offset: Time offset in seconds to add to segment timestamps.

        Returns:
            List of TranscriptionSegment with adjusted timestamps.
        """
        try:
            result = self._model.transcribe(
                str(audio_path), language="en"
            )
        except Exception as e:
            raise AudioFileError(
                f"Failed to transcribe '{audio_path}': {e}"
            ) from e

        segments = []
        for seg in result.get("segments", []):
            segments.append(
                TranscriptionSegment(
                    start=seg["start"] + offset,
                    end=seg["end"] + offset,
                    text=seg["text"],
                )
            )
        return segments


DEFAULT_ONLINE_MODEL = "whisper-1"


class OnlineTranscriber:
    """Transcribes audio files using OpenAI's hosted Whisper API."""

    def __init__(self, api_key: str = "", model: str = "", endpoint: str = ""):
        """Configure the online transcriber.

        Args:
            api_key: OpenAI API key (overrides env var if set).
            model: Whisper model ID to use (defaults to 'whisper-1').
            endpoint: Custom API base URL (empty = OpenAI default).
        """
        self.api_key = api_key
        self.model = model or DEFAULT_ONLINE_MODEL
        self.endpoint = endpoint

    def transcribe(self, audio_path: Path) -> TranscriptionResult:
        """Transcribe an audio file via the OpenAI Whisper API, chunking if necessary.

        Args:
            audio_path: Path to the audio file.

        Returns:
            TranscriptionResult with segments, full text, language, and model ID.

        Raises:
            AudioFileError: If the audio file cannot be read or a chunk upload fails.
            ModelLoadError: If the 'openai' package is not installed.
        """
        if not audio_path.exists():
            raise AudioFileError(f"Audio file not found: '{audio_path}'")

        try:
            import openai
        except ImportError:
            raise ModelLoadError(
                "Online transcription requires the 'openai' package. "
                "Install it with: pip install openai"
            )

        kwargs = {}
        if self.api_key:
            kwargs["api_key"] = self.api_key
        if self.endpoint:
            kwargs["base_url"] = self.endpoint
        client = openai.OpenAI(**kwargs)

        chunk_paths = _split_audio(audio_path)
        all_segments: list[TranscriptionSegment] = []
        language = "en"
        current_offset = 0.0

        for chunk_path in chunk_paths:
            try:
                with open(chunk_path, "rb") as f:
                    result = client.audio.transcriptions.create(
                        model=self.model,
                        file=f,
                        response_format="verbose_json",
                    )
            except Exception as e:
                raise AudioFileError(
                    f"Online transcription failed for '{chunk_path}': {e}. "
                    "Check your API key and network connection."
                ) from e

            language = getattr(result, "language", language) or language
            for seg in getattr(result, "segments", None) or []:
                start = seg["start"] if isinstance(seg, dict) else seg.start
                end = seg["end"] if isinstance(seg, dict) else seg.end
                text = seg["text"] if isinstance(seg, dict) else seg.text
                all_segments.append(
                    TranscriptionSegment(
                        start=start + current_offset,
                        end=end + current_offset,
                        text=text,
                    )
                )

            try:
                audio = AudioSegment.from_file(str(chunk_path))
                current_offset += len(audio) / 1000.0
            except Exception:
                pass

        full_text = " ".join(seg.text.strip() for seg in all_segments)

        return TranscriptionResult(
            segments=all_segments,
            full_text=full_text,
            language=language,
            model_size=self.model,
        )
