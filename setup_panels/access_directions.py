"""Controles compactos para vectores de sentido usados por zonas de acceso."""

import tkinter as tk
from tkinter import messagebox, ttk


def build_lane_direction_controls(parent, app):
    """Añade dibujo/eliminación de vectores sin cambiar el modo de conteo."""
    app.selected_lane_direction = tk.StringVar(value="")
    frame = tk.Frame(parent, bg="#181825")
    frame.pack(fill="x", pady=4)
    tk.Label(frame, text="Sentido del carril (opcional):", bg="#181825", fg="#A6ADC8",
             anchor="w").pack(fill="x")
    ttk.Entry(frame, textvariable=app.current_direction_name).pack(fill="x", pady=2)
    tk.Button(frame, text="➡  Dibujar vector de sentido", command=app._start_direction_draw,
              bg="#313244", fg="#89B4FA", relief="flat", pady=3).pack(fill="x", pady=2)
    row = tk.Frame(frame, bg="#181825")
    row.pack(fill="x", pady=2)
    selector = ttk.Combobox(row, textvariable=app.selected_lane_direction,
                            state="readonly", width=18)
    selector.pack(side="left", fill="x", expand=True)

    def refresh():
        names = sorted(app.directions)
        selector.configure(values=names)
        if app.selected_lane_direction.get() not in names:
            app.selected_lane_direction.set(names[0] if names else "")

    def delete():
        name = app.selected_lane_direction.get()
        if not name or name not in app.directions:
            messagebox.showinfo("Sentido", "Selecciona un vector de sentido.")
            return
        if messagebox.askyesno("Eliminar", f"¿Eliminar sentido '{name}'?"):
            del app.directions[name]
            for spec in getattr(app, "zone_roles", {}).values():
                if spec.get("direction") == name:
                    spec.pop("direction", None)
            refresh()
            app._redraw()

    tk.Button(row, text="🗑", command=delete, width=3).pack(side="left", padx=(3, 0))
    app._refresh_lane_directions = refresh
    refresh()
    return frame
