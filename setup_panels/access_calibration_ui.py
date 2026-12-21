"""Carga y comparación de recorridos guardados para calibrar accesos."""

import json
import os
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from carcounter.access_calibration import compare_access_profiles, coverage_incidents
from carcounter.calibrated_copy import CalibrationSaveError, same_file, save_calibrated_copy
from carcounter.app_config import AppConfig
from carcounter.flight_workspace import register_if_project_profile
from carcounter.journey_render import journeys_by_number, load_journey_package
from carcounter.journey_replay import read_observation_rows


def build_access_calibration_controls(parent, app):
    """Botones compactos del Paso 2 para cargar, inspeccionar y comparar."""
    frame = tk.Frame(parent, bg="#181825")
    frame.pack(fill="x", pady=4)
    tk.Frame(frame, bg="#313244", height=1).pack(fill="x", pady=4)
    tk.Button(frame, text="Cargar recorridos para calibrar",
              command=lambda: load_access_calibration(app)).pack(fill="x", pady=2)
    app.calibration_status_label = tk.Label(frame, text="Sin recorridos de calibración",
                                            bg="#181825", fg="#A6ADC8", anchor="w", justify="left")
    app.calibration_status_label.pack(fill="x")
    row = tk.Frame(frame, bg="#181825")
    row.pack(fill="x", pady=2)
    app.btn_calib_next = tk.Button(row, text="Siguiente X", width=10,
                                   command=lambda: show_next_incident(app), state="disabled")
    app.btn_calib_next.pack(side="left", fill="x", expand=True)
    app.btn_calib_compare = tk.Button(row, text="Comparar", width=9,
                                      command=lambda: compare_calibration_profiles(app), state="disabled")
    app.btn_calib_compare.pack(side="left", fill="x", expand=True, padx=2)
    app.btn_calib_clear = tk.Button(row, text="Limpiar", width=8,
                                    command=lambda: clear_access_calibration(app), state="disabled")
    app.btn_calib_clear.pack(side="left", fill="x", expand=True)
    return frame


def _update_controls(app):
    calibration = getattr(app, "access_calibration", None)
    enabled = "normal" if calibration else "disabled"
    for name in ("btn_calib_next", "btn_calib_compare", "btn_calib_clear"):
        if hasattr(app, name):
            getattr(app, name).config(state=enabled)
    if hasattr(app, "calibration_status_label"):
        if calibration:
            count = len(calibration.get("incidents", []))
            text = f"{os.path.basename(calibration['package_path'])}: {count} incidencias"
        else:
            text = "Sin recorridos de calibración"
        app.calibration_status_label.config(text=text)


def _geometry_key(config):
    return json.dumps({
        "zones": config.get("zones", {}), "zone_roles": config.get("zone_roles", {}),
        "directions": config.get("directions", {}),
        "min_dest_frames": (config.get("settings") or {}).get("min_dest_frames"),
    }, sort_keys=True, default=list)


def refresh_calibration_incidents(app):
    """Re-calcula incidencias solo cuando cambia la geometría relevante."""
    calibration = getattr(app, "access_calibration", None)
    if not calibration:
        return []
    config = app._build_current_config()
    key = _geometry_key(config)
    if calibration.get("incidents_key") != key:
        calibration["incidents"] = coverage_incidents(
            calibration["rows"], calibration["journeys"], config)
        calibration["incidents_key"] = key
        _update_controls(app)
    return calibration["incidents"]


def calibration_window_rows(calibration, current_frame, window):
    """Filtra una sola vez por cuadro absoluto para no recorrer 900k filas por redraw."""
    index = calibration.get("rows_by_display_frame")
    if index is None:
        index = {}
        for row in calibration["rows"]:
            if row.get("journey_number") in (None, "") or row.get("kind", "original") != "original":
                continue
            frame = int(row.get("source_frame") or row["frame"])
            index.setdefault(frame, []).append(row)
        calibration["rows_by_display_frame"] = index
    first = max(1, int(current_frame) - int(window) + 1)
    return [row for frame in range(first, int(current_frame) + 1) for row in index.get(frame, [])]


