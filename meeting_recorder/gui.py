"""Optional GUI for the meeting recorder application using tkinter."""

import threading
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk
from pathlib import Path

from meeting_recorder.config import AppConfig
from meeting_recorder.exporter import Exporter
from meeting_recorder.models import RecorderConfig, TranscriptionResult
from meeting_recorder.recorder import Recorder
from meeting_recorder.summarizer import Summarizer
from meeting_recorder.transcriber import Transcriber, VALID_MODEL_SIZES

BACKEND_CHOICES = ("openai", "gemini", "claude", "ollama")


class MeetingRecorderGUI:
    """Graphical interface for recording, transcribing, and summarizing meetings."""

    CONFIG_PATH = Path("meeting_output") / ".config.json"

    def __init__(self):
        self._root = tk.Tk()
        self._root.title("Meeting Recorder & Summarizer")
        self._root.geometry("700x600")
        self._root.minsize(600, 500)

        self._recorder = None
        self._recording = False
        self._elapsed = 0
        self._timer_id = None
        self._transcription = None
        self._notes = None
        self._md_content = None

        self._config = self._load_settings()
        self._create_controls()
        self._create_settings_panel()

    def _create_controls(self) -> None:
        """Create main controls: record button, progress, notes display, export."""
        frame = ttk.Frame(self._root, padding=10)
        frame.pack(fill=tk.X)

        self._record_btn = ttk.Button(frame, text="Start Recording", command=self._on_record_toggle)
        self._record_btn.pack(side=tk.LEFT, padx=5)

        self._elapsed_label = ttk.Label(frame, text="00:00:00")
        self._elapsed_label.pack(side=tk.LEFT, padx=10)

        self._progress_label = ttk.Label(frame, text="")
        self._progress_label.pack(side=tk.LEFT, padx=10)

        self._export_btn = ttk.Button(frame, text="Export Notes", command=self._on_export, state=tk.DISABLED)
        self._export_btn.pack(side=tk.RIGHT, padx=5)

        # Notes display
        notes_frame = ttk.LabelFrame(self._root, text="Meeting Notes", padding=5)
        notes_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        self._notes_text = scrolledtext.ScrolledText(notes_frame, wrap=tk.WORD, state=tk.DISABLED)
        self._notes_text.pack(fill=tk.BOTH, expand=True)

    def _create_settings_panel(self) -> None:
        """Create settings panel for output dir, model size, audio device."""
        settings_frame = ttk.LabelFrame(self._root, text="Settings", padding=5)
        settings_frame.pack(fill=tk.X, padx=10, pady=5)

        # Output directory
        row1 = ttk.Frame(settings_frame)
        row1.pack(fill=tk.X, pady=2)
        ttk.Label(row1, text="Output Dir:").pack(side=tk.LEFT)
        self._output_dir_var = tk.StringVar(value=str(self._config.output_dir))
        ttk.Entry(row1, textvariable=self._output_dir_var, width=40).pack(side=tk.LEFT, padx=5)
        ttk.Button(row1, text="Browse", command=self._browse_output_dir).pack(side=tk.LEFT)

        # Model size
        row2 = ttk.Frame(settings_frame)
        row2.pack(fill=tk.X, pady=2)
        ttk.Label(row2, text="Model:").pack(side=tk.LEFT)
        self._model_var = tk.StringVar(value=self._config.model_size)
        ttk.Combobox(row2, textvariable=self._model_var, values=list(VALID_MODEL_SIZES), state="readonly", width=10).pack(side=tk.LEFT, padx=5)

        # LLM Backend
        ttk.Label(row2, text="  Backend:").pack(side=tk.LEFT)
        self._backend_var = tk.StringVar(value=self._config.summarizer_backend)
        ttk.Combobox(row2, textvariable=self._backend_var, values=list(BACKEND_CHOICES), state="readonly", width=10).pack(side=tk.LEFT, padx=5)

        # Ollama settings
        row3 = ttk.Frame(settings_frame)
        row3.pack(fill=tk.X, pady=2)
        ttk.Label(row3, text="Ollama Host:").pack(side=tk.LEFT)
        self._ollama_host_var = tk.StringVar(value=self._config.ollama_host)
        ttk.Entry(row3, textvariable=self._ollama_host_var, width=30).pack(side=tk.LEFT, padx=5)
        ttk.Label(row3, text="Model:").pack(side=tk.LEFT)
        self._ollama_model_var = tk.StringVar(value=self._config.ollama_model)
        ttk.Entry(row3, textvariable=self._ollama_model_var, width=15).pack(side=tk.LEFT, padx=5)

        # Save settings button
        ttk.Button(settings_frame, text="Save Settings", command=self._save_settings).pack(anchor=tk.E, pady=2)

    def _browse_output_dir(self) -> None:
        path = filedialog.askdirectory()
        if path:
            self._output_dir_var.set(path)

    def _on_record_toggle(self) -> None:
        """Handle start/stop recording button click."""
        if not self._recording:
            self._start_recording()
        else:
            self._stop_recording()

    def _start_recording(self) -> None:
        config = RecorderConfig(output_dir=Path(self._output_dir_var.get()))
        try:
            self._recorder = Recorder(config)
            self._recorder.start()
            self._recording = True
            self._elapsed = 0
            self._record_btn.config(text="Stop Recording")
            self._progress_label.config(text="Recording...")
            self._update_timer()
        except Exception as e:
            messagebox.showerror("Recording Error", str(e))

    def _stop_recording(self) -> None:
        self._recording = False
        if self._timer_id:
            self._root.after_cancel(self._timer_id)
            self._timer_id = None
        self._record_btn.config(text="Start Recording", state=tk.DISABLED)
        self._progress_label.config(text="Saving recording...")

        def process():
            try:
                mp3_path = self._recorder.stop()

                transcriber = Transcriber(model_size=self._model_var.get())
                if not transcriber.is_model_cached():
                    self._root.after(0, lambda: self._progress_label.config(text="Downloading Whisper model..."))
                    transcriber.ensure_model()

                self._root.after(0, lambda: self._progress_label.config(text="Transcribing..."))

                transcriber = Transcriber(model_size=self._model_var.get())
                self._transcription = transcriber.transcribe(mp3_path)

                # Save transcription
                json_path = Path(self._output_dir_var.get()) / "transcriptions" / f"{mp3_path.stem}.json"
                self._transcription.to_json(json_path)

                self._root.after(0, lambda: self._progress_label.config(text="Summarizing..."))
                backend = self._config.summarizer_backend
                api_key_map = {"openai": self._config.openai_api_key, "gemini": self._config.gemini_api_key, "claude": self._config.claude_api_key}
                model_map = {"openai": self._config.openai_model, "gemini": self._config.gemini_model, "claude": self._config.claude_model, "bedrock": self._config.bedrock_model}
                endpoint_map = {"openai": self._config.openai_endpoint, "claude": self._config.claude_endpoint}
                summarizer = Summarizer(
                    backend=backend,
                    api_key=api_key_map.get(backend, ""),
                    model=model_map.get(backend, ""),
                    endpoint=endpoint_map.get(backend, ""),
                    ollama_host=self._config.ollama_host,
                    ollama_model=self._config.ollama_model,
                    bedrock_region=self._config.bedrock_region,
                    bedrock_api_key=self._config.bedrock_api_key,
                    bedrock_access_key=self._config.bedrock_access_key,
                    bedrock_secret_key=self._config.bedrock_secret_key,
                )
                self._notes = summarizer.summarize(self._transcription)
                self._md_content = Exporter.to_markdown(self._notes, self._transcription)

                self._root.after(0, self._display_notes)
            except Exception as e:
                self._root.after(0, lambda: messagebox.showerror("Error", str(e)))
                self._root.after(0, lambda: self._progress_label.config(text=""))
                self._root.after(0, lambda: self._record_btn.config(text="Start Recording", state=tk.NORMAL))

        threading.Thread(target=process, daemon=True).start()

    def _display_notes(self) -> None:
        self._notes_text.config(state=tk.NORMAL)
        self._notes_text.delete("1.0", tk.END)
        self._notes_text.insert(tk.END, self._md_content or "")
        self._notes_text.config(state=tk.DISABLED)
        self._progress_label.config(text="Done")
        self._record_btn.config(text="Start Recording", state=tk.NORMAL)
        self._export_btn.config(state=tk.NORMAL)

    def _update_timer(self) -> None:
        if self._recording:
            self._elapsed += 1
            h, rem = divmod(self._elapsed, 3600)
            m, s = divmod(rem, 60)
            self._elapsed_label.config(text=f"{h:02d}:{m:02d}:{s:02d}")
            self._timer_id = self._root.after(1000, self._update_timer)

    def _on_export(self) -> None:
        if not self._md_content:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".md",
            filetypes=[("Markdown", "*.md"), ("All files", "*.*")],
        )
        if path:
            try:
                Exporter.save(self._md_content, Path(path))
                messagebox.showinfo("Export", f"Notes saved to {path}")
            except Exception as e:
                messagebox.showerror("Export Error", str(e))

    def _load_settings(self) -> AppConfig:
        try:
            return AppConfig.load(self.CONFIG_PATH)
        except Exception:
            return AppConfig()

    def _save_settings(self) -> None:
        self._config.output_dir = Path(self._output_dir_var.get())
        self._config.model_size = self._model_var.get()
        self._config.summarizer_backend = self._backend_var.get()
        self._config.ollama_host = self._ollama_host_var.get()
        self._config.ollama_model = self._ollama_model_var.get()
        try:
            self._config.save(self.CONFIG_PATH)
            messagebox.showinfo("Settings", "Settings saved.")
        except Exception as e:
            messagebox.showerror("Settings Error", str(e))

    def run(self) -> None:
        """Start the GUI event loop."""
        self._root.mainloop()


if __name__ == "__main__":
    app = MeetingRecorderGUI()
    app.run()
