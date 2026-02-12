"""Unit tests for the Summarizer module."""

import json
from unittest.mock import patch, MagicMock

import pytest

from meeting_recorder.exceptions import SummarizerBackendError
from meeting_recorder.models import TranscriptionResult, TranscriptionSegment
from meeting_recorder.summarizer import Summarizer, SUPPORTED_BACKENDS


class TestSummarizerInit:
    def test_supported_backends(self):
        assert "openai" in SUPPORTED_BACKENDS
        assert "gemini" in SUPPORTED_BACKENDS
        assert "claude" in SUPPORTED_BACKENDS
        assert "bedrock" in SUPPORTED_BACKENDS
        assert "ollama" in SUPPORTED_BACKENDS

    def test_unsupported_backend_raises(self):
        with pytest.raises(SummarizerBackendError, match="Unsupported backend"):
            Summarizer(backend="nonexistent")

    @patch.dict("sys.modules", {"openai": None})
    def test_openai_missing_raises(self):
        with pytest.raises(SummarizerBackendError, match="openai"):
            Summarizer(backend="openai")

    @patch.dict("sys.modules", {"google.generativeai": None, "google": None})
    def test_gemini_missing_raises(self):
        with pytest.raises(SummarizerBackendError, match="google-generativeai"):
            Summarizer(backend="gemini")

    @patch.dict("sys.modules", {"anthropic": None})
    def test_claude_missing_raises(self):
        with pytest.raises(SummarizerBackendError, match="anthropic"):
            Summarizer(backend="claude")

    @patch.dict("sys.modules", {"requests": None})
    def test_ollama_missing_requests_raises(self):
        with pytest.raises(SummarizerBackendError, match="requests"):
            Summarizer(backend="ollama")

    def test_ollama_default_host(self):
        with patch("meeting_recorder.summarizer.Summarizer._validate_backend"):
            s = Summarizer(backend="ollama")
            assert s.ollama_host == "http://localhost:11434"

    def test_ollama_custom_host(self):
        with patch("meeting_recorder.summarizer.Summarizer._validate_backend"):
            s = Summarizer(backend="ollama", ollama_host="http://192.168.1.100:11434")
            assert s.ollama_host == "http://192.168.1.100:11434"


class TestSummarizerSummarize:
    def _make_transcription(self, text="We decided to launch next week."):
        return TranscriptionResult(
            segments=[TranscriptionSegment(start=0.0, end=5.0, text=text)],
            full_text=text,
            language="en",
            model_size="base",
        )

    @patch("meeting_recorder.summarizer.Summarizer._validate_backend")
    @patch("meeting_recorder.summarizer.Summarizer._call_llm")
    def test_empty_action_items(self, mock_llm, mock_validate):
        mock_llm.return_value = json.dumps({
            "title": "Team Sync",
            "date": "2025-01-15",
            "key_points": ["Discussed roadmap"],
            "action_items": [],
            "decisions": ["Go with plan A"],
            "next_steps": ["Follow up next week"],
        })

        summarizer = Summarizer(backend="openai")
        notes = summarizer.summarize(self._make_transcription())

        assert notes.action_items == []
        assert notes.title == "Team Sync"

    @patch("meeting_recorder.summarizer.Summarizer._validate_backend")
    @patch("meeting_recorder.summarizer.Summarizer._call_llm")
    def test_llm_failure_raises(self, mock_llm, mock_validate):
        mock_llm.side_effect = SummarizerBackendError("API down")

        summarizer = Summarizer(backend="openai")
        with pytest.raises(SummarizerBackendError):
            summarizer.summarize(self._make_transcription())

    @patch("meeting_recorder.summarizer.Summarizer._validate_backend")
    @patch("meeting_recorder.summarizer.Summarizer._call_llm")
    def test_all_backends_route_correctly(self, mock_llm, mock_validate):
        """Each backend should be callable through summarize()."""
        mock_llm.return_value = json.dumps({
            "title": "Test", "date": "2025-01-01",
            "key_points": [], "action_items": [],
            "decisions": [], "next_steps": [],
        })

        for backend in SUPPORTED_BACKENDS:
            s = Summarizer(backend=backend)
            notes = s.summarize(self._make_transcription())
            assert notes.title == "Test"
