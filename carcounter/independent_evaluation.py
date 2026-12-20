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


def read_reference(path, *, frame_size=None, total_frames=None, admission_end=None,
                   allow_empty=False):
    """Lee la referencia humana y valida el formato antes de cualquier comparación.

    Una referencia incompleta se rechaza con fila y motivo: el evaluador no
    puede distinguir después entre un dato ausente y uno inválido. Toda fila
    debe cerrarse en una de tres formas: salida con destino, sin salida
    observada con fin de visibilidad, o indeterminado con motivo en notas.
    Las reglas de borde se aplican al importar: una entrada posterior al
    cierre de admisión queda limítrofe aunque el anotador no la marcara, y
    los cuadros fuera del tramo son error.
    """
    rows = []
    with Path(path).open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        missing = [field for field in ("clave", "cuadro_entrada") if field not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"La referencia no tiene las columnas obligatorias: {', '.join(missing)}")
        for line, row in enumerate(reader, start=2):
            rows.append(parse_reference_row(row, line, frame_size,
                                            total_frames=total_frames, admission_end=admission_end))
    if not rows and not allow_empty:
        raise ValueError("La referencia no tiene ninguna fila de datos: una plantilla "
                         "vacía no es una medición y no puede evaluarse; si el tramo "
                         "está vacío de verdad, la evaluación debe confirmarlo explícitamente")
    keys = [row["key"] for row in rows]
    if len(keys) != len(set(keys)):
        raise ValueError("La referencia repite claves humanas")
    return rows


def parse_reference_row(row, line, frame_size, *, total_frames=None, admission_end=None):
    key = (row.get("clave") or "").strip()
    if not key:
        raise ValueError(f"Fila {line}: clave humana vacía")
    borderline = (row.get("entrada_limitrofe") or "").strip().lower() == "si"
    indeterminate = (row.get("indeterminado") or "").strip().lower() == "si"
    entry = _optional_int(row.get("cuadro_entrada"), "cuadro_entrada", line, key)
    exit_frame = _optional_int(row.get("cuadro_salida"), "cuadro_salida", line, key)
    end_frame = _optional_int(row.get("cuadro_fin"), "cuadro_fin", line, key)
    if entry is None and not borderline and not indeterminate:
        raise ValueError(f"Fila {line} ({key}): cuadro_entrada vacío sin marcar limítrofe; "
                         "si la entrada no se distingue, el caso es indeterminado con motivo")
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
    if exit_frame is not None:
        # un control dentro del anillo no puede ser posterior al cruce de
        # salida: el vehículo ya no está en el anillo (cuarto review, P0.6)
        late = [p for p in points if p["frame"] > exit_frame]
        if late:
            raise ValueError(
                f"Fila {line} ({key}): {len(late)} punto(s) de control después de la salida "
                f"({exit_frame}); dentro del anillo los controles van entre la entrada y la salida")
    if entry is not None:
        # un control anterior a la entrada no demuestra continuidad en el
        # anillo: la continuidad se acredita dentro, no en la aproximación
        # por la calle (quinto review, bloqueo 3)
        early = [p for p in points if p["frame"] < entry]
        if early:
            raise ValueError(
                f"Fila {line} ({key}): {len(early)} punto(s) de control antes de la entrada "
                f"({entry}); los controles que acreditan el recorrido van dentro del anillo")
    if total_frames is not None:
        frames = {"cuadro_entrada": entry, "cuadro_salida": exit_frame, "cuadro_fin": end_frame}
        for name, value in frames.items():
            if value is not None and not 1 <= value <= total_frames:
                raise ValueError(
                    f"Fila {line} ({key}): {name} {value} fuera del tramo del clip (1-{total_frames})")
        for point in points:
            if not 1 <= point["frame"] <= total_frames:
                raise ValueError(
                    f"Fila {line} ({key}): control en cuadro {point['frame']} fuera del clip (1-{total_frames})")
    auto_borderline = False
    if (admission_end is not None and entry is not None and not indeterminate
            and entry > admission_end and not borderline):
        borderline = True
        auto_borderline = True
    if indeterminate and not (row.get("notas") or "").strip():
        raise ValueError(f"Fila {line} ({key}): indeterminado sin motivo en notas")
    if not indeterminate:
        has_exit = exit_frame is not None and bool(destination)
        has_observed_end = end_frame is not None
        if not has_exit and not has_observed_end:
            raise ValueError(
                f"Fila {line} ({key}): borrador sin cierre — falta salida con destino, "
                "fin de visibilidad (sin salida observada) o marca de indeterminado con motivo")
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
        "auto_borderline": auto_borderline,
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


