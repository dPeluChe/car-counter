"""Cruce de autos de referencia con recorridos auditados por identidad de entrada."""

from __future__ import annotations

import csv
from pathlib import Path

from carcounter.journey_compare import match_entries


def _read_csv(path):
    with Path(path).open(newline="", encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def _int(value):
    return int(float(value)) if value not in (None, "") else None


def _find(directory, pattern):
    matches = sorted(Path(directory).glob(pattern))
    return matches[0] if matches else None


def load_reference_correspondences(path):
    """Lee numero/cuadro_acceso/id_actual del mapa de correspondencias de referencia."""
    entries = []
    for row in _read_csv(path):
        number = _int(row.get("numero"))
        access_frame = _int(row.get("cuadro_acceso"))
        track_id = _int(row.get("id_actual"))
        if number is None or access_frame is None or track_id is None:
            continue
        entries.append({
            "number": number, "access_frame": access_frame, "track_id": track_id,
            "lane": row.get("carril") or "",
        })
    return entries


def load_reference_positions(path):
    """Lee posiciones de referencia por (auto, cuadro_relativo)."""
    positions = {}
    for row in _read_csv(path):
        number = _int(row.get("auto"))
        frame = _int(row.get("cuadro_relativo"))
        x, y = row.get("x"), row.get("y")
        if number is None or frame is None or x in (None, "") or y in (None, ""):
            continue
        positions[(number, frame)] = (float(x), float(y))
    return positions


def match_reference_cases(reference_dir, cases, rows, *, frame_tolerance=10,
                          position_tolerance=6.0):
    """Empareja autos de referencia con recorridos sin usar el número de admisión.

    Prioridad: posiciones + correspondencias por entrada; correspondencias por ID
    cuando las observaciones son las mismas; sin identidad verificable en otro caso.
    """
    directory = Path(reference_dir) if reference_dir else None
    result = {
        "available": False, "method": "sin_referencias", "mapping": {},
        "admission_swaps": [], "missing_reference": [], "unmatched_cases": [],
        "warnings": [],
    }
    if directory is None or not directory.is_dir():
        return result
    correspondences_path = _find(directory, "correspondencias*.csv")
    if correspondences_path is None:
        result["warnings"].append("sin correspondencias.csv; no hay mapa de identidad de referencia")
        return result
    entries = load_reference_correspondences(correspondences_path)
    if not entries:
        result["warnings"].append("correspondencias.csv sin filas utilizables")
        return result
    result["available"] = True
    result["correspondences"] = str(correspondences_path)

    case_by_track = {}
    for case in cases:
        case_by_track.setdefault(int(case["track_id"]), int(case["journey_number"]))
    case_tracks = set(case_by_track)
    reference_tracks = {entry["track_id"] for entry in entries}

    positions_path = _find(directory, "posiciones*.csv")
    mapping = {}
    method = None
    if positions_path is not None and rows:
        positions = load_reference_positions(positions_path)
        positioned = []
        missing_positions = []
        for entry in entries:
            xy = positions.get((entry["number"], entry["access_frame"]))
            if xy is None:
                missing_positions.append(entry["number"])
                continue
            positioned.append({**entry, "x": xy[0], "y": xy[1]})
        if positioned:
            assignments, ties, _unresolved, _options = match_entries(
                positioned, rows, frame_tolerance=frame_tolerance,
                position_tolerance=position_tolerance)
            for entry in positioned:
                assignment = assignments.get(entry["number"])
                if assignment is None:
                    continue
                case_number = case_by_track.get(int(assignment["track_id"]))
                if case_number is not None:
                    mapping[entry["number"]] = {
                        "case_number": case_number, "track_id": int(assignment["track_id"]),
                        "cost": round(float(assignment["cost"]), 2),
                    }
            method = "entrada"
            result["positions"] = str(positions_path)
            if missing_positions:
                result["warnings"].append(
                    f"sin posición de referencia en el cuadro de acceso para: {missing_positions}")
            if ties:
                result["warnings"].append(
                    f"empates de entrada en referencia: {sorted(tie['journey_number'] for tie in ties)}")
    if method is None and reference_tracks & case_tracks:
        for entry in entries:
            if entry["track_id"] in case_tracks:
                mapping[entry["number"]] = {
                    "case_number": case_by_track[entry["track_id"]],
                    "track_id": entry["track_id"], "cost": 0.0,
                }
        method = "track_id"
    if method is None:
        result["method"] = "sin_identidad"
        result["warnings"].append(
            "ningún ID de referencia aparece en la corrida auditada y faltan posiciones; "
            "el cruce por número de admisión no verifica identidad")
        return result

    result["method"] = method
    result["mapping"] = mapping
    swaps = []
    for number, match in sorted(mapping.items()):
        if int(match["case_number"]) != int(number):
            swaps.append({"reference_number": number, "case_number": match["case_number"],
                          "track_id": match["track_id"]})
    result["admission_swaps"] = swaps
    result["missing_reference"] = sorted(
        entry["number"] for entry in entries if entry["number"] not in mapping)
    matched_cases = {match["case_number"] for match in mapping.values()}
    result["unmatched_cases"] = sorted(
        int(case["journey_number"]) for case in cases
        if int(case["journey_number"]) not in matched_cases)
    return result
