#!/usr/bin/env bash
#
# Launcher for the Meeting Notes Generator web UI.
#
# Run this from your own Terminal (not from inside an IDE) so that macOS
# attributes Screen Recording / Microphone permissions to Terminal, which makes
# the screenshot preview and audio capture work reliably.
#
# Usage:
#   ./run.sh              # start the web UI on the default port (5050)
#   ./run.sh --port 8080  # start on a custom port
#

set -euo pipefail

# Absolute path to the project, derived from this script's own location so
# the venv and code are always found regardless of where the repo is cloned.
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

VENV_PYTHON="$PROJECT_DIR/.venv/bin/python"
PORT=5050

# Parse a simple --port argument.
while [[ $# -gt 0 ]]; do
    case "$1" in
        --port)
            PORT="${2:-5050}"
            shift 2
            ;;
        --port=*)
            PORT="${1#*=}"
            shift
            ;;
        *)
            echo "Unknown argument: $1" >&2
            echo "Usage: ./run.sh [--port PORT]" >&2
            exit 1
            ;;
    esac
done

# --- Preflight checks -------------------------------------------------------

if [[ ! -x "$VENV_PYTHON" ]]; then
    echo "❌ Virtual environment not found at .venv/"
    echo "   Create it and install dependencies first:"
    echo "     python3 -m venv .venv"
    echo "     .venv/bin/pip install -r requirements.txt"
    exit 1
fi

if ! command -v ffmpeg >/dev/null 2>&1; then
    echo "⚠️  ffmpeg not found — transcription and video import will not work."
    echo "   Install it with: brew install ffmpeg"
    echo
fi

# Warn if the port is already in use.
if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "⚠️  Port $PORT is already in use. Stop the other process or pass --port."
    echo "   Find it with: lsof -nP -iTCP:$PORT -sTCP:LISTEN"
    exit 1
fi

# --- Launch -----------------------------------------------------------------

echo "🎙️  Starting Meeting Notes Generator on http://127.0.0.1:$PORT"
echo "    Press Ctrl+C to stop."
echo
exec "$VENV_PYTHON" -m meeting_recorder.cli web --port "$PORT"
