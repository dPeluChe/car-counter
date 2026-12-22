"""Compara una pasada humana con los recorridos del sistema, auto por auto.

No modifica la pasada ni el paquete: las correcciones y los veredictos van a un archivo aparte.
"""
import json
import threading
from datetime import datetime, timezone
from pathlib import Path

from carcounter.annotation_store import GROUPS, load_annotations
from carcounter.count_pass import pass_lines
from carcounter.evaluation_variant import evaluate_variant
from carcounter.output_guard import publish_texts

# La misma que proponen los paquetes nuevos en criterios-congelados.json
ENTRY_TOLERANCE = 15
VERDICTS = ("humano", "sistema", "duda")
AGREE, OTHER_EXIT, LOST, MISSED, EXTRA, UNSURE, APART = (
    "coincide", "otra_salida", "rastro_perdido", "no_contado", "de_mas", "dudoso", "aparte")
ORDER = {code: place for place, code in enumerate((OTHER_EXIT, MISSED, EXTRA, LOST, UNSURE, AGREE, APART))}


def counted_at_line(journeys):
    """Visible en el cuadro 1 no es limítrofe si cruzó la línea después: ambos lados lo cuentan."""
    return [{**row, "present_at_start": False} if row.get("present_at_start") and row["admission_frame"] > 1
            else row for row in journeys]


def _human(row):
    return {"entry": row["entry_frame"], "exit": row["exit_frame"], "destination": row["destination"],
            "points": [[p["frame"], p["x"], p["y"]] for p in row["control_points"]]}


def _system(journey, path):
    return {"entry": journey["admission_frame"],
            "exit": journey["exit_frame"], "destination": journey["exit_destination"] or "",
            "end": journey["analysis_end_frame"], "path": path}


def _apart(row, group):
    """Por qué un auto de la pasada queda fuera, o None si entra a la comparación."""
    if group and row["group"] != group:
        return "otro_tipo"
    return "limitrofe" if row["borderline"] else None


def _result(row, record, journey, group):
    if _apart(row, group):
        return APART
    if row["indeterminate"] or record.get("pairing_ambiguous") or record["status"] == "vehiculo_distinto":
        return UNSURE
    if journey is None:
        return MISSED
    if not journey["exit_destination"]:
        return AGREE if not row["destination"] and journey["end_reason"] == "video_end" else LOST
    return AGREE if journey["exit_destination"] == row["destination"] else OTHER_EXIT


def compare(rows, package, observations):
    """(casos, totales) del tipo que cuenta el paquete, o de todos si su grupo es "all"."""
    group = None if package["selection"]["group"] == "all" else package["selection"]["group"]
    journeys = counted_at_line(package["journeys"])
    outcome = evaluate_variant(rows, journeys, observations, entry_before=ENTRY_TOLERANCE,
                               entry_after=ENTRY_TOLERANCE, group=group)
    records = {record["key"]: record for record in outcome["vehicles"]}
    by_number = {int(journey["journey_number"]): journey for journey in journeys}
    paths = {int(journey["track_id"]): [] for journey in journeys}
    for item in observations:
        if (track := int(item["track_id"])) in paths:
            paths[track].append([int(item["frame"]), round(float(item["x"]), 1), round(float(item["y"]), 1)])

    def system(journey):
        return journey and _system(journey, [point for point in paths[int(journey["track_id"])]
                                             if point[0] <= journey["analysis_end_frame"]])

    cases, paired = [], set()
    for row in rows:
        number = records[row["key"]].get("journey_number") if group in (None, row["group"]) else None
        journey = by_number.get(number)
        paired.add(number)
        cases.append({"id": row["key"], "group": row["group"], "human": _human(row), "system": system(journey),
                      "system_group": journey and journey["group"], "reason": _apart(row, group),
                      "result": _result(row, records[row["key"]], journey, group)})
    for number, journey in by_number.items():
        if number not in paired:
            cases.append({"id": f"S{number}", "group": journey["group"], "human": None, "system": system(journey),
                          "system_group": journey["group"],
                          "reason": "al_inicio" if journey.get("present_at_start") else None,
                          "result": APART if journey.get("present_at_start") else EXTRA})
    cases.sort(key=lambda case: (ORDER[case["result"]], (case["human"] or case["system"])["entry"] or 0))
    main = [case for case in cases if case["result"] != APART]
    totals = {code: sum(case["result"] == code for case in cases) for code in ORDER}
    totals.update(human=sum(case["human"] is not None for case in main),
                  system=sum(case["system"] is not None for case in main), group=group)
    return cases, totals


class Comparison:
    def __init__(self, pass_path, package, observations, notes_path=None):
        self.rows, self.package = load_annotations(pass_path), package
        tracks = {int(journey["track_id"]) for journey in package["journeys"]}
        self.observations = [row for row in observations if int(row["track_id"]) in tracks]
        self.entry, self.exits = pass_lines(package, package["selection"]["access"])
        self.path = Path(notes_path or Path(pass_path).with_suffix(".comparacion.json"))
        self.notes = json.loads(self.path.read_text(encoding="utf-8")) if self.path.is_file() else {}
        self._lock, self._last = threading.Lock(), (None, None)

    def state(self):
        rows = [{**row, "group": self.notes.get(row["key"], {}).get("group", row["group"])} for row in self.rows]
        groups = [row["group"] for row in rows]
        if self._last[0] != groups:
            self._last = groups, compare(rows, self.package, self.observations)
        cases, totals = self._last[1]
        cases = [{**case, "note": self.notes.get(case["id"], {})} for case in cases]
        return {"entry": self.entry, "exits": self.exits, "cases": cases, "totals": totals,
                "frames": (self.package.get("run") or {}).get("processed_frames")}

    def note(self, body):
        """Guarda un veredicto o una corrección de tipo; la pasada original no cambia."""
        key, original = body.get("id"), {row["key"]: row["group"] for row in self.rows}
        known = set(original) | {f"S{journey['journey_number']}" for journey in self.package["journeys"]}
        if key not in known:
            raise ValueError("ese caso no existe")
        with self._lock:
            entry = dict(self.notes.get(key, {}))
            if "verdict" in body:
                if body["verdict"] not in (*VERDICTS, None):
                    raise ValueError("veredicto desconocido")
                entry["verdict"] = body["verdict"]
            if "group" in body:
                if key not in original or body["group"] not in GROUPS:
                    raise ValueError("tipo de vehículo desconocido")
                entry["group"], entry["original_group"] = body["group"], original[key]
            entry["at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            self.notes = {**self.notes, key: entry}
            publish_texts({self.path: json.dumps(self.notes, ensure_ascii=False, indent=2)})
        return self.state()
