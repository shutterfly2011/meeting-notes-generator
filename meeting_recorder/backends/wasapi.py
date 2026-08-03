"""Windows WASAPI loopback audio backend."""

import threading
import numpy as np
import sounddevice as sd

from meeting_recorder.backends.base import AudioBackend
from meeting_recorder.exceptions import AudioDeviceError


class WasapiBackend(AudioBackend):
    """Captures microphone and system audio using Windows WASAPI loopback."""

    def __init__(self):
        self._mic_stream = None
        self._sample_rate = 16000
        self._channels = 1
        self._mic_device = None
        self._mic_native_channels = 1
        # PyAudioWPatch loopback
        self._pa = None
        self._loopback_stream = None
        self._loopback_buffer = []
        self._loopback_lock = threading.Lock()
        self._loopback_active = False

    def open_mic_stream(self, sample_rate: int = 16000, channels: int = 1, device: int | None = None) -> None:
        """Open microphone capture stream using specified or default input device."""
        self._sample_rate = sample_rate
        self._channels = channels
        try:
            self._mic_device = device if device is not None else sd.default.device[0]
            dev_info = sd.query_devices(self._mic_device)
            self._mic_native_channels = max(1, int(dev_info.get("max_input_channels", 1)))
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

    def open_system_stream(self, sample_rate: int = 16000, channels: int = 1, device: int | None = None) -> None:
        """Open system audio capture using PyAudioWPatch WASAPI loopback.

        This captures whatever is playing through the default output device.
        Falls back to sounddevice Stereo Mix if PyAudioWPatch is unavailable.
        """
        self._sample_rate = sample_rate
        self._channels = channels

        try:
            import pyaudiowpatch as pyaudio

            self._pa = pyaudio.PyAudio()
            # Find the default WASAPI loopback device
            wasapi_info = self._pa.get_host_api_info_by_type(pyaudio.paWASAPI)
            default_speakers = self._pa.get_device_info_by_index(
                wasapi_info["defaultOutputDevice"]
            )

            # Find the loopback device for the default speakers
            loopback_device = None
            for i in range(self._pa.get_device_count()):
                dev = self._pa.get_device_info_by_index(i)
                if (dev.get("name", "").startswith(default_speakers["name"])
                        and dev.get("isLoopbackDevice", False)):
                    loopback_device = dev
                    break

            if loopback_device is None:
                self._pa.terminate()
                self._pa = None
                self._loopback_active = False
                return

            def loopback_callback(in_data, frame_count, time_info, status):
                audio_data = np.frombuffer(in_data, dtype=np.int16)
                with self._loopback_lock:
                    self._loopback_buffer.append(audio_data.copy())
                return (None, pyaudio.paContinue)

            self._loopback_stream = self._pa.open(
                format=pyaudio.paInt16,
                channels=loopback_device["maxInputChannels"],
                rate=int(loopback_device["defaultSampleRate"]),
                input=True,
                input_device_index=loopback_device["index"],
                frames_per_buffer=1024,
                stream_callback=loopback_callback,
            )
            self._loopback_active = True
            self._loopback_stream.start_stream()
            self._sys_native_rate = int(loopback_device["defaultSampleRate"])
            self._sys_native_channels = loopback_device["maxInputChannels"]

        except Exception:
            # PyAudioWPatch not available or failed — try Stereo Mix fallback
            if self._pa:
                try:
                    self._pa.terminate()
                except Exception:
                    pass
                self._pa = None
            self._loopback_active = False
            self._try_stereo_mix_fallback(sample_rate, channels)

    def _try_stereo_mix_fallback(self, sample_rate: int, channels: int) -> None:
        """Fallback: try to open Stereo Mix via sounddevice."""
        devices = sd.query_devices()
        for i, dev in enumerate(devices):
            name = dev.get("name", "").lower()
            if dev.get("max_input_channels", 0) > 0 and "stereo mix" in name:
                try:
                    native_ch = max(1, int(dev.get("max_input_channels", 1)))
                    self._fallback_stream = sd.InputStream(
                        device=i,
                        samplerate=sample_rate,
                        channels=native_ch,
                        dtype="int16",
                    )
                    self._fallback_stream.start()
                    self._sys_native_channels = native_ch
                    return
                except Exception:
                    pass
        # No system audio capture available
        self._fallback_stream = None

    def _to_mono(self, data: np.ndarray) -> np.ndarray:
        """Downmix multi-channel audio to mono."""
        if data.ndim == 1:
            return data.reshape(-1, 1)
        if data.shape[1] == 1:
            return data
        return data.mean(axis=1, keepdims=True).astype(np.int16)

    def _resample(self, data: np.ndarray, orig_rate: int, target_rate: int) -> np.ndarray:
        """Simple resample by linear interpolation."""
        if orig_rate == target_rate:
            return data
        ratio = target_rate / orig_rate
        n_samples = int(len(data) * ratio)
        indices = np.linspace(0, len(data) - 1, n_samples)
        return np.interp(indices, np.arange(len(data)), data.astype(np.float64)).astype(np.int16)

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

        # Read system audio from loopback buffer
        if self._loopback_active:
            with self._loopback_lock:
                if self._loopback_buffer:
                    raw = np.concatenate(self._loopback_buffer)
                    self._loopback_buffer.clear()
                    # Reshape to channels
                    n_ch = getattr(self, "_sys_native_channels", 2)
                    if n_ch > 1:
                        raw = raw.reshape(-1, n_ch)
                        raw = self._to_mono(raw).flatten()
                    # Resample to target rate
                    native_rate = getattr(self, "_sys_native_rate", self._sample_rate)
                    raw = self._resample(raw, native_rate, self._sample_rate)
                    # Fit to expected frame size
                    if len(raw) >= frames:
                        sys_data = raw[:frames].reshape(-1, 1)
                    else:
                        sys_data[:len(raw), 0] = raw
        elif hasattr(self, "_fallback_stream") and self._fallback_stream and self._fallback_stream.active:
            try:
                raw, _ = self._fallback_stream.read(frames)
                sys_data = self._to_mono(raw) if self._channels == 1 else raw
            except Exception:
                pass

        # Track per-source RMS levels
        self._last_mic_rms = float(np.sqrt(np.mean(mic_data.astype(np.float64) ** 2)))
        self._last_sys_rms = float(np.sqrt(np.mean(sys_data.astype(np.float64) ** 2)))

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

        if self._loopback_stream:
            try:
                self._loopback_stream.stop_stream()
                self._loopback_stream.close()
            except Exception:
                pass
            self._loopback_stream = None

        if self._pa:
            try:
                self._pa.terminate()
            except Exception:
                pass
            self._pa = None
        self._loopback_active = False

        if hasattr(self, "_fallback_stream") and self._fallback_stream:
            try:
                self._fallback_stream.stop()
                self._fallback_stream.close()
            except Exception:
                pass
            self._fallback_stream = None
