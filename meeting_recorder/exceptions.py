"""Custom exception hierarchy for the meeting recorder application."""


class MeetingRecorderError(Exception):
    """Base exception for meeting recorder application."""
    pass


class AudioDeviceError(MeetingRecorderError):
    """Raised when a selected audio device is unavailable."""
    pass


class UnsupportedPlatformError(MeetingRecorderError):
    """Raised when running on an unsupported operating system."""
    pass


class DependencyError(MeetingRecorderError):
    """Raised when a required platform-specific dependency is missing."""
    pass


class AudioFileError(MeetingRecorderError):
    """Raised when an audio file is corrupted or in an unsupported format."""
    pass


class ModelLoadError(MeetingRecorderError):
    """Raised when a Whisper model fails to load."""
    pass


class SummarizerBackendError(MeetingRecorderError):
    """Raised when the summarization backend is unavailable."""
    pass


class ExportError(MeetingRecorderError):
    """Raised when exporting meeting notes fails."""
    pass
