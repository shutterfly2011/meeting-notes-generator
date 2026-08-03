"""macOS BlackHole virtual audio device backend."""

import numpy as np
import sounddevice as sd

from meeting_recorder.backends.base import AudioBackend
from meeting_recorder.exceptions import AudioDeviceError, DependencyError


class BlackHoleBackend(AudioBackend):
    """Captures microphone and system audio using BlackHole on macOS."""

    def __init__(self):
        self._mic_stream = None
        self._system_stream = None
        self._sample_rate = 16000
        self._channels = 1
        self._mic_device = None
        self._system_device = None

    def _find_blackhole_device(self) -> int:
        """Find the BlackHole virtual audio device index."""
        devices = sd.query_devices()
        for i, dev in enumerate(devices):
            if "blackhole" in dev.get("name", "").lower() and dev.get("max_input_channels", 0) > 0:
                return i
        raise DependencyError(
            "BlackHole virtual audio device not found. "
            "Install BlackHole from: https://existential.audio/blackhole/"
        )

    def open_mic_stream(self, sample_rate: int = 16000, channels: int = 1, device: int | None = None) -> None:
        """Open microphone capture stream using specified or default input device."""
        self._sample_rate = sample_rate
        self._channels = channels
        try:
            self._mic_device = device if device is not None else sd.default.device[0]
            self._mic_stream = sd.InputStream(
                device=self._mic_device,
                samplerate=sample_rate,
                channels=channels,
                dtype="int16",
            )
            self._mic_stream.start()
        except Exception as e:
            device_name = str(self._mic_device or "default microphone")
            raise AudioDeviceError(
                f"Microphone device '{device_name}' is unavailable: {e}"
            ) from e

    def open_system_stream(self, sample_rate: int = 16000, channels: int = 1, device: int | None = None) -> None:
        """Open system audio capture using BlackHole virtual device."""
        self._sample_rate = sample_rate
        self._channels = channels
        try:
            self._system_device = self._find_blackhole_device()
            self._system_stream = sd.InputStream(
                device=self._system_device,
                samplerate=sample_rate,
                channels=channels,
                dtype="int16",
            )
            self._system_stream.start()
        except DependencyError:
            raise
        except Exception as e:
            device_name = str(self._system_device or "BlackHole")
            raise AudioDeviceError(
                f"System audio device '{device_name}' is unavailable: {e}"
            ) from e

    def read_chunk(self, frames: int = 1024) -> np.ndarray:
        """Read and mix a chunk of audio from mic and system streams."""
        mic_data = np.zeros((frames, self._channels), dtype=np.int16)
        sys_data = np.zeros((frames, self._channels), dtype=np.int16)

        if self._mic_stream and self._mic_stream.active:
            try:
                mic_data, _ = self._mic_stream.read(frames)
            except Exception:
                pass

        if self._system_stream and self._system_stream.active:
            try:
                sys_data, _ = self._system_stream.read(frames)
            except Exception:
                pass

        # Track per-source RMS levels
        self._last_mic_rms = float(np.sqrt(np.mean(mic_data.astype(np.float64) ** 2)))
        self._last_sys_rms = float(np.sqrt(np.mean(sys_data.astype(np.float64) ** 2)))

        mixed = (mic_data.astype(np.int32) + sys_data.astype(np.int32)) // 2
        return mixed.astype(np.int16)

    def close(self) -> None:
        """Close all audio streams."""
        if self._mic_stream:
            try:
                self._mic_stream.stop()
                self._mic_stream.close()
            except Exception:
                pass
            self._mic_stream = None

        if self._system_stream:
            try:
                self._system_stream.stop()
                self._system_stream.close()
            except Exception:
                pass
            self._system_stream = None
