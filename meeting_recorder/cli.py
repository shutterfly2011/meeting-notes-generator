"""Command-line interface for the meeting recorder application."""

import argparse
import sys
from pathlib import Path

from meeting_recorder.config import AppConfig
from meeting_recorder.transcriber import VALID_MODEL_SIZES, DEFAULT_MODEL_SIZE
from meeting_recorder.summarizer import SUPPORTED_BACKENDS

CONFIG_FILENAME = ".config.json"


def _config_path(output_dir: str) -> Path:
    """Return the config file path (project root)."""
    return Path(CONFIG_FILENAME)


def _load_config(output_dir: str = "meeting_output") -> AppConfig:
    """Load saved config, falling back to defaults."""
    try:
        return AppConfig.load(_config_path(output_dir))
    except Exception:
        return AppConfig(output_dir=Path(output_dir))


def _apply_config_defaults(args: argparse.Namespace) -> argparse.Namespace:
    """Fill in unset CLI args from saved config file."""
    config = _load_config(args.output_dir)

    if hasattr(args, "model") and args.model == DEFAULT_MODEL_SIZE:
        args.model = config.model_size
    if hasattr(args, "backend") and args.backend == "openai":
        args.backend = config.summarizer_backend
    if hasattr(args, "ollama_host") and args.ollama_host == "http://localhost:11434":
        args.ollama_host = config.ollama_host
    if hasattr(args, "ollama_model") and args.ollama_model == "llama3":
        args.ollama_model = config.ollama_model

    return args


