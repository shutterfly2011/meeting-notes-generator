"""Windows WASAPI loopback audio backend."""

import numpy as np
import sounddevice as sd

from meeting_recorder.backends.base import AudioBackend
from meeting_recorder.exceptions import AudioDeviceError


class WasapiBackend(AudioBackend):
    """Captures microphone and system audio using Windows WASAPI loopback."""

    def __init__(self):
        self._mic_stream = None
        self._system_stream = None
        self._sample_rate = 16000
        self._channels = 1
        self._mic_device = None
        self._system_device = None
        self._mic_native_channels = 1
        self._sys_native_channels = 1

    def open_mic_stream(self, sample_rate: int = 16000, channels: int = 1) -> None:
        """Open microphone capture stream using default input device."""
        self._sample_rate = sample_rate
        self._channels = channels
        try:
            self._mic_device = sd.default.device[0]
            dev_info = sd.query_devices(self._mic_device)
            self._mic_native_channels = max(1, int(dev_info.get("max_input_channels", 1)))
            # Use native channels to avoid PortAudio errors
            open_channels = max(channels, self._mic_native_channels)
            self._mic_native_channels = open_channels
            self._mic_stream = sd.InputStream(
                device=self._mic_device,
                samplerate=sample_rate,
                channels=open_channels,
                dtype="int16",
            )
            self._mic_stream.start()
        except Exception as e:
            device_name = str(self._mic_device or "default microphone")
            raise AudioDeviceError(
                f"Microphone device '{device_name}' is unavailable: {e}"
            ) from e

    def _find_system_capture_device(self) -> int | None:
        """Find a device capable of capturing system audio.

        Search order:
        1. A device with 'loopback' in its name (WASAPI loopback virtual device)
        2. A 'Stereo Mix' device (Realtek/system mixer that captures desktop audio)
        3. None — system audio capture is not available
        """
        devices = sd.query_devices()
        # Pass 1: look for explicit loopback devices
        for i, dev in enumerate(devices):
            if dev.get("max_input_channels", 0) > 0 and "loopback" in dev.get("name", "").lower():
                return i
        # Pass 2: look for Stereo Mix (common on Realtek)
        for i, dev in enumerate(devices):
            if dev.get("max_input_channels", 0) > 0 and "stereo mix" in dev.get("name", "").lower():
                return i
        return None

    def open_system_stream(self, sample_rate: int = 16000, channels: int = 1) -> None:
        """Open system audio capture using WASAPI loopback or Stereo Mix.

        If no suitable capture device is found, system audio is silently
        skipped — the recorder will still capture microphone audio.
        """
        self._sample_rate = sample_rate
        self._channels = channels

        capture_device = self._find_system_capture_device()
        if capture_device is None:
            # No system audio capture available — skip gracefully
            self._system_stream = None
            return

        try:
            self._system_device = capture_device
            dev_info = sd.query_devices(capture_device)
            self._sys_native_channels = max(1, int(dev_info.get("max_input_channels", 1)))
            open_channels = max(channels, self._sys_native_channels)
            self._sys_native_channels = open_channels
            self._system_stream = sd.InputStream(
                device=capture_device,
                samplerate=sample_rate,
                channels=open_channels,
                dtype="int16",
            )
            self._system_stream.start()
        except Exception as e:
            # System audio failed — log but don't crash, mic still works
            self._system_stream = None

    def _to_mono(self, data: np.ndarray) -> np.ndarray:
        """Downmix multi-channel audio to mono."""
        if data.ndim == 1:
            return data.reshape(-1, 1)
        if data.shape[1] == 1:
            return data
        # Average all channels to mono
        return data.mean(axis=1, keepdims=True).astype(np.int16)

    def read_chunk(self, frames: int = 1024) -> np.ndarray:
        """Read and mix a chunk of audio from mic and system streams."""
        mic_data = np.zeros((frames, self._channels), dtype=np.int16)
        sys_data = np.zeros((frames, self._channels), dtype=np.int16)

        if self._mic_stream and self._mic_stream.active:
            try:
                raw, _ = self._mic_stream.read(frames)
                mic_data = self._to_mono(raw) if self._channels == 1 else raw
            except Exception:
                pass

        if self._system_stream and self._system_stream.active:
            try:
                raw, _ = self._system_stream.read(frames)
                sys_data = self._to_mono(raw) if self._channels == 1 else raw
            except Exception:
                pass

        # Mix by averaging to avoid clipping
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
