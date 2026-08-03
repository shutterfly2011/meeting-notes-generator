"""Platform-specific audio backends."""

import sys

from meeting_recorder.exceptions import DependencyError, UnsupportedPlatformError
from meeting_recorder.backends.base import AudioBackend


def detect_platform() -> str:
    """Detect the current platform.

    Returns:
        'windows' or 'macos'.

    Raises:
        UnsupportedPlatformError: If the platform is not supported.
    """
    if sys.platform == "win32":
        return "windows"
    elif sys.platform == "darwin":
        return "macos"
    else:
        raise UnsupportedPlatformError(
            f"Unsupported platform: '{sys.platform}'. "
            "Only Windows and macOS are supported."
        )


def create_backend(platform: str | None = None) -> AudioBackend:
    """Create the appropriate audio backend for the current platform.

    Args:
        platform: Override platform detection ('windows' or 'macos').

    Returns:
        An AudioBackend instance.

    Raises:
        UnsupportedPlatformError: If the platform is not supported.
        DependencyError: If the required backend dependency is missing.
    """
    if platform is None:
        platform = detect_platform()

    if platform == "windows":
        try:
            from meeting_recorder.backends.wasapi import WasapiBackend
            return WasapiBackend()
        except ImportError:
            raise DependencyError(
                "Windows WASAPI backend requires 'sounddevice'. "
                "Install it with: pip install sounddevice"
            )
    elif platform == "macos":
        try:
            from meeting_recorder.backends.blackhole import BlackHoleBackend
            return BlackHoleBackend()
        except ImportError:
            raise DependencyError(
                "macOS audio backend requires 'sounddevice' and BlackHole. "
                "Install sounddevice with: pip install sounddevice\n"
                "Install BlackHole from: https://existential.audio/blackhole/"
            )
    else:
        raise UnsupportedPlatformError(
            f"Unsupported platform: '{platform}'. "
            "Only 'windows' and 'macos' are supported."
        )
