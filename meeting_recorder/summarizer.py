"""Meeting summarization module with multiple LLM backends."""

import json
import os
from datetime import date
from typing import Optional

from meeting_recorder.exceptions import SummarizerBackendError
from meeting_recorder.models import MeetingNotes, TranscriptionResult

SUPPORTED_BACKENDS = ("openai", "gemini", "claude", "bedrock", "ollama", "openrouter")
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


class Summarizer:
    """Generates structured meeting notes from transcription text."""

    def __init__(
        self,
        backend: str = "openai",
        api_key: str = "",
        model: str = "",
        endpoint: str = "",
        ollama_host: str = "http://localhost:11434",
        ollama_model: str = "llama3",
        bedrock_region: str = "us-east-1",
        bedrock_api_key: str = "",
    ):
        """Initialize summarizer with specified backend.

        Args:
            backend: One of 'openai', 'gemini', 'claude', 'bedrock', 'ollama', 'openrouter'.
            api_key: API key for the selected backend (overrides env var).
            model: Model ID to use (backend-specific default if empty).
            endpoint: Custom API endpoint URL (empty = use default).
            ollama_host: Ollama server URL (for LAN-hosted instances).
            ollama_model: Model name to use with Ollama.
            bedrock_region: AWS region for Bedrock (e.g. 'us-east-1').

        Raises:
            SummarizerBackendError: If the backend is unavailable.
        """
        if backend not in SUPPORTED_BACKENDS:
            raise SummarizerBackendError(
                f"Unsupported backend '{backend}'. "
                f"Supported: {', '.join(SUPPORTED_BACKENDS)}"
            )
        self.backend = backend
        self.api_key = api_key
        self.model = model
        self.endpoint = endpoint
        self.ollama_host = ollama_host.rstrip("/")
        self.ollama_model = ollama_model
        self.bedrock_region = bedrock_region
        self.bedrock_api_key = bedrock_api_key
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
        elif self.backend == "openrouter":
            try:
                import openai
                self._client = openai
            except ImportError:
                raise SummarizerBackendError(
                    "OpenRouter backend requires the 'openai' package (OpenRouter is "
                    "OpenAI-API-compatible). Install it with: pip install openai"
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
        elif self.backend == "bedrock":
            if self.bedrock_api_key:
                # API key mode uses REST directly
                try:
                    import requests  # noqa: F401
                except ImportError:
                    raise SummarizerBackendError(
                        "Bedrock API key mode requires the 'requests' package. "
                        "Install it with: pip install requests"
                    )
            else:
                try:
                    import boto3  # noqa: F401
                except ImportError:
                    raise SummarizerBackendError(
                        "Bedrock backend requires the 'boto3' package. "
                        "Install it with: pip install boto3"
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
        from datetime import date
        today = date.today().isoformat()
        return f"""Analyze the following meeting transcription and produce a JSON object with these fields:
- "title": A concise meeting title
- "date": The meeting date in ISO 8601 format (YYYY-MM-DD). Use {today} if the date is not mentioned in the transcription.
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
            "bedrock": self._call_bedrock,
            "ollama": self._call_ollama,
            "openrouter": self._call_openrouter,
        }
        handler = handlers.get(self.backend)
        if not handler:
            raise SummarizerBackendError(f"No handler for backend '{self.backend}'")
        return handler(prompt)

    def _call_openai(self, prompt: str) -> str:
        """Call OpenAI API."""
        try:
            kwargs = {}
            if self.api_key:
                kwargs["api_key"] = self.api_key
            if self.endpoint:
                kwargs["base_url"] = self.endpoint
            client = self._client.OpenAI(**kwargs)
            model = self.model or "gpt-4"
            response = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.3,
            )
            return response.choices[0].message.content
        except Exception as e:
            raise SummarizerBackendError(
                f"OpenAI API call failed: {e}. "
                "Check your API key and network connection."
            ) from e

    def _call_openrouter(self, prompt: str) -> str:
        """Call an OpenRouter model (OpenAI-compatible API)."""
        try:
            api_key = self.api_key or os.environ.get("OPENROUTER_API_KEY", "")
            client = self._client.OpenAI(
                api_key=api_key,
                base_url=self.endpoint or OPENROUTER_BASE_URL,
            )
            model = self.model or "openai/gpt-4o-mini"
            response = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.3,
            )
            return response.choices[0].message.content
        except Exception as e:
            raise SummarizerBackendError(
                f"OpenRouter API call failed: {e}. "
                "Check your API key (or OPENROUTER_API_KEY env var) and model ID "
                "(OpenRouter model IDs are namespaced, e.g. 'openai/gpt-4o-mini', "
                "'anthropic/claude-sonnet-4', 'meta-llama/llama-3.1-70b-instruct')."
            ) from e

    def _call_gemini(self, prompt: str) -> str:
        """Call Google Gemini API."""
        try:
            if self.api_key:
                self._client.configure(api_key=self.api_key)
            model_name = self.model or "gemini-1.5-flash"
            model = self._client.GenerativeModel(model_name)
            response = model.generate_content(prompt)
            return response.text
        except Exception as e:
            raise SummarizerBackendError(
                f"Gemini API call failed: {e}. "
                "Check your API key and network connection."
            ) from e

    def _call_claude(self, prompt: str) -> str:
        """Call Anthropic Claude API."""
        try:
            kwargs = {}
            if self.api_key:
                kwargs["api_key"] = self.api_key
            if self.endpoint:
                kwargs["base_url"] = self.endpoint
            client = self._client.Anthropic(**kwargs)
            model = self.model or "claude-sonnet-4-20250514"
            response = client.messages.create(
                model=model,
                max_tokens=4096,
                messages=[{"role": "user", "content": prompt}],
            )
            return response.content[0].text
        except Exception as e:
            raise SummarizerBackendError(
                f"Claude API call failed: {e}. "
                "Check your API key and network connection."
            ) from e

    def _call_bedrock(self, prompt: str) -> str:
        """Call Claude via AWS Bedrock (API key or IAM credentials)."""
        import json as _json

        model_id = self.model or "anthropic.claude-sonnet-4-20250514-v1:0"

        if self.bedrock_api_key:
            return self._call_bedrock_api_key(prompt, model_id)
        return self._call_bedrock_boto3(prompt, model_id)

    def _call_bedrock_api_key(self, prompt: str, model_id: str) -> str:
        """Call Bedrock using API key via REST (Bearer token)."""
        import requests
        import json as _json
        from urllib.parse import quote

        encoded_model = quote(model_id, safe="")
        url = f"https://bedrock-runtime.{self.bedrock_region}.amazonaws.com/model/{encoded_model}/converse"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.bedrock_api_key}",
        }
        body = {
            "messages": [{"role": "user", "content": [{"text": prompt}]}],
            "inferenceConfig": {"maxTokens": 4096},
        }
        try:
            resp = requests.post(url, headers=headers, json=body, timeout=120)
            resp.raise_for_status()
            result = resp.json()
            return result["output"]["message"]["content"][0]["text"]
        except requests.exceptions.HTTPError as e:
            detail = ""
            try:
                detail = resp.text
            except Exception:
                pass
            raise SummarizerBackendError(
                f"Bedrock API key call failed: {e}. "
                f"Region: {self.bedrock_region}, Model: {model_id}. "
                f"Response: {detail}"
            ) from e
        except Exception as e:
            raise SummarizerBackendError(
                f"Bedrock API key call failed: {e}. "
                f"Region: {self.bedrock_region}, Model: {model_id}"
            ) from e


    def _call_bedrock_boto3(self, prompt: str, model_id: str) -> str:
        """Call Bedrock using boto3 with default AWS credential chain."""
        import boto3
        import json as _json

        try:
            client = boto3.client("bedrock-runtime", region_name=self.bedrock_region)
            body = _json.dumps({
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": 4096,
                "messages": [{"role": "user", "content": prompt}],
            })
            response = client.invoke_model(
                modelId=model_id,
                contentType="application/json",
                accept="application/json",
                body=body,
            )
            result = _json.loads(response["body"].read())
            return result["content"][0]["text"]
        except Exception as e:
            raise SummarizerBackendError(
                f"AWS Bedrock call failed: {e}. "
                f"Check your AWS credentials and region ({self.bedrock_region})."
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
