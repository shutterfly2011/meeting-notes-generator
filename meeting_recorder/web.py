"""Web UI for the meeting recorder application using Flask."""

import json
import threading
import time
from datetime import datetime
from pathlib import Path

from flask import Flask, render_template_string, request, jsonify, send_file, Response

from meeting_recorder.config import AppConfig
from meeting_recorder.exporter import Exporter
from meeting_recorder.models import RecorderConfig, TranscriptionResult
from meeting_recorder.recorder import Recorder
from meeting_recorder.summarizer import Summarizer, SUPPORTED_BACKENDS
from meeting_recorder.transcriber import Transcriber, VALID_MODEL_SIZES

app = Flask(__name__)

_state = {
    "recorder": None,
    "recording": False,
    "start_time": None,
    "transcription": None,
    "transcript_text": None,
    "notes": None,
    "md_content": None,
    "status": "idle",
    "error": None,
    "last_mp3": None,
    "last_mp3_name": None,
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
        .btn-warning { background: #d97706; color: #fff; }
        .btn-warning:hover { background: #b45309; }
        button:disabled { opacity: 0.5; cursor: not-allowed; }
        .controls { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
        .timer { font-size: 1.5em; font-family: monospace; color: #1a1a2e; }
        .mode-toggle { display: flex; align-items: center; gap: 8px; font-size: 14px; }
        .mode-toggle label { cursor: pointer; font-weight: 500; }
        .switch { position: relative; width: 44px; height: 24px; }
        .switch input { opacity: 0; width: 0; height: 0; }
        .slider { position: absolute; cursor: pointer; top: 0; left: 0; right: 0; bottom: 0; background: #ccc; border-radius: 24px; transition: .3s; }
        .slider:before { position: absolute; content: ""; height: 18px; width: 18px; left: 3px; bottom: 3px; background: #fff; border-radius: 50%; transition: .3s; }
        .switch input:checked + .slider { background: #2563eb; }
        .switch input:checked + .slider:before { transform: translateX(20px); }
        .status { padding: 6px 14px; border-radius: 12px; font-size: 13px; font-weight: 600; display: inline-flex; align-items: center; gap: 6px; }
        .status-idle { background: #e5e7eb; color: #374151; }
        .status-recording { background: #fecaca; color: #991b1b; animation: pulse 1.5s infinite; }
        .status-saving { background: #e0e7ff; color: #3730a3; }
        .status-recorded { background: #dbeafe; color: #1e40af; }
        .status-downloading { background: #dbeafe; color: #1e40af; animation: pulse 2s infinite; }
        .status-extracting { background: #e0e7ff; color: #3730a3; animation: pulse 2s infinite; }
        .status-transcribing { background: #fef3c7; color: #92400e; animation: pulse 2s infinite; }
        .status-transcribed { background: #fef3c7; color: #92400e; }
        .status-summarizing { background: #ede9fe; color: #5b21b6; animation: pulse 2s infinite; }
        .status-done { background: #d1fae5; color: #065f46; }
        .status-error { background: #fecaca; color: #991b1b; }
        @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.6; } }
        .status-bar { background: #fff; border-radius: 8px; padding: 14px 20px; margin-bottom: 16px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); display: flex; align-items: center; gap: 12px; }
        .status-bar .status-icon { font-size: 20px; }
        .status-bar .status-label { font-size: 15px; font-weight: 500; color: #333; flex: 1; }
        .progress-steps { display: flex; gap: 0; margin-bottom: 16px; }
        .progress-step { flex: 1; height: 4px; background: #e5e7eb; border-radius: 2px; margin: 0 2px; transition: background 0.3s; }
        .progress-step.active { background: #2563eb; }
        .progress-step.completed { background: #16a34a; }
        .progress-step.error { background: #dc2626; }
        .output-box { white-space: pre-wrap; font-family: monospace; font-size: 13px; max-height: 400px; overflow-y: auto; background: #fafafa; padding: 16px; border-radius: 6px; border: 1px solid #e5e7eb; }
        .file-info { display: flex; align-items: center; gap: 10px; padding: 10px 14px; background: #f0f9ff; border: 1px solid #bae6fd; border-radius: 6px; font-size: 14px; color: #0369a1; }
        .file-info .file-icon { font-size: 18px; }
        .action-row { margin-top: 12px; display: flex; gap: 8px; align-items: center; }
        .hidden { display: none; }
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
    <h1 style="display: flex; align-items: center; justify-content: space-between;">
        Meeting Recorder & Summarizer
        <a href="/settings" title="Settings" style="color: #6b7280; text-decoration: none; font-size: 24px;">⚙️</a>
    </h1>

    <div class="card">
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px;">
            <h2 style="margin-bottom: 0;">Recording</h2>
            <div class="mode-toggle">
                <span>Manual</span>
                <label class="switch"><input type="checkbox" id="autopilot" checked onchange="onModeChange()"><span class="slider"></span></label>
                <span>Autopilot</span>
            </div>
        </div>
        <div class="controls">
            <button id="recordBtn" class="btn-primary" onclick="toggleRecording()">Start Recording</button>
            <span class="timer" id="timer">00:00:00</span>
        </div>
    </div>

    <div class="status-bar">
        <span class="status-icon" id="statusIcon">⏸</span>
        <span class="status-label" id="statusLabel">Idle — ready to record</span>
        <span class="status status-idle" id="statusBadge">Idle</span>
    </div>
    <div class="progress-steps">
        <div class="progress-step" id="step-recording" title="Recording"></div>
        <div class="progress-step" id="step-saving" title="Saving"></div>
        <div class="progress-step" id="step-downloading" title="Downloading model"></div>
        <div class="progress-step" id="step-transcribing" title="Transcribing"></div>
        <div class="progress-step" id="step-summarizing" title="Summarizing"></div>
        <div class="progress-step" id="step-done" title="Done"></div>
    </div>

    <!-- Audio file output -->
    <div class="card hidden" id="audioCard">
        <h2>Audio Recording</h2>
        <div class="file-info" id="audioFileInfo"><span class="file-icon">🎵</span><span id="audioFilePath" style="color: #0369a1;">—</span></div>
        <div class="action-row">
            <button class="btn-warning hidden" id="transcribeBtn" onclick="manualTranscribe()">Transcribe</button>
        </div>
    </div>

    <!-- Load audio/video from local file -->
    <div class="card">
        <h2>Or Load Audio / Video File</h2>
        <div class="controls">
            <input type="file" id="fileInput" accept="audio/*,video/*,.mp3,.wav,.m4a,.mp4,.mkv,.avi,.mov,.webm,.flv,.wmv" style="font-size: 14px; flex: 1;">
            <button class="btn-primary" onclick="loadAndTranscribe()">Transcribe</button>
        </div>
        <div style="font-size: 12px; color: #6b7280; margin-top: 6px;" id="loadHint">Supports audio (mp3, wav, m4a...) and video (mp4, mkv, avi, mov...) — audio will be extracted automatically.</div>
    </div>

    <!-- Transcript output -->
    <div class="card hidden" id="transcriptCard">
        <h2>Transcript</h2>
        <div id="transcriptArea" class="output-box">—</div>
        <div class="action-row">
            <button class="btn-success" onclick="downloadTranscript()">Download Transcript</button>
            <button class="btn-warning hidden" id="summarizeBtn" onclick="manualSummarize()">Summarize</button>
        </div>
    </div>

    <!-- Meeting notes output -->
    <div class="card hidden" id="notesCard">
        <h2>Meeting Notes</h2>
        <div id="notesArea" class="output-box">—</div>
        <div class="action-row">
            <button class="btn-success" onclick="downloadNotes()">Download Notes</button>
        </div>
    </div>
</div>
"""

HTML_TEMPLATE += """
<script>
let recording = false;
let timerInterval = null;
let seconds = 0;
let pollInterval = null;

function isAutopilot() { return document.getElementById('autopilot').checked; }

function onModeChange() {
    // Show/hide manual buttons based on current state
    const manual = !isAutopilot();
    document.getElementById('transcribeBtn').classList.toggle('hidden', !manual);
    document.getElementById('summarizeBtn').classList.toggle('hidden', !manual);
}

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
                // Reset output cards
                hide('audioCard'); hide('transcriptCard'); hide('notesCard');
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
    document.getElementById('recordBtn').textContent = 'Saving...';
    setStatus('saving', 'Saving recording...');

    const auto = isAutopilot();
    fetch('/api/record/stop', { method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ autopilot: auto }) })
        .then(r => r.json())
        .then(data => {
            if (data.ok) {
                pollInterval = setInterval(pollStatus, 1200);
            } else {
                setStatus('error', data.error || 'Failed');
                resetBtn();
            }
        });
}

function pollStatus() {
    fetch('/api/status').then(r => r.json()).then(data => {
        setStatus(data.status, data.status_text);

        // Show audio card when recording is saved
        if (data.audio_file) {
            document.getElementById('audioFilePath').textContent = data.audio_file;
            show('audioCard');
            document.getElementById('loadHint').innerHTML = 'Last recorded: <span style="color:#0369a1; font-weight:500;">' + data.audio_file + '</span>';
            if (!isAutopilot()) {
                document.getElementById('transcribeBtn').classList.remove('hidden');
            }
        }

        // Show transcript when available
        if (data.transcript) {
            document.getElementById('transcriptArea').textContent = data.transcript;
            show('transcriptCard');
            // Always show summarize button in manual mode when transcript is ready
            if (!isAutopilot()) {
                document.getElementById('summarizeBtn').classList.remove('hidden');
                document.getElementById('summarizeBtn').disabled = false;
            }
        }

        // Show notes when done
        if (data.notes) {
            document.getElementById('notesArea').textContent = data.notes;
            show('notesCard');
        }

        // Stop polling on terminal states
        if (data.status === 'done' || data.status === 'recorded' || data.status === 'transcribed') {
            clearInterval(pollInterval);
            resetBtn();
        } else if (data.status === 'error') {
            clearInterval(pollInterval);
            resetBtn();
        }
    });
}

function manualTranscribe() {
    document.getElementById('transcribeBtn').disabled = true;
    setStatus('transcribing', 'Transcribing audio...');
    fetch('/api/transcribe', { method: 'POST' })
        .then(r => r.json())
        .then(data => {
            if (data.ok) {
                pollInterval = setInterval(pollStatus, 1200);
            } else {
                setStatus('error', data.error || 'Transcription failed');
                document.getElementById('transcribeBtn').disabled = false;
            }
        });
}

function manualSummarize() {
    document.getElementById('summarizeBtn').disabled = true;
    setStatus('summarizing', 'Generating summary...');
    fetch('/api/summarize', { method: 'POST' })
        .then(r => r.json())
        .then(data => {
            if (data.ok) {
                pollInterval = setInterval(pollStatus, 1200);
            } else {
                setStatus('error', data.error || 'Summarization failed');
                document.getElementById('summarizeBtn').disabled = false;
            }
        });
}

function loadAndTranscribe() {
    const fileInput = document.getElementById('fileInput');
    if (!fileInput.files.length) { alert('Please select a file first.'); return; }
    const file = fileInput.files[0];
    const auto = isAutopilot();
    setStatus('transcribing', 'Uploading & processing...');
    document.getElementById('audioFilePath').textContent = file.name;
    show('audioCard');
    hide('transcriptCard'); hide('notesCard');
    const formData = new FormData();
    formData.append('file', file);
    formData.append('autopilot', auto ? '1' : '0');
    fetch('/api/load', { method: 'POST', body: formData })
        .then(r => r.json())
        .then(data => {
            if (data.ok) {
                pollInterval = setInterval(pollStatus, 1200);
            } else {
                setStatus('error', data.error || 'Load failed');
            }
        });
}

function resetBtn() {
    document.getElementById('recordBtn').disabled = false;
    document.getElementById('recordBtn').textContent = 'Start Recording';
    document.getElementById('recordBtn').className = 'btn-primary';
    document.getElementById('transcribeBtn').disabled = false;
    document.getElementById('summarizeBtn').disabled = false;
}

function updateTimer() {
    seconds++;
    const h = String(Math.floor(seconds / 3600)).padStart(2, '0');
    const m = String(Math.floor((seconds % 3600) / 60)).padStart(2, '0');
    const s = String(seconds % 60).padStart(2, '0');
    document.getElementById('timer').textContent = h + ':' + m + ':' + s;
}

function show(id) { document.getElementById(id).classList.remove('hidden'); }
function hide(id) { document.getElementById(id).classList.add('hidden'); }

function setStatus(type, text) {
    const badge = document.getElementById('statusBadge');
    const icon = document.getElementById('statusIcon');
    const label = document.getElementById('statusLabel');
    badge.textContent = text;
    badge.className = 'status status-' + type;
    const icons = {
        idle: '⏸', recording: '🔴', saving: '💾', recorded: '🎵',
        extracting: '🎬', downloading: '⬇️', transcribing: '🎙️', transcribed: '📝',
        summarizing: '🤖', done: '✅', error: '❌'
    };
    const labels = {
        idle: 'Idle — ready to record',
        recording: 'Recording in progress...',
        saving: 'Saving audio file...',
        recorded: 'Recording saved — ready to transcribe',
        extracting: 'Extracting audio from video...',
        downloading: 'Downloading Whisper model (first time only)...',
        transcribing: 'Transcribing audio with Whisper...',
        transcribed: 'Transcript ready — ready to summarize',
        summarizing: 'Generating meeting notes with AI...',
        done: 'Complete — meeting notes are ready',
        error: text
    };
    icon.textContent = icons[type] || '⏸';
    label.textContent = labels[type] || text;
    const stepOrder = ['recording', 'saving', 'downloading', 'transcribing', 'summarizing', 'done'];
    const currentIdx = stepOrder.indexOf(type);
    // Map recorded->saving completed, transcribed->transcribing completed
    let effectiveIdx = currentIdx;
    if (type === 'recorded') effectiveIdx = stepOrder.indexOf('saving');
    if (type === 'transcribed') effectiveIdx = stepOrder.indexOf('transcribing');
    stepOrder.forEach((step, idx) => {
        const el = document.getElementById('step-' + step);
        el.className = 'progress-step';
        if (type === 'error') { el.classList.add('error'); }
        else if (idx <= effectiveIdx) { el.classList.add('completed'); }
        else if (idx === effectiveIdx + 1 && type !== 'done') { el.classList.add('active'); }
    });
}

function downloadTranscript() { window.location.href = '/api/download/transcript'; }
function downloadNotes() { window.location.href = '/api/download/notes'; }

</script>
</body>
</html>
"""


SETTINGS_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Settings — Meeting Recorder</title>
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background: #f5f5f5; color: #333; }
        .container { max-width: 900px; margin: 0 auto; padding: 20px; }
        h1 { margin-bottom: 20px; color: #1a1a2e; display: flex; align-items: center; gap: 12px; }
        h1 a { color: #2563eb; text-decoration: none; font-size: 16px; }
        h1 a:hover { text-decoration: underline; }
        .card { background: #fff; border-radius: 8px; padding: 20px; margin-bottom: 16px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }
        .card h2 { font-size: 1.1em; margin-bottom: 12px; color: #555; }
        button { padding: 10px 20px; border: none; border-radius: 6px; cursor: pointer; font-size: 14px; font-weight: 500; }
        .btn-secondary { background: #6b7280; color: #fff; }
        .btn-secondary:hover { background: #4b5563; }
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
    <h1><a href="/">← Back</a> Settings</h1>
    <div class="card">
        <h2>General</h2>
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
    </div>
    <div class="card">
        <h2>LLM Backend</h2>
        <div class="form-row">
            <div class="form-group">
                <label>Backend</label>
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
            <div class="form-group backend-field" data-backends="bedrock">
                <label>Bedrock API Key (recommended)</label>
                <input type="password" id="bedrockApiKey" value="" placeholder="{{ '••••••••  (saved)' if config.bedrock_api_key else 'Bearer token from Bedrock console' }}">
            </div>
            <div class="form-group backend-field" data-backends="bedrock">
                <label>&nbsp;</label>
                <div style="font-size: 12px; color: #6b7280; padding-top: 4px;">Or use IAM credentials below (legacy)</div>
            </div>
        </div>
        <div class="form-row">
            <div class="form-group backend-field" data-backends="bedrock">
                <label>AWS Access Key ID (optional)</label>
                <input type="password" id="bedrockAccessKey" value="" placeholder="{{ '••••••••  (saved)' if config.bedrock_access_key else 'Leave blank if using API key above' }}">
            </div>
            <div class="form-group backend-field" data-backends="bedrock">
                <label>AWS Secret Access Key (optional)</label>
                <input type="password" id="bedrockSecretKey" value="" placeholder="{{ '••••••••  (saved)' if config.bedrock_secret_key else 'Leave blank if using API key above' }}">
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
    </div>
    <button class="btn-secondary" onclick="saveSettings()">Save Settings</button>
    <div id="settingsMsg"></div>
</div>
<script>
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
    const vals = backendDefaults[backend] || {};
    document.getElementById('apiKey').value = vals.api_key || '';
    document.getElementById('backendModel').value = vals.model || '';
    document.getElementById('backendEndpoint').value = vals.endpoint || '';
}
toggleBackendFields();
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
        bedrock_api_key: document.getElementById('bedrockApiKey').value,
        bedrock_access_key: document.getElementById('bedrockAccessKey').value,
        bedrock_secret_key: document.getElementById('bedrockSecretKey').value,
    };
    fetch('/api/settings', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body) })
        .then(r => r.json())
        .then(data => {
            const el = document.getElementById('settingsMsg');
            el.className = data.ok ? 'msg msg-success' : 'msg msg-error';
            el.textContent = data.ok ? 'Settings saved.' : (data.error || 'Failed');
            setTimeout(() => { el.textContent = ''; }, 3000);
        });
}
</script>
</body>
</html>
"""


def _make_summarizer(config: AppConfig) -> Summarizer:
    """Create a Summarizer from the current config."""
    backend = config.summarizer_backend
    api_key_map = {"openai": config.openai_api_key, "gemini": config.gemini_api_key, "claude": config.claude_api_key}
    model_map = {"openai": config.openai_model, "gemini": config.gemini_model, "claude": config.claude_model, "bedrock": config.bedrock_model}
    endpoint_map = {"openai": config.openai_endpoint, "claude": config.claude_endpoint}
    return Summarizer(
        backend=backend,
        api_key=api_key_map.get(backend, ""),
        model=model_map.get(backend, ""),
        endpoint=endpoint_map.get(backend, ""),
        ollama_host=config.ollama_host,
        ollama_model=config.ollama_model,
        bedrock_region=config.bedrock_region,
        bedrock_api_key=config.bedrock_api_key,
        bedrock_access_key=config.bedrock_access_key,
        bedrock_secret_key=config.bedrock_secret_key,
    )


def _run_transcribe(config: AppConfig) -> None:
    """Transcribe the last recorded audio (runs in background thread)."""
    try:
        transcriber = Transcriber(model_size=config.model_size)
        if not transcriber.is_model_cached():
            _state["status"] = "downloading"
        transcriber.ensure_model()

        _state["status"] = "transcribing"
        transcription = transcriber.transcribe(_state["last_mp3"])
        _state["transcription"] = transcription
        # Build timestamped transcript for display
        lines = []
        for seg in transcription.segments:
            mins, secs = divmod(int(seg.start), 60)
            hrs, mins = divmod(mins, 60)
            ts = f"[{hrs:02d}:{mins:02d}:{secs:02d}]"
            lines.append(f"{ts} {seg.text.strip()}")
        _state["transcript_text"] = "\n".join(lines) if lines else transcription.full_text

        # Save transcription JSON
        json_dir = config.output_dir / "transcriptions"
        json_dir.mkdir(parents=True, exist_ok=True)
        transcription.to_json(json_dir / f"{_state['last_mp3'].stem}.json")
    except Exception as e:
        _state["status"] = "error"
        _state["error"] = str(e)
        raise


def _run_summarize(config: AppConfig) -> None:
    """Summarize the current transcription (runs in background thread)."""
    try:
        _state["status"] = "summarizing"
        summarizer = _make_summarizer(config)
        notes = summarizer.summarize(_state["transcription"])
        _state["notes"] = notes

        md_content = Exporter.to_markdown(notes, _state["transcription"])
        _state["md_content"] = md_content

        notes_dir = config.output_dir / "notes"
        notes_dir.mkdir(parents=True, exist_ok=True)
        Exporter.save(md_content, notes_dir / f"{_state['last_mp3'].stem}.md")
    except Exception as e:
        _state["status"] = "error"
        _state["error"] = str(e)
        raise


@app.route("/")
def index():
    config = _load_config()
    return render_template_string(
        HTML_TEMPLATE,
        config=config,
        model_sizes=VALID_MODEL_SIZES,
        backends=SUPPORTED_BACKENDS,
    )


@app.route("/settings")
def settings_page():
    config = _load_config()
    return render_template_string(
        SETTINGS_TEMPLATE,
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
        _state["transcription"] = None
        _state["transcript_text"] = None
        _state["notes"] = None
        _state["md_content"] = None
        _state["last_mp3"] = None
        _state["last_mp3_name"] = None
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


@app.route("/api/record/stop", methods=["POST"])
def api_record_stop():
    if not _state["recording"]:
        return jsonify({"ok": False, "error": "Not recording"})

    _state["recording"] = False
    _state["status"] = "saving"

    data = request.get_json(silent=True) or {}
    autopilot = data.get("autopilot", True)

    def process():
        try:
            mp3_path = _state["recorder"].stop()
            _state["last_mp3"] = mp3_path
            _state["last_mp3_name"] = mp3_path.name

            if not autopilot:
                _state["status"] = "recorded"
                return

            config = _load_config()
            _run_transcribe(config)
            _state["status"] = "transcribed"  # brief moment
            _run_summarize(config)
            _state["status"] = "done"
        except Exception as e:
            _state["status"] = "error"
            _state["error"] = str(e)

    threading.Thread(target=process, daemon=True).start()
    return jsonify({"ok": True})


@app.route("/api/transcribe", methods=["POST"])
def api_transcribe():
    """Manual transcription trigger."""
    if not _state["last_mp3"]:
        return jsonify({"ok": False, "error": "No audio file to transcribe"})

    def process():
        try:
            config = _load_config()
            _run_transcribe(config)
            _state["status"] = "transcribed"
        except Exception:
            pass  # error already set in _run_transcribe

    threading.Thread(target=process, daemon=True).start()
    return jsonify({"ok": True})


@app.route("/api/summarize", methods=["POST"])
def api_summarize():
    """Manual summarization trigger."""
    if not _state["transcription"]:
        return jsonify({"ok": False, "error": "No transcript to summarize"})

    def process():
        try:
            config = _load_config()
            _run_summarize(config)
            _state["status"] = "done"
        except Exception:
            pass  # error already set in _run_summarize

    threading.Thread(target=process, daemon=True).start()
    return jsonify({"ok": True})


VIDEO_EXTENSIONS = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".flv", ".wmv", ".m4v"}


def _extract_audio_from_video(video_path: Path, output_dir: Path) -> Path:
    """Extract audio from a video file using ffmpeg. Returns path to extracted mp3."""
    import subprocess
    output_dir.mkdir(parents=True, exist_ok=True)
    audio_path = output_dir / f"{video_path.stem}_audio.mp3"
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(video_path), "-vn", "-acodec", "libmp3lame", "-q:a", "2", str(audio_path)],
        check=True, capture_output=True,
    )
    return audio_path


@app.route("/api/load", methods=["POST"])
def api_load():
    """Load a local audio or video file and optionally transcribe/summarize it."""
    config = _load_config()

    # Handle file upload (FormData)
    if "file" in request.files:
        file = request.files["file"]
        if not file.filename:
            return jsonify({"ok": False, "error": "Empty filename"})
        upload_dir = config.output_dir / "recordings"
        upload_dir.mkdir(parents=True, exist_ok=True)
        save_path = upload_dir / file.filename
        file.save(str(save_path))
        path = save_path
        autopilot = request.form.get("autopilot", "1") == "1"
    else:
        # Handle JSON path (legacy/API)
        data = request.get_json(silent=True) or {}
        file_path = data.get("file_path", "").strip()
        if not file_path:
            return jsonify({"ok": False, "error": "No file provided"})
        path = Path(file_path)
        if not path.exists():
            return jsonify({"ok": False, "error": f"File not found: {file_path}"})
        autopilot = data.get("autopilot", True)

    # If video file, extract audio first
    is_video = path.suffix.lower() in VIDEO_EXTENSIONS
    if is_video:
        try:
            _state["status"] = "extracting"
            audio_path = _extract_audio_from_video(path, config.output_dir / "recordings")
            _state["last_mp3"] = audio_path
            _state["last_mp3_name"] = f"{path.name} → {audio_path.name}"
        except Exception as e:
            _state["status"] = "error"
            _state["error"] = f"Failed to extract audio from video: {e}"
            return jsonify({"ok": False, "error": _state["error"]})
    else:
        _state["last_mp3"] = path
        _state["last_mp3_name"] = path.name

    _state["transcription"] = None
    _state["transcript_text"] = None
    _state["notes"] = None
    _state["md_content"] = None
    _state["error"] = None

    def process():
        try:
            _run_transcribe(config)
            if autopilot:
                _run_summarize(config)
                _state["status"] = "done"
            else:
                _state["status"] = "transcribed"
        except Exception:
            pass  # error already set

    threading.Thread(target=process, daemon=True).start()
    return jsonify({"ok": True})


@app.route("/api/status")
def api_status():
    status = _state["status"]
    status_map = {
        "idle": "Idle",
        "recording": "Recording",
        "saving": "Saving recording...",
        "recorded": "Recording saved",
        "extracting": "Extracting audio from video...",
        "downloading": "Downloading Whisper model...",
        "transcribing": "Transcribing audio...",
        "transcribed": "Transcript ready",
        "summarizing": "Generating summary...",
        "done": "Done",
        "error": f"Error: {_state['error']}",
    }
    return jsonify({
        "status": status,
        "status_text": status_map.get(status, status),
        "audio_file": str(_state["last_mp3"]) if _state["last_mp3"] else None,
        "transcript": _state["transcript_text"],
        "notes": _state["md_content"] if _state["md_content"] else None,
    })


@app.route("/api/download/audio")
def download_audio():
    if not _state["last_mp3"] or not _state["last_mp3"].exists():
        return "No audio file available", 404
    return send_file(str(_state["last_mp3"].resolve()), as_attachment=True, download_name=_state["last_mp3"].name)


@app.route("/api/download/transcript")
def download_transcript():
    if not _state["transcript_text"]:
        return "No transcript available", 404
    return Response(
        _state["transcript_text"],
        mimetype="text/plain",
        headers={"Content-Disposition": f"attachment; filename={_state['last_mp3'].stem}_transcript.txt"}
    )


@app.route("/api/download/notes")
def download_notes():
    if not _state["md_content"]:
        return "No notes available", 404
    stem = _state["last_mp3"].stem if _state["last_mp3"] else "meeting"
    return Response(
        _state["md_content"],
        mimetype="text/markdown",
        headers={"Content-Disposition": f"attachment; filename={stem}_notes.md"}
    )


@app.route("/api/settings", methods=["POST"])
def api_settings():
    try:
        data = request.get_json()
        config = _load_config()
        config.output_dir = Path(data.get("output_dir", str(config.output_dir)))
        config.model_size = data.get("model_size", config.model_size)
        backend = data.get("backend", config.summarizer_backend)
        config.summarizer_backend = backend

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
            bk = data.get("bedrock_api_key", "")
            ak = data.get("bedrock_access_key", "")
            sk = data.get("bedrock_secret_key", "")
            if bk: config.bedrock_api_key = bk
            if ak: config.bedrock_access_key = ak
            if sk: config.bedrock_secret_key = sk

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
