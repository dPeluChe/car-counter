"""Evaluación de una variante del sistema contra la referencia humana.

- Acreditar continuidad exige controles suficientes y verificados; lo que
  falta se reporta como no evaluable, nunca como acierto (R3).
- Coincidencia potencial (misma ventana de entrada) no es evidencia de
  duplicado, unión o intercambio; la evidencia son los puntos de control (R1).
- El aforo del sistema se construye desde sus propias salidas, con su propio
  acceso, destino y grupo, independientemente del emparejamiento (R2).
"""

from __future__ import annotations

from collections import defaultdict

from carcounter.evaluation_matching import assign_one_to_one, score_candidates
from carcounter.independent_evaluation import (
    MIN_CONTROL_POINTS, control_evidence, match_entries, positions_index)

def evaluate_variant(reference_rows, journeys, observation_rows, *, entry_before=60,
                     entry_after=10, exit_tolerance=15, position_tolerance=6.0, group="ligeros"):
    """Compara una variante del sistema contra la referencia humana."""
    numbers = [int(journey["journey_number"]) for journey in journeys]
    if len(numbers) != len(set(numbers)):
        raise ValueError("El paquete repite números de recorrido")
    positions = positions_index(observation_rows)
    candidates = match_entries(
        reference_rows, journeys, entry_before=entry_before, entry_after=entry_after)
    scored = score_candidates(reference_rows, candidates, positions,
                              position_tolerance=position_tolerance)
    assignment, reverse = assign_one_to_one(reference_rows, scored)

    vehicles = []
    for row in reference_rows:
        vehicles.append(_vehicle_record(
            row, assignment.get(row["key"]), scored.get(row["key"], []),
            position_tolerance, exit_tolerance))

    duplicates, unions = _evidence_anomalies(
        reference_rows, assignment, journeys, positions, position_tolerance)
    potential = _potential_coincidences(reference_rows, scored)
    system_only, system_borderline = _system_side(journeys, assignment)
    matrices = _route_matrices(reference_rows, journeys, group)
    discrepancies = _classification_discrepancies(reference_rows, assignment)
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
        "potential_coincidences": potential,
        "system_only_journeys": system_only,
        "system_borderline_journeys": system_borderline,
        "counts": dict(counts),
        "routes": matrices,
        "classification_discrepancies": discrepancies,
        "reconciliation": _reconciliation(journeys, matrices, assignment, system_only,
                                          system_borderline),
        "entry_lag_frames": sorted(
            record["frame_delta"] for record in main_group if record.get("frame_delta") is not None),
        "coverage": {
            "human_vehicles": len(reference_rows),
            "in_main_evaluation": len(main_group),
            "aparte": sum(record["status"] == "aparte" for record in vehicles),
            "without_control_points": sum(
                1 for record in main_group if record["control_samples"] < MIN_CONTROL_POINTS),
        },
    }


def _vehicle_record(row, chosen, all_candidates, position_tolerance, exit_tolerance):
    record = {
        "key": row["key"], "group": row["group"], "borderline": row["borderline"],
        "indeterminate": row["indeterminate"],
        "entry_frame": row["entry_frame"], "destination": row["destination"],
        "exit_frame": row["exit_frame"],
        "control_samples": len(row["control_points"]),
    }
    if row["borderline"] or row["indeterminate"]:
        record["status"] = "aparte"
        return record
    if chosen is None:
        record["status"] = "omitido"
        return record
    journey = chosen["journey"]
    control = chosen["control"]
    record.update({
        "journey_number": int(chosen["journey_number"]),
        "frame_delta": chosen["frame_delta"],
        "control_check": control,
        "competing_candidates": len(all_candidates) - 1,
    })
    state = control["state"]
    if state == "fallido":
        record["status"] = "vehiculo_distinto"
    elif state == "verificado":
        record["status"] = "emparejado"
        _destination_check(record, row, journey, exit_tolerance)
    else:
        record["status"] = "no_evaluable"
        record["reason"] = ("sin puntos de control suficientes" if state == "sin_controles"
                            else "el sistema no cubre los puntos de control")
    record["system_destination"] = (journey.get("exit_destination") or "").strip()
    record["system_exit_frame"] = _int_or_none(journey.get("exit_frame"))
    record["system_access"] = (journey.get("access") or "").strip()
    record["system_group"] = (journey.get("group") or "").strip()
    return record


