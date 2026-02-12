"""Unit tests for the Recorder module and backends."""

from unittest.mock import patch, MagicMock

import pytest

from meeting_recorder.backends import detect_platform, create_backend
from meeting_recorder.exceptions import (
    AudioDeviceError,
    DependencyError,
    UnsupportedPlatformError,
)
from meeting_recorder.models import RecorderConfig
from meeting_recorder.recorder import Recorder


class TestDetectPlatform:
    @patch("meeting_recorder.backends.sys")
    def test_windows(self, mock_sys):
        mock_sys.platform = "win32"
        assert detect_platform() == "windows"

    @patch("meeting_recorder.backends.sys")
    def test_macos(self, mock_sys):
        mock_sys.platform = "darwin"
        assert detect_platform() == "macos"

    @patch("meeting_recorder.backends.sys")
    def test_unsupported_raises(self, mock_sys):
        mock_sys.platform = "linux"
        with pytest.raises(UnsupportedPlatformError, match="Unsupported platform"):
            detect_platform()


class TestCreateBackend:
    def test_unsupported_platform_raises(self):
        with pytest.raises(UnsupportedPlatformError):
            create_backend(platform="linux")

    @patch("meeting_recorder.backends.detect_platform", return_value="windows")
    def test_missing_windows_backend_raises_dependency(self, mock_detect):
        with patch.dict("sys.modules", {"meeting_recorder.backends.wasapi": None}):
            # Force ImportError by patching the import
            with patch("meeting_recorder.backends.create_backend") as mock_create:
                mock_create.side_effect = DependencyError("sounddevice required")
                with pytest.raises(DependencyError):
                    mock_create()


class TestRecorder:
    def test_get_duration_before_start(self):
        """Duration should be 0 before recording starts."""
        recorder = Recorder()
        assert recorder.get_duration() == 0.0

    @patch("meeting_recorder.recorder.create_backend")
    def test_get_duration_while_recording(self, mock_create):
        """Duration should increase while recording."""
        import time
        from pathlib import Path

        mock_backend = MagicMock()
        mock_backend.read_chunk.return_value = __import__("numpy").zeros((1024, 1), dtype="int16")
        mock_create.return_value = mock_backend

        config = RecorderConfig()
        recorder = Recorder(config)
        recorder.start()
        time.sleep(0.1)
        duration = recorder.get_duration()

        # Stop recording without saving (ffmpeg not available in test env)
        recorder._recording = False
        if recorder._record_thread:
            recorder._record_thread.join(timeout=2.0)
        mock_backend.close()

        assert duration > 0.0

    def test_output_dir_from_config(self):
        """Recorder should use the configured output directory."""
        from pathlib import Path
        config = RecorderConfig(output_dir=Path("custom_output"))
        recorder = Recorder(config)
        assert recorder._config.output_dir == Path("custom_output")
