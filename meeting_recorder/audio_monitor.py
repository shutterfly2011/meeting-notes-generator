"""Lightweight audio level monitor for real-time signal indicators."""

import sys
import threading
import numpy as np


class AudioMonitor:
    """Monitors audio input levels without recording.

    Mic monitoring uses sounddevice on every platform. Playback (system audio)
    monitoring is platform-specific:
    - Windows: PyAudioWPatch WASAPI loopback on the output device.
    - macOS: sounddevice on the BlackHole virtual device (system audio is
      routed there for capture).
    """

    def __init__(self):
        self._mic_stream = None
        self._sys_stream = None  # PyAudioWPatch loopback stream (Windows)
        self._sys_sd_stream = None  # sounddevice InputStream (macOS BlackHole)
        self._pa = None  # PyAudio instance
        self._mic_rms: float = 0.0
        self._sys_rms: float = 0.0
        self._lock = threading.Lock()
        self._loopback_thread = None
        self._loopback_active = False

    def start(self, mic_device: int | None = None, sys_device: int | None = None,
              sample_rate: int = 16000) -> None:
        """Open monitoring streams on the given devices.

        Args:
            mic_device: sounddevice device index for mic (None = default).
            sys_device: sounddevice device index for playback device to monitor via loopback (None = skip).
            sample_rate: Sample rate for mic monitoring stream.
        """
        self.stop()
        self._start_mic_monitor(mic_device, sample_rate)
        self._start_playback_monitor(sys_device)

    def _start_mic_monitor(self, mic_device: int | None, sample_rate: int) -> None:
        """Open a sounddevice InputStream on the mic for level monitoring."""
        try:
            import sounddevice as sd

            def mic_callback(indata, frames, time_info, status):
                rms = float(np.sqrt(np.mean(indata.astype(np.float64) ** 2)))
                with self._lock:
                    self._mic_rms = rms

            device = mic_device if mic_device is not None else sd.default.device[0]
            dev_info = sd.query_devices(device)
            channels = max(1, int(dev_info.get("max_input_channels", 1)))
            self._mic_stream = sd.InputStream(
                device=device,
                samplerate=sample_rate,
                channels=channels,
                dtype="int16",
                blocksize=1024,
                callback=mic_callback,
            )
            self._mic_stream.start()
        except Exception:
            self._mic_stream = None

    def _start_playback_monitor(self, sys_device: int | None) -> None:
        """Monitor system/playback audio levels, dispatching by platform."""
        if sys.platform == "darwin":
            self._start_playback_monitor_macos(sys_device)
        else:
            self._start_playback_monitor_windows(sys_device)

    def _find_blackhole_device_index(self) -> int | None:
        """Return the sounddevice index of the BlackHole input device, or None."""
        try:
            import sounddevice as sd
            for i, dev in enumerate(sd.query_devices()):
                name = dev.get("name", "").lower()
                if "blackhole" in name and dev.get("max_input_channels", 0) > 0:
                    return i
        except Exception:
            pass
        return None

    def _start_playback_monitor_macos(self, sys_device: int | None) -> None:
        """Monitor system audio on macOS via the BlackHole virtual input device.

        If sys_device is not a usable input device, falls back to auto-detecting
        BlackHole. Degrades gracefully (no playback indicator) if unavailable.
        """
        try:
            import sounddevice as sd

            device = sys_device
            # Validate the provided device has input channels; otherwise find BlackHole.
            if device is not None:
                try:
                    info = sd.query_devices(device)
                    if info.get("max_input_channels", 0) <= 0:
                        device = None
                except Exception:
                    device = None
            if device is None:
                device = self._find_blackhole_device_index()
            if device is None:
                # BlackHole not installed / no system-audio source to monitor.
                return

            dev_info = sd.query_devices(device)
            channels = max(1, int(dev_info.get("max_input_channels", 1)))

            def sys_callback(indata, frames, time_info, status):
                rms = float(np.sqrt(np.mean(indata.astype(np.float64) ** 2)))
                with self._lock:
                    self._sys_rms = rms

            self._sys_sd_stream = sd.InputStream(
                device=device,
                samplerate=16000,
                channels=channels,
                dtype="int16",
                blocksize=1024,
                callback=sys_callback,
            )
            self._sys_sd_stream.start()
            self._loopback_active = True
        except Exception:
            self._sys_sd_stream = None
            self._loopback_active = False

    def _start_playback_monitor_windows(self, sys_device: int | None) -> None:
        """Monitor a playback device using PyAudioWPatch WASAPI loopback.

        If sys_device is None, monitors the default output device.
        Falls back gracefully if PyAudioWPatch is unavailable.
        """
        try:
            import pyaudiowpatch as pyaudio

            self._pa = pyaudio.PyAudio()

            if sys_device is not None:
                # Map sounddevice index to a speaker name, then find its loopback
                import sounddevice as sd
                target_name = sd.query_devices(sys_device).get("name", "")
            else:
                # Use default output device
                wasapi_info = self._pa.get_host_api_info_by_type(pyaudio.paWASAPI)
                target_dev = self._pa.get_device_info_by_index(wasapi_info["defaultOutputDevice"])
                target_name = target_dev.get("name", "")

            # Find the WASAPI loopback device matching the target speaker
            loopback_device = None
            for i in range(self._pa.get_device_count()):
                dev = self._pa.get_device_info_by_index(i)
                if (dev.get("name", "").startswith(target_name)
                        and dev.get("isLoopbackDevice", False)):
                    loopback_device = dev
                    break

            if loopback_device is None:
                self._pa.terminate()
                self._pa = None
                return

            def loopback_callback(in_data, frame_count, time_info, status):
                audio = np.frombuffer(in_data, dtype=np.int16)
                rms = float(np.sqrt(np.mean(audio.astype(np.float64) ** 2)))
                with self._lock:
                    self._sys_rms = rms
                return (None, pyaudio.paContinue)

            self._sys_stream = self._pa.open(
                format=pyaudio.paInt16,
                channels=loopback_device["maxInputChannels"],
                rate=int(loopback_device["defaultSampleRate"]),
                input=True,
                input_device_index=loopback_device["index"],
                frames_per_buffer=1024,
                stream_callback=loopback_callback,
            )
            self._loopback_active = True
            self._sys_stream.start_stream()

        except Exception:
            if self._pa:
                try:
                    self._pa.terminate()
                except Exception:
                    pass
                self._pa = None
            self._sys_stream = None
            self._loopback_active = False

    def stop(self) -> None:
        """Close all monitoring streams."""
        if self._mic_stream is not None:
            try:
                self._mic_stream.stop()
                self._mic_stream.close()
            except Exception:
                pass
            self._mic_stream = None

        self._loopback_active = False
        if self._sys_stream is not None:
            try:
                self._sys_stream.stop_stream()
                self._sys_stream.close()
            except Exception:
                pass
            self._sys_stream = None

        if self._sys_sd_stream is not None:
            try:
                self._sys_sd_stream.stop()
                self._sys_sd_stream.close()
            except Exception:
                pass
            self._sys_sd_stream = None

        if self._pa is not None:
            try:
                self._pa.terminate()
            except Exception:
                pass
            self._pa = None

        with self._lock:
            self._mic_rms = 0.0
            self._sys_rms = 0.0

    def get_levels(self) -> tuple[float, float]:
        """Return (mic_rms, sys_rms)."""
        with self._lock:
            return self._mic_rms, self._sys_rms

    @property
    def is_active(self) -> bool:
        return self._mic_stream is not None or self._loopback_active
