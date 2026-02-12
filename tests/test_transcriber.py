"""Unit tests for the Transcriber module."""

import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from meeting_recorder.exceptions import AudioFileError
from meeting_recorder.transcriber import (
    Transcriber,
    VALID_MODEL_SIZES,
    DEFAULT_MODEL_SIZE,
)


class TestTranscriberInit:
    def test_valid_model_sizes_accepted(self):
        """All valid model sizes should be accepted without error."""
        for size in VALID_MODEL_SIZES:
            t = Transcriber(model_size=size)
            assert t.model_size == size

    def test_invalid_model_size_raises(self):
        """Invalid model size should raise ValueError."""
        with pytest.raises(ValueError, match="Invalid model size"):
            Transcriber(model_size="huge")

    def test_default_model_size(self):
        """Default model size should be 'base'."""
        t = Transcriber()
        assert t.model_size == DEFAULT_MODEL_SIZE
        assert t.model_size == "base"


class TestTranscriberTranscribe:
    def test_nonexistent_file_raises(self):
        """Transcribing a nonexistent file should raise AudioFileError."""
        t = Transcriber()
        # Mock model loading to avoid needing whisper installed
        t._model = MagicMock()
        with pytest.raises(AudioFileError, match="Audio file not found"):
            t.transcribe(Path("/nonexistent/audio.mp3"))

    @patch("meeting_recorder.transcriber.AudioSegment")
    def test_corrupted_audio_raises(self, mock_audio_segment):
        """Corrupted audio file should raise AudioFileError."""
        mock_audio_segment.from_file.side_effect = Exception("corrupt file")
        t = Transcriber()
        t._model = MagicMock()

        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
            f.write(b"not real audio data")
            tmp_path = Path(f.name)

        try:
            with pytest.raises(AudioFileError, match="Cannot read audio"):
                t.transcribe(tmp_path)
        finally:
            tmp_path.unlink(missing_ok=True)

    def test_language_is_english(self):
        """Transcriber should use English language."""
        t = Transcriber()
        # The language is set in the transcribe method when calling whisper
        # We verify by checking the call to _transcribe_chunk
        t._model = MagicMock()
        t._model.transcribe.return_value = {"segments": [], "text": ""}

        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
            f.write(b"fake")
            tmp_path = Path(f.name)

        try:
            with patch("meeting_recorder.transcriber._split_audio", return_value=[tmp_path]):
                with patch("meeting_recorder.transcriber.AudioSegment") as mock_as:
                    mock_audio = MagicMock()
                    mock_audio.__len__ = MagicMock(return_value=1000)
                    mock_as.from_file.return_value = mock_audio
                    result = t.transcribe(tmp_path)

            # Verify whisper was called with language="en"
            t._model.transcribe.assert_called_once()
            call_kwargs = t._model.transcribe.call_args
            assert call_kwargs[1]["language"] == "en"
            assert result.language == "en"
        finally:
            tmp_path.unlink(missing_ok=True)