def create_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser with subcommands."""
    parser = argparse.ArgumentParser(
        prog="meeting-recorder",
        description="Record, transcribe, and summarize meetings.",
    )

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # record
    record_parser = subparsers.add_parser("record", help="Start a recording session")
    record_parser.add_argument(
        "--output-dir", type=str, default="meeting_output",
        help="Output directory (default: meeting_output)",
    )

    # transcribe
    transcribe_parser = subparsers.add_parser("transcribe", help="Transcribe an audio file")
    transcribe_parser.add_argument("audio_file", type=str, help="Path to audio file")
    transcribe_parser.add_argument(
        "--model", type=str, default=DEFAULT_MODEL_SIZE, choices=VALID_MODEL_SIZES,
        help=f"Whisper model size (default: {DEFAULT_MODEL_SIZE})",
    )
    transcribe_parser.add_argument(
        "--output-dir", type=str, default="meeting_output",
        help="Output directory (default: meeting_output)",
    )

    # summarize
    summarize_parser = subparsers.add_parser("summarize", help="Summarize a transcription")
    summarize_parser.add_argument("transcription_file", type=str, help="Path to transcription JSON")
    summarize_parser.add_argument(
        "--output-dir", type=str, default="meeting_output",
        help="Output directory (default: meeting_output)",
    )
    summarize_parser.add_argument(
        "--backend", type=str, default="openai", choices=SUPPORTED_BACKENDS,
        help="LLM backend for summarization (default: openai)",
    )
    summarize_parser.add_argument(
        "--ollama-host", type=str, default="http://localhost:11434",
        help="Ollama server URL (default: http://localhost:11434)",
    )
    summarize_parser.add_argument(
        "--ollama-model", type=str, default="llama3",
        help="Ollama model name (default: llama3)",
    )

    # run (full pipeline)
    run_parser = subparsers.add_parser("run", help="Record, transcribe, and summarize")
    run_parser.add_argument(
        "--model", type=str, default=DEFAULT_MODEL_SIZE, choices=VALID_MODEL_SIZES,
        help=f"Whisper model size (default: {DEFAULT_MODEL_SIZE})",
    )
    run_parser.add_argument(
        "--output-dir", type=str, default="meeting_output",
        help="Output directory (default: meeting_output)",
    )
    run_parser.add_argument(
        "--backend", type=str, default="openai", choices=SUPPORTED_BACKENDS,
        help="LLM backend for summarization (default: openai)",
    )
    run_parser.add_argument(
        "--ollama-host", type=str, default="http://localhost:11434",
        help="Ollama server URL (default: http://localhost:11434)",
    )
    run_parser.add_argument(
        "--ollama-model", type=str, default="llama3",
        help="Ollama model name (default: llama3)",
    )

    # config
    config_parser = subparsers.add_parser("config", help="Save or show configuration")
    config_parser.add_argument(
        "--output-dir", type=str, default="meeting_output",
        help="Output directory (default: meeting_output)",
    )
    config_parser.add_argument(
        "--backend", type=str, default=None, choices=SUPPORTED_BACKENDS,
        help="LLM backend for summarization",
    )
    config_parser.add_argument(
        "--model", type=str, default=None, choices=VALID_MODEL_SIZES,
        help="Whisper model size",
    )
    config_parser.add_argument(
        "--ollama-host", type=str, default=None,
        help="Ollama server URL",
    )
    config_parser.add_argument(
        "--ollama-model", type=str, default=None,
        help="Ollama model name",
    )
    config_parser.add_argument(
        "--show", action="store_true",
        help="Show current saved configuration",
    )

    # web
    web_parser = subparsers.add_parser("web", help="Start the web UI")
    web_parser.add_argument(
        "--host", type=str, default="127.0.0.1",
        help="Host to bind to (default: 127.0.0.1)",
    )
    web_parser.add_argument(
        "--port", type=int, default=5050,
        help="Port to listen on (default: 5050)",
    )

    return parser


def cmd_record(args: argparse.Namespace) -> None:
    """Handle the 'record' command."""
    from meeting_recorder.models import RecorderConfig
    from meeting_recorder.recorder import Recorder

    config = RecorderConfig(output_dir=Path(args.output_dir))
    recorder = Recorder(config)

    print("Recording... Press Enter to stop.")
    recorder.start()

    try:
        input()
    except (KeyboardInterrupt, EOFError):
        pass

    mp3_path = recorder.stop()
    print(f"Recording saved to: {mp3_path}")


def cmd_transcribe(args: argparse.Namespace) -> None:
    """Handle the 'transcribe' command."""
    args = _apply_config_defaults(args)
    from meeting_recorder.transcriber import Transcriber

    audio_path = Path(args.audio_file)
    if not audio_path.exists():
        print(f"Error: Audio file not found: {audio_path}", file=sys.stderr)
        sys.exit(1)

    print(f"Transcribing {audio_path} with model '{args.model}'...")
    transcriber = Transcriber(model_size=args.model)
    result = transcriber.transcribe(audio_path)

    output_dir = Path(args.output_dir) / "transcriptions"
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / f"{audio_path.stem}.json"
    result.to_json(json_path)

    print(f"Transcription saved to: {json_path}")


def cmd_summarize(args: argparse.Namespace) -> None:
    """Handle the 'summarize' command."""
    args = _apply_config_defaults(args)
    from meeting_recorder.exporter import Exporter
    from meeting_recorder.models import TranscriptionResult
    from meeting_recorder.summarizer import Summarizer

    json_path = Path(args.transcription_file)
    if not json_path.exists():
        print(f"Error: Transcription file not found: {json_path}", file=sys.stderr)
        sys.exit(1)

    print("Loading transcription...")
    transcription = TranscriptionResult.from_json(json_path)

    print("Summarizing...")
    summarizer = Summarizer(
        backend=args.backend,
        ollama_host=args.ollama_host,
        ollama_model=args.ollama_model,
    )
    notes = summarizer.summarize(transcription)

    md_content = Exporter.to_markdown(notes, transcription)
    output_dir = Path(args.output_dir) / "notes"
    md_path = output_dir / f"{json_path.stem}.md"
    Exporter.save(md_content, md_path)

    print(f"Meeting notes saved to: {md_path}")


def cmd_run(args: argparse.Namespace) -> None:
    """Handle the 'run' command (full pipeline)."""
    args = _apply_config_defaults(args)
    from meeting_recorder.exporter import Exporter
    from meeting_recorder.models import RecorderConfig
    from meeting_recorder.recorder import Recorder
    from meeting_recorder.summarizer import Summarizer
    from meeting_recorder.transcriber import Transcriber

    output_dir = Path(args.output_dir)
    config = RecorderConfig(output_dir=output_dir)

    # Record
    recorder = Recorder(config)
    print("Recording... Press Enter to stop.")
    recorder.start()
    try:
        input()
    except (KeyboardInterrupt, EOFError):
        pass
    mp3_path = recorder.stop()
    print(f"Recording saved to: {mp3_path}")

    # Transcribe
    print(f"Transcribing with model '{args.model}'...")
    transcriber = Transcriber(model_size=args.model)
    transcription = transcriber.transcribe(mp3_path)
    json_path = output_dir / "transcriptions" / f"{mp3_path.stem}.json"
    transcription.to_json(json_path)
    print(f"Transcription saved to: {json_path}")

    # Summarize
    print("Summarizing...")
    summarizer = Summarizer(
        backend=args.backend,
        ollama_host=args.ollama_host,
        ollama_model=args.ollama_model,
    )
    notes = summarizer.summarize(transcription)

    # Export
    md_content = Exporter.to_markdown(notes, transcription)
    md_path = output_dir / "notes" / f"{mp3_path.stem}.md"
    Exporter.save(md_content, md_path)
    print(f"Meeting notes saved to: {md_path}")


def cmd_config(args: argparse.Namespace) -> None:
    """Handle the 'config' command — save or show configuration."""
    cfg_path = _config_path(args.output_dir)
    config = _load_config(args.output_dir)

    if args.show:
        print(f"Config file: {cfg_path}")
        print(f"  output_dir:         {config.output_dir}")
        print(f"  model_size:         {config.model_size}")
        print(f"  summarizer_backend: {config.summarizer_backend}")
        print(f"  ollama_host:        {config.ollama_host}")
        print(f"  ollama_model:       {config.ollama_model}")
        print(f"  audio_device:       {config.audio_device}")
        return

    # Update config with any provided args
    changed = False
    if args.backend is not None:
        config.summarizer_backend = args.backend
        changed = True
    if args.model is not None:
        config.model_size = args.model
        changed = True
    if args.ollama_host is not None:
        config.ollama_host = args.ollama_host
        changed = True
    if args.ollama_model is not None:
        config.ollama_model = args.ollama_model
        changed = True

    config.output_dir = Path(args.output_dir)

    if changed:
        config.save(cfg_path)
        print(f"Configuration saved to {cfg_path}")
    else:
        print("No settings provided. Use --show to view current config, or pass settings to save.")
        print("Example: meeting-recorder config --backend ollama --ollama-host http://192.168.1.50:11434")


def cmd_web(args: argparse.Namespace) -> None:
    """Handle the 'web' command — start the web UI server."""
    from meeting_recorder.web import run_web
    run_web(host=args.host, port=args.port)


def main() -> None:
    """Entry point."""
    parser = create_parser()
    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        sys.exit(1)

    commands = {
        "record": cmd_record,
        "transcribe": cmd_transcribe,
        "summarize": cmd_summarize,
        "run": cmd_run,
        "config": cmd_config,
        "web": cmd_web,
    }

    handler = commands.get(args.command)
    if handler:
        handler(args)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
