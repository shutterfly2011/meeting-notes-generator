"""Web UI for the meeting recorder application using Flask."""

import json
import threading
import time
from datetime import datetime
from pathlib import Path

from flask import Flask, render_template_string, request, jsonify, send_file

from meeting_recorder.config import AppConfig
from meeting_recorder.exporter import Exporter
from meeting_recorder.models import RecorderConfig, TranscriptionResult
from meeting_recorder.recorder import Recorder
from meeting_recorder.summarizer import Summarizer, SUPPORTED_BACKENDS
from meeting_recorder.transcriber import Transcriber, VALID_MODEL_SIZES

app = Flask(__name__)

# Global state
_state = {
    "recorder": None,
    "recording": False,
    "start_time": None,
    "transcription": None,
    "notes": None,
    "md_content": None,
    "status": "idle",
    "error": None,
    "last_mp3": None,
}

CONFIG_PATH = Path("meeting_output") / ".config.json"


def _load_config() -> AppConfig:
    try:
        return AppConfig.load(CONFIG_PATH)
    except Exception:
        return AppConfig()


def _save_config(config: AppConfig) -> None:
    config.save(CONFIG_PATH)


HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Meeting Recorder</title>
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background: #f5f5f5; color: #333; }
        .container { max-width: 900px; margin: 0 auto; padding: 20px; }
        h1 { margin-bottom: 20px; color: #1a1a2e; }
        .card { background: #fff; border-radius: 8px; padding: 20px; margin-bottom: 16px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }
        .card h2 { font-size: 1.1em; margin-bottom: 12px; color: #555; }
        button { padding: 10px 20px; border: none; border-radius: 6px; cursor: pointer; font-size: 14px; font-weight: 500; }
        .btn-primary { background: #2563eb; color: #fff; }
        .btn-primary:hover { background: #1d4ed8; }
        .btn-danger { background: #dc2626; color: #fff; }
        .btn-danger:hover { background: #b91c1c; }
        .btn-secondary { background: #6b7280; color: #fff; }
        .btn-secondary:hover { background: #4b5563; }
        .btn-success { background: #16a34a; color: #fff; }
        .btn-success:hover { background: #15803d; }
        button:disabled { opacity: 0.5; cursor: not-allowed; }
        .controls { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
        .timer { font-size: 1.5em; font-family: monospace; color: #1a1a2e; }
        .status { padding: 6px 14px; border-radius: 12px; font-size: 13px; font-weight: 600; display: inline-flex; align-items: center; gap: 6px; }
        .status-idle { background: #e5e7eb; color: #374151; }
        .status-recording { background: #fecaca; color: #991b1b; animation: pulse 1.5s infinite; }
        .status-saving { background: #e0e7ff; color: #3730a3; }
        .status-downloading { background: #dbeafe; color: #1e40af; animation: pulse 2s infinite; }
        .status-transcribing { background: #fef3c7; color: #92400e; animation: pulse 2s infinite; }
        .status-summarizing { background: #ede9fe; color: #5b21b6; animation: pulse 2s infinite; }
        .status-done { background: #d1fae5; color: #065f46; }
        .status-error { background: #fecaca; color: #991b1b; }
        @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.6; } }
        .status-bar { background: #fff; border-radius: 8px; padding: 14px 20px; margin-bottom: 16px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); display: flex; align-items: center; gap: 12px; }
        .status-bar .status-icon { font-size: 20px; }
        .status-bar .status-label { font-size: 15px; font-weight: 500; color: #333; flex: 1; }
        .progress-steps { display: flex; gap: 0; margin-top: 8px; }
        .progress-step { flex: 1; height: 4px; background: #e5e7eb; border-radius: 2px; margin: 0 2px; transition: background 0.3s; }
        .progress-step.active { background: #2563eb; }
        .progress-step.completed { background: #16a34a; }
        .progress-step.error { background: #dc2626; }
        .notes-display { white-space: pre-wrap; font-family: monospace; font-size: 13px; max-height: 500px; overflow-y: auto; background: #fafafa; padding: 16px; border-radius: 6px; border: 1px solid #e5e7eb; }
        .form-group { margin-bottom: 12px; }
        .form-group label { display: block; font-size: 13px; font-weight: 500; margin-bottom: 4px; color: #555; }
        .form-group select, .form-group input { padding: 8px 12px; border: 1px solid #d1d5db; border-radius: 6px; font-size: 14px; width: 100%; }
        .form-row { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
        .msg { padding: 8px 12px; border-radius: 6px; margin-top: 8px; font-size: 13px; }
        .msg-success { background: #d1fae5; color: #065f46; }
        .msg-error { background: #fecaca; color: #991b1b; }
    </style>
</head>
<body>
<div class="container">
    <h1>Meeting Recorder & Summarizer</h1>

    <div class="card">
        <h2>Recording</h2>
        <div class="controls">
            <button id="recordBtn" class="btn-primary" onclick="toggleRecording()">Start Recording</button>
            <span class="timer" id="timer">00:00:00</span>
        </div>
    </div>

    <div class="status-bar" id="statusBar">
        <span class="status-icon" id="statusIcon">⏸</span>
        <span class="status-label" id="statusLabel">Idle — ready to record</span>
        <span class="status status-idle" id="statusBadge">Idle</span>
    </div>
    <div class="progress-steps" id="progressSteps">
        <div class="progress-step" id="step-recording" title="Recording"></div>
        <div class="progress-step" id="step-saving" title="Saving"></div>
        <div class="progress-step" id="step-downloading" title="Downloading model"></div>
        <div class="progress-step" id="step-transcribing" title="Transcribing"></div>
        <div class="progress-step" id="step-summarizing" title="Summarizing"></div>
        <div class="progress-step" id="step-done" title="Done"></div>
    </div>
    <div style="height: 12px;"></div>

    <div class="card">
        <h2>Meeting Notes</h2>
        <div id="notesArea" class="notes-display">No notes yet. Start a recording to generate meeting notes.</div>
        <div style="margin-top: 12px; display: flex; gap: 8px;">
            <button id="exportBtn" class="btn-success" onclick="exportNotes()" disabled>Export Markdown</button>
        </div>
    </div>

    <div class="card">
        <h2>Settings</h2>
        <div class="form-row">
            <div class="form-group">
                <label>Output Directory</label>
                <input type="text" id="outputDir" value="{{ config.output_dir }}">
            </div>
            <div class="form-group">
                <label>Whisper Model</label>
                <select id="modelSize">
                    {% for m in model_sizes %}<option value="{{ m }}" {{ 'selected' if m == config.model_size else '' }}>{{ m }}</option>{% endfor %}
                </select>
            </div>
        </div>
        <div class="form-row">
            <div class="form-group">
                <label>LLM Backend</label>
                <select id="backend" onchange="toggleBackendFields()">
                    {% for b in backends %}<option value="{{ b }}" {{ 'selected' if b == config.summarizer_backend else '' }}>{{ b }}</option>{% endfor %}
                </select>
            </div>
            <div class="form-group backend-field" data-backends="openai,gemini,claude">
                <label>API Key</label>
                <input type="password" id="apiKey" value="" placeholder="Leave blank to use environment variable">
            </div>
        </div>
        <div class="form-row">
            <div class="form-group backend-field" data-backends="openai,gemini,claude">
                <label>Model ID</label>
                <input type="text" id="backendModel" value="">
            </div>
            <div class="form-group backend-field" data-backends="openai,claude">
                <label>Custom Endpoint (optional)</label>
                <input type="text" id="backendEndpoint" value="" placeholder="Leave blank for default">
            </div>
        </div>
        <div class="form-row">
            <div class="form-group backend-field" data-backends="bedrock">
                <label>AWS Region</label>
                <input type="text" id="bedrockRegion" value="{{ config.bedrock_region }}">
            </div>
            <div class="form-group backend-field" data-backends="bedrock">
                <label>Bedrock Model ID</label>
                <input type="text" id="bedrockModel" value="{{ config.bedrock_model }}">
            </div>
        </div>
        <div class="form-row">
            <div class="form-group backend-field" data-backends="ollama">
                <label>Ollama Host</label>
                <input type="text" id="ollamaHost" value="{{ config.ollama_host }}">
            </div>
            <div class="form-group backend-field" data-backends="ollama">
                <label>Ollama Model</label>
                <input type="text" id="ollamaModel" value="{{ config.ollama_model }}">
            </div>
        </div>
        <button class="btn-secondary" onclick="saveSettings()">Save Settings</button>
        <div id="settingsMsg"></div>
    </div>
</div>

<script>
let recording = false;
let timerInterval = null;
let seconds = 0;
let pollInterval = null;

function toggleRecording() {
    if (!recording) startRecording();
    else stopRecording();
}

function startRecording() {
    fetch('/api/record/start', { method: 'POST' })
        .then(r => r.json())
        .then(data => {
            if (data.ok) {
                recording = true;
                seconds = 0;
                document.getElementById('recordBtn').textContent = 'Stop Recording';
                document.getElementById('recordBtn').className = 'btn-danger';
                setStatus('recording', 'Recording');
                timerInterval = setInterval(updateTimer, 1000);
            } else {
                setStatus('error', data.error || 'Failed to start');
            }
        });
}

function stopRecording() {
    recording = false;
    clearInterval(timerInterval);
    document.getElementById('recordBtn').disabled = true;
    document.getElementById('recordBtn').textContent = 'Processing...';
    setStatus('processing', 'Processing...');

    fetch('/api/record/stop', { method: 'POST' })
        .then(r => r.json())
        .then(data => {
            if (data.ok) {
                pollInterval = setInterval(pollStatus, 1500);
            } else {
                setStatus('error', data.error || 'Failed');
                resetBtn();
            }
        });
}

function pollStatus() {
    fetch('/api/status').then(r => r.json()).then(data => {
        setStatus(data.status, data.status_text);
        if (data.status === 'done') {
            clearInterval(pollInterval);
            document.getElementById('notesArea').textContent = data.notes || '';
            document.getElementById('exportBtn').disabled = false;
            resetBtn();
        } else if (data.status === 'error') {
            clearInterval(pollInterval);
            resetBtn();
        }
    });
}

function resetBtn() {
    document.getElementById('recordBtn').disabled = false;
    document.getElementById('recordBtn').textContent = 'Start Recording';
    document.getElementById('recordBtn').className = 'btn-primary';
}

function updateTimer() {
    seconds++;
    const h = String(Math.floor(seconds / 3600)).padStart(2, '0');
    const m = String(Math.floor((seconds % 3600) / 60)).padStart(2, '0');
    const s = String(seconds % 60).padStart(2, '0');
    document.getElementById('timer').textContent = `${h}:${m}:${s}`;
}

function setStatus(type, text) {
    const badge = document.getElementById('statusBadge');
    const icon = document.getElementById('statusIcon');
    const label = document.getElementById('statusLabel');
    badge.textContent = text;
    badge.className = 'status status-' + type;

    const icons = {
        idle: '⏸', recording: '🔴', saving: '💾',
        downloading: '⬇️', transcribing: '🎙️', summarizing: '🤖',
        done: '✅', error: '❌'
    };
    const labels = {
        idle: 'Idle — ready to record',
        recording: 'Recording in progress...',
        saving: 'Saving audio file...',
        downloading: 'Downloading Whisper model (first time only)...',
        transcribing: 'Transcribing audio with Whisper...',
        summarizing: 'Generating meeting notes with AI...',
        done: 'Complete — meeting notes are ready',
        error: text
    };
    icon.textContent = icons[type] || '⏸';
    label.textContent = labels[type] || text;

    // Update progress steps
    const stepOrder = ['recording', 'saving', 'downloading', 'transcribing', 'summarizing', 'done'];
    const currentIdx = stepOrder.indexOf(type);
    stepOrder.forEach((step, idx) => {
        const el = document.getElementById('step-' + step);
        el.className = 'progress-step';
        if (type === 'error') { el.classList.add('error'); }
        else if (idx < currentIdx) { el.classList.add('completed'); }
        else if (idx === currentIdx) { el.classList.add('active'); }
    });
}

function exportNotes() {
    window.location.href = '/api/export';
}

function saveSettings() {
    const backend = document.getElementById('backend').value;
    const body = {
        output_dir: document.getElementById('outputDir').value,
        model_size: document.getElementById('modelSize').value,
        backend: backend,
        api_key: document.getElementById('apiKey').value,
        backend_model: document.getElementById('backendModel').value,
        backend_endpoint: document.getElementById('backendEndpoint').value,
        ollama_host: document.getElementById('ollamaHost').value,
        ollama_model: document.getElementById('ollamaModel').value,
        bedrock_region: document.getElementById('bedrockRegion').value,
        bedrock_model: document.getElementById('bedrockModel').value,
    };
    fetch('/api/settings', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body) })
        .then(r => r.json())
        .then(data => {
            const el = document.getElementById('settingsMsg');
            el.className = data.ok ? 'msg msg-success' : 'msg msg-error';
            el.textContent = data.ok ? 'Settings saved.' : (data.error || 'Failed');
            setTimeout(() => el.textContent = '', 3000);
        });
}

// Per-backend defaults and stored values
const backendDefaults = {
    openai: { model: '{{ config.openai_model }}', endpoint: '{{ config.openai_endpoint }}', api_key: '{{ config.openai_api_key }}' },
    gemini: { model: '{{ config.gemini_model }}', endpoint: '', api_key: '{{ config.gemini_api_key }}' },
    claude: { model: '{{ config.claude_model }}', endpoint: '{{ config.claude_endpoint }}', api_key: '{{ config.claude_api_key }}' },
    bedrock: { model: '', endpoint: '', api_key: '' },
    ollama: { model: '', endpoint: '', api_key: '' },
};

function toggleBackendFields() {
    const backend = document.getElementById('backend').value;
    document.querySelectorAll('.backend-field').forEach(el => {
        const backends = el.getAttribute('data-backends').split(',');
        el.style.display = backends.includes(backend) ? '' : 'none';
    });
    // Populate fields with stored values for this backend
    const vals = backendDefaults[backend] || {};
    document.getElementById('apiKey').value = vals.api_key || '';
    document.getElementById('backendModel').value = vals.model || '';
    document.getElementById('backendEndpoint').value = vals.endpoint || '';
}
toggleBackendFields();
</script>
</body>
</html>
"""


@app.route("/")
def index():
    config = _load_config()
    return render_template_string(
        HTML_TEMPLATE,
        config=config,
        model_sizes=VALID_MODEL_SIZES,
        backends=SUPPORTED_BACKENDS,
    )


@app.route("/api/record/start", methods=["POST"])
def api_record_start():
    if _state["recording"]:
        return jsonify({"ok": False, "error": "Already recording"})

    try:
        config = _load_config()
        rec_config = RecorderConfig(output_dir=config.output_dir)
        recorder = Recorder(rec_config)
        recorder.start()
        _state["recorder"] = recorder
        _state["recording"] = True
        _state["start_time"] = time.time()
        _state["status"] = "recording"
        _state["error"] = None
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@app.route("/api/record/stop", methods=["POST"])
def api_record_stop():
    if not _state["recording"]:
        return jsonify({"ok": False, "error": "Not recording"})

    _state["recording"] = False
    _state["status"] = "saving"

    def process():
        try:
            mp3_path = _state["recorder"].stop()
            _state["last_mp3"] = mp3_path
            config = _load_config()
            transcriber = Transcriber(model_size=config.model_size)

            # Show download status if model isn't cached yet
            if not transcriber.is_model_cached():
                _state["status"] = "downloading"
            transcriber.ensure_model()

            _state["status"] = "transcribing"
            transcription = transcriber.transcribe(mp3_path)
            _state["transcription"] = transcription

            # Save transcription JSON
            json_dir = config.output_dir / "transcriptions"
            json_dir.mkdir(parents=True, exist_ok=True)
            transcription.to_json(json_dir / f"{mp3_path.stem}.json")

            _state["status"] = "summarizing"
            # Resolve per-backend api_key/model/endpoint
            backend = config.summarizer_backend
            api_key_map = {"openai": config.openai_api_key, "gemini": config.gemini_api_key, "claude": config.claude_api_key}
            model_map = {"openai": config.openai_model, "gemini": config.gemini_model, "claude": config.claude_model, "bedrock": config.bedrock_model}
            endpoint_map = {"openai": config.openai_endpoint, "claude": config.claude_endpoint}
            summarizer = Summarizer(
                backend=backend,
                api_key=api_key_map.get(backend, ""),
                model=model_map.get(backend, ""),
                endpoint=endpoint_map.get(backend, ""),
                ollama_host=config.ollama_host,
                ollama_model=config.ollama_model,
                bedrock_region=config.bedrock_region,
            )
            notes = summarizer.summarize(transcription)
            _state["notes"] = notes

            md_content = Exporter.to_markdown(notes, transcription)
            _state["md_content"] = md_content

            # Save notes
            notes_dir = config.output_dir / "notes"
            notes_dir.mkdir(parents=True, exist_ok=True)
            Exporter.save(md_content, notes_dir / f"{mp3_path.stem}.md")

            _state["status"] = "done"
        except Exception as e:
            _state["status"] = "error"
            _state["error"] = str(e)

    threading.Thread(target=process, daemon=True).start()
    return jsonify({"ok": True})


@app.route("/api/status")
def api_status():
    status = _state["status"]
    status_map = {
        "idle": "Idle",
        "recording": "Recording",
        "saving": "Saving recording...",
        "downloading": "Downloading Whisper model...",
        "transcribing": "Transcribing audio...",
        "summarizing": "Generating summary...",
        "done": "Done",
        "error": f"Error: {_state['error']}",
    }
    return jsonify({
        "status": status,
        "status_text": status_map.get(status, status),
        "notes": _state["md_content"] if status == "done" else None,
    })


@app.route("/api/export")
def api_export():
    if not _state["md_content"]:
        return "No notes to export", 404

    config = _load_config()
    stem = _state["last_mp3"].stem if _state["last_mp3"] else "meeting"
    export_path = config.output_dir / "notes" / f"{stem}.md"

    if export_path.exists():
        return send_file(str(export_path.resolve()), as_attachment=True, download_name=export_path.name)

    # Fallback: write and serve
    Exporter.save(_state["md_content"], export_path)
    return send_file(str(export_path.resolve()), as_attachment=True, download_name=export_path.name)


@app.route("/api/settings", methods=["POST"])
def api_settings():
    try:
        data = request.get_json()
        config = _load_config()
        config.output_dir = Path(data.get("output_dir", str(config.output_dir)))
        config.model_size = data.get("model_size", config.model_size)
        backend = data.get("backend", config.summarizer_backend)
        config.summarizer_backend = backend

        # Save per-backend settings to the correct config fields
        api_key = data.get("api_key", "")
        backend_model = data.get("backend_model", "")
        backend_endpoint = data.get("backend_endpoint", "")

        if backend == "openai":
            if api_key: config.openai_api_key = api_key
            if backend_model: config.openai_model = backend_model
            config.openai_endpoint = backend_endpoint
        elif backend == "gemini":
            if api_key: config.gemini_api_key = api_key
            if backend_model: config.gemini_model = backend_model
        elif backend == "claude":
            if api_key: config.claude_api_key = api_key
            if backend_model: config.claude_model = backend_model
            config.claude_endpoint = backend_endpoint
        elif backend == "bedrock":
            config.bedrock_region = data.get("bedrock_region", config.bedrock_region)
            config.bedrock_model = data.get("bedrock_model", config.bedrock_model)

        config.ollama_host = data.get("ollama_host", config.ollama_host)
        config.ollama_model = data.get("ollama_model", config.ollama_model)
        _save_config(config)
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


def run_web(host: str = "127.0.0.1", port: int = 5000):
    """Start the web UI server."""
    print(f"Meeting Recorder Web UI: http://{host}:{port}/")
    app.run(host=host, port=port, debug=False)


if __name__ == "__main__":
    run_web()
