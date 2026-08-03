"""Data models for the meeting recorder application."""

from dataclasses import dataclass, field
from pathlib import Path
import json
from typing import Any


@dataclass
class TranscriptionSegment:
    """A single segment of transcribed audio with timestamps."""
    start: float
    end: float
    text: str


@dataclass
class TranscriptionResult:
    """Complete transcription result with segments, text, and metadata."""
    segments: list[TranscriptionSegment]
    full_text: str
    language: str
    model_size: str

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            "segments": [
                {"start": s.start, "end": s.end, "text": s.text}
                for s in self.segments
            ],
            "full_text": self.full_text,
            "language": self.language,
            "model_size": self.model_size,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TranscriptionResult":
        """Create from dictionary (JSON deserialization)."""
        if not isinstance(data, dict):
            raise ValueError("Expected a dictionary")
        for key in ("segments", "full_text", "language", "model_size"):
            if key not in data:
                raise ValueError(f"Missing required key: {key}")
        if not isinstance(data["segments"], list):
            raise ValueError("'segments' must be a list")
        segments = [
            TranscriptionSegment(
                start=float(s["start"]),
                end=float(s["end"]),
                text=str(s["text"]),
            )
            for s in data["segments"]
        ]
        return cls(
            segments=segments,
            full_text=str(data["full_text"]),
            language=str(data["language"]),
            model_size=str(data["model_size"]),
        )

    def to_srt(self) -> str:
        """Render as SubRip (.srt) subtitle text with numbered, timestamped blocks."""
        def fmt(t: float) -> str:
            total_ms = max(0, round(t * 1000))
            hours, rem_ms = divmod(total_ms, 3_600_000)
            minutes, rem_ms = divmod(rem_ms, 60_000)
            seconds, millis = divmod(rem_ms, 1000)
            return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"

        blocks = []
        for i, seg in enumerate(self.segments, start=1):
            blocks.append(
                f"{i}\n{fmt(seg.start)} --> {fmt(seg.end)}\n{seg.text.strip()}\n"
            )
        return "\n".join(blocks)

    def to_json(self, path: Path) -> None:
        """Serialize to JSON file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2, ensure_ascii=False)

    @classmethod
    def from_json(cls, path: Path) -> "TranscriptionResult":
        """Deserialize from JSON file."""
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return cls.from_dict(data)


@dataclass
class MeetingNotes:
    """Structured meeting notes produced by the summarizer."""
    title: str
    date: str
    key_points: list[str] = field(default_factory=list)
    action_items: list[str] = field(default_factory=list)
    decisions: list[str] = field(default_factory=list)
    next_steps: list[str] = field(default_factory=list)


@dataclass
class RecorderConfig:
    """Configuration for the audio recorder."""
    sample_rate: int = 16000
    channels: int = 1
    bit_depth: int = 16
    output_dir: Path = field(default_factory=lambda: Path("meeting_output"))
    mic_device_index: int | None = None
    system_device_index: int | None = None
    mic_device_index: int | None = None
    system_device_index: int | None = None