def trajectory_index(rows, kinds=("original", "association_accepted")):
    """Índice de trayectorias evaluables: recorrido y pre-admisión por separado.

    Las filas numeradas se indexan por número de recorrido, no por ID del
    tracker: una identidad recuperada cambia de ID pero conserva el número, y
    sus filas aceptadas pertenecen a la trayectoria del recorrido dentro de
    su intervalo autorizado. En el mismo cuadro gana la fila original sobre
    la aceptada. Las filas sin número son la pre-admisión y se indexan por
    el ID inicial, porque todavía no pertenecen a ningún recorrido.
    """
    by_number = defaultdict(dict)
    unnumbered_by_track = defaultdict(dict)
    for row in rows:
        if row.get("kind", "original") not in kinds:
            continue
        frame = int(row["frame"])
        position = (float(row["x"]), float(row["y"]))
        number = row.get("journey_number")
        if number not in (None, ""):
            key = int(number)
            existing = by_number[key].get(frame)
            if existing is None or (row.get("kind", "original") == "original"
                                    and existing[1] != "original"):
                by_number[key][frame] = (position, row.get("kind", "original"))
        else:
            track = row.get("track_id")
            if track not in (None, ""):
                unnumbered_by_track[int(track)].setdefault(frame, position)
    return {"by_number": by_number, "unnumbered_by_track": unnumbered_by_track}


def journey_positions_detailed(journey, index):
    """cuadro -> ((x, y), segmento) dentro del intervalo válido del recorrido.

    El intervalo válido es el del vehículo en el anillo: las filas sin número
    cuentan en la preadmisión justificada o dentro de la vida activa del
    recorrido — nunca después de terminado, donde el ID puede estar reusado
    (cuarto review, P0.6); en las corridas reales las filas activas van
    numeradas, así que la ventana no admite nada extra. El segmento derivado
    se acota a la salida: sus filas posteriores al cruce no forman parte del
    recorrido.
    El segmento distingue preadmisión, original y aceptado: la procedencia de
    cada posición decide qué evidencia puede acreditar.
    """
    positions = {}
    track = journey.get("track_id")
    admission = journey.get("admission_frame")
    exit_frame = journey.get("exit_frame")
    if track not in (None, ""):
        for frame, position in index["unnumbered_by_track"].get(int(track), {}).items():
            # preadmisión justificada, o la ventana de vida del recorrido: una
            # fila sin número después de la salida pertenece a un ID reusado,
            # nunca a este vehículo; en las corridas reales las filas activas
            # van numeradas y esta ventana no admite nada extra
            before_admission = admission in (None, "") or frame < int(admission)
            within_lifetime = exit_frame not in (None, "") and frame <= int(exit_frame)
            if not before_admission and not within_lifetime:
                continue
            positions[frame] = (position, "preadmission")
    for frame, item in index["by_number"].get(int(journey["journey_number"]), {}).items():
        # solo el segmento derivado se acota a la salida: sus filas continúan
        # numeradas más allá del cruce y no forman parte del recorrido; las
        # filas originales se conservan porque una salida prematura del
        # sistema no debe impedir verificar el vehículo en el anillo
        if item[1] != "original" and exit_frame not in (None, "") and frame > int(exit_frame):
            continue
        positions[frame] = (item[0], item[1])
    return positions


def journey_positions(journey, index):
    """cuadro -> (x, y) de la trayectoria autorizada del recorrido.

    Filas numeradas del recorrido (originales y aceptadas) más la pre-admisión
    de su propio ID inicial, dentro del intervalo válido. La historia
    independiente del candidato antes del enlace nunca entra: no lleva el
    número del recorrido.
    """
    return {frame: item[0] for frame, item in journey_positions_detailed(journey, index).items()}


def journey_segments(journey, index):
    """cuadro -> segmento de la posición dentro del intervalo válido."""
    return {frame: item[1] for frame, item in journey_positions_detailed(journey, index).items()}


def ring_control_points(row):
    """Puntos de control dentro del intervalo que acredita el recorrido.

    La ventana de búsqueda de candidatos admite margen alrededor de la
    entrada, pero la continuidad en el anillo solo se acredita con puntos
    entre la entrada y la salida o el fin de visibilidad: un punto en la
    aproximación por la calle no dice nada del seguimiento dentro de la
    glorieta (quinto review, bloqueo 3).
    """
    entry = row.get("entry_frame")
    end = row.get("exit_frame") or row.get("end_frame")
    points = row.get("control_points") or []
    if entry is None:
        return list(points)
    valid = [point for point in points if point["frame"] >= entry]
    if end is not None:
        valid = [point for point in valid if point["frame"] <= end]
    return valid


def control_evidence(points, positions, *, position_tolerance=6.0, min_points=MIN_CONTROL_POINTS,
                     segments=None):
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
    covered_frames = []
    detail = []
    missing = 0
    for point in points:
        position = positions.get(point["frame"])
        if position is None:
            missing += 1
            detail.append({"frame": point["frame"], "covered": False})
            continue
        error = ((position[0] - point["x"]) ** 2 + (position[1] - point["y"]) ** 2) ** 0.5
        covered_frames.append(point["frame"])
        errors.append(error)
        entry = {"frame": point["frame"], "covered": True,
                 "error_px": round(error, 2), "within": error <= position_tolerance}
        if segments is not None:
            entry["segment"] = segments.get(point["frame"])
        detail.append(entry)
    result = {
        "covered": len(errors), "missing": missing, "samples": len(points),
        "errors": [round(error, 2) for error in errors],
        "covered_frames": sorted(covered_frames),
        "points": detail,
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
