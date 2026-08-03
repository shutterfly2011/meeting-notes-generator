"""Application configuration management."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import json


@dataclass
class AppConfig:
    """Application-wide configuration with persistence."""
    output_dir: Path = field(default_factory=lambda: Path("meeting_output"))
    model_size: str = "base"
    audio_device: Optional[str] = None
    mic_device_name: Optional[str] = None
    system_device_name: Optional[str] = None
    summarizer_backend: str = "openai"
    transcribe_backend: str = "local"
    openai_transcribe_model: str = "whisper-1"
    # Per-backend settings: api_key, model, endpoint
    openai_api_key: str = ""
    openai_model: str = "gpt-4"
    openai_endpoint: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-1.5-flash"
    claude_api_key: str = ""
    claude_model: str = "claude-sonnet-4-20250514"
    claude_endpoint: str = ""
    bedrock_region: str = "us-east-1"
    bedrock_model: str = "us.anthropic.claude-sonnet-4-20250514-v1:0"
    bedrock_api_key: str = ""
    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "llama3"
    openrouter_api_key: str = ""
    openrouter_model: str = "openai/gpt-4o-mini"
    openrouter_endpoint: str = ""
    transcribe_enabled: bool = True
    summarize_enabled: bool = True

    def save(self, path: Path) -> None:
        """Persist config to JSON file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "output_dir": str(self.output_dir),
            "model_size": self.model_size,
            "audio_device": self.audio_device,
            "mic_device_name": self.mic_device_name,
            "system_device_name": self.system_device_name,
            "summarizer_backend": self.summarizer_backend,
            "transcribe_backend": self.transcribe_backend,
            "openai_transcribe_model": self.openai_transcribe_model,
            "openai_api_key": self.openai_api_key,
            "openai_model": self.openai_model,
            "openai_endpoint": self.openai_endpoint,
            "gemini_api_key": self.gemini_api_key,
            "gemini_model": self.gemini_model,
            "claude_api_key": self.claude_api_key,
            "claude_model": self.claude_model,
            "claude_endpoint": self.claude_endpoint,
            "bedrock_region": self.bedrock_region,
            "bedrock_model": self.bedrock_model,
            "bedrock_api_key": self.bedrock_api_key,
            "ollama_host": self.ollama_host,
            "ollama_model": self.ollama_model,
            "openrouter_api_key": self.openrouter_api_key,
            "openrouter_model": self.openrouter_model,
            "openrouter_endpoint": self.openrouter_endpoint,
            "transcribe_enabled": self.transcribe_enabled,
            "summarize_enabled": self.summarize_enabled,
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    @classmethod
    def load(cls, path: Path) -> "AppConfig":
        """Load config from JSON file."""
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return cls(
            output_dir=Path(data.get("output_dir", "meeting_output")),
            model_size=data.get("model_size", "base"),
            audio_device=data.get("audio_device"),
            mic_device_name=data.get("mic_device_name"),
            system_device_name=data.get("system_device_name"),
            summarizer_backend=data.get("summarizer_backend", "openai"),
            transcribe_backend=data.get("transcribe_backend", "local"),
            openai_transcribe_model=data.get("openai_transcribe_model", "whisper-1"),
            openai_api_key=data.get("openai_api_key", ""),
            openai_model=data.get("openai_model", "gpt-4"),
            openai_endpoint=data.get("openai_endpoint", ""),
            gemini_api_key=data.get("gemini_api_key", ""),
            gemini_model=data.get("gemini_model", "gemini-1.5-flash"),
            claude_api_key=data.get("claude_api_key", ""),
            claude_model=data.get("claude_model", "claude-sonnet-4-20250514"),
            claude_endpoint=data.get("claude_endpoint", ""),
            bedrock_region=data.get("bedrock_region", "us-east-1"),
            bedrock_model=data.get("bedrock_model", "us.anthropic.claude-sonnet-4-20250514-v1:0"),
            bedrock_api_key=data.get("bedrock_api_key", ""),
            ollama_host=data.get("ollama_host", "http://localhost:11434"),
            ollama_model=data.get("ollama_model", "llama3"),
            openrouter_api_key=data.get("openrouter_api_key", ""),
            openrouter_model=data.get("openrouter_model", "openai/gpt-4o-mini"),
            openrouter_endpoint=data.get("openrouter_endpoint", ""),
            transcribe_enabled=data.get("transcribe_enabled", True),
            summarize_enabled=data.get("summarize_enabled", True),
        )
