"""Una pasada de conteo humano operada desde el navegador, sobre AnnotationSession.

No lee predicciones: del paquete solo toma el clip, las líneas y la ventana.
"""
import json
import math
import re
import threading
from pathlib import Path

from carcounter.annotation_seal import close as close_pass
from carcounter.annotation_session import AnnotationSession
from carcounter.annotation_store import GROUPS
from carcounter.independent_evaluation import MIN_CONTROL_POINTS
from carcounter.output_guard import publish_texts
from carcounter.street_marks import mark_code, marked_exits, travel_direction

LINE_REACH = 60
# Los carriles distan unos 16 px: un radio mayor confunde autos vecinos con un doble clic
DOUBLE_CLICK_FRAMES, DOUBLE_CLICK_PX = 8, 6
SAME_CAR_FRAMES, SAME_CAR_PX = 2, 9
# El clic con el video corriendo puede llegar tarde: el primer clic en pausa corrige la entrada
EARLY_CLICK = 30


def _distance_to_segment(point, line):
    (ax, ay), (bx, by) = line
    dx, dy = bx - ax, by - ay
    t = max(0, min(1, ((point[0] - ax) * dx + (point[1] - ay) * dy) / (dx * dx + dy * dy)))
    return math.dist(point, (ax + t * dx, ay + t * dy))


def pass_lines(package, access):
    """(línea de entrada, líneas de salida) del perfil congelado del paquete."""
    config = (package.get("run") or {}).get("config_snapshot") or {}
    exits, roles = marked_exits(config), config.get("zone_roles") or {}
    lines = [{"code": mark_code(mark), "kind": mark["kind"], "street": str(mark["street"]),
              "name": roles[mark_code(mark)]["access"], "line": mark["line"],
              "direction": travel_direction(mark)}
             for mark in (config.get("street_marks") or {}).get("marks", [])]
    entry = [item for item in lines if item["kind"] == "O" and item["name"] == access]
    if not entry or not exits:
        raise ValueError("el paquete no tiene calles marcadas: usa scripts/annotate_minute.py")
    return entry[0], [item for item in lines if item["kind"] == "D"]


