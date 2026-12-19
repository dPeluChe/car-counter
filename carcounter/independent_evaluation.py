"""Lectura y validación de la referencia humana y evidencia de control.

La referencia manda: una clave humana es un vehículo real y las claves del
sistema solo se comparan contra ella. Nada aquí marca ``reviewed``; eso lo
decide el revisor al reconciliar las dos pasadas. La evaluación por variante
y la asignación uno a uno viven en ``evaluation_matching``.
"""

from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path

REFERENCE_FIELDS = [
    "clave", "grupo_eps", "clase_visible", "acceso", "carril", "cuadro_entrada",
    "puntos_control", "destino", "cuadro_salida", "cuadro_fin",
    "entrada_limitrofe", "indeterminado", "notas",
]

CONTROL_SEPARATOR = ";"
KNOWN_GROUPS = {"ligeros", "pesados", "dos_ruedas"}
MIN_CONTROL_POINTS = 2


def read_reference(path, *, frame_size=None):
    """Lee la referencia humana y valida el formato antes de cualquier comparación.

    Una referencia incompleta se rechaza con fila y motivo: el evaluador no
    puede distinguir después entre un dato ausente y uno inválido. Los casos
    limítrofes e indeterminados sí pueden llevar campos vacíos porque se
    reportan aparte.
    """
    rows = []
    with Path(path).open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        missing = [field for field in ("clave", "cuadro_entrada") if field not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"La referencia no tiene las columnas obligatorias: {', '.join(missing)}")
        for line, row in enumerate(reader, start=2):
            rows.append(_parse_row(row, line, frame_size))
    keys = [row["key"] for row in rows]
    if len(keys) != len(set(keys)):
        raise ValueError("La referencia repite claves humanas")
    return rows


def _parse_row(row, line, frame_size):
    key = (row.get("clave") or "").strip()
    if not key:
        raise ValueError(f"Fila {line}: clave humana vacía")
    borderline = (row.get("entrada_limitrofe") or "").strip().lower() == "si"
    indeterminate = (row.get("indeterminado") or "").strip().lower() == "si"
    entry = _optional_int(row.get("cuadro_entrada"), "cuadro_entrada", line, key)
    exit_frame = _optional_int(row.get("cuadro_salida"), "cuadro_salida", line, key)
    end_frame = _optional_int(row.get("cuadro_fin"), "cuadro_fin", line, key)
    if entry is None and not borderline:
        raise ValueError(f"Fila {line} ({key}): cuadro_entrada vacío sin marcar limítrofe")
    group = (row.get("grupo_eps") or "").strip()
    if group and group not in KNOWN_GROUPS:
        raise ValueError(f"Fila {line} ({key}): grupo_eps '{group}' desconocido")
    access = (row.get("acceso") or "").strip()
    if not access and not (borderline or indeterminate):
        raise ValueError(f"Fila {line} ({key}): acceso vacío en un caso del denominador principal")
    destination = (row.get("destino") or "").strip()
    if exit_frame is not None and not destination:
        raise ValueError(f"Fila {line} ({key}): cuadro_salida sin destino")
    if entry is not None and exit_frame is not None and exit_frame < entry:
        raise ValueError(f"Fila {line} ({key}): cuadro_salida anterior a la entrada")
    if entry is not None and end_frame is not None and end_frame < entry:
        raise ValueError(f"Fila {line} ({key}): cuadro_fin anterior a la entrada")
    if exit_frame is not None and end_frame is not None and end_frame < exit_frame:
        raise ValueError(f"Fila {line} ({key}): cuadro_fin anterior a la salida")
    points = _parse_control_points(row.get("puntos_control"), line, key)
    for point in points:
        if point["x"] < 0 or point["y"] < 0:
            raise ValueError(f"Fila {line} ({key}): punto de control con coordenadas negativas")
        if frame_size is not None:
            width, height = frame_size
            if point["x"] >= width or point["y"] >= height:
                raise ValueError(f"Fila {line} ({key}): punto de control fuera de la imagen")
    if entry is not None and end_frame is not None:
        outside = [p for p in points if not entry - 90 <= p["frame"] <= end_frame]
        if outside:
            raise ValueError(
                f"Fila {line} ({key}): {len(outside)} punto(s) de control fuera del tramo del vehículo")
    return {
        "key": key,
        "group": group,
        "visible_class": (row.get("clase_visible") or "").strip(),
        "access": access,
        "lane": (row.get("carril") or "").strip(),
        "entry_frame": entry,
        "control_points": points,
        "destination": destination,
        "exit_frame": exit_frame,
        "end_frame": end_frame,
        "borderline": borderline,
        "indeterminate": indeterminate,
        "notes": (row.get("notas") or "").strip(),
    }


