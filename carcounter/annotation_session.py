"""Lógica de la sesión de anotación humana, separada de la interfaz.

Una sesión recorre el clip cuadro a cuadro y marca por vehículo: entrada,
puntos de control dentro del anillo, salida y fin de visibilidad. Cada marca
autoguarda el archivo completo de forma atómica. La sesión nunca muestra ni
lee predicciones del sistema: dos pasadas independientes parten del video
limpio y producen archivos separados.
"""

from __future__ import annotations

from carcounter.annotation_store import (
    GROUPS, VISIBLE_CLASSES, empty_vehicle, load_annotations, save_annotations,
)


def _next_key(vehicles):
    highest = 0
    for vehicle in vehicles:
        key = vehicle["key"]
        if key.startswith("H") and key[1:].isdigit():
            highest = max(highest, int(key[1:]))
    return f"H{highest + 1}"


class AnnotationSession:
    """Estado de una pasada de anotación con autoguardado tras cada marca."""

    def __init__(self, path, total_frames, access="Oeste"):
        self.path = path
        self.total_frames = int(total_frames)
        self.access = access
        self.vehicles = load_annotations(path)
        self.frame = 1
        self.selected = len(self.vehicles) - 1 if self.vehicles else None
        self.pending_position = None
        self.message = ""
        self._delete_armed = False

    # --- navegación ---

    def jump(self, delta):
        self.frame = max(1, min(self.total_frames, self.frame + int(delta)))
        return self.frame

    def go_to(self, frame):
        self.frame = max(1, min(self.total_frames, int(frame)))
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
        if self.pending_position is None:
            raise ValueError("marca la posición del vehículo con un clic antes del punto de control")
        x, y = self.pending_position
        point = {"frame": self.frame, "x": float(x), "y": float(y)}
        points = [p for p in vehicle["control_points"] if p["frame"] != self.frame]
        points.append(point)
        points.sort(key=lambda p: p["frame"])
        vehicle["control_points"] = points
        self._autosave_message(
            f"{vehicle['key']}: control {len(points)} en cuadro {self.frame} ({x:g}, {y:g})")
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
            f"{vehicle['key']}: indeterminado {'si' if vehicle['indeterminate'] else 'no'}")
        return vehicle["indeterminate"]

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
        if entry is None and not vehicle["borderline"]:
            warnings.append("sin cuadro de entrada")
        frames = [p["frame"] for p in vehicle["control_points"]]
        if len(frames) != len(set(frames)):
            warnings.append("cuadros de control repetidos")
        if len(frames) < 2 and not vehicle["indeterminate"]:
            warnings.append("menos de dos puntos de control")
        if entry is not None:
            early = [frame for frame in frames if frame <= entry]
            if early:
                warnings.append(f"controles en o antes de la entrada: {early}")
        if vehicle["exit_frame"] is not None:
            if entry is not None and vehicle["exit_frame"] < entry:
                warnings.append("salida anterior a la entrada")
            if vehicle["destination"] == "":
                warnings.append("salida sin destino")
        if vehicle["exit_frame"] is None and vehicle["destination"]:
            warnings.append("destino sin cuadro de salida")
        return warnings

    def summary(self):
        total = len(self.vehicles)
        complete = sum(
            1 for vehicle in self.vehicles
            if vehicle["entry_frame"] is not None or vehicle["borderline"])
        return {"vehicles": total, "with_entry": complete, "frame": self.frame,
                "total_frames": self.total_frames}

    def _save(self, message):
        save_annotations(self.path, self.vehicles)
        self.message = message