def _validate_run_match(package, rows):
    package_run = ((package.get("run") or {}).get("run_id"))
    row_runs = {row.get("run_id") for row in rows if row.get("run_id")}
    if package_run and row_runs and row_runs != {package_run}:
        raise ValueError(f"El paquete es {package_run}, pero las observaciones son {sorted(row_runs)}")


def load_access_calibration(app):
    package_path = filedialog.askopenfilename(
        title="Seleccionar recorridos.json", filetypes=[("Recorridos", "*.json"), ("Todos", "*.*")])
    if not package_path:
        return
    observations_path = Path(package_path).with_name("observaciones.csv")
    if not observations_path.exists():
        selected = filedialog.askopenfilename(
            title="Seleccionar observaciones.csv", filetypes=[("Observaciones", "*.csv"), ("Todos", "*.*")])
        if not selected:
            return
        observations_path = Path(selected)
    config = app._build_current_config()
    generation = getattr(app, "_calibration_load_generation", 0) + 1
    app._calibration_load_generation = generation
    app._calibration_load_result = None
    app.status_var.set("Cargando observaciones de calibración…")

    def worker():
        try:
            package = load_journey_package(package_path)
            rows = read_observation_rows(observations_path)
            _validate_run_match(package, rows)
            journeys = journeys_by_number(package)
            incidents = coverage_incidents(rows, journeys, config)
            result = {"package": package, "rows": rows, "journeys": journeys, "incidents": incidents}
            app._calibration_load_result = (generation, "ok", result)
        except (OSError, ValueError, KeyError) as error:
            app._calibration_load_result = (generation, "error", str(error))

    threading.Thread(target=worker, daemon=True).start()
    app.after(100, lambda: _finish_access_calibration_load(
        app, generation, package_path, str(observations_path), config))


def _finish_access_calibration_load(app, generation, package_path, observations_path, config):
    result = getattr(app, "_calibration_load_result", None)
    if generation != getattr(app, "_calibration_load_generation", 0):
        return
    if result is None:
        app.after(100, lambda: _finish_access_calibration_load(
            app, generation, package_path, observations_path, config))
        return
    _generation, status, payload = result
    if status == "error":
        messagebox.showerror("Calibración por recorridos", payload)
        return
    app.access_calibration = {
        "package_path": package_path, "observations_path": observations_path,
        "package": payload["package"], "rows": payload["rows"], "journeys": payload["journeys"],
        "incidents": payload["incidents"], "incidents_key": _geometry_key(config), "index": -1,
    }
    _update_controls(app)
    incidents = payload["incidents"]
    app.status_var.set(
        f"Calibración cargada: {len(payload['journeys'])} recorridos, {len(incidents)} incidencias")
    if incidents:
        show_next_incident(app)
    else:
        app._redraw_zones()
        messagebox.showinfo("Calibración por recorridos",
                            "No se detectaron incidencias de cobertura en los recorridos sin salida.")


def show_next_incident(app):
    calibration = getattr(app, "access_calibration", None)
    if not calibration:
        return
    incidents = refresh_calibration_incidents(app)
    if not incidents:
        app.status_var.set("No hay incidencias de cobertura con la geometría actual")
        app._redraw_zones()
        return
    calibration["index"] = (calibration.get("index", -1) + 1) % len(incidents)
    incident = incidents[calibration["index"]]
    frame = int(incident.get("source_frame") or incident["frame"]) - 1
    app._load_frame_at(frame)
    app.status_var.set(
        f"Incidencia {calibration['index'] + 1}/{len(incidents)}: recorrido #{incident['journey_number']} "
        f"{incident['reason']} en cuadro {frame + 1}")


def clear_access_calibration(app):
    app.access_calibration = None
    _update_controls(app)
    app._redraw_zones()
    app.status_var.set("Capa de calibración limpiada")