def _destination_check(record, row, journey, exit_tolerance):
    system_destination = (journey.get("exit_destination") or "").strip()
    system_exit = _int_or_none(journey.get("exit_frame"))
    if row["destination"]:
        if not system_destination:
            record["destination_check"] = "salida_ausente"
        elif system_destination != row["destination"]:
            record["destination_check"] = "destino_incorrecto"
        else:
            record["destination_check"] = "correcto"
            if row["exit_frame"] is not None and system_exit is not None:
                delta = system_exit - row["exit_frame"]
                record["exit_frame_delta"] = delta
                if abs(delta) > exit_tolerance:
                    record["destination_check"] = "correcto_desfasado"
            else:
                record["exit_frame_delta"] = None
                record["timing_check"] = "no_evaluable"
    else:
        record["destination_check"] = "sin_salida_humana" if not system_destination else "salida_espuria"


def _control_on_journey(row, journey, positions, position_tolerance):
    track = int(journey.get("track_id") or 0)
    return control_evidence(
        row["control_points"], positions.get(track, {}),
        position_tolerance=position_tolerance)


def _evidence_anomalies(reference_rows, assignment, journeys, positions, position_tolerance):
    """Duplicados y uniones con evidencia de control, no por ventana temporal.

    Duplicado: dos recorridos del sistema verifican los controles del mismo
    vehículo humano; el sistema pudo dividirlo en dos. Unión: un recorrido
    verifica los controles de dos vehículos humanos distintos; el recorrido
    mezcla vehículos. Se examinan todos los recorridos, no solo los
    candidatos de entrada: una unión puede empezar dentro del anillo. Una
    verificación exige cobertura suficiente; lo que no se puede comprobar no
    suma evidencia en ninguna dirección.
    """
    rows_by_key = {row["key"]: row for row in reference_rows}
    assigned_pair = {key: item["journey_number"] for key, item in assignment.items()}
    verifies = defaultdict(list)  # key humana -> recorridos que verifican sus controles
    for key, row in rows_by_key.items():
        if not row["control_points"] or row["borderline"] or row["indeterminate"]:
            continue
        for journey in journeys:
            number = int(journey["journey_number"])
            check = _control_on_journey(row, journey, positions, position_tolerance)
            if check["state"] == "verificado":
                verifies[key].append({
                    "journey_number": number,
                    "median_px": check.get("median_px"),
                    "assigned": assigned_pair.get(key) == number,
                })
    duplicates = []
    for key, matches in sorted(verifies.items()):
        numbers = sorted(match["journey_number"] for match in matches)
        if len(numbers) > 1:
            duplicates.append({
                "key": key,
                "journey_numbers": numbers,
                "assigned_journey": assigned_pair.get(key),
                "detail": matches,
            })
    unions = []
    by_journey = defaultdict(list)
    for key, matches in verifies.items():
        for match in matches:
            by_journey[match["journey_number"]].append(key)
    for number, keys in sorted(by_journey.items()):
        if len(keys) > 1:
            unions.append({"journey_number": number, "keys": sorted(keys)})
    return duplicates, unions


def _potential_coincidences(reference_rows, scored):
    """Coincidencias de ventana de entrada sin evidencia: inspección, no anomalía."""
    coincidences = []
    for row in reference_rows:
        entries = scored.get(row["key"], [])
        if len(entries) > 1:
            coincidences.append({
                "key": row["key"],
                "journey_numbers": [item["journey_number"] for item in entries],
            })
    return coincidences


def _system_side(journeys, assignment):
    assigned = {item["journey_number"] for item in assignment.values()}
    system_only = []
    borderline = []
    for journey in journeys:
        number = int(journey["journey_number"])
        if journey.get("present_at_start"):
            borderline.append(number)
        elif number not in assigned:
            system_only.append(number)
    return sorted(system_only), sorted(borderline)


