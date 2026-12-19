"""Evaluación del minuto reservado contra la referencia humana reconciliada.

La referencia manda: una clave humana es un vehículo real y las claves del
sistema solo se comparan contra ella. Nada aquí marca ``reviewed``; eso lo
decide el revisor al reconciliar las dos pasadas.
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


def read_reference(path):
    """Lee la referencia humana y valida el formato antes de cualquier comparación."""
    rows = []
    with Path(path).open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        missing = [field for field in ("clave", "cuadro_entrada") if field not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"La referencia no tiene las columnas obligatorias: {', '.join(missing)}")
        for line, row in enumerate(reader, start=2):
            key = (row.get("clave") or "").strip()
            if not key:
                raise ValueError(f"Fila {line}: clave humana vacía")
            entry = _optional_int(row.get("cuadro_entrada"))
            if entry is None and (row.get("entrada_limitrofe") or "").strip().lower() != "si":
                raise ValueError(f"Fila {line} ({key}): cuadro_entrada vacío sin marcar limítrofe")
            rows.append({
                "key": key,
                "group": (row.get("grupo_eps") or "").strip(),
                "visible_class": (row.get("clase_visible") or "").strip(),
                "access": (row.get("acceso") or "").strip(),
                "lane": (row.get("carril") or "").strip(),
                "entry_frame": entry,
                "control_points": _parse_control_points(row.get("puntos_control"), line, key),
                "destination": (row.get("destino") or "").strip(),
                "exit_frame": _optional_int(row.get("cuadro_salida")),
                "end_frame": _optional_int(row.get("cuadro_fin")),
                "borderline": (row.get("entrada_limitrofe") or "").strip().lower() == "si",
                "indeterminate": (row.get("indeterminado") or "").strip().lower() == "si",
                "notes": (row.get("notas") or "").strip(),
            })
    keys = [row["key"] for row in rows]
    if len(keys) != len(set(keys)):
        raise ValueError("La referencia repite claves humanas")
    return rows


def _optional_int(value):
    if value in (None, ""):
        return None
    return int(value)


def _parse_control_points(raw, line, key):
    points = []
    for chunk in (raw or "").split(CONTROL_SEPARATOR):
        chunk = chunk.strip()
        if not chunk:
            continue
        parts = chunk.split(":")
        if len(parts) != 3:
            raise ValueError(f"Fila {line} ({key}): punto de control '{chunk}' debe ser cuadro:x:y")
        frame, x, y = (float(part) for part in parts)
        points.append({"frame": int(frame), "x": x, "y": y})
    return sorted(points, key=lambda point: point["frame"])


def match_entries(reference_rows, journeys, *, entry_before=60, entry_after=10):
    """Empareja cada vehículo humano con los recorridos por cuadro de admisión.

    La admisión del sistema ocurre cuando el vehículo entra a la zona; el
    ``cuadro_entrada`` humano marca el cruce físico de la bocacalle, que es
    posterior. En el primer minuto la admisión precedió al cruce entre 6 y 57
    cuadros (mediana 12), de modo que la ventana es asimétrica: la admisión
    puede caer hasta ``entry_before`` cuadros antes del cruce humano y hasta
    ``entry_after`` después. ``frame_delta`` conserva el signo para medir el
    desfase real en lugar de esconderlo.
    """
    candidates_by_key = {}
    for row in reference_rows:
        if row["entry_frame"] is None or row["borderline"]:
            candidates_by_key[row["key"]] = []
            continue
        matches = []
        for journey in journeys:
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


def verify_control_points(rows, positions_by_journey, *, position_tolerance=6.0):
    """Mediana de error en los puntos de control; None si no hay cobertura."""
    errors = []
    for point in rows:
        positions = positions_by_journey.get(point["frame"])
        if positions is None:
            continue
        errors.append(((positions[0] - point["x"]) ** 2 + (positions[1] - point["y"]) ** 2) ** 0.5)
    if not errors:
        return None
    errors.sort()
    median = errors[len(errors) // 2] if len(errors) % 2 else (errors[len(errors) // 2 - 1] + errors[len(errors) // 2]) / 2
    return {"median_px": round(median, 2), "samples": len(errors),
            "within": bool(median <= position_tolerance)}


def positions_index(rows, kinds=("original", "association_accepted")):
    """journey_number -> frame -> (x, y) con un punto por cuadro."""
    index = defaultdict(dict)
    for row in rows:
        if row.get("kind", "original") not in kinds:
            continue
        number = row.get("journey_number")
        if number in (None, ""):
            continue
        key = int(number)
        frame = int(row["frame"])
        if frame not in index[key]:
            index[key][frame] = (float(row["x"]), float(row["y"]))
    return index


def _int_or_none(value):
    if value in (None, ""):
        return None
    return int(value)


def evaluate_variant(reference_rows, journeys, observation_rows, *, entry_before=60,
                     entry_after=10, exit_tolerance=15, position_tolerance=6.0, group="ligeros"):
    """Compara una variante del sistema contra la referencia humana.

    Devuelve por vehículo el emparejamiento, la comparación de destino y los
    errores de identidad detectables con la cobertura anotada. Lo que la
    referencia no cubre se reporta como no evaluable, nunca como acierto.
    """
    positions = positions_index(observation_rows)
    entry_matches = match_entries(reference_rows, journeys, entry_before=entry_before, entry_after=entry_after)
    journey_to_keys = defaultdict(list)
    vehicles = []
    for row in reference_rows:
        matches = entry_matches[row["key"]]
        record = {
            "key": row["key"], "group": row["group"], "borderline": row["borderline"],
            "indeterminate": row["indeterminate"],
            "entry_frame": row["entry_frame"], "destination": row["destination"],
            "exit_frame": row["exit_frame"],
            "control_samples": len(row["control_points"]),
        }
        if row["borderline"] or row["indeterminate"]:
            record["status"] = "aparte"
            vehicles.append(record)
            continue
        if not matches:
            record["status"] = "omitido"
            vehicles.append(record)
            continue
        chosen = matches[0]
        control = None
        if row["control_points"] and len(matches) > 1:
            scored = []
            for item in matches:
                check = verify_control_points(
                    row["control_points"], positions.get(int(item["journey_number"]), {}),
                    position_tolerance=position_tolerance)
                scored.append((check, item))
            fitting = [(check, item) for check, item in scored if check and check["within"]]
            if fitting:
                fitting.sort(key=lambda pair: (pair[0]["median_px"], pair[1]["frame_delta"],
                                               pair[1]["journey_number"]))
                control, chosen = fitting[0]
        if control is None and row["control_points"]:
            control = verify_control_points(
                row["control_points"], positions.get(int(chosen["journey_number"]), {}),
                position_tolerance=position_tolerance)
        ambiguous = len(matches) > 1 and abs(matches[1]["frame_delta"]) == abs(matches[0]["frame_delta"]) \
            and chosen is matches[0]
        extra = [item for item in matches if item["journey_number"] != chosen["journey_number"]]
        journey = chosen["journey"]
        record.update({
            "journey_number": int(chosen["journey_number"]),
            "frame_delta": chosen["frame_delta"],
            "ambiguous_entry": ambiguous,
            "control_check": control,
        })
        journey_to_keys[int(chosen["journey_number"])].append(row["key"])
        for item in extra:
            journey_to_keys[int(item["journey_number"])].append(row["key"])
            record.setdefault("extra_system_matches", []).append({
                "journey_number": int(item["journey_number"]),
                "frame_delta": item["frame_delta"],
            })
        if control is not None and not control["within"]:
            record["status"] = "vehiculo_distinto"
        elif ambiguous:
            record["status"] = "entrada_ambigua"
        else:
            record["status"] = "emparejado"
            system_destination = (journey.get("exit_destination") or "").strip()
            system_exit = _int_or_none(journey.get("exit_frame"))
            record["system_destination"] = system_destination
            record["system_exit_frame"] = system_exit
            if row["destination"]:
                if not system_destination:
                    record["destination_check"] = "salida_ausente"
                elif system_destination != row["destination"]:
                    record["destination_check"] = "destino_incorrecto"
                else:
                    delta = None
                    if row["exit_frame"] is not None and system_exit is not None:
                        delta = system_exit - row["exit_frame"]
                    record["exit_frame_delta"] = delta
                    within = delta is not None and abs(delta) <= exit_tolerance
                    record["destination_check"] = "correcto" if within or delta is None else "correcto_desfasado"
            else:
                record["destination_check"] = "sin_salida_humana" if not system_destination else "salida_espuria"
        vehicles.append(record)

    duplicates = []
    unions = []
    for number, keys in sorted(journey_to_keys.items()):
        if len(keys) > 1:
            unions.append({"journey_number": number, "keys": keys})
    for record in vehicles:
        extras = record.get("extra_system_matches") or []
        if record.get("journey_number") is not None and extras:
            duplicates.append({
                "key": record["key"],
                "journey_numbers": sorted({record["journey_number"]}
                                          | {item["journey_number"] for item in extras}),
            })

    system_only = []
    system_borderline = []
    matched_numbers = {record.get("journey_number") for record in vehicles if record.get("journey_number") is not None}
    for record in vehicles:
        for item in record.get("extra_system_matches") or []:
            matched_numbers.add(item["journey_number"])
    for journey in journeys:
        number = int(journey["journey_number"])
        if number in matched_numbers:
            continue
        if journey.get("present_at_start"):
            system_borderline.append(number)
        else:
            system_only.append(number)

    human_routes = defaultdict(int)
    system_routes = defaultdict(int)
    for row in reference_rows:
        if row["borderline"] or row["indeterminate"] or row["group"] not in ("", group):
            continue
        route = f"{row['access'] or '?'} -> {row['destination'] or 'sin salida'}"
        human_routes[route] += 1
    for record in vehicles:
        if record.get("status") != "emparejado" or record["group"] not in ("", group):
            continue
        access = next((row["access"] for row in reference_rows if row["key"] == record["key"]), "?")
        destination = record.get("system_destination") or "sin salida"
        system_routes[f"{access or '?'} -> {destination}"] += 1

    main = [record for record in vehicles if record["status"] != "aparte"]
    main_group = [record for record in main if record["group"] in ("", group)]
    counts = defaultdict(int)
    for record in main_group:
        counts[record["status"]] += 1
        if record.get("destination_check"):
            counts[f"destino_{record['destination_check']}"] += 1
    return {
        "vehicles": vehicles,
        "duplicates": duplicates,
        "unions": unions,
        "system_only_journeys": sorted(system_only),
        "system_borderline_journeys": sorted(system_borderline),
        "counts": dict(counts),
        "routes": {
            "human": dict(sorted(human_routes.items())),
            "system": dict(sorted(system_routes.items())),
        },
        "entry_lag_frames": sorted(
            record["frame_delta"] for record in main_group if record.get("frame_delta") is not None),
        "coverage": {
            "human_vehicles": len(reference_rows),
            "in_main_evaluation": len(main_group),
            "aparte": sum(record["status"] == "aparte" for record in vehicles),
            "without_control_points": sum(
                1 for record in main_group if not record["control_samples"]),
        },
    }


def evaluate_recovery_links(report, base_evaluation, recovery_evaluation):
    """Veredicto de cada enlace aceptado segun la referencia humana.

    Para el vehículo humano emparejado al recorrido se compara la salida en la
    variante base y en la recuperada: si la base no tenía salida y la
    recuperada acierta el destino humano, el enlace es consistente con la
    referencia; si la recuperada produce destino incorrecto o una salida
    espuria, queda refutado. Sin vehículo emparejado no hay veredicto y eso se
    reporta, no se cuenta como acierto.
    """
    def record_by_journey(evaluation):
        return {record.get("journey_number"): record for record in evaluation["vehicles"]
                if record.get("journey_number") is not None}

    base_records = record_by_journey(base_evaluation)
    recovery_records = record_by_journey(recovery_evaluation)
    evaluations = {}
    for association in (report or {}).get("associations", []):
        applied = association.get("applied")
        if applied is None:
            applied = association.get("decision") == "accepted"
        if not applied:
            continue
        number = int(association["journey_number"])
        base = base_records.get(number)
        recovered = recovery_records.get(number)
        entry = {
            "candidate_track": association.get("candidate_track"),
            "verdict": "sin_cobertura_humana",
        }
        if recovered is not None:
            key = recovered["key"]
            base_check = (base or {}).get("destination_check")
            recovered_check = recovered.get("destination_check")
            entry.update({
                "human_key": key,
                "base_destination_check": base_check,
                "recovery_destination_check": recovered_check,
            })
            if recovered_check in ("correcto", "correcto_desfasado") and base_check in (None, "salida_ausente"):
                entry["verdict"] = "consistente"
            elif recovered_check in ("destino_incorrecto", "salida_espuria"):
                entry["verdict"] = "refutado"
            elif recovered.get("status") in ("vehiculo_distinto", "omitido"):
                entry["verdict"] = "refutado"
            else:
                entry["verdict"] = "sin_veredicto"
        evaluations[number] = entry
    return evaluations
