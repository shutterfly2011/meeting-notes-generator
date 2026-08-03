"""Audio recorder module - captures mic and system audio, saves as MP3."""

import threading
import time
from datetime import datetime
from pathlib import Path

import numpy as np
from pydub import AudioSegment

from meeting_recorder.backends import create_backend, detect_platform
from meeting_recorder.exceptions import AudioDeviceError
from meeting_recorder.models import RecorderConfig


class Recorder:
    """Records microphone and system audio, saves as MP3."""

    def __init__(self, config: RecorderConfig | None = None):
        """Initialize recorder with platform-specific backend.

        Args:
            config: Recording configuration. Uses defaults if None.
        """
        self._config = config or RecorderConfig()
        self._backend = None
        self._recording = False
        self._start_time: float | None = None
        self._audio_frames: list[np.ndarray] = []
        self._record_thread: threading.Thread | None = None

    def start(self) -> None:
        """Start recording from microphone and system audio.

        Raises:
            AudioDeviceError: If audio devices are unavailable.
        """
        if self._recording:
            return

        self._backend = create_backend()
        self._backend.open_mic_stream(
            self._config.sample_rate,
            self._config.channels,
            device=self._config.mic_device_index,
        )
        self._backend.open_system_stream(
            self._config.sample_rate,
            self._config.channels,
            device=self._config.system_device_index,
        )

        self._audio_frames = []
        self._recording = True
        self._start_time = time.monotonic()

        self._record_thread = threading.Thread(target=self._capture_loop, daemon=True)
        self._record_thread.start()

    def _capture_loop(self) -> None:
        """Continuously read audio chunks while recording."""
        while self._recording:
            try:
                chunk = self._backend.read_chunk(1024)
                self._audio_frames.append(chunk)
            except Exception:
                break

    def stop(self) -> Path:
        """Stop recording and return path to the saved MP3 file.

        Returns:
            Path to the saved MP3 file.
        """
        self._recording = False
        if self._record_thread:
            self._record_thread.join(timeout=2.0)
            self._record_thread = None

        if self._backend:
            self._backend.close()
            self._backend = None

        return self._save_audio()

    def _save_audio(self) -> Path:
        """Save captured audio frames as MP3."""
        recordings_dir = self._config.output_dir / "recordings"
        recordings_dir.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        output_path = recordings_dir / f"meeting_{timestamp}.mp3"

        if not self._audio_frames:
            # Produce a valid silent MP3
            silence = AudioSegment.silent(
                duration=1000,
                frame_rate=self._config.sample_rate,
            )
            silence.export(str(output_path), format="mp3")
        else:
            raw = np.concatenate(self._audio_frames, axis=0)
            # Flatten to 1D if mono
            if raw.ndim > 1 and raw.shape[1] == 1:
                raw = raw.flatten()

            audio = AudioSegment(
                data=raw.tobytes(),
                sample_width=self._config.bit_depth // 8,
                frame_rate=self._config.sample_rate,
                channels=self._config.channels,
            )
            audio.export(str(output_path), format="mp3")

        self._audio_frames = []
        return output_path

    def get_duration(self) -> float:
        """Return current recording duration in seconds."""
        if self._start_time is None:
            return 0.0
        if self._recording:
            return time.monotonic() - self._start_time
        return 0.0

    def is_silent(self, threshold: int = 100) -> bool:
        """Check if recent audio frames are effectively silent.

        Args:
            threshold: RMS amplitude below which audio is considered silent.

        Returns:
            True if the last few seconds of audio are silent.
        """
        if len(self._audio_frames) < 10:
            return False  # Not enough data yet
        recent = self._audio_frames[-10:]
        combined = np.concatenate(recent, axis=0)
        rms = np.sqrt(np.mean(combined.astype(np.float64) ** 2))
        return rms < threshold

    def get_audio_levels(self) -> tuple[float, float]:
        """Return (mic_rms, system_rms) from the backend's last read.

        Returns:
            Tuple of (mic_rms, system_rms). Both 0.0 if not recording.
        """
        if self._backend and self._recording:
            return self._backend.get_levels()
        return (0.0, 0.0)

    @staticmethod
    def detect_platform() -> str:
        """Return 'windows' or 'macos'. Raise error for unsupported platforms."""
        return detect_platform()

    @staticmethod
    def list_audio_devices() -> list[dict]:
        """List available audio input devices."""
        try:
            import sounddevice as sd
            devices = sd.query_devices()
            return [
                {"index": i, "name": d["name"], "channels": d["max_input_channels"]}
                for i, d in enumerate(devices)
                if d["max_input_channels"] > 0
            ]
        except Exception:
            return []
