"""Abstract base class for platform-specific audio backends."""

from abc import ABC, abstractmethod
import numpy as np


class AudioBackend(ABC):
    """Interface for platform-specific audio capture."""

    @abstractmethod
    def open_mic_stream(self, sample_rate: int, channels: int, device: int | None = None) -> None:
        """Open microphone capture stream."""
        ...

    @abstractmethod
    def open_system_stream(self, sample_rate: int, channels: int, device: int | None = None) -> None:
        """Open system audio capture stream."""
        ...

    @abstractmethod
    def read_chunk(self, frames: int) -> np.ndarray:
        """Read a chunk of mixed audio data (mic + system)."""
        ...

    @abstractmethod
    def close(self) -> None:
        """Close all audio streams and release resources."""
        ...

    def get_levels(self) -> tuple[float, float]:
        """Return (mic_rms, system_rms) from the last read_chunk call.

        Subclasses should update these during read_chunk.
        Returns (0.0, 0.0) by default.
        """
        return (
            getattr(self, "_last_mic_rms", 0.0),
            getattr(self, "_last_sys_rms", 0.0),
        )
