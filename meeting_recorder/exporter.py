"""Exporter module - formats and writes meeting notes to Markdown."""

from pathlib import Path

from meeting_recorder.exceptions import ExportError
from meeting_recorder.models import MeetingNotes, TranscriptionResult


class Exporter:
    """Formats and writes meeting notes to Markdown files."""

    @staticmethod
    def to_markdown(notes: MeetingNotes, transcription: TranscriptionResult) -> str:
        """Format meeting notes and transcription as a Markdown string."""
        lines = [
            f"# {notes.title}",
            "",
            f"**Date:** {notes.date}",
            "",
        ]

        lines.append("## Key Discussion Points")
        lines.append("")
        if notes.key_points:
            for point in notes.key_points:
                lines.append(f"- {point}")
        else:
            lines.append("_No key points identified._")
        lines.append("")

        lines.append("## Action Items")
        lines.append("")
        if notes.action_items:
            for item in notes.action_items:
                lines.append(f"- [ ] {item}")
        else:
            lines.append("_No action items identified._")
        lines.append("")

        lines.append("## Decisions")
        lines.append("")
        if notes.decisions:
            for decision in notes.decisions:
                lines.append(f"- {decision}")
        else:
            lines.append("_No decisions identified._")
        lines.append("")

        lines.append("## Next Steps")
        lines.append("")
        if notes.next_steps:
            for step in notes.next_steps:
                lines.append(f"- {step}")
        else:
            lines.append("_No next steps identified._")
        lines.append("")

        lines.append("---")
        lines.append("")
        lines.append("## Appendix: Full Transcription")
        lines.append("")
        lines.append(transcription.full_text)
        lines.append("")

        return "\n".join(lines)

    @staticmethod
    def save(content: str, path: Path) -> Path:
        """Write Markdown content to file.

        Args:
            content: Markdown string to write.
            path: Destination file path.

        Returns:
            The written file path.

        Raises:
            ExportError: If the file cannot be written.
        """
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            return path
        except PermissionError as e:
            raise ExportError(
                f"Cannot write to '{path}': permission denied. {e}"
            ) from e
        except OSError as e:
            raise ExportError(
                f"Cannot write to '{path}': {e}"
            ) from e
