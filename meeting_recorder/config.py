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
    summarizer_backend: str = "openai"
    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "llama3"

    def save(self, path: Path) -> None:
        """Persist config to JSON file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "output_dir": str(self.output_dir),
            "model_size": self.model_size,
            "audio_device": self.audio_device,
            "summarizer_backend": self.summarizer_backend,
            "ollama_host": self.ollama_host,
            "ollama_model": self.ollama_model,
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
            summarizer_backend=data.get("summarizer_backend", "openai"),
            ollama_host=data.get("ollama_host", "http://localhost:11434"),
            ollama_model=data.get("ollama_model", "llama3"),
        )
