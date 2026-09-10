"""
StudyLens GUI.

CustomTkinter front-end. Generation runs on a background thread so the
UI never freezes during transcription/synthesis; status updates flow
back to the main thread through a queue polled via .after().
"""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from app.core.models import ProcessingMode
from app.core.pipeline import process_material
from app.core.settings import StudyLensSettings, load_settings, save_settings

SUPPORTED_EXTENSIONS = [
    (
        "Lecture material",
        "*.mp4 *.mov *.mkv *.webm *.avi *.m4v "
        "*.mp3 *.wav *.m4a *.aac *.flac *.ogg *.opus "
        "*.pdf *.pptx *.docx *.txt *.md *.markdown",
    ),
    ("All files", "*.*"),
]

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


class StudyLensApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()

        self.title("StudyLens")
        self.geometry("760x760")
        self.minsize(680, 640)

        self.settings: StudyLensSettings = load_settings()

        self.vault_path: Path | None = (
            Path(self.settings.vault_path) if self.settings.vault_path else None
        )
        self.existing_note_path: Path | None = None
        self.file_paths: list[Path] = []

        self.status_queue: queue.Queue[str] = queue.Queue()
        self.worker_thread: threading.Thread | None = None

        self._build_layout()
        self._poll_status_queue()

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def _build_layout(self) -> None:
        self.grid_columnconfigure(0, weight=1)

        header = ctk.CTkLabel(self, text="StudyLens", font=ctk.CTkFont(size=28, weight="bold"))
        header.grid(row=0, column=0, padx=24, pady=(24, 4), sticky="w")

        subheader = ctk.CTkLabel(
            self,
            text="Local lecture material \u2192 structured, linked Obsidian notes",
            font=ctk.CTkFont(size=13),
            text_color="gray70",
        )
        subheader.grid(row=1, column=0, padx=24, pady=(0, 16), sticky="w")

        # --- Mode ---
        mode_frame = ctk.CTkFrame(self, fg_color="transparent")
        mode_frame.grid(row=2, column=0, padx=24, pady=(0, 12), sticky="ew")

        self.mode_var = tk.StringVar(value="create")
        create_radio = ctk.CTkRadioButton(
            mode_frame, text="Create new note", variable=self.mode_var,
            value="create", command=self._on_mode_change,
        )
        create_radio.pack(side="left")
        update_radio = ctk.CTkRadioButton(
            mode_frame, text="Update existing note", variable=self.mode_var,
            value="update", command=self._on_mode_change,
        )
        update_radio.pack(side="left", padx=(16, 0))

        # --- Existing note picker (update mode only) ---
        self.existing_note_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.existing_note_frame.grid(row=3, column=0, padx=24, pady=(0, 12), sticky="ew")
        self.existing_note_frame.grid_columnconfigure(0, weight=1)

        self.existing_note_entry = ctk.CTkEntry(
            self.existing_note_frame, placeholder_text="No note selected", state="disabled",
        )
        self.existing_note_entry.grid(row=0, column=0, sticky="ew")

        self.choose_note_button = ctk.CTkButton(
            self.existing_note_frame, text="Choose Note", width=120,
            command=self.choose_existing_note, state="disabled",
        )
        self.choose_note_button.grid(row=0, column=1, padx=(8, 0))

        # --- Unit / Week / Title row ---
        fields_frame = ctk.CTkFrame(self, fg_color="transparent")
        fields_frame.grid(row=4, column=0, padx=24, pady=(0, 16), sticky="ew")
        fields_frame.grid_columnconfigure((0, 1, 2), weight=1)

        ctk.CTkLabel(fields_frame, text="Unit Code", anchor="w").grid(row=0, column=0, sticky="w")
        self.unit_entry = ctk.CTkEntry(fields_frame, placeholder_text="e.g. FIT2099")
        self.unit_entry.grid(row=1, column=0, padx=(0, 8), pady=(2, 0), sticky="ew")
        if self.settings.last_unit_code:
            self.unit_entry.insert(0, self.settings.last_unit_code)

        ctk.CTkLabel(fields_frame, text="Week #", anchor="w").grid(row=0, column=1, sticky="w")
        self.week_entry = ctk.CTkEntry(fields_frame, placeholder_text="e.g. 3")
        self.week_entry.grid(row=1, column=1, padx=8, pady=(2, 0), sticky="ew")

        ctk.CTkLabel(fields_frame, text="Lecture Title (optional)", anchor="w").grid(
            row=0, column=2, sticky="w"
        )
        self.title_entry = ctk.CTkEntry(fields_frame, placeholder_text="Leave blank to auto-generate")
        self.title_entry.grid(row=1, column=2, padx=(8, 0), pady=(2, 0), sticky="ew")

        # --- Lecture material list ---
        ctk.CTkLabel(self, text="Lecture Material", anchor="w").grid(
            row=5, column=0, padx=24, pady=(8, 4), sticky="w"
        )

        list_frame = ctk.CTkFrame(self)
        list_frame.grid(row=6, column=0, padx=24, pady=(0, 8), sticky="nsew")
        self.grid_rowconfigure(6, weight=1)
        list_frame.grid_columnconfigure(0, weight=1)
        list_frame.grid_rowconfigure(0, weight=1)

        self.file_listbox = tk.Listbox(
            list_frame, selectmode=tk.EXTENDED, bg="#1e1e1e", fg="white",
            selectbackground="#1f6aa5", borderwidth=0, highlightthickness=0,
            font=("SF Pro Text", 12),
        )
        self.file_listbox.grid(row=0, column=0, padx=8, pady=8, sticky="nsew")

        scrollbar = ctk.CTkScrollbar(list_frame, command=self.file_listbox.yview)
        scrollbar.grid(row=0, column=1, sticky="ns", pady=8)
        self.file_listbox.configure(yscrollcommand=scrollbar.set)

        file_buttons = ctk.CTkFrame(self, fg_color="transparent")
        file_buttons.grid(row=7, column=0, padx=24, pady=(0, 16), sticky="ew")

        ctk.CTkButton(file_buttons, text="Add Files", command=self.add_files).pack(side="left")
        ctk.CTkButton(
            file_buttons, text="Remove Selected", fg_color="transparent",
            border_width=1, command=self.remove_selected,
        ).pack(side="left", padx=(8, 0))

        # --- Vault ---
        ctk.CTkLabel(self, text="Obsidian Vault", anchor="w").grid(
            row=8, column=0, padx=24, pady=(0, 4), sticky="w"
        )

        vault_frame = ctk.CTkFrame(self, fg_color="transparent")
        vault_frame.grid(row=9, column=0, padx=24, pady=(0, 12), sticky="ew")
        vault_frame.grid_columnconfigure(0, weight=1)

        self.vault_entry = ctk.CTkEntry(vault_frame, placeholder_text="No vault selected", state="disabled")
        self.vault_entry.grid(row=0, column=0, sticky="ew")
        if self.vault_path:
            self._set_vault_entry_text(str(self.vault_path))

        ctk.CTkButton(vault_frame, text="Choose Vault", command=self.choose_vault, width=120).grid(
            row=0, column=1, padx=(8, 0)
        )

        # --- Options ---
        options_frame = ctk.CTkFrame(self, fg_color="transparent")
        options_frame.grid(row=10, column=0, padx=24, pady=(0, 16), sticky="ew")

        self.dedupe_var = tk.BooleanVar(value=self.settings.dedupe_enabled)
        ctk.CTkCheckBox(
            options_frame, text="Skip duplicate audio/video", variable=self.dedupe_var,
        ).pack(side="left")

        self.link_concepts_var = tk.BooleanVar(value=self.settings.link_concepts_enabled)
        ctk.CTkCheckBox(
            options_frame, text="Link concepts to earlier weeks", variable=self.link_concepts_var,
        ).pack(side="left", padx=(16, 0))

        # --- Generate ---
        self.generate_button = ctk.CTkButton(
            self, text="GENERATE NOTES", font=ctk.CTkFont(size=16, weight="bold"),
            height=48, command=self.generate_notes,
        )
        self.generate_button.grid(row=11, column=0, padx=24, pady=(0, 8), sticky="ew")

        self.status_label = ctk.CTkLabel(
            self, text="Status: Ready", anchor="w", text_color="gray70", wraplength=700, justify="left",
        )
        self.status_label.grid(row=12, column=0, padx=24, pady=(0, 20), sticky="w")

    # ------------------------------------------------------------------
    # Mode handling
    # ------------------------------------------------------------------

    def _on_mode_change(self) -> None:
        is_update = self.mode_var.get() == "update"
        state = "normal" if is_update else "disabled"
        self.choose_note_button.configure(state=state)
        if not is_update:
            self.existing_note_path = None
            self._set_existing_note_entry_text("")

    def choose_existing_note(self) -> None:
        initial_dir = str(self.vault_path) if self.vault_path else None
        selected = filedialog.askopenfilename(
            title="Select the existing note to update",
            filetypes=[("Markdown", "*.md"), ("All files", "*.*")],
            initialdir=initial_dir,
        )
        if not selected:
            return
        self.existing_note_path = Path(selected)
        self._set_existing_note_entry_text(str(self.existing_note_path))

    def _set_existing_note_entry_text(self, text: str) -> None:
        self.existing_note_entry.configure(state="normal")
        self.existing_note_entry.delete(0, tk.END)
        self.existing_note_entry.insert(0, text)
        self.existing_note_entry.configure(state="disabled")

    # ------------------------------------------------------------------
    # File / vault actions
    # ------------------------------------------------------------------

    def add_files(self) -> None:
        selected = filedialog.askopenfilenames(title="Select lecture material", filetypes=SUPPORTED_EXTENSIONS)
        for raw_path in selected:
            path = Path(raw_path)
            if path not in self.file_paths:
                self.file_paths.append(path)
                self.file_listbox.insert(tk.END, path.name)
        self._update_status(f"{len(self.file_paths)} file(s) selected")

    def remove_selected(self) -> None:
        for index in reversed(self.file_listbox.curselection()):
            self.file_listbox.delete(index)
            del self.file_paths[index]
        self._update_status(f"{len(self.file_paths)} file(s) selected")

    def choose_vault(self) -> None:
        selected = filedialog.askdirectory(title="Select your Obsidian vault folder")
        if not selected:
            return
        self.vault_path = Path(selected)
        self._set_vault_entry_text(str(self.vault_path))
        self.settings.vault_path = str(self.vault_path)
        save_settings(self.settings)
        self._update_status(f"Vault set: {self.vault_path.name}")

    def _set_vault_entry_text(self, text: str) -> None:
        self.vault_entry.configure(state="normal")
        self.vault_entry.delete(0, tk.END)
        self.vault_entry.insert(0, text)
        self.vault_entry.configure(state="disabled")

    # ------------------------------------------------------------------
    # Generation
    # ------------------------------------------------------------------

    def generate_notes(self) -> None:
        if self.worker_thread and self.worker_thread.is_alive():
            messagebox.showinfo("StudyLens", "A generation is already running.")
            return

        if not self.file_paths:
            messagebox.showwarning("StudyLens", "Please add at least one lecture file.")
            return
        if not self.vault_path:
            messagebox.showwarning("StudyLens", "Please select your Obsidian vault.")
            return

        mode = ProcessingMode.UPDATE if self.mode_var.get() == "update" else ProcessingMode.CREATE
        if mode == ProcessingMode.UPDATE and not self.existing_note_path:
            messagebox.showwarning("StudyLens", "Please choose the existing note to update.")
            return

        unit_code = self.unit_entry.get().strip()
        title = self.title_entry.get().strip()

        week_text = self.week_entry.get().strip()
        week_number = None
        if week_text:
            try:
                week_number = int(week_text)
            except ValueError:
                messagebox.showwarning("StudyLens", "Week # must be a whole number.")
                return

        self.settings.remember_unit(unit_code)
        self.settings.dedupe_enabled = self.dedupe_var.get()
        self.settings.link_concepts_enabled = self.link_concepts_var.get()
        save_settings(self.settings)

        files = [(path, self._detect_source_type(path)) for path in self.file_paths]

        self.generate_button.configure(state="disabled", text="GENERATING...")
        self._update_status("Starting...")

        self.worker_thread = threading.Thread(
            target=self._run_pipeline,
            args=(files, unit_code, week_number, title, mode),
            daemon=True,
        )
        self.worker_thread.start()

    def _run_pipeline(
        self,
        files: list[tuple[Path, str]],
        unit_code: str,
        week_number: int | None,
        title: str,
        mode: ProcessingMode,
    ) -> None:
        try:
            output_path = process_material(
                files=files,
                vault_path=self.vault_path,
                unit_code=unit_code,
                week_number=week_number,
                requested_title=title,
                mode=mode,
                existing_note_path=self.existing_note_path,
                whisper_model_size=self.settings.whisper_model,
                qwen_model=self.settings.qwen_model,
                status_callback=self.status_queue.put,
                dedupe_enabled=self.dedupe_var.get(),
                link_concepts_enabled=self.link_concepts_var.get(),
            )
            self.status_queue.put(f"__DONE__{output_path}")
        except Exception as error:  # noqa: BLE001 — surfaced to the user, not swallowed
            self.status_queue.put(f"__ERROR__{error}")

    def _poll_status_queue(self) -> None:
        try:
            while True:
                message = self.status_queue.get_nowait()

                if message.startswith("__DONE__"):
                    output_path = message[len("__DONE__") :]
                    self._on_generation_complete(output_path)
                elif message.startswith("__ERROR__"):
                    self._on_generation_error(message[len("__ERROR__") :])
                else:
                    self._update_status(message)
        except queue.Empty:
            pass

        self.after(150, self._poll_status_queue)

    def _on_generation_complete(self, output_path: str) -> None:
        self.generate_button.configure(state="normal", text="GENERATE NOTES")
        self._update_status(f"Complete: {Path(output_path).name}")
        messagebox.showinfo("StudyLens", f"Notes saved:\n{output_path}")

    def _on_generation_error(self, error_message: str) -> None:
        self.generate_button.configure(state="normal", text="GENERATE NOTES")
        self._update_status(f"Error: {error_message}")
        messagebox.showerror("StudyLens", error_message)

    def _update_status(self, message: str) -> None:
        self.status_label.configure(text=f"Status: {message}")

    @staticmethod
    def _detect_source_type(path: Path) -> str:
        suffix = path.suffix.lower()
        if suffix in {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus"}:
            return "lecture_audio"
        if suffix in {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}:
            return "lecture_video"
        if suffix in {".pdf", ".pptx"}:
            return "slides"
        if suffix == ".docx":
            return "pre_reading"
        if suffix in {".txt", ".md", ".markdown"}:
            return "lecture_transcript"
        return "additional_material"


def main() -> None:
    app = StudyLensApp()
    app.mainloop()


if __name__ == "__main__":
    main()