def _comparison_text(report, incidents=None):
    totals = report["totals"]
    invalid = ", ".join(report["invalidated_by"]) if report["invalidated_by"] else "no"
    incident_lines = ""
    if incidents:
        incident_lines = "\nIncidencias de cobertura con la geometría actual:\n" + "\n".join(
            f"#{item['journey_number']} {item['reason']} cuadro {item.get('source_frame') or item['frame']} "
            f"distancia {item['distance_to_exit_px']} px"
            for item in incidents[:12])
        if len(incidents) > 12:
            incident_lines += f"\n… y {len(incidents) - 12} más"
        incident_lines += "\n"
    validity = report.get("validity") or {}
    levels = []
    if validity.get("requires_inference"):
        levels.append("requiere repetir inferencia: " + ", ".join(validity["requires_inference"]))
    if validity.get("requires_tracker"):
        levels.append("requiere repetir tracker: " + ", ".join(validity["requires_tracker"]))
    if validity.get("manifest_mismatches"):
        levels.append("no coincide con la corrida grabada: " + ", ".join(validity["manifest_mismatches"][:6]))
    level_text = "\n".join(levels) + "\n" if levels else ""
    return (
        f"Válida: {'sí' if report['valid'] else 'no'} (cambios de inferencia/tracker: {invalid})\n"
        f"{level_text}"
        f"Eventos antes → después: {report['events_before']} → {report['events_after']}\n"
        f"Exactos: {totals['matches']}\n"
        f"Salidas ganadas: {totals['unexpected_actual']}  {report['unexpected_actual']}\n"
        f"Salidas perdidas: {totals['missing_actual']}  {report['missing_actual']}\n"
        f"Cambios de destino: {totals['destination_mismatches']}\n"
        f"Cambios solo de cuadro: {totals['frame_mismatches']}  "
        f"{[row['journey_number'] for row in report['frame_mismatches']]}\n"
        f"Empates o eventos múltiples: {totals['ties']}\n"
        f"{incident_lines}\n"
        "Los cambios de cuadro se reportan porque la salida puede ocurrir antes o después; "
        "no cuentan como pérdida si el destino se conserva."
    )



def _save_calibrated_copy(app, after, rows, frame_size, parent, report):
    initial = Path(app._output_config)
    suggested = initial.with_name(f"{initial.stem}-calibrado.json")
    certified = bool(report.get("valid"))
    title = "Guardar copia calibrada" if certified else "Guardar copia sin certificar"
    path = filedialog.asksaveasfilename(
        title=title, initialfile=suggested.name, initialdir=str(initial.parent),
        defaultextension=".json", filetypes=[("Perfil", "*.json")], parent=parent)
    if not path:
        return
    if same_file(path, initial):
        messagebox.showerror(
            "Guardar copia",
            "El destino elegido es el perfil original. La copia calibrada debe guardarse "
            "en otro archivo; el original nunca se sobrescribe.", parent=parent)
        return
    flight = getattr(app, "_flight_ref", None)
    if flight and Path(path).exists():
        messagebox.showerror("Guardar copia", "Ese perfil ya existe y los perfiles del proyecto "
                             "no se reemplazan. Elige otro nombre.", parent=parent)
        return
    if certified:
        question = ("Se guardará una copia calibrada del perfil con comparación válida. "
                    "El perfil original no se sobrescribirá.\n¿Aplicar los cambios en esa copia?")
    else:
        invalid = ", ".join(report.get("invalidated_by") or []) or "cambios sin comparar"
        question = (f"La comparación está invalidada ({invalid}). La copia quedará pendiente "
                    "de comprobar y NO certificada.\n¿Guardar de todas formas en otro archivo?")
    if not messagebox.askyesno(title, question, parent=parent):
        return
    try:
        result = save_calibrated_copy(
            after, path, original_path=initial, rows=rows, frame_size=frame_size,
            comparison_valid=certified)
        if flight:
            register_if_project_profile(flight, path)
    except (CalibrationSaveError, OSError) as error:
        messagebox.showerror("Guardar copia", str(error), parent=parent)
        return
    if result["certified"]:
        messagebox.showinfo(
            "Copia calibrada",
            f"Copia guardada, reabierta y verificada sin diferencias (certificada):\n{result['path']}\n\n"
            "Ábrela como perfil cuando quieras usarla; el original quedó intacto.", parent=parent)
    else:
        messagebox.showwarning(
            "Copia pendiente de comprobar",
            f"La copia se guardó en {result['path']}, pero la comparación estaba invalidada: "
            "no está certificada. Repite la comparación con una configuración compatible "
            "antes de usarla.", parent=parent)