def _optional_int(value, field="", line=0, key=""):
    if value in (None, ""):
        return None
    try:
        return int(value)
    except ValueError:
        raise ValueError(f"Fila {line} ({key}): {field} '{value}' no es un cuadro entero") from None


def _parse_control_points(raw, line, key):
    points = []
    for chunk in (raw or "").split(CONTROL_SEPARATOR):
        chunk = chunk.strip()
        if not chunk:
            continue
        parts = chunk.split(":")
        if len(parts) != 3:
            raise ValueError(f"Fila {line} ({key}): punto de control '{chunk}' debe ser cuadro:x:y")
        try:
            frame, x, y = (float(part) for part in parts)
        except ValueError:
            raise ValueError(f"Fila {line} ({key}): punto de control '{chunk}' no es numérico") from None
        points.append({"frame": int(frame), "x": x, "y": y})
    points.sort(key=lambda point: point["frame"])
    frames = [point["frame"] for point in points]
    if len(frames) != len(set(frames)):
        raise ValueError(f"Fila {line} ({key}): puntos de control con cuadros repetidos")
    return points


def positions_index(rows, kinds=("original", "association_accepted")):
    """track_id -> frame -> (x, y) con un punto por cuadro.

    Se indexa por track y no por número de recorrido para no perder las
    observaciones anteriores a la admisión, que no llevan número. Los
    recorridos se enlazan por su propio ``track_id``. Un segundo registro del
    mismo cuadro nunca sobrescribe al primero.
    """
    index = defaultdict(dict)
    for row in rows:
        if row.get("kind", "original") not in kinds:
            continue
        track = row.get("track_id")
        if track in (None, ""):
            continue
        key = int(track)
        frame = int(row["frame"])
        if frame not in index[key]:
            index[key][frame] = (float(row["x"]), float(row["y"]))
    return index


def control_evidence(points, positions, *, position_tolerance=6.0, min_points=MIN_CONTROL_POINTS):
    """Evalúa los puntos de control anotados contra las posiciones del track.

    Devuelve el estado de evidencia: ``sin_controles`` si el humano no anotó,
    ``cobertura_insuficiente`` si el sistema no tiene observaciones en
    suficientes cuadros, ``verificado`` si la mediana queda dentro de
    tolerancia con suficientes muestras y ``fallido`` si hay suficientes
    muestras y la trayectoria no pasa por los puntos. La cobertura
    insuficiente no absuelve ni condena: reporta lo que falta.
    """
    if not points:
        return {"state": "sin_controles", "covered": 0, "samples": 0}
    errors = []
    missing = 0
    for point in points:
        position = positions.get(point["frame"])
        if position is None:
            missing += 1
            continue
        errors.append(((position[0] - point["x"]) ** 2 + (position[1] - point["y"]) ** 2) ** 0.5)
    result = {
        "covered": len(errors), "missing": missing, "samples": len(points),
        "errors": [round(error, 2) for error in errors],
    }
    if len(errors) < min_points:
        result["state"] = "cobertura_insuficiente"
        return result
    ordered = sorted(errors)
    median = (ordered[len(ordered) // 2] if len(ordered) % 2
              else (ordered[len(ordered) // 2 - 1] + ordered[len(ordered) // 2]) / 2)
    result["median_px"] = round(median, 2)
    result["state"] = "verificado" if median <= position_tolerance else "fallido"
    return result


def match_entries(reference_rows, journeys, *, entry_before=60, entry_after=10):
    """Candidatos de emparejamiento por ventana de admisión.

    La admisión del sistema ocurre cuando el vehículo entra a la zona; el
    ``cuadro_entrada`` humano marca el cruce físico de la bocacalle, que es
    posterior (mediana 12, máximo 57 cuadros en el primer minuto), de modo que
    la ventana es asimétrica. Los recorridos presentes desde el inicio no son
    candidatos: su admisión es artificial y se reportan como limítrofes. Esta
    lista es la coincidencia potencial; la evidencia la aportan los controles
    y la asignación uno a uno de ``evaluation_matching``.
    """
    candidates_by_key = {}
    for row in reference_rows:
        if row["entry_frame"] is None or row["borderline"] or row["indeterminate"]:
            candidates_by_key[row["key"]] = []
            continue
        matches = []
        for journey in journeys:
            if journey.get("present_at_start"):
                continue
            admission = _optional_int(journey.get("admission_frame"))
            if admission is None:
                continue
            delta = admission - row["entry_frame"]
            if -entry_before <= delta <= entry_after:
                matches.append({
                    "journey_number": int(journey["journey_number"]),
                    "track_id": int(journey.get("track_id") or 0),
                    "admission_frame": admission,
                    "frame_delta": delta,
                    "journey": journey,
                })
        matches.sort(key=lambda item: (abs(item["frame_delta"]), item["journey_number"]))
        candidates_by_key[row["key"]] = matches
    return candidates_by_key
