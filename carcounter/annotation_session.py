"""Lógica de la sesión de anotación humana, separada de la interfaz.

Una sesión recorre el clip cuadro a cuadro y marca por vehículo: entrada,
puntos de control dentro del anillo, salida y fin de visibilidad. Cada marca
autoguarda el archivo completo de forma atómica. La sesión nunca muestra ni
lee predicciones del sistema: dos pasadas independientes parten del video
limpio y producen archivos separados.
"""

from __future__ import annotations

from pathlib import Path

from carcounter.annotation_store import (
    GROUPS, VISIBLE_CLASSES, empty_vehicle, load_annotations, save_annotations, vehicle_to_row,
)
from carcounter.independent_evaluation import parse_reference_row


def _next_key(vehicles):
    highest = 0
    for vehicle in vehicles:
        key = vehicle["key"]
        if key.startswith("H") and key[1:].isdigit():
            highest = max(highest, int(key[1:]))
    return f"H{highest + 1}"


class AnnotationSession:
    """Estado de una pasada de anotación con autoguardado tras cada marca."""

    def __init__(self, path, total_frames, access="Oeste", admission_end=None):
        self.path = path
        self.total_frames = int(total_frames)
        self.access = access
        self.admission_end = int(admission_end) if admission_end else None
        self.vehicles = load_annotations(path)
        cursor = self._load_cursor()
        self.frame = min(cursor.get("frame", 1), self.total_frames)
        self.selected = self._restore_selection(cursor)
        self.pending_position = None
        self.message = ""
        self._delete_armed = False

    def _state_path(self):
        return Path(str(self.path) + ".estado.json")

    def _load_cursor(self):
        import json
        try:
            return json.loads(self._state_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _restore_selection(self, cursor):
        if not self.vehicles:
            return None
        key = cursor.get("selected_key")
        for index, vehicle in enumerate(self.vehicles):
            if vehicle["key"] == key:
                return index
        return len(self.vehicles) - 1

    def _save_cursor(self):
        import json
        key = None
        vehicle = self.current_vehicle()
        if vehicle is not None:
            key = vehicle["key"]
        self._state_path().write_text(
            json.dumps({"frame": self.frame, "selected_key": key}), encoding="utf-8")

    def phase(self):
        """Fase del cuadro actual: admisión (cuenta nuevas entradas) o seguimiento."""
        if self.admission_end is not None and self.frame > self.admission_end:
            return "seguimiento"
        return "admision"

    def set_pending_position(self, x, y):
        """El clic queda ligado al cuadro y vehículo actuales.

        Se consume al guardar un control y se invalida al navegar o cambiar
        de vehículo: ninguna coordenada se reutiliza sin un clic nuevo.
        """
        vehicle = self.current_vehicle()
        self.pending_position = {
            "x": float(x), "y": float(y), "frame": self.frame,
            "vehicle_key": vehicle["key"] if vehicle else None,
        }
        self.message = f"posicion ({float(x):.0f}, {float(y):.0f}) en cuadro {self.frame}"

    def _invalidate_pending(self):
        self.pending_position = None

    # --- navegación ---

    def jump(self, delta):
        self.frame = max(1, min(self.total_frames, self.frame + int(delta)))
        self._invalidate_pending()
        self._save_cursor()
        return self.frame

    def go_to(self, frame):
        self.frame = max(1, min(self.total_frames, int(frame)))
        self._invalidate_pending()
        self._save_cursor()
        return self.frame

    # --- selección de vehículo ---

    def current_vehicle(self):
        if self.selected is None or not self.vehicles:
            return None
        return self.vehicles[self.selected]

    def new_vehicle(self):
        vehicle = empty_vehicle(_next_key(self.vehicles), access=self.access)
        self.vehicles.append(vehicle)
        self.selected = len(self.vehicles) - 1
        self._delete_armed = False
        self._invalidate_pending()
        self._save(f"{vehicle['key']} creado en el cuadro {self.frame}")
        return vehicle

    def select_next(self, delta=1):
        if not self.vehicles:
            return None
        if self.selected is None:
            self.selected = 0
        else:
            self.selected = (self.selected + delta) % len(self.vehicles)
        self._delete_armed = False
        self._invalidate_pending()
        self._save_cursor()
        return self.current_vehicle()

    def request_delete(self):
        """Borrar exige dos pulsaciones seguidas: no hay deshacer.

        La primera arma la confirmación; cualquier marca o cambio de selección
        la desactiva. La segunda pulsación borra de verdad.
        """
        vehicle = self.current_vehicle()
        if vehicle is None:
            return None
        if not self._delete_armed:
            self._delete_armed = True
            self.message = f"repite el borrado para confirmar {vehicle['key']}"
            return None
        removed = self.vehicles.pop(self.selected)
        self.selected = min(self.selected, len(self.vehicles) - 1) if self.vehicles else None
        self._delete_armed = False
        self._save(f"{removed['key']} borrado")
        return removed

    # --- marcas ---

    def _require_vehicle(self):
        vehicle = self.current_vehicle()
        if vehicle is None:
            raise ValueError("no hay vehículo seleccionado; crea uno con la tecla de nuevo")
        return vehicle

    def _autosave_message(self, text):
        self._delete_armed = False
        self._save(text)

    def mark_entry(self):
        vehicle = self._require_vehicle()
        vehicle["entry_frame"] = self.frame
        self._autosave_message(f"{vehicle['key']}: entrada en el cuadro {self.frame}")
        return vehicle

    def add_control_point(self):
        vehicle = self._require_vehicle()
        if vehicle["exit_frame"] is not None and self.frame > vehicle["exit_frame"]:
            raise ValueError(
                f"el cuadro {self.frame} es posterior a la salida ({vehicle['exit_frame']}): "
                "el vehículo ya no está en el anillo")
        pending = self.pending_position
        if pending is None:
            raise ValueError("marca la posición del vehículo con un clic antes del punto de control")
        if pending["frame"] != self.frame or pending["vehicle_key"] != vehicle["key"]:
            self._invalidate_pending()
            raise ValueError("el clic quedó de otro cuadro o vehículo; haz un clic nuevo")
        x, y = pending["x"], pending["y"]
        point = {"frame": self.frame, "x": x, "y": y}
        points = [p for p in vehicle["control_points"] if p["frame"] != self.frame]
        replaced = len(points) != len(vehicle["control_points"])
        points.append(point)
        points.sort(key=lambda p: p["frame"])
        vehicle["control_points"] = points
        self._invalidate_pending()
        action = "corregido" if replaced else str(len(points))
        self._autosave_message(
            f"{vehicle['key']}: control {action} en cuadro {self.frame} ({x:g}, {y:g})")
        return point

    def remove_last_control_point(self):
        vehicle = self._require_vehicle()
        if not vehicle["control_points"]:
            raise ValueError(f"{vehicle['key']} no tiene puntos de control")
        removed = vehicle["control_points"].pop()
        self._autosave_message(
            f"{vehicle['key']}: control del cuadro {removed['frame']} quitado")
        return removed

    def mark_exit(self, destination):
        vehicle = self._require_vehicle()
        late = [p["frame"] for p in vehicle["control_points"] if p["frame"] > self.frame]
        if late:
            raise ValueError(
                f"hay controles posteriores en {late}: dentro del anillo van antes de la "
                "salida; quita el control con u o corrige el cuadro")
        vehicle["exit_frame"] = self.frame
        vehicle["destination"] = destination
        if vehicle["end_frame"] is None or vehicle["end_frame"] < self.frame:
            vehicle["end_frame"] = self.frame
        self._autosave_message(
            f"{vehicle['key']}: salida a {destination} en el cuadro {self.frame}")
        return vehicle

    def mark_no_exit(self):
        """El vehículo no sale dentro del tramo: queda constancia, sin inventar salida."""
        vehicle = self._require_vehicle()
        vehicle["exit_frame"] = None
        vehicle["destination"] = ""
        vehicle["end_frame"] = self.frame
        self._autosave_message(
            f"{vehicle['key']}: sin salida observada; último visible en {self.frame}")
        return vehicle

    def mark_end(self):
        vehicle = self._require_vehicle()
        vehicle["end_frame"] = self.frame
        self._autosave_message(f"{vehicle['key']}: fin de visibilidad en el cuadro {self.frame}")
        return vehicle

    # --- atributos ---

    def cycle_group(self):
        vehicle = self._require_vehicle()
        index = GROUPS.index(vehicle["group"]) if vehicle["group"] in GROUPS else 0
        vehicle["group"] = GROUPS[(index + 1) % len(GROUPS)]
        self._autosave_message(f"{vehicle['key']}: grupo {vehicle['group']}")
        return vehicle["group"]

    def cycle_visible_class(self):
        vehicle = self._require_vehicle()
        index = (VISIBLE_CLASSES.index(vehicle["visible_class"])
                 if vehicle["visible_class"] in VISIBLE_CLASSES else 0)
        vehicle["visible_class"] = VISIBLE_CLASSES[(index + 1) % len(VISIBLE_CLASSES)]
        self._autosave_message(f"{vehicle['key']}: clase {vehicle['visible_class']}")
        return vehicle["visible_class"]

    def toggle_borderline(self):
        vehicle = self._require_vehicle()
        vehicle["borderline"] = not vehicle["borderline"]
        self._autosave_message(
            f"{vehicle['key']}: limítrofe {'si' if vehicle['borderline'] else 'no'}")
        return vehicle["borderline"]

    def toggle_indeterminate(self):
        vehicle = self._require_vehicle()
        vehicle["indeterminate"] = not vehicle["indeterminate"]
        self._autosave_message(
            f"{vehicle['key']}: indeterminado {'si' if vehicle['indeterminate'] else 'no'}"
            + (" - anota el motivo con la tecla de notas" if vehicle["indeterminate"] else ""))
        return vehicle["indeterminate"]

    def cycle_lane(self):
        vehicle = self._require_vehicle()
        lanes = ["A", "B", "C"]
        index = lanes.index(vehicle["lane"]) if vehicle["lane"] in lanes else -1
        vehicle["lane"] = lanes[(index + 1) % len(lanes)]
        self._autosave_message(f"{vehicle['key']}: carril {vehicle['lane']}")
        return vehicle["lane"]

    def set_notes(self, notes):
        vehicle = self._require_vehicle()
        vehicle["notes"] = str(notes)
        self._autosave_message(f"{vehicle['key']}: notas actualizadas")
        return vehicle

    # --- revisión de consistencia ---

    def warnings_for(self, vehicle):
        """Avisos de consistencia en vivo; la validación formal es de read_reference."""
        warnings = []
        entry = vehicle["entry_frame"]
        if entry is None and not vehicle["borderline"] and not vehicle["indeterminate"]:
            warnings.append("sin cuadro de entrada")
        frames = [p["frame"] for p in vehicle["control_points"]]
        if len(frames) != len(set(frames)):
            warnings.append("cuadros de control repetidos")
        if len(frames) < 2 and not vehicle["indeterminate"]:
            warnings.append("menos de dos puntos de control")
        if entry is not None:
            early = [frame for frame in frames if frame < entry]
            if early:
                warnings.append(f"controles antes de la entrada: {early}")
        if vehicle["exit_frame"] is not None:
            if entry is not None and vehicle["exit_frame"] < entry:
                warnings.append("salida anterior a la entrada")
            if vehicle["destination"] == "":
                warnings.append("salida sin destino")
        if vehicle["exit_frame"] is None and vehicle["destination"]:
            warnings.append("destino sin cuadro de salida")
        if (vehicle["exit_frame"] is None and vehicle["end_frame"] is None
                and not vehicle["indeterminate"] and vehicle["entry_frame"] is not None):
            warnings.append("borrador sin cierre: falta salida, fin o indeterminado")
        if vehicle["indeterminate"] and not (vehicle["notes"] or "").strip():
            warnings.append("indeterminado sin motivo en notas")
        if (self.admission_end is not None and entry is not None
                and entry > self.admission_end and not vehicle["borderline"]):
            warnings.append(f"entrada tras el cierre ({self.admission_end}): marcar limitrofe")
        return warnings

    def closure_issues(self, vehicle):
        """Pendientes que la importación rechazaría: cierre, motivo y coherencia.

        Distinto de los avisos de calidad en vivo (separación de controles):
        estas son las condiciones sin las cuales la pasada no puede evaluarse.
        """
        issues = []
        entry = vehicle["entry_frame"]
        if entry is None and not vehicle["borderline"] and not vehicle["indeterminate"]:
            issues.append("sin cuadro de entrada")
        if vehicle["exit_frame"] is not None and not vehicle["destination"]:
            issues.append("salida sin destino")
        if entry is not None and vehicle["exit_frame"] is not None and vehicle["exit_frame"] < entry:
            issues.append("salida anterior a la entrada")
        if entry is not None and vehicle["end_frame"] is not None and vehicle["end_frame"] < entry:
            issues.append("fin anterior a la entrada")
        if (vehicle["exit_frame"] is not None and vehicle["end_frame"] is not None
                and vehicle["end_frame"] < vehicle["exit_frame"]):
            issues.append("fin anterior a la salida")
        # el mismo intervalo que la importación: los controles que acreditan
        # el recorrido van dentro del anillo, entre la entrada y la salida o
        # el fin de visibilidad (quinto review, bloqueo 3 y ajuste P1)
        points = vehicle.get("control_points") or []
        if entry is not None:
            early = [p for p in points if p["frame"] < entry]
            if early:
                issues.append(f"{len(early)} control(es) antes de la entrada ({entry})")
        if vehicle["exit_frame"] is not None:
            late = [p for p in points if p["frame"] > vehicle["exit_frame"]]
            if late:
                issues.append(f"{len(late)} control(es) después de la salida ({vehicle['exit_frame']})")
        if vehicle["end_frame"] is not None and vehicle["exit_frame"] is None:
            beyond = [p for p in points if p["frame"] > vehicle["end_frame"]]
            if beyond:
                issues.append(f"{len(beyond)} control(es) después del fin de visibilidad ({vehicle['end_frame']})")
        if vehicle["indeterminate"] and not (vehicle["notes"] or "").strip():
            issues.append("indeterminado sin motivo en notas")
        has_exit = vehicle["exit_frame"] is not None and bool(vehicle["destination"])
        if not vehicle["indeterminate"] and not has_exit and vehicle["end_frame"] is None:
            issues.append("borrador sin cierre: falta salida, fin de visibilidad o indeterminado")
        if not issues:
            issues.extend(self._import_issues(vehicle))
        return issues

    def _import_issues(self, vehicle):
        """El lector de la evaluación tiene la última palabra sobre el cierre."""
        try:
            parse_reference_row(vehicle_to_row(vehicle), 0, None,
                                total_frames=self.total_frames, admission_end=self.admission_end)
        except ValueError as error:
            return [str(error).split("): ", 1)[-1]]
        return []

    def pending_closure(self):
        """Clave y motivo de cada vehículo pendiente al cerrar la pasada."""
        pending = []
        for vehicle in self.vehicles:
            issues = self.closure_issues(vehicle)
            if issues:
                pending.append({"key": vehicle["key"], "reasons": issues})
        return pending

    def summary(self):
        total = len(self.vehicles)
        complete = sum(
            1 for vehicle in self.vehicles
            if vehicle["entry_frame"] is not None or vehicle["borderline"])
        return {"vehicles": total, "with_entry": complete, "frame": self.frame,
                "total_frames": self.total_frames}

    def _save(self, message):
        save_annotations(self.path, self.vehicles)
        self._save_cursor()
        self.message = message
