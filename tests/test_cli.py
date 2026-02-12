"""Unit tests for the CLI module."""

import pytest

from meeting_recorder.cli import create_parser


class TestCLIParser:
    def test_recognizes_record(self):
        parser = create_parser()
        args = parser.parse_args(["record"])
        assert args.command == "record"

    def test_recognizes_transcribe(self):
        parser = create_parser()
        args = parser.parse_args(["transcribe", "audio.mp3"])
        assert args.command == "transcribe"
        assert args.audio_file == "audio.mp3"

    def test_recognizes_summarize(self):
        parser = create_parser()
        args = parser.parse_args(["summarize", "transcript.json"])
        assert args.command == "summarize"
        assert args.transcription_file == "transcript.json"

    def test_recognizes_run(self):
        parser = create_parser()
        args = parser.parse_args(["run"])
        assert args.command == "run"

    def test_model_argument_valid_sizes(self):
        parser = create_parser()
        for size in ("tiny", "base", "small", "medium", "large"):
            args = parser.parse_args(["transcribe", "audio.mp3", "--model", size])
            assert args.model == size

    def test_model_argument_invalid_raises(self):
        parser = create_parser()
        with pytest.raises(SystemExit):
            parser.parse_args(["transcribe", "audio.mp3", "--model", "huge"])

    def test_output_dir_default(self):
        parser = create_parser()
        args = parser.parse_args(["record"])
        assert args.output_dir == "meeting_output"

    def test_output_dir_custom(self):
        parser = create_parser()
        args = parser.parse_args(["record", "--output-dir", "/custom/path"])
        assert args.output_dir == "/custom/path"

    def test_no_command_returns_none(self):
        parser = create_parser()
        args = parser.parse_args([])
        assert args.command is None