def _route_matrices(reference_rows, journeys, group):
    """Matrices independientes: cada lado con su propio origen, destino y grupo."""
    human = defaultdict(int)
    for row in reference_rows:
        if row["borderline"] or row["indeterminate"] or row["group"] not in ("", group):
            continue
        human[f"{row['access'] or '?'} -> {row['destination'] or 'sin salida'}"] += 1
    system = defaultdict(int)
    system_borderline = defaultdict(int)
    for journey in journeys:
        jgroup = (journey.get("group") or "").strip()
        if group and jgroup and jgroup != group:
            continue
        route = (f"{(journey.get('access') or '').strip() or '?'} -> "
                 f"{(journey.get('exit_destination') or '').strip() or 'sin salida'}")
        if journey.get("present_at_start"):
            system_borderline[route] += 1
        else:
            system[route] += 1
    return {
        "human": dict(sorted(human.items())),
        "system": dict(sorted(system.items())),
        "system_borderline": dict(sorted(system_borderline.items())),
    }


def _classification_discrepancies(reference_rows, assignment):
    """Diferencias de acceso o grupo en parejas asignadas: se reportan aparte."""
    rows_by_key = {row["key"]: row for row in reference_rows}
    discrepancies = []
    for key, item in assignment.items():
        row = rows_by_key[key]
        journey = item["journey"]
        jaccess = (journey.get("access") or "").strip()
        jgroup = (journey.get("group") or "").strip()
        entry = {"key": key, "journey_number": item["journey_number"]}
        if row["access"] and jaccess and row["access"] != jaccess:
            discrepancies.append({**entry, "kind": "acceso",
                                  "human": row["access"], "system": jaccess})
        if row["group"] and jgroup and row["group"] != jgroup:
            discrepancies.append({**entry, "kind": "grupo",
                                  "human": row["group"], "system": jgroup})
    return discrepancies


def _reconciliation(journeys, matrices, assignment, system_only, system_borderline):
    """La matriz del sistema, los excluidos y los limítrofes deben cuadrar."""
    total = len(journeys)
    assigned = len({item["journey_number"] for item in assignment.values()})
    matrix_total = sum(matrices["system"].values()) + sum(matrices["system_borderline"].values())
    return {
        "journeys": total,
        "assigned": assigned,
        "system_only": len(system_only),
        "borderline": len(system_borderline),
        "matrix_rows_total": matrix_total,
        "consistent": bool(total == assigned + len(system_only) + len(system_borderline)
                           and matrix_total == total),
    }


def evaluate_recovery_links(report, base_evaluation, recovery_evaluation):
    """Veredicto de cada enlace aplicado según la referencia humana.

    Un enlace solo puede acreditarse para la misma clave humana en ambas
    variantes, con control suficiente y sin ambigüedad; cualquier otra
    combinación es no evaluable o refuta. Que el número de recorrido coincida
    no basta: la identidad del vehículo emparejado debe ser estable.
    """
    def records_by_journey(evaluation):
        records = {}
        for record in evaluation["vehicles"]:
            number = record.get("journey_number")
            if number is None:
                continue
            if number in records:
                raise ValueError(f"dos registros humanos comparten el recorrido {number}")
            records[number] = record
        return records

    base_records = records_by_journey(base_evaluation)
    recovery_records = records_by_journey(recovery_evaluation)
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
            entry["human_key"] = recovered["key"]
            entry["base_destination_check"] = (base or {}).get("destination_check")
            entry["recovery_destination_check"] = recovered.get("destination_check")
            base_key = (base or {}).get("key")
            if base is None:
                entry["verdict"] = "no_evaluable"
                entry["reason"] = "el recorrido no tiene vehículo humano en la base"
            elif base_key != recovered["key"]:
                entry["verdict"] = "no_evaluable"
                entry["reason"] = (f"la base vincula el recorrido con {base_key} y la "
                                   f"recuperación con {recovered['key']}: la identidad no es estable")
            elif recovered.get("status") != "emparejado":
                entry["verdict"] = "no_evaluable"
                entry["reason"] = "sin evidencia de control suficiente en la recuperación"
            elif recovered.get("competing_candidates"):
                entry["verdict"] = "no_evaluable"
                entry["reason"] = "emparejamiento ambiguo"
            else:
                base_check = base.get("destination_check")
                recovered_check = recovered.get("destination_check")
                if (recovered_check in ("correcto", "correcto_desfasado")
                        and base_check in (None, "salida_ausente")):
                    entry["verdict"] = "consistente"
                elif recovered_check in ("destino_incorrecto", "salida_espuria"):
                    entry["verdict"] = "refutado"
                else:
                    entry["verdict"] = "sin_veredicto"
        evaluations[number] = entry
    return evaluations


def _int_or_none(value):
    if value in (None, ""):
        return None
    return int(value)
