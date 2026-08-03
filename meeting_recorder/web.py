"""Web UI for the meeting recorder application using Flask."""

import base64
import io
import json
import threading
import time
from datetime import datetime
from pathlib import Path

from flask import Flask, render_template_string, request, jsonify, send_file, Response

from meeting_recorder.audio_monitor import AudioMonitor
from meeting_recorder.config import AppConfig
from meeting_recorder.exporter import Exporter
from meeting_recorder.models import RecorderConfig, TranscriptionResult
from meeting_recorder.recorder import Recorder
from meeting_recorder.screenshot import (
    ScreenshotCapturer,
    list_windows,
    capture_window,
    has_screen_recording_permission,
    request_screen_recording_permission,
)
from meeting_recorder.summarizer import Summarizer, SUPPORTED_BACKENDS
from meeting_recorder.transcriber import Transcriber, OnlineTranscriber, VALID_MODEL_SIZES

TRANSCRIBE_BACKENDS = ("local", "online")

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

# Audio monitoring state
_monitor = AudioMonitor()
_monitor_lock = threading.Lock()

# Screenshot state
_screenshot_capturer: ScreenshotCapturer | None = None

CONFIG_PATH = Path(".config.json")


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

        /* Audio device styles */
        .device-row { display: flex; align-items: center; gap: 10px; margin-bottom: 8px; }
        .device-row select { flex: 1; padding: 8px 12px; border: 1px solid #d1d5db; border-radius: 6px; font-size: 14px; }
        .device-row label { font-size: 13px; font-weight: 500; color: #555; min-width: 100px; }
        .signal-dot { width: 12px; height: 12px; border-radius: 50%; background: #d1d5db; transition: background 0.3s; flex-shrink: 0; }
        .signal-dot.active { background: #16a34a; }
        .signal-dot.warning { background: #d97706; }
        .level-bar { width: 80px; height: 8px; background: #e5e7eb; border-radius: 4px; overflow: hidden; flex-shrink: 0; }
        .level-bar-fill { height: 100%; background: #16a34a; border-radius: 4px; transition: width 0.15s; width: 0%; }
        .silence-warning { color: #dc2626; font-size: 12px; font-weight: 500; margin-top: 4px; display: none; align-items: center; gap: 4px; }
        .silence-warning.visible { display: flex; }

        /* Screenshot styles */
        .screenshot-controls { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 10px; }
        .screenshot-controls select { padding: 6px 10px; border: 1px solid #d1d5db; border-radius: 6px; font-size: 13px; }
        #screenshotWindow { min-width: 190px; }
        .screenshot-controls label { font-size: 13px; font-weight: 500; color: #555; }
        .screenshot-preview { width: 100%; max-width: 360px; height: 200px; background: #1e1e1e; border-radius: 6px; display: flex; align-items: center; justify-content: center; overflow: hidden; margin-top: 8px; }
        .screenshot-preview img { max-width: 100%; max-height: 100%; object-fit: contain; }
        .screenshot-preview .placeholder { color: #888; font-size: 13px; }
        .checkbox-row { display: flex; align-items: center; gap: 6px; }
        .checkbox-row input[type="checkbox"] { width: 16px; height: 16px; }
        .settings-grid { display: flex; flex-direction: column; gap: 16px; }
        .sub-card { background: #f8fafc; border: 1px solid #e5e7eb; border-radius: 10px; padding: 16px; }
        .transcribe-header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 16px; }
        .toggle-row { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
        .section { background: #f9fafb; border: 1px solid #e5e7eb; border-radius: 10px; padding: 16px; margin-bottom: 16px; }
        .section h3 { margin-bottom: 12px; font-size: 1em; color: #334155; }
    </style>
</head>
<body>
<div class="container">
    <h1 style="display: flex; align-items: center; justify-content: space-between;">
        Meeting Recorder & Summarizer
        <a href="/settings" title="Settings" style="color: #6b7280; text-decoration: none; font-size: 24px;">&#9881;&#65039;</a>
    </h1>

    <div class="card">
        <div class="status-bar">
            <span class="status-icon" id="statusIcon">&#9208;</span>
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
    </div>

    <div class="card">
        <h2>Recording</h2>
        <div class="controls">
            <button id="recordBtn" class="btn-primary" onclick="toggleRecording()">Start Recording</button>
            <span class="timer" id="timer">00:00:00</span>
        </div>
    </div>

    <div class="card">
        <h2>Recording Settings</h2>
        <div class="settings-grid">
            <div class="sub-card">
                <h3>Audio Devices</h3>
                <div class="device-row">
                    <div class="signal-dot" id="micSignal"></div>
                    <label>Microphone:</label>
                    <select id="micDevice" onchange="onDeviceChanged()"></select>
                    <div class="level-bar"><div class="level-bar-fill" id="micLevel"></div></div>
                </div>
                <div class="device-row">
                    <div class="signal-dot" id="sysSignal"></div>
                    <label>System Audio:</label>
                    <select id="sysDevice" onchange="onDeviceChanged()"></select>
                    <div class="level-bar"><div class="level-bar-fill" id="sysLevel"></div></div>
                </div>
                <div id="sysAudioNote" style="display:none; font-size:12px; color:#92400e; background:#fef3c7; border:1px solid #fde68a; border-radius:6px; padding:8px 12px; margin-top:4px; line-height:1.5;"></div>
                <div style="display: flex; align-items: center; gap: 10px; margin-top: 8px;">
                    <button class="btn-secondary" onclick="reinitDevices()" style="padding: 6px 14px; font-size: 13px;">Refresh Devices</button>
                    <div class="silence-warning" id="silenceWarning">&#9888;&#65039; No audio signal detected — check device selection</div>
                </div>
            </div>
            <div class="sub-card">
                <h3>Screenshot Options</h3>
                <div class="screenshot-controls">
                    <div class="checkbox-row">
                        <input type="checkbox" id="screenshotEnabled" onchange="onScreenshotToggle()">
                        <label for="screenshotEnabled">Enable</label>
                    </div>
                    <label style="margin-left: 12px;">Application:</label>
                    <select id="screenshotWindow" disabled onmousedown="refreshWindows()" onchange="refreshPreview()"></select>
                    <label style="margin-left: 8px;">Interval (s):</label>
                    <select id="screenshotInterval" disabled>
                        <option value="5">5</option>
                        <option value="10" selected>10</option>
                        <option value="15">15</option>
                        <option value="30">30</option>
                        <option value="60">60</option>
                        <option value="120">120</option>
                    </select>
                </div>
                <div class="checkbox-row" style="margin-left: 8px; margin-bottom: 10px;">
                    <input type="checkbox" id="skipVideoFeeds" checked disabled>
                    <label for="skipVideoFeeds">Skip video feeds</label>
                </div>
                <button class="btn-secondary" onclick="refreshWindows()" disabled id="refreshAppsBtn" style="padding: 6px 14px; font-size: 13px;">Refresh Apps</button>
                <div class="screenshot-preview" id="screenshotPreview" style="margin-top: 12px;">
                    <span class="placeholder">Enable and select an application</span>
                </div>
            </div>
        </div>
    </div>

    <div class="card">
        <div class="transcribe-header">
            <h2 style="margin:0;">Transcribe &amp; Summarize</h2>
            <div class="toggle-row">
                <div class="mode-toggle">
                    <label class="switch"><input type="checkbox" id="autoTranscribe" onchange="onAutoChange()"><span class="slider"></span></label>
                    <span>Auto Transcribe</span>
                </div>
                <div class="mode-toggle">
                    <label class="switch"><input type="checkbox" id="autoSummarize" onchange="onAutoChange()"><span class="slider"></span></label>
                    <span>Auto Summarize</span>
                </div>
            </div>
        </div>
        <div class="section hidden" id="audioCard">
            <h3>Audio Recording</h3>
            <div class="file-info" id="audioFileInfo"><span class="file-icon">&#127925;</span><span id="audioFilePath" style="color: #0369a1;">—</span></div>
            <div class="action-row">
                <button class="btn-warning hidden" id="transcribeBtn" onclick="manualTranscribe()">Transcribe</button>
            </div>
        </div>
        <div class="section hidden" id="transcriptCard">
            <h3>Transcript</h3>
            <div id="transcriptArea" class="output-box">—</div>
            <div class="action-row">
                <button class="btn-success" onclick="downloadTranscript()">Download Transcript</button>
                <button class="btn-warning hidden" id="summarizeBtn" onclick="manualSummarize()">Summarize</button>
            </div>
        </div>
        <div class="section hidden" id="notesCard">
            <h3>Meeting Notes</h3>
            <div id="notesArea" class="output-box">—</div>
            <div class="action-row">
                <button class="btn-success" onclick="downloadNotes()">Download Notes</button>
            </div>
        </div>
    </div>

    <div class="card">
        <h2>Manual transcribe</h2>
        <div class="section">
            <div class="controls">
                <input type="file" id="fileInput" accept="audio/*,video/*,.mp3,.wav,.m4a,.mp4,.mkv,.avi,.mov,.webm,.flv,.wmv" style="font-size: 14px; flex: 1;">
                <button class="btn-primary" onclick="loadAndTranscribe()">{{ 'Transcribe' if config.transcribe_enabled else 'Load' }}</button>
            </div>
            <div style="font-size: 12px; color: #6b7280; margin-top: 6px;" id="loadHint">Supports audio (mp3, wav, m4a...) and video (mp4, mkv, avi, mov...) — audio will be extracted automatically.</div>
        </div>
    </div>
</div>
"""

HTML_TEMPLATE += """
<script>
let recording = false;
let timerInterval = null;
let startTime = null;
let pollInterval = null;
let levelInterval = null;
let previewInterval = null;
let silenceCheckStart = null;
const TRANSCRIBE_ENABLED = {{ 'true' if config.transcribe_enabled else 'false' }};

function isAutoTranscribe() { return document.getElementById('autoTranscribe').checked; }
function isAutoSummarize() { return document.getElementById('autoSummarize').checked; }

function onAutoChange() {
    const summarize = document.getElementById('autoSummarize');
    const transcribe = document.getElementById('autoTranscribe');
    if (summarize.checked && !transcribe.checked) {
        transcribe.checked = true;
    }
}

// ---- Audio Devices ----

function reinitDevices() {
    // Reinitialize PortAudio server-side (picks up newly added/removed devices),
    // then reload the device lists.
    const btn = event && event.target;
    if (btn) { btn.disabled = true; btn.textContent = 'Refreshing...'; }
    fetch('/api/devices/refresh', { method: 'POST' })
        .then(r => r.json())
        .then(() => refreshDevices())
        .finally(() => { if (btn) { btn.disabled = false; btn.textContent = 'Refresh Devices'; } });
}

function refreshDevices() {
    fetch('/api/devices').then(r => r.json()).then(data => {
        const micSel = document.getElementById('micDevice');
        const sysSel = document.getElementById('sysDevice');
        const sysNote = document.getElementById('sysAudioNote');
        micSel.innerHTML = '';
        sysSel.innerHTML = '';

        // Microphone dropdown: input-only devices.
        data.mic_devices.forEach(d => {
            const opt = document.createElement('option');
            opt.value = d.index;
            opt.textContent = d.name + (d.default ? ' (default)' : '');
            micSel.appendChild(opt);
        });

        if (!data.system_audio_available) {
            // macOS without BlackHole: system audio capture is impossible.
            const opt = document.createElement('option');
            opt.value = -1;
            opt.textContent = 'Unavailable — BlackHole not installed';
            sysSel.appendChild(opt);
            sysSel.disabled = true;
            if (data.platform === 'macos') {
                sysNote.innerHTML = '&#9888;&#65039; To capture system audio on macOS, install BlackHole (<code>brew install blackhole-2ch</code>) and route output to it via a Multi-Output Device.';
                sysNote.style.display = 'block';
            }
        } else {
            sysSel.disabled = false;
            sysNote.style.display = 'none';
            // "Auto" entry first, then the capture sources.
            const autoOpt = document.createElement('option');
            autoOpt.value = -1;
            autoOpt.textContent = (data.platform === 'macos') ? 'Auto (BlackHole)' : 'Auto (default output)';
            sysSel.appendChild(autoOpt);
            data.sys_devices.forEach(d => {
                const opt = document.createElement('option');
                opt.value = d.index;
                opt.textContent = d.name + (d.default ? ' (default)' : '');
                sysSel.appendChild(opt);
            });
            sysSel.value = (data.sys_device !== null) ? data.sys_device : -1;
        }

        if (data.mic_device !== null) micSel.value = data.mic_device;
        onDeviceChanged();
    });
}

function onDeviceChanged() {
    const mic = document.getElementById('micDevice').value;
    const sys = document.getElementById('sysDevice').value;
    fetch('/api/devices/select', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ mic_device: parseInt(mic), sys_device: parseInt(sys) })
    });
}

function updateLevels() {
    fetch('/api/audio-levels').then(r => r.json()).then(data => {
        const micRms = data.mic_rms;
        const sysRms = data.sys_rms;
        // Normalize RMS (int16 max ~32768, typical speech ~500-3000)
        const micPct = Math.min(100, (micRms / 3000) * 100);
        const sysPct = Math.min(100, (sysRms / 3000) * 100);
        document.getElementById('micLevel').style.width = micPct + '%';
        document.getElementById('sysLevel').style.width = sysPct + '%';
        // Signal dots
        document.getElementById('micSignal').className = micRms > 50 ? 'signal-dot active' : 'signal-dot';
        document.getElementById('sysSignal').className = sysRms > 50 ? 'signal-dot active' : 'signal-dot';
        // Silence warning (show after 5s of recording with no signal)
        if (recording) {
            if (!silenceCheckStart) silenceCheckStart = Date.now();
            const elapsed = Date.now() - silenceCheckStart;
            if (elapsed > 5000 && micRms < 50 && sysRms < 50) {
                document.getElementById('silenceWarning').classList.add('visible');
            } else if (micRms > 50 || sysRms > 50) {
                document.getElementById('silenceWarning').classList.remove('visible');
            }
        } else {
            silenceCheckStart = null;
            // Also show warning in idle if both silent for monitoring
            if (micRms < 50 && sysRms < 50) {
                // Only show if monitoring has been active a bit
            }
            document.getElementById('silenceWarning').classList.remove('visible');
        }
    }).catch(() => {});
}

// ---- Screenshot ----

function onScreenshotToggle() {
    const enabled = document.getElementById('screenshotEnabled').checked;
    document.getElementById('screenshotWindow').disabled = !enabled;
    document.getElementById('screenshotInterval').disabled = !enabled;
    document.getElementById('skipVideoFeeds').disabled = !enabled;
    document.getElementById('refreshAppsBtn').disabled = !enabled;
    if (enabled) {
        refreshWindows();
        startPreviewPolling();
    } else {
        stopPreviewPolling();
        document.getElementById('screenshotPreview').innerHTML = '<span class="placeholder">Enable and select an application</span>';
        // Stop server-side capturer if running
        fetch('/api/screenshot/stop', { method: 'POST' });
    }
}

function refreshWindows() {
    return fetch('/api/screenshot/windows').then(r => r.json()).then(data => {
        const sel = document.getElementById('screenshotWindow');
        const prev = sel.value;  // preserve current selection across refreshes
        sel.innerHTML = '';
        data.windows.forEach(w => {
            const opt = document.createElement('option');
            opt.value = w.id;
            opt.textContent = w.title;
            sel.appendChild(opt);
        });
        // Restore prior selection if it still exists, else pick the first.
        const stillThere = data.windows.some(w => String(w.id) === prev);
        if (stillThere) {
            sel.value = prev;
        } else if (data.windows.length > 0) {
            refreshPreview();
        }
    });
}

function refreshPreview() {
    const windowId = document.getElementById('screenshotWindow').value;
    if (!windowId) return;
    fetch('/api/screenshot/preview?window_id=' + windowId).then(r => r.json()).then(data => {
        const container = document.getElementById('screenshotPreview');
        if (data.image) {
            container.innerHTML = '<img src="data:image/png;base64,' + data.image + '" alt="Preview">';
        } else if (data.permission_required) {
            stopPreviewPolling();
            container.innerHTML = '<span class="placeholder" style="color:#fca5a5; padding:12px; text-align:center; line-height:1.5;">&#128274; ' + data.error + '</span>';
        } else {
            container.innerHTML = '<span class="placeholder">' + (data.error || 'No preview available') + '</span>';
        }
    }).catch(() => {});
}

function startPreviewPolling() {
    stopPreviewPolling();
    previewInterval = setInterval(refreshPreview, 1000);
}

function stopPreviewPolling() {
    if (previewInterval) { clearInterval(previewInterval); previewInterval = null; }
}

// ---- Recording ----

function toggleRecording() {
    if (!recording) startRecording();
    else stopRecording();
}

function startRecording() {
    // Start screenshot capturer if enabled
    const ssEnabled = document.getElementById('screenshotEnabled').checked;
    if (ssEnabled) {
        const windowId = document.getElementById('screenshotWindow').value;
        const interval = document.getElementById('screenshotInterval').value;
        const filterFaces = document.getElementById('skipVideoFeeds').checked;
        fetch('/api/screenshot/start', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ window_id: parseInt(windowId), interval: parseInt(interval), filter_faces: filterFaces })
        });
    }

    fetch('/api/record/start', { method: 'POST' })
        .then(r => r.json())
        .then(data => {
            if (data.ok) {
                recording = true;
                startTime = Date.now();
                hide('audioCard'); hide('transcriptCard'); hide('notesCard');
                document.getElementById('recordBtn').textContent = 'Stop Recording';
                document.getElementById('recordBtn').className = 'btn-danger';
                setStatus('recording', 'Recording');
                timerInterval = setInterval(updateTimer, 500);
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

    // Stop screenshot capturer
    fetch('/api/screenshot/stop', { method: 'POST' });

    const autoTranscribe = isAutoTranscribe();
    const autoSummarize = isAutoSummarize();
    fetch('/api/record/stop', { method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ autotranscribe: autoTranscribe, autosummarize: autoSummarize }) })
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
        if (data.audio_file) {
            document.getElementById('audioFilePath').textContent = data.audio_file;
            show('audioCard');
            document.getElementById('loadHint').innerHTML = 'Last recorded: <span style="color:#0369a1; font-weight:500;">' + data.audio_file + '</span>';
            if (data.transcript) {
                document.getElementById('transcribeBtn').classList.add('hidden');
            } else {
                document.getElementById('transcribeBtn').classList.toggle('hidden', !TRANSCRIBE_ENABLED);
            }
        }
        if (data.transcript) {
            document.getElementById('transcriptArea').textContent = data.transcript;
            show('transcriptCard');
            const summarizeBtn = document.getElementById('summarizeBtn');
            summarizeBtn.classList.toggle('hidden', !!data.notes || !TRANSCRIBE_ENABLED);
            summarizeBtn.disabled = false;
        }
        if (data.notes) {
            document.getElementById('notesArea').textContent = data.notes;
            show('notesCard');
        }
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
            if (data.ok) { pollInterval = setInterval(pollStatus, 1200); }
            else { setStatus('error', data.error || 'Transcription failed'); document.getElementById('transcribeBtn').disabled = false; }
        });
}

function manualSummarize() {
    document.getElementById('summarizeBtn').disabled = true;
    setStatus('summarizing', 'Generating summary...');
    fetch('/api/summarize', { method: 'POST' })
        .then(r => r.json())
        .then(data => {
            if (data.ok) { pollInterval = setInterval(pollStatus, 1200); }
            else { setStatus('error', data.error || 'Summarization failed'); document.getElementById('summarizeBtn').disabled = false; }
        });
}

function loadAndTranscribe() {
    const fileInput = document.getElementById('fileInput');
    if (!fileInput.files.length) { alert('Please select a file first.'); return; }
    const file = fileInput.files[0];
    const autoTranscribe = isAutoTranscribe();
    const autoSummarize = isAutoSummarize();
    setStatus('transcribing', 'Uploading & processing...');
    document.getElementById('audioFilePath').textContent = file.name;
    show('audioCard');
    hide('transcriptCard'); hide('notesCard');
    const formData = new FormData();
    formData.append('file', file);
    formData.append('autotranscribe', autoTranscribe ? '1' : '0');
    formData.append('autosummarize', autoSummarize ? '1' : '0');
    fetch('/api/load', { method: 'POST', body: formData })
        .then(r => r.json())
        .then(data => {
            if (data.ok) { pollInterval = setInterval(pollStatus, 1200); }
            else { setStatus('error', data.error || 'Load failed'); }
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
    if (!startTime) return;
    const elapsed = Math.floor((Date.now() - startTime) / 1000);
    const h = String(Math.floor(elapsed / 3600)).padStart(2, '0');
    const m = String(Math.floor((elapsed % 3600) / 60)).padStart(2, '0');
    const s = String(elapsed % 60).padStart(2, '0');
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
    const icons = { idle: '\\u23F8', recording: '\\uD83D\\uDD34', saving: '\\uD83D\\uDCBE', recorded: '\\uD83C\\uDFB5', extracting: '\\uD83C\\uDFAC', downloading: '\\u2B07\\uFE0F', transcribing: '\\uD83C\\uDF99\\uFE0F', transcribed: '\\uD83D\\uDCDD', summarizing: '\\uD83E\\uDD16', done: '\\u2705', error: '\\u274C' };
    const labels = { idle: 'Idle \\u2014 ready to record', recording: 'Recording in progress...', saving: 'Saving audio file...', recorded: 'Recording saved \\u2014 ready to transcribe', extracting: 'Extracting audio from video...', downloading: 'Downloading Whisper model (first time only)...', transcribing: 'Transcribing audio with Whisper...', transcribed: 'Transcript ready \\u2014 ready to summarize', summarizing: 'Generating meeting notes with AI...', done: 'Complete \\u2014 meeting notes are ready', error: text };
    icon.textContent = icons[type] || '\\u23F8';
    label.textContent = labels[type] || text;
    const stepOrder = ['recording', 'saving', 'downloading', 'transcribing', 'summarizing', 'done'];
    const currentIdx = stepOrder.indexOf(type);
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

// Initialize on page load
document.addEventListener('DOMContentLoaded', function() {
    refreshDevices();
    levelInterval = setInterval(updateLevels, 300);
});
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
    <h1><a href="/">&larr; Back</a> Settings</h1>
    <div class="card">
        <h2>General</h2>
        <div class="form-row">
            <div class="form-group">
                <label>Output Directory</label>
                <input type="text" id="outputDir" value="{{ config.output_dir }}">
            </div>
        </div>
    </div>
    <div class="card">
        <h2>Transcription</h2>
        <div class="form-group">
            <label style="display: flex; align-items: center; gap: 8px; font-weight: 500; color: #333;">
                <input type="checkbox" id="transcribeEnabled" {{ 'checked' if config.transcribe_enabled else '' }} onchange="toggleTranscribeFields()" style="width: auto;">
                Enable Audio Transcription
            </label>
        </div>
        <div class="form-row">
            <div class="form-group">
                <label>Method</label>
                <select id="transcribeBackend" onchange="toggleTranscribeFields()">
                    <option value="local" {{ 'selected' if config.transcribe_backend == 'local' else '' }}>Local (Whisper)</option>
                    <option value="online" {{ 'selected' if config.transcribe_backend == 'online' else '' }}>Online (OpenAI Whisper API)</option>
                </select>
            </div>
            <div class="form-group transcribe-field" data-methods="local">
                <label>Whisper Model</label>
                <select id="modelSize">
                    {% for m in model_sizes %}<option value="{{ m }}" {{ 'selected' if m == config.model_size else '' }}>{{ m }}</option>{% endfor %}
                </select>
            </div>
            <div class="form-group transcribe-field" data-methods="online">
                <label>OpenAI API Key</label>
                <input type="password" id="transcribeApiKey" value="" placeholder="{{ '••••••••  (saved)' if config.openai_api_key else 'Leave blank to use environment variable' }}">
            </div>
        </div>
        <div class="form-row">
            <div class="form-group transcribe-field" data-methods="online">
                <label>Online Model</label>
                <input type="text" id="transcribeModel" value="{{ config.openai_transcribe_model }}">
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
            <div class="form-group backend-field" data-backends="openai,gemini,claude,openrouter">
                <label>API Key</label>
                <input type="password" id="apiKey" value="" placeholder="Leave blank to use environment variable">
            </div>
        </div>
        <div class="form-row">
            <div class="form-group backend-field" data-backends="openai,gemini,claude,openrouter">
                <label>Model ID</label>
                <input type="text" id="backendModel" value="">
            </div>
            <div class="form-group backend-field" data-backends="openai,claude,openrouter">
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
    openrouter: { model: '{{ config.openrouter_model }}', endpoint: '{{ config.openrouter_endpoint }}', api_key: '{{ config.openrouter_api_key }}' },
};
const backendModelPlaceholders = {
    openrouter: 'e.g. openai/gpt-4o-mini, anthropic/claude-sonnet-4',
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
    document.getElementById('backendModel').placeholder = backendModelPlaceholders[backend] || '';
    document.getElementById('backendEndpoint').value = vals.endpoint || '';
}
toggleBackendFields();
function toggleTranscribeFields() {
    const enabled = document.getElementById('transcribeEnabled').checked;
    const method = document.getElementById('transcribeBackend').value;
    document.getElementById('transcribeBackend').disabled = !enabled;
    document.querySelectorAll('.transcribe-field').forEach(el => {
        const methods = el.getAttribute('data-methods').split(',');
        el.style.display = methods.includes(method) ? '' : 'none';
        el.querySelectorAll('input, select').forEach(field => { field.disabled = !enabled; });
    });
}
toggleTranscribeFields();
function saveSettings() {
    const backend = document.getElementById('backend').value;
    const body = {
        output_dir: document.getElementById('outputDir').value,
        model_size: document.getElementById('modelSize').value,
        transcribe_enabled: document.getElementById('transcribeEnabled').checked,
        transcribe_backend: document.getElementById('transcribeBackend').value,
        transcribe_api_key: document.getElementById('transcribeApiKey').value,
        transcribe_model: document.getElementById('transcribeModel').value,
        backend: backend,
        api_key: document.getElementById('apiKey').value,
        backend_model: document.getElementById('backendModel').value,
        backend_endpoint: document.getElementById('backendEndpoint').value,
        ollama_host: document.getElementById('ollamaHost').value,
        ollama_model: document.getElementById('ollamaModel').value,
        bedrock_region: document.getElementById('bedrockRegion').value,
        bedrock_model: document.getElementById('bedrockModel').value,
        bedrock_api_key: document.getElementById('bedrockApiKey').value,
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


# ---- Helper functions ----

def _make_summarizer(config: AppConfig) -> Summarizer:
    """Create a Summarizer from the current config."""
    backend = config.summarizer_backend
    api_key_map = {"openai": config.openai_api_key, "gemini": config.gemini_api_key, "claude": config.claude_api_key, "openrouter": config.openrouter_api_key}
    model_map = {"openai": config.openai_model, "gemini": config.gemini_model, "claude": config.claude_model, "bedrock": config.bedrock_model, "openrouter": config.openrouter_model}
    endpoint_map = {"openai": config.openai_endpoint, "claude": config.claude_endpoint, "openrouter": config.openrouter_endpoint}
    return Summarizer(
        backend=backend,
        api_key=api_key_map.get(backend, ""),
        model=model_map.get(backend, ""),
        endpoint=endpoint_map.get(backend, ""),
        ollama_host=config.ollama_host,
        ollama_model=config.ollama_model,
        bedrock_region=config.bedrock_region,
        bedrock_api_key=config.bedrock_api_key,
    )


def _run_transcribe(config: AppConfig) -> None:
    """Transcribe the last recorded audio (runs in background thread)."""
    try:
        if config.transcribe_backend == "online":
            transcriber = OnlineTranscriber(
                api_key=config.openai_api_key,
                model=config.openai_transcribe_model,
                endpoint=config.openai_endpoint,
            )
            _state["status"] = "transcribing"
            transcription = transcriber.transcribe(_state["last_mp3"])
        else:
            transcriber = Transcriber(model_size=config.model_size)
            if not transcriber.is_model_cached():
                _state["status"] = "downloading"
            transcriber.ensure_model()

            _state["status"] = "transcribing"
            transcription = transcriber.transcribe(_state["last_mp3"])

        _state["transcription"] = transcription
        _state["transcript_text"] = transcription.to_srt()

        transcriptions_dir = config.output_dir / "transcriptions"
        transcriptions_dir.mkdir(parents=True, exist_ok=True)
        stem = _state["last_mp3"].stem
        transcription.to_json(transcriptions_dir / f"{stem}.json")
        (transcriptions_dir / f"{stem}.srt").write_text(transcription.to_srt(), encoding="utf-8")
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


# ---- Routes ----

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


# ---- Audio Device APIs ----

def _list_input_devices() -> list[dict]:
    """Return input-only devices (microphones), deduplicated by name."""
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        try:
            default_in = sd.default.device[0]
        except Exception:
            default_in = None
        result = []
        seen: set[str] = set()
        for i, d in enumerate(devices):
            if d.get("max_input_channels", 0) > 0 and d.get("max_output_channels", 0) == 0:
                name = (d.get("name") or f"Device {i}").strip()
                low = name.lower()
                if not name or name in seen:
                    continue
                if "sound mapper" in low or "primary sound" in low:
                    continue
                seen.add(name)
                result.append({"index": i, "name": name, "default": i == default_in})
        return result
    except Exception:
        return []


def _list_output_devices() -> list[dict]:
    """Return output-only devices (playback), deduplicated by name."""
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        try:
            default_out = sd.default.device[1]
        except Exception:
            default_out = None
        result = []
        seen: set[str] = set()
        for i, d in enumerate(devices):
            if d.get("max_output_channels", 0) > 0 and d.get("max_input_channels", 0) == 0:
                name = (d.get("name") or f"Device {i}").strip()
                low = name.lower()
                if not name or name in seen:
                    continue
                if "sound mapper" in low or "primary sound" in low:
                    continue
                seen.add(name)
                result.append({"index": i, "name": name, "default": i == default_out})
        return result
    except Exception:
        return []


def _list_blackhole_sources() -> list[dict]:
    """Return BlackHole (and similar loopback) input devices for macOS system capture."""
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        result = []
        seen: set[str] = set()
        for i, d in enumerate(devices):
            name = (d.get("name") or "").strip()
            low = name.lower()
            if d.get("max_input_channels", 0) > 0 and ("blackhole" in low or "loopback" in low or "soundflower" in low):
                if name in seen:
                    continue
                seen.add(name)
                result.append({"index": i, "name": name, "default": False})
        return result
    except Exception:
        return []


@app.route("/api/devices")
def api_devices():
    """List input (mic) and system-audio capture devices, platform-aware.

    On macOS, system audio can only be captured via a virtual loopback device
    (BlackHole). On Windows, any playback device can be captured via WASAPI
    loopback, so output devices are listed.
    """
    import sys as _sys
    platform = "macos" if _sys.platform == "darwin" else ("windows" if _sys.platform == "win32" else "other")

    mic_devices = _list_input_devices()

    if platform == "macos":
        sys_devices = _list_blackhole_sources()
        system_audio_available = len(sys_devices) > 0
    else:
        sys_devices = _list_output_devices()
        system_audio_available = True

    config = _load_config()

    mic_device = None
    if config.mic_device_name:
        for d in mic_devices:
            if d["name"] == config.mic_device_name:
                mic_device = d["index"]
                break
    sys_device = None
    if config.system_device_name:
        for d in sys_devices:
            if d["name"] == config.system_device_name:
                sys_device = d["index"]
                break

    return jsonify({
        "platform": platform,
        "system_audio_available": system_audio_available,
        "mic_devices": mic_devices,
        "sys_devices": sys_devices,
        "mic_device": mic_device,
        "sys_device": sys_device,
    })


@app.route("/api/devices/select", methods=["POST"])
def api_devices_select():
    """Select audio devices and restart the audio monitor."""
    data = request.get_json()
    mic_idx = data.get("mic_device")
    sys_idx = data.get("sys_device")

    # Save device names to config (look up in the appropriate device list).
    config = _load_config()
    if mic_idx is not None and mic_idx >= 0:
        for d in _list_input_devices():
            if d["index"] == mic_idx:
                config.mic_device_name = d["name"]
                break
    if sys_idx is not None and sys_idx >= 0:
        # System source list is platform-aware (BlackHole on macOS, outputs on Windows).
        import sys as _sys
        sys_list = _list_blackhole_sources() if _sys.platform == "darwin" else _list_output_devices()
        for d in sys_list:
            if d["index"] == sys_idx:
                config.system_device_name = d["name"]
                break
    else:
        # "auto" was selected for system audio.
        config.system_device_name = None
    _save_config(config)

    # Restart audio monitor with new devices. On macOS the playback monitor
    # auto-detects BlackHole when the selected device has no input channels.
    monitor_sys = sys_idx if (sys_idx is not None and sys_idx >= 0) else None
    with _monitor_lock:
        _monitor.stop()
        _monitor.start(mic_device=mic_idx, sys_device=monitor_sys)

    return jsonify({"ok": True})


@app.route("/api/audio-levels")
def api_audio_levels():
    """Return current audio levels from the monitor."""
    mic_rms, sys_rms = _monitor.get_levels()
    return jsonify({"mic_rms": mic_rms, "sys_rms": sys_rms})


@app.route("/api/devices/refresh", methods=["POST"])
def api_devices_refresh():
    """Reinitialize PortAudio so newly added/removed audio devices are picked up.

    PortAudio enumerates devices once at process start, so a long-running server
    keeps a stale device list after drivers (e.g. BlackHole) are installed or
    hardware is (un)docked. Tearing it down and reinitializing refreshes the
    list without restarting the app. Streams must be closed first.
    """
    try:
        import sounddevice as sd
        with _monitor_lock:
            _monitor.stop()
            try:
                sd._terminate()
                sd._initialize()
            except Exception:
                pass
            # Restart monitoring with saved device preferences.
            config = _load_config()
            mic_idx = None
            sys_idx = None
            if config.mic_device_name:
                for d in _list_input_devices():
                    if d["name"] == config.mic_device_name:
                        mic_idx = d["index"]
                        break
            if config.system_device_name:
                import sys as _sys
                sys_list = _list_blackhole_sources() if _sys.platform == "darwin" else _list_output_devices()
                for d in sys_list:
                    if d["name"] == config.system_device_name:
                        sys_idx = d["index"]
                        break
            _monitor.start(mic_device=mic_idx, sys_device=sys_idx)
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


# ---- Screenshot APIs ----

@app.route("/api/screenshot/windows")
def api_screenshot_windows():
    """List visible application windows."""
    windows = list_windows()
    return jsonify({
        "windows": [{"id": wid, "title": title} for wid, title in windows]
    })


@app.route("/api/screenshot/preview")
def api_screenshot_preview():
    """Capture a preview of the specified window."""
    window_id = request.args.get("window_id", type=int)
    if window_id is None:
        return jsonify({"image": None, "error": "No window_id provided"})

    # On macOS, screen capture needs explicit permission. Detect this up front
    # and trigger the system prompt so the user knows exactly what to do.
    if not has_screen_recording_permission():
        request_screen_recording_permission()
        return jsonify({
            "image": None,
            "permission_required": True,
            "error": "Screen Recording permission required. Grant it in System "
                     "Settings \u2192 Privacy & Security \u2192 Screen Recording, "
                     "then fully quit and reopen this app.",
        })

    img = capture_window(window_id)
    if img is None:
        return jsonify({"image": None, "error": "Could not capture window"})

    # Resize for preview (max 360px wide)
    max_w = 360
    if img.width > max_w:
        ratio = max_w / img.width
        img = img.resize((max_w, int(img.height * ratio)))

    # Encode as base64 PNG
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return jsonify({"image": b64})


@app.route("/api/screenshot/start", methods=["POST"])
def api_screenshot_start():
    """Start the screenshot capturer for a recording session."""
    global _screenshot_capturer
    data = request.get_json()
    window_id = data.get("window_id")
    interval = data.get("interval", 10)
    filter_faces = data.get("filter_faces", False)

    if window_id is None:
        return jsonify({"ok": False, "error": "No window_id"})

    config = _load_config()
    output_dir = config.output_dir / "recordings" / "Screenshots"

    if _screenshot_capturer:
        _screenshot_capturer.stop()

    _screenshot_capturer = ScreenshotCapturer(
        hwnd=window_id,
        interval_seconds=interval,
        output_dir=output_dir,
        filter_faces=filter_faces,
    )
    _screenshot_capturer.start()
    return jsonify({"ok": True})


@app.route("/api/screenshot/stop", methods=["POST"])
def api_screenshot_stop():
    """Stop the screenshot capturer."""
    global _screenshot_capturer
    if _screenshot_capturer:
        _screenshot_capturer.stop()
        _screenshot_capturer = None
    return jsonify({"ok": True})


# ---- Recording APIs ----

@app.route("/api/record/start", methods=["POST"])
def api_record_start():
    if _state["recording"]:
        return jsonify({"ok": False, "error": "Already recording"})
    try:
        config = _load_config()
        rec_config = RecorderConfig(output_dir=config.output_dir)

        # Apply saved device selections (mic = input device, system = playback).
        if config.mic_device_name:
            for d in _list_input_devices():
                if d["name"] == config.mic_device_name:
                    rec_config.mic_device_index = d["index"]
                    break
        if config.system_device_name:
            for d in _list_output_devices():
                if d["name"] == config.system_device_name:
                    rec_config.system_device_index = d["index"]
                    break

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
    autotranscribe = data.get("autotranscribe")
    autosummarize = data.get("autosummarize")
    if autotranscribe is None:
        autotranscribe = False
    if autosummarize is None:
        autosummarize = autotranscribe

    def process():
        try:
            mp3_path = _state["recorder"].stop()
            _state["last_mp3"] = mp3_path
            _state["last_mp3_name"] = mp3_path.name

            config = _load_config()
            if not config.transcribe_enabled:
                _state["status"] = "recorded"
                return
            if not autotranscribe:
                _state["status"] = "recorded"
                return

            _run_transcribe(config)
            _state["status"] = "transcribed"
            if autosummarize:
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

    config = _load_config()
    if not config.transcribe_enabled:
        return jsonify({"ok": False, "error": "Audio transcription is disabled. Enable it in Settings."})

    def process():
        try:
            _run_transcribe(config)
            _state["status"] = "transcribed"
        except Exception:
            pass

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
            pass

    threading.Thread(target=process, daemon=True).start()
    return jsonify({"ok": True})


VIDEO_EXTENSIONS = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".flv", ".wmv", ".m4v"}


def _extract_audio_from_video(video_path: Path, output_dir: Path) -> Path:
    """Extract audio from a video file using ffmpeg."""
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

    if "file" in request.files:
        file = request.files["file"]
        if not file.filename:
            return jsonify({"ok": False, "error": "Empty filename"})
        upload_dir = config.output_dir / "recordings"
        upload_dir.mkdir(parents=True, exist_ok=True)
        save_path = upload_dir / file.filename
        file.save(str(save_path))
        path = save_path
        autotranscribe = request.form.get("autotranscribe", "1") == "1"
        autosummarize = request.form.get("autosummarize", "1") == "1"
    else:
        data = request.get_json(silent=True) or {}
        file_path = data.get("file_path", "").strip()
        if not file_path:
            return jsonify({"ok": False, "error": "No file provided"})
        path = Path(file_path)
        if not path.exists():
            return jsonify({"ok": False, "error": f"File not found: {file_path}"})
        autotranscribe = data.get("autotranscribe", True)
        autosummarize = data.get("autosummarize", autotranscribe)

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
            if not config.transcribe_enabled:
                _state["status"] = "loaded"
                return
            if not autotranscribe:
                _state["status"] = "loaded"
                return
            _run_transcribe(config)
            if autosummarize:
                _run_summarize(config)
                _state["status"] = "done"
            else:
                _state["status"] = "transcribed"
        except Exception:
            pass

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
        "loaded": "File loaded (transcription disabled)",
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
        mimetype="application/x-subrip",
        headers={"Content-Disposition": f"attachment; filename={_state['last_mp3'].stem}.srt"}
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
        config.transcribe_enabled = bool(data.get("transcribe_enabled", config.transcribe_enabled))
        transcribe_backend = data.get("transcribe_backend", config.transcribe_backend)
        if transcribe_backend in TRANSCRIBE_BACKENDS:
            config.transcribe_backend = transcribe_backend
        transcribe_api_key = data.get("transcribe_api_key", "")
        if transcribe_api_key:
            config.openai_api_key = transcribe_api_key
        transcribe_model = data.get("transcribe_model", "")
        if transcribe_model:
            config.openai_transcribe_model = transcribe_model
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
        elif backend == "openrouter":
            if api_key: config.openrouter_api_key = api_key
            if backend_model: config.openrouter_model = backend_model
            config.openrouter_endpoint = backend_endpoint
        elif backend == "bedrock":
            config.bedrock_region = data.get("bedrock_region", config.bedrock_region)
            config.bedrock_model = data.get("bedrock_model", config.bedrock_model)
            bk = data.get("bedrock_api_key", "")
            if bk: config.bedrock_api_key = bk

        config.ollama_host = data.get("ollama_host", config.ollama_host)
        config.ollama_model = data.get("ollama_model", config.ollama_model)
        _save_config(config)
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


def run_web(host: str = "127.0.0.1", port: int = 5050):
    """Start the web UI server."""
    # Start audio monitor on launch with saved device preferences
    config = _load_config()
    mic_idx = None
    sys_idx = None
    if config.mic_device_name:
        for d in _list_input_devices():
            if d["name"] == config.mic_device_name:
                mic_idx = d["index"]
                break
    if config.system_device_name:
        for d in _list_output_devices():
            if d["name"] == config.system_device_name:
                sys_idx = d["index"]
                break
    _monitor.start(mic_device=mic_idx, sys_device=sys_idx)

    print(f"Meeting Recorder Web UI: http://{host}:{port}/")
    app.run(host=host, port=port, debug=False)


if __name__ == "__main__":
    run_web()
