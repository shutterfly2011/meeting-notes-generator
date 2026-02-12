"""Meeting summarization module with multiple LLM backends."""

import json
from datetime import date
from typing import Optional

from meeting_recorder.exceptions import SummarizerBackendError
from meeting_recorder.models import MeetingNotes, TranscriptionResult

SUPPORTED_BACKENDS = ("openai", "gemini", "claude", "ollama")


class Summarizer:
    """Generates structured meeting notes from transcription text."""

    def __init__(
        self,
        backend: str = "openai",
        ollama_host: str = "http://localhost:11434",
        ollama_model: str = "llama3",
    ):
        """Initialize summarizer with specified backend.

        Args:
            backend: One of 'openai', 'gemini', 'claude', 'ollama'.
            ollama_host: Ollama server URL (for LAN-hosted instances).
            ollama_model: Model name to use with Ollama.

        Raises:
            SummarizerBackendError: If the backend is unavailable.
        """
        if backend not in SUPPORTED_BACKENDS:
            raise SummarizerBackendError(
                f"Unsupported backend '{backend}'. "
                f"Supported: {', '.join(SUPPORTED_BACKENDS)}"
            )
        self.backend = backend
        self.ollama_host = ollama_host.rstrip("/")
        self.ollama_model = ollama_model
        self._client = None
        self._validate_backend()

    def _validate_backend(self) -> None:
        """Check that the backend dependencies are available."""
        if self.backend == "openai":
            try:
                import openai
                self._client = openai
            except ImportError:
                raise SummarizerBackendError(
                    "OpenAI backend requires the 'openai' package. "
                    "Install it with: pip install openai"
                )
        elif self.backend == "gemini":
            try:
                import google.generativeai
                self._client = google.generativeai
            except ImportError:
                raise SummarizerBackendError(
                    "Gemini backend requires the 'google-generativeai' package. "
                    "Install it with: pip install google-generativeai"
                )
        elif self.backend == "claude":
            try:
                import anthropic
                self._client = anthropic
            except ImportError:
                raise SummarizerBackendError(
                    "Claude backend requires the 'anthropic' package. "
                    "Install it with: pip install anthropic"
                )
        elif self.backend == "ollama":
            # Ollama uses HTTP API — no extra package needed beyond requests
            try:
                import requests  # noqa: F401
            except ImportError:
                raise SummarizerBackendError(
                    "Ollama backend requires the 'requests' package. "
                    "Install it with: pip install requests"
                )

    def summarize(self, transcription: TranscriptionResult) -> MeetingNotes:
        """Generate meeting notes from transcription."""
        prompt = self._build_prompt(transcription.full_text)

        try:
            response_text = self._call_llm(prompt)
        except SummarizerBackendError:
            raise
        except Exception as e:
            raise SummarizerBackendError(
                f"Summarization failed with backend '{self.backend}': {e}"
            ) from e

        return self._parse_response(response_text)

    def _build_prompt(self, text: str) -> str:
        """Build the summarization prompt."""
        return f"""Analyze the following meeting transcription and produce a JSON object with these fields:
- "title": A concise meeting title
- "date": The meeting date in ISO 8601 format (YYYY-MM-DD), or today's date if not mentioned
- "key_points": A list of key discussion points
- "action_items": A list of action items (empty list if none)
- "decisions": A list of decisions made (empty list if none)
- "next_steps": A list of next steps (empty list if none)

Respond ONLY with valid JSON, no other text.

Transcription:
{text}"""

    def _call_llm(self, prompt: str) -> str:
        """Route to the appropriate backend."""
        handlers = {
            "openai": self._call_openai,
            "gemini": self._call_gemini,
            "claude": self._call_claude,
            "ollama": self._call_ollama,
        }
        handler = handlers.get(self.backend)
        if not handler:
            raise SummarizerBackendError(f"No handler for backend '{self.backend}'")
        return handler(prompt)

    def _call_openai(self, prompt: str) -> str:
        """Call OpenAI API (GPT-4)."""
        try:
            client = self._client.OpenAI()
            response = client.chat.completions.create(
                model="gpt-4",
                messages=[{"role": "user", "content": prompt}],
                temperature=0.3,
            )
            return response.choices[0].message.content
        except Exception as e:
            raise SummarizerBackendError(
                f"OpenAI API call failed: {e}. "
                "Check your OPENAI_API_KEY and network connection."
            ) from e

    def _call_gemini(self, prompt: str) -> str:
        """Call Google Gemini API."""
        try:
            model = self._client.GenerativeModel("gemini-1.5-flash")
            response = model.generate_content(prompt)
            return response.text
        except Exception as e:
            raise SummarizerBackendError(
                f"Gemini API call failed: {e}. "
                "Check your GOOGLE_API_KEY and network connection."
            ) from e

    def _call_claude(self, prompt: str) -> str:
        """Call Anthropic Claude API."""
        try:
            client = self._client.Anthropic()
            response = client.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=4096,
                messages=[{"role": "user", "content": prompt}],
            )
            return response.content[0].text
        except Exception as e:
            raise SummarizerBackendError(
                f"Claude API call failed: {e}. "
                "Check your ANTHROPIC_API_KEY and network connection."
            ) from e

    def _call_ollama(self, prompt: str) -> str:
        """Call Ollama API on local network."""
        import requests

        url = f"{self.ollama_host}/api/generate"
        payload = {
            "model": self.ollama_model,
            "prompt": prompt,
            "stream": False,
        }
        try:
            resp = requests.post(url, json=payload, timeout=120)
            resp.raise_for_status()
            return resp.json().get("response", "")
        except requests.ConnectionError:
            raise SummarizerBackendError(
                f"Cannot connect to Ollama at '{self.ollama_host}'. "
                "Ensure the Ollama server is running and accessible on your network."
            )
        except Exception as e:
            raise SummarizerBackendError(
                f"Ollama API call failed: {e}. "
                f"Host: {self.ollama_host}, Model: {self.ollama_model}"
            ) from e

    def _parse_response(self, response_text: str) -> MeetingNotes:
        """Parse LLM response into MeetingNotes."""
        try:
            data = json.loads(response_text)
        except json.JSONDecodeError:
            start = response_text.find("{")
            end = response_text.rfind("}") + 1
            if start >= 0 and end > start:
                try:
                    data = json.loads(response_text[start:end])
                except json.JSONDecodeError:
                    data = {}
            else:
                data = {}

        return MeetingNotes(
            title=data.get("title", "Untitled Meeting"),
            date=data.get("date", date.today().isoformat()),
            key_points=data.get("key_points", []),
            action_items=data.get("action_items", []),
            decisions=data.get("decisions", []),
            next_steps=data.get("next_steps", []),
        )
