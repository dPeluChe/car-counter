"""Step 2 del wizard: seleccion de video."""

import os
from pathlib import Path
import tkinter as tk
from tkinter import filedialog

from carcounter import flight_workspace
from carcounter.app_theme import BG, BG_CARD, BG_DARK, FG, FG_DIM, GREEN, YELLOW, btn
from carcounter.paths import paths
from carcounter.wizard_actions import resolve_path


class VideoStepMixin:
    """Construccion del paso 2 (seleccion de video) + acciones."""

    def _build_step_video(self):
        f = self._content
        summary = tk.Frame(f, bg=BG_CARD, padx=12, pady=8)
        summary.pack(fill="x")
        tk.Label(summary, text=f"Modelo: {self._model_choice().label or 'sin elegir'}", bg=BG_CARD, fg=GREEN,
                 font=("Arial", 11, "bold"), anchor="w").pack(fill="x")

        tk.Label(f, text="Elige el video a procesar", bg=BG, fg="#FFFFFF",
                 font=("Arial", 14, "bold"), anchor="w").pack(fill="x", pady=(12, 0))

        profile_video = resolve_path(self._profile().get("video_path", ""))
        if profile_video:
            card = tk.Frame(f, bg=BG_CARD, padx=12, pady=8)
            card.pack(fill="x", pady=(6, 0))
            exists = Path(profile_video).is_file()
            tk.Label(card, text=f"Video del perfil: {os.path.basename(profile_video)}"
                     + ("" if exists else " (no encontrado)"), bg=BG_CARD, fg=GREEN if exists else YELLOW,
                     font=("Arial", 10, "bold"), anchor="w").pack(side="left")
            if exists:
                btn(card, "Usar el del perfil", bg=GREEN, fg=BG_DARK, font=("Arial", 9, "bold"),
                    command=lambda: self._select_video(profile_video, self._selected_flight)).pack(side="right")

        btn_row = tk.Frame(f, bg=BG)
        btn_row.pack(side="bottom", fill="x", pady=(12, 0))
        btn(btn_row, "Atrás", fg=FG_DIM, command=lambda: self._show_step(0)).pack(side="left")
        btn(btn_row, "Buscar otro video...", command=self._pick_video_file).pack(side="right")

        rows = self._flight_rows() + [(vp.name, str(vp), "") for vp in self._scan_videos()]
        if rows:
            tk.Label(f, text="Videos de los vuelos en clients/ y sueltos en assets/", bg=BG, fg=FG_DIM,
                     font=("Arial", 9), anchor="w").pack(fill="x", pady=(8, 6))
            self._render_video_list(f, rows)
        else:
            tk.Label(f, text="No hay vuelos en clients/ ni videos en assets/", bg=BG, fg=YELLOW,
                     font=("Arial", 10)).pack(pady=20)

    def _flight_rows(self):
        """(texto, ruta, vuelo) por video registrado; un vuelo ilegible no bloquea a los demás."""
        rows = []
        for ref in flight_workspace.flight_refs():
            try:
                rows += [(f"{ref} · {name}", path, ref)
                         for name, path in flight_workspace.flight_videos(ref).items()]
            except (OSError, ValueError, KeyError) as error:
                self._status.set(f"No se pudo leer {ref}: {error}")
        return rows

    def _flight_profile(self, ref):
        try:
            return flight_workspace.flight_profile(ref) or ""
        except (OSError, ValueError) as error:
            self._status.set(str(error))
            return ""

    def _scan_videos(self):
        """Lista videos en assets/ ordenados por mtime desc."""
        assets = paths.assets_dir
        if not assets.exists():
            return []
        return sorted(
            [fp for fp in assets.iterdir() if fp.suffix.lower() in (".mp4", ".avi", ".mov", ".mkv")],
            key=lambda fp: fp.stat().st_mtime, reverse=True,
        )

    def _render_video_list(self, parent, rows):
        """Una fila por video, con tamaño y botón Usar; el disco externo puede no estar conectado."""
        outer = tk.Frame(parent, bg=BG_DARK)
        outer.pack(fill="both", expand=True)
        canvas = tk.Canvas(outer, bg=BG_DARK, highlightthickness=0)
        scrollbar = tk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        canvas.configure(yscrollcommand=scrollbar.set)
        list_frame = tk.Frame(canvas, bg=BG_DARK)
        window = canvas.create_window((0, 0), window=list_frame, anchor="nw")
        list_frame.bind("<Configure>", lambda event: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(window, width=event.width))
        self._bind_wheel(canvas)
        for text, path, flight in rows:
            available = Path(path).is_file()
            row = tk.Frame(list_frame, bg=BG_CARD, pady=6, padx=12)
            row.pack(fill="x", pady=1)
            btn(row, "Usar", bg=GREEN, fg="#11111B", font=("Arial", 9, "bold"), width=8,
                state="normal" if available else "disabled",
                command=lambda p=path, ref=flight: self._select_video(p, ref)).pack(side="right")
            tk.Label(row, text=text, bg=BG_CARD, fg=FG if available else FG_DIM,
                     font=("Courier", 10, "bold"), anchor="w").pack(side="left")
            size = f"{Path(path).stat().st_size / 1e6:.0f} MB" if available else "no disponible"
            tk.Label(row, text=size, bg=BG_CARD, fg=FG_DIM,
                     font=("Courier", 9)).pack(side="left", padx=12)

    def _select_video(self, path, flight=""):
        """El vuelo trae su perfil; al salir de un vuelo no se arrastra el suyo."""
        self._status.set(f"Video: {os.path.basename(path)}" + (f" ({flight})" if flight else ""))
        if flight:
            self._selected_config.set(self._flight_profile(flight))
        elif self._selected_flight:
            self._selected_config.set("")
        self._selected_flight = flight
        self._selected_video.set(path)
        self._show_step(2)

    def _pick_video_file(self):
        path = filedialog.askopenfilename(
            title="Seleccionar video",
            filetypes=[("Video", "*.mp4 *.avi *.mov *.mkv *.MOV *.MP4 *.AVI *.MKV"), ("Todos", "*.*")])
        if path:
            self._select_video(path)