def compare_calibration_profiles(app):
    calibration = getattr(app, "access_calibration", None)
    if not calibration:
        messagebox.showinfo("Comparar perfiles", "Carga primero recorridos para calibrar.")
        return
    if not getattr(app, "_loaded_config", None):
        messagebox.showinfo("Comparar perfiles", "Carga primero el perfil base que quieres calibrar.")
        return
    if getattr(app, "_calibration_compare_result", None) == "running":
        app.status_var.set("La comparación anterior sigue en curso…")
        return
    after = app._build_current_config()
    errors = AppConfig.from_dict(after).validate()
    if errors:
        messagebox.showwarning("Perfil actual inválido", "\n".join(errors))
        return
    rows = calibration["rows"]
    frame_size = (app.img_w, app.img_h)
    before = app._loaded_config
    manifest = ((calibration.get("package") or {}).get("run") or {}).get("config_snapshot")
    generation = getattr(app, "_calibration_compare_generation", 0) + 1
    app._calibration_compare_generation = generation
    app._calibration_compare_result = "running"
    app.status_var.set("Comparando perfiles sobre las mismas observaciones…")

    def worker():
        try:
            report = compare_access_profiles(before, after, rows, frame_size=frame_size,
                                             manifest=manifest)
            incidents = coverage_incidents(rows, calibration["journeys"], after)
            app._calibration_compare_result = (generation, "ok",
                                               {"report": report, "incidents": incidents})
        except ValueError as error:
            app._calibration_compare_result = (generation, "error", str(error))

    threading.Thread(target=worker, daemon=True).start()
    app.after(100, lambda: _finish_compare(app, generation, after, rows, frame_size))


def _finish_compare(app, generation, after, rows, frame_size):
    result = getattr(app, "_calibration_compare_result", None)
    if generation != getattr(app, "_calibration_compare_generation", 0):
        return
    if result == "running" or result is None:
        app.after(100, lambda: _finish_compare(app, generation, after, rows, frame_size))
        return
    app._calibration_compare_result = None
    _generation, status, payload = result
    if status == "error":
        app.status_var.set("Comparación no realizada")
        messagebox.showerror("Comparar perfiles", payload)
        return
    report = payload["report"]
    incidents = payload["incidents"]
    calibration = getattr(app, "access_calibration", None)
    if calibration is not None:
        calibration["incidents"] = incidents
    app.status_var.set(
        f"Comparación lista: {report['events_before']} → {report['events_after']} eventos"
        + ("" if report.get("valid") else " (invalidada)"))
    _show_comparison_dialog(app, after, rows, frame_size, report, incidents)


def _show_comparison_dialog(app, after, rows, frame_size, report, incidents):
    dialog = tk.Toplevel(app)
    dialog.title("Comparación antes/después")
    dialog.geometry("680x430")
    dialog.transient(app)
    tk.Label(dialog, text="Mismo video y mismas observaciones; no se ejecutó inferencia.",
             anchor="w").pack(fill="x", padx=10, pady=(8, 0))
    text = tk.Text(dialog, wrap="word", height=18)
    text.pack(fill="both", expand=True, padx=10, pady=8)
    text.insert("1.0", _comparison_text(report, incidents))
    text.configure(state="disabled")
    buttons = tk.Frame(dialog)
    buttons.pack(fill="x", pady=8)
    ttk.Button(buttons, text="Cerrar", command=dialog.destroy).pack(side="left", padx=10)
    save_label = "Guardar copia calibrada…" if report.get("valid") else "Guardar copia sin certificar…"
    ttk.Button(buttons, text=save_label,
               command=lambda: _save_calibrated_copy(app, after, rows, frame_size, dialog, report)).pack(side="right", padx=10)
