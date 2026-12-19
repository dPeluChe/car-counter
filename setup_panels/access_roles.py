import tkinter as tk
from tkinter import messagebox, ttk

from carcounter.access_calibration import access_plan
from carcounter.access_routes import zone_role_errors


def edit_access_roles(app):
    if not app.zones:
        messagebox.showinfo("Accesos", "Dibuja primero las zonas de entrada y salida.")
        return
    app._stop_zone_preview()
    dialog = tk.Toplevel(app)
    dialog.title("Entradas, salidas y tránsito por acceso")
    dialog.geometry("900x500")
    dialog.transient(app)
    tk.Label(dialog, text="Entrada y salida usan el acceso para nombrar la ruta. Tránsito conserva "
                         "el anillo visible sin contar como origen ni destino.\n"
                         "El sentido puede ser el nombre de un vector definido en Direcciones; carril es libre.",
             justify="left").pack(pady=8, anchor="w", padx=10)
    controls = tk.Frame(dialog)
    controls.pack(side="bottom", fill="x", pady=10)
    canvas = tk.Canvas(dialog, highlightthickness=0)
    scrollbar = tk.Scrollbar(dialog, command=canvas.yview)
    scrollbar.pack(side="right", fill="y")
    canvas.pack(fill="both", expand=True)
    canvas.configure(yscrollcommand=scrollbar.set)
    body = tk.Frame(canvas)
    window = canvas.create_window((0, 0), window=body, anchor="nw")
    body.bind("<Configure>", lambda event: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.bind("<Configure>", lambda event: canvas.itemconfigure(window, width=event.width))

    values = {}
    labels = {"entry": "Entrada", "exit": "Salida", "transit": "Tránsito"}
    direction_values = [""] + sorted(getattr(app, "directions", {}) or {})
    header = tk.Frame(body)
    header.pack(fill="x", padx=10, pady=(2, 0))
    for text, width in (("Zona", 18), ("Rol", 10), ("Acceso", 18), ("Carril", 14), ("Sentido", 16)):
        tk.Label(header, text=text, width=width, anchor="w", font=("Arial", 9, "bold")).pack(side="left", padx=3)
    for name in app.zones:
        saved = getattr(app, "zone_roles", {}).get(name, {})
        row = tk.Frame(body)
        row.pack(fill="x", padx=10, pady=3)
        tk.Label(row, text=name, width=18, anchor="w").pack(side="left", padx=3)
        role = tk.StringVar(value=labels.get(saved.get("role"), ""))
        access = tk.StringVar(value=saved.get("access", name if saved.get("role") != "transit" else ""))
        lane = tk.StringVar(value=saved.get("lane", ""))
        direction = tk.StringVar(value=saved.get("direction", ""))
        ttk.Combobox(row, textvariable=role, values=list(labels.values()),
                     state="readonly", width=10).pack(side="left", padx=3)
        ttk.Entry(row, textvariable=access, width=18).pack(side="left", padx=3)
        ttk.Entry(row, textvariable=lane, width=14).pack(side="left", padx=3)
        ttk.Combobox(row, textvariable=direction, values=direction_values,
                     width=16).pack(side="left", padx=3)
        values[name] = (role, access, lane, direction)

    def save():
        reverse = {value: key for key, value in labels.items()}
        roles = {}
        for name, (role, access, lane, direction) in values.items():
            saved = dict(getattr(app, "zone_roles", {}).get(name, {}))
            saved["role"] = reverse.get(role.get())
            saved["access"] = access.get().strip()
            for key, variable in (("lane", lane), ("direction", direction)):
                value = variable.get().strip()
                if value:
                    saved[key] = value
                else:
                    saved.pop(key, None)
            roles[name] = saved
        errors = zone_role_errors(app.zones, roles)
        if errors:
            messagebox.showwarning("Accesos incompletos", "\n".join(errors), parent=dialog)
            return
        app.zone_roles = roles
        parts = []
        for access, spec in sorted(access_plan(roles).items()):
            label = access or "tránsito común"
            parts.append(f"{label}: {len(spec['entries'])}E/{len(spec['exits'])}S/{len(spec['transit'])}T")
        app.status_var.set("Accesos guardados en el perfil — " + "; ".join(parts))
        dialog.destroy()

    def clear():
        app.zone_roles = {}
        app.status_var.set("Modo de zonas libre: cualquier zona distinta puede ser destino.")
        dialog.destroy()

    tk.Button(controls, text="Cancelar", command=dialog.destroy).pack(side="left", padx=10)
    tk.Button(controls, text="Usar zonas sin roles", command=clear).pack(side="left")
    tk.Button(controls, text="Aplicar accesos", command=save).pack(side="right", padx=10)
    dialog.grab_set()