class CountPass:
    def __init__(self, target, package, total_frames, size):
        selection = package.get("selection") or {}
        self.entry, self.exits = pass_lines(package, selection.get("access"))
        self.size, self.path = size, Path(target)
        self.session = AnnotationSession(target, total_frames, access=selection["access"],
                                         admission_end=selection.get("admission_end_frame"))
        self._lock = threading.Lock()
        self._spots = self._load_spots()
        self._drop_blank()

    def _spots_path(self):
        return Path(str(self.path) + ".vista.json")

    def _load_spots(self):
        try:
            return json.loads(self._spots_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_spots(self):
        self._spots_path().parent.mkdir(parents=True, exist_ok=True)
        publish_texts({self._spots_path(): json.dumps(self._spots)})

    def _drop_blank(self):
        """Quita vehículos creados sin una sola marca."""
        for vehicle in list(self.session.vehicles):
            if (vehicle["entry_frame"] is None and vehicle["exit_frame"] is None
                    and vehicle["end_frame"] is None and not vehicle["control_points"]
                    and not vehicle["notes"] and not vehicle["borderline"] and not vehicle["indeterminate"]):
                self._select(vehicle["key"])
                self._delete()

    def _select(self, key):
        for index, vehicle in enumerate(self.session.vehicles):
            if vehicle["key"] == key:
                self.session.selected = index
                return vehicle
        raise ValueError(f"no existe el auto {key}")

    def _delete(self):
        self.session.request_delete()
        self.session.request_delete()

    def _position(self, body):
        x, y = float(body["x"]), float(body["y"])
        if not (0 <= x < self.size[0] and 0 <= y < self.size[1]):
            raise ValueError("el clic quedó fuera del video")
        return x, y

    def state(self):
        with self._lock:
            return self._state()

    def _state(self):
        vehicles = []
        for vehicle in self.session.vehicles:
            vehicles.append({**vehicle, "spot": self._spots.get(vehicle["key"]),
                             "issues": self._issues(vehicle), "missing_points": self._missing_points(vehicle)})
        return {"vehicles": vehicles, "entry": self.entry, "exits": self.exits, "groups": GROUPS,
                "frames": self.session.total_frames, "admission_end": self.session.admission_end,
                "size": self.size}

    @staticmethod
    def _missing_points(vehicle):
        return 0 if vehicle["indeterminate"] else max(0, MIN_CONTROL_POINTS - len(vehicle["control_points"]))

    def _issues(self, vehicle):
        """Lo que falta para cerrar; sin clics suficientes no se puede comparar."""
        missing = self._missing_points(vehicle)
        return self.session.closure_issues(vehicle) + ([f"faltan {missing} clics en el auto"] if missing else [])

    def act(self, body):
        action = getattr(self, f"_do_{body.get('action')}", None)
        if action is None:
            raise ValueError("acción desconocida")
        with self._lock:
            session = self.session
            if "frame" in body:
                frame = body["frame"]
                if not isinstance(frame, int) or not 1 <= frame <= session.total_frames:
                    raise ValueError("cuadro fuera del video")
                session.go_to(frame)
            vehicle = self._select(body.get("key")) if body["action"] != "entry" else None
            action(body, vehicle)
            return {**self._state(), "key": (session.current_vehicle() or {}).get("key")}

    def _do_entry(self, body, _vehicle):
        session, spot = self.session, self._position(body)
        if _distance_to_segment(spot, self.entry["line"]) > LINE_REACH:
            raise ValueError(f"haz clic sobre el auto cuando cruza la línea {self.entry['code']}")
        for other in session.vehicles:
            place = self._spots.get(other["key"])
            if (place and abs(other["entry_frame"] - session.frame) <= DOUBLE_CLICK_FRAMES
                    and math.dist(place, spot) <= DOUBLE_CLICK_PX):
                raise ValueError(f"ese auto ya es el {other['key'][1:]}")
        vehicle = session.new_vehicle()
        self._mark_entry(vehicle)
        self._spots[vehicle["key"]] = spot
        self._save_spots()

    def _do_move_entry(self, _body, vehicle):
        session = self.session
        after = [point["frame"] for point in vehicle["control_points"]]
        after += [frame for frame in (vehicle["exit_frame"], vehicle["end_frame"]) if frame is not None]
        if after and session.frame > min(after):
            raise ValueError("la entrada no puede quedar después de los puntos o la salida")
        self._mark_entry(vehicle)

    def _mark_entry(self, vehicle):
        self.session.mark_entry()
        if (self.session.phase() == "seguimiento") != vehicle["borderline"]:
            self.session.toggle_borderline()

    def _do_point(self, body, vehicle):
        session, spot = self.session, self._position(body)
        for other in session.vehicles:
            if other is not vehicle and any(
                    abs(point["frame"] - session.frame) <= SAME_CAR_FRAMES
                    and math.dist((point["x"], point["y"]), spot) <= SAME_CAR_PX
                    for point in other["control_points"]):
                raise ValueError(f"ese parece ser el auto {other['key'][1:]}: si lo contaste dos veces, borra uno")
        restart = body.get("restart") is True and vehicle["exit_frame"] is None and vehicle["end_frame"] is None
        early = (vehicle["entry_frame"] or 0) - session.frame
        if early > 0 and (early > EARLY_CLICK or (vehicle["control_points"] and not restart)):
            raise ValueError("ese momento es anterior a la entrada del auto")
        if restart:
            vehicle["control_points"] = []
        if early > 0:
            self._do_move_entry(body, vehicle)
        self.session.set_pending_position(*spot)
        self.session.add_control_point()

    def _do_undo_point(self, _body, _vehicle):
        self.session.remove_last_control_point()

    def _closable(self, vehicle):
        if vehicle["entry_frame"] is not None and self.session.frame <= vehicle["entry_frame"]:
            raise ValueError("ese momento es anterior a la entrada del auto")
        if any(point["frame"] > self.session.frame for point in vehicle["control_points"]):
            raise ValueError("le hiciste clic al auto después de este momento: quita ese clic o avanza el video")

    def _settle(self, vehicle):
        if vehicle["indeterminate"]:
            self.session.toggle_indeterminate()

    def _do_exit(self, body, vehicle):
        self._closable(vehicle)
        names = {item["street"]: item["name"] for item in self.exits}
        if str(body.get("street")) not in names:
            raise ValueError("salida desconocida")
        vehicle["end_frame"] = None
        self.session.mark_exit(names[str(body["street"])])
        self._settle(vehicle)

    def _do_no_exit(self, _body, vehicle):
        self._closable(vehicle)
        self.session.mark_no_exit()
        self._settle(vehicle)

    def _do_unsure(self, body, vehicle):
        note = re.sub(r"\s+", " ", str(body.get("note") or "")).strip()
        if not note:
            raise ValueError("escribe por qué no estás seguro")
        self.session.set_notes(note)
        if not vehicle["indeterminate"]:
            self.session.toggle_indeterminate()

    def _do_group(self, body, vehicle):
        if body.get("group") not in GROUPS:
            raise ValueError("tipo desconocido")
        while vehicle["group"] != body["group"]:
            self.session.cycle_group()

    def _do_delete(self, _body, vehicle):
        self._delete()
        self._spots.pop(vehicle["key"], None)
        self._save_spots()

    def finish(self):
        with self._lock:
            pending = [{"key": vehicle["key"], "reasons": issues} for vehicle in self.session.vehicles
                       if (issues := self._issues(vehicle))]
            close_pass(self.path, pending)
            return pending
