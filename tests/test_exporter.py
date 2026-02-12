"""Unit tests for the Exporter module."""

import tempfile
from pathlib import Path

import pytest

from meeting_recorder.exceptions import ExportError
from meeting_recorder.exporter import Exporter
from meeting_recorder.models import MeetingNotes, TranscriptionResult, TranscriptionSegment


class TestExporterSave:
    def _make_content(self):
        return "# Test Meeting\n\nSome content."

    def test_save_to_correct_path(self):
        """File should be saved to the specified path."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes" / "test.md"
            result = Exporter.save(self._make_content(), path)
            assert result == path
            assert path.exists()
            assert path.read_text(encoding="utf-8") == self._make_content()

    def test_unwritable_path_raises(self):
        """Unwritable path should raise ExportError."""
        # Use an invalid path that can't be created
        bad_path = Path("Z:\\nonexistent_drive\\impossible\\test.md")
        with pytest.raises(ExportError):
            Exporter.save(self._make_content(), bad_path)


class TestExporterToMarkdown:
    def test_contains_all_sections(self):
        """Markdown output should contain all meeting notes sections."""
        notes = MeetingNotes(
            title="Sprint Review",
            date="2025-02-12",
            key_points=["Completed feature X"],
            action_items=["Deploy to staging"],
            decisions=["Use React for frontend"],
            next_steps=["Schedule demo"],
        )
        transcription = TranscriptionResult(
            segments=[TranscriptionSegment(start=0.0, end=5.0, text="Hello everyone")],
            full_text="Hello everyone",
            language="en",
            model_size="base",
        )

        md = Exporter.to_markdown(notes, transcription)

        assert "Sprint Review" in md
        assert "2025-02-12" in md
        assert "Completed feature X" in md
        assert "Deploy to staging" in md
        assert "Use React for frontend" in md
        assert "Schedule demo" in md
        assert "Hello everyone" in md
        assert "Appendix" in md
