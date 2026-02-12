"""Unit tests for data models and configuration."""

import tempfile
from pathlib import Path

import pytest

from meeting_recorder.config import AppConfig
from meeting_recorder.models import RecorderConfig, TranscriptionResult


class TestRecorderConfig:
    def test_defaults(self):
        """RecorderConfig defaults to 16kHz, mono, 16-bit."""
        config = RecorderConfig()
        assert config.sample_rate == 16000
        assert config.channels == 1
        assert config.bit_depth == 16
        assert config.output_dir == Path("meeting_output")


class TestAppConfig:
    def test_defaults(self):
        config = AppConfig()
        assert config.output_dir == Path("meeting_output")
        assert config.model_size == "base"
        assert config.audio_device is None
        assert config.summarizer_backend == "openai"

    def test_save_load_round_trip(self):
        """AppConfig save/load produces equivalent config."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            original = AppConfig(
                output_dir=Path("/custom/path"),
                model_size="large",
                audio_device="mic1",
                summarizer_backend="local",
            )
            original.save(path)
            loaded = AppConfig.load(path)

            assert str(loaded.output_dir) == str(original.output_dir)
            assert loaded.model_size == original.model_size
            assert loaded.audio_device == original.audio_device
            assert loaded.summarizer_backend == original.summarizer_backend


class TestTranscriptionResultFromDict:
    def test_missing_key_raises(self):
        with pytest.raises(ValueError, match="Missing required key"):
            TranscriptionResult.from_dict({"segments": []})

    def test_invalid_segments_type_raises(self):
        with pytest.raises(ValueError, match="'segments' must be a list"):
            TranscriptionResult.from_dict({
                "segments": "not a list",
                "full_text": "",
                "language": "en",
                "model_size": "base",
            })

    def test_non_dict_raises(self):
        with pytest.raises(ValueError, match="Expected a dictionary"):
            TranscriptionResult.from_dict("not a dict")
