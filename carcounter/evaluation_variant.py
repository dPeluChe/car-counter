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
    MIN_CONTROL_POINTS, control_evidence, journey_positions, journey_segments,
    match_entries,
    trajectory_index, ring_control_points)

def evaluate_variant(reference_rows, journeys, observation_rows, *, entry_before=60,
                     entry_after=10, exit_tolerance=15, position_tolerance=6.0, group="ligeros"):
    """Compara una variante del sistema contra la referencia humana."""
    numbers = [int(journey["journey_number"]) for journey in journeys]
    if len(numbers) != len(set(numbers)):
        raise ValueError("El paquete repite números de recorrido")
    trajectories = trajectory_index(observation_rows)
    candidates = match_entries(
        reference_rows, journeys, entry_before=entry_before, entry_after=entry_after)
    scored = score_candidates(reference_rows, candidates, trajectories,
                              position_tolerance=position_tolerance)
    assignment, reverse, ambiguous, tied_unassigned = assign_one_to_one(reference_rows, scored)

    vehicles = []
    for row in reference_rows:
        vehicles.append(_vehicle_record(
            row, assignment.get(row["key"]), scored.get(row["key"], []),
            position_tolerance, exit_tolerance,
            ambiguous=row["key"] in ambiguous,
            tie_participant=row["key"] in tied_unassigned))

    duplicates, unions, spatial = _evidence_anomalies(
        reference_rows, assignment, journeys, trajectories, position_tolerance)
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
    if tied_unassigned:
        counts["deficit_empates"] = len(tied_unassigned)
    return {
        "vehicles": vehicles,
        "duplicates": duplicates,
        "unions": unions,
        "spatial_compatibilities": spatial,
        "potential_coincidences": potential,
        "system_only_journeys": system_only,
        "system_borderline_journeys": system_borderline,
        "counts": dict(counts),
        "routes": matrices,
        "classification_discrepancies": discrepancies,
        "reconciliation": _reconciliation(journeys, matrices, assignment, system_only,
                                          system_borderline, group),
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


def _vehicle_record(row, chosen, all_candidates, position_tolerance, exit_tolerance,
                    *, ambiguous=False, tie_participant=False):
    record = {
        "key": row["key"], "group": row["group"], "borderline": row["borderline"],
        "indeterminate": row["indeterminate"],
        "entry_frame": row["entry_frame"], "destination": row["destination"],
        "exit_frame": row["exit_frame"],
        "control_samples": len(ring_control_points(row)),
    }
    if row["borderline"] or row["indeterminate"]:
        record["status"] = "aparte"
        return record
    if chosen is None:
        if tie_participant:
            record["pairing_ambiguous"] = True
            record["status"] = "no_evaluable"
            record["reason"] = ("empate indistinguible entre claves por el mismo recorrido: "
                                "el déficit es agregado y ninguna clave queda firme")
        else:
            record["status"] = "omitido"
        return record
    journey = chosen["journey"]
    control = chosen["control"]
    alternatives = []
    for item in all_candidates:
        if item is chosen:
            continue
        alt_control = item["control"]
        # un solo punto cubierto fuera de tolerancia refuta al candidato: el
        # vehículo humano estaba en el control y este recorrido en otra parte;
        # el umbral de agregación confirma, pero la refutación es por punto
        refuted = any(
            point.get("covered") and not point.get("within")
            for point in alt_control.get("points", []))
        alternatives.append({
            "journey_number": int(item["journey_number"]),
            "frame_delta": item["frame_delta"],
            "control_state": alt_control["state"],
            "control_median_px": alt_control.get("median_px"),
            "access_conflict": item.get("access_conflict", False),
            "refuted": refuted,
        })
    record.update({
        "journey_number": int(chosen["journey_number"]),
        "frame_delta": chosen["frame_delta"],
        "control_check": control,
        "access_conflict": chosen.get("access_conflict", False),
        "competing_candidates": len(all_candidates) - 1,
        "alternatives": alternatives,
    })
    record["pairing_ambiguous"] = ambiguous
    state = control["state"]
    if ambiguous:
        record["status"] = "no_evaluable"
        record["reason"] = ("empate indistinguible entre candidatos o claves: "
                            "el veredicto no puede depender del orden del archivo")
    elif state == "fallido":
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
        if not system_destination:
            record["destination_check"] = "sin_salida_humana"
        else:
            end_frame = row.get("end_frame")
            if end_frame is not None and system_exit is not None and system_exit > end_frame:
                # la salida del sistema cae después del fin de observación humana:
                # la referencia no cubre ese tramo y no puede contradecirla
                record["destination_check"] = "fuera_de_observacion"
            else:
                record["destination_check"] = "salida_espuria"


def _control_on_journey(row, journey, trajectories, position_tolerance):
    return control_evidence(
        ring_control_points(row), journey_positions(journey, trajectories),
        position_tolerance=position_tolerance,
        segments=journey_segments(journey, trajectories))


def _evidence_anomalies(reference_rows, assignment, journeys, trajectories, position_tolerance):
    """Duplicados y uniones confirmados, separados de la proximidad espacial.

    Duplicado confirmado: un recorrido sin mejor explicación verifica los
    controles del mismo vehículo humano que otro recorrido. Unión confirmada:
    un recorrido verifica los controles de dos vehículos y al menos uno no
    tiene otro soporte verificado. Cuando los recorridos o las claves cruzadas
    tienen sus propias parejas verificadas, la verificación cruzada es
    compatibilidad espacial — vehículos cercanos dentro de la tolerancia — y
    se reporta como información, nunca como anomalía (punto 4 del tercer
    review). Una verificación exige cobertura suficiente; lo que no se puede
    comprobar no suma evidencia en ninguna dirección.
    """
    rows_by_key = {row["key"]: row for row in reference_rows}
    assigned_pair = {key: item["journey_number"] for key, item in assignment.items()}
    inverse = {number: key for key, number in assigned_pair.items()}
    verified = defaultdict(dict)  # clave -> recorrido -> mediana
    for key, row in rows_by_key.items():
        if not row["control_points"] or row["borderline"] or row["indeterminate"]:
            continue
        for journey in journeys:
            number = int(journey["journey_number"])
            check = _control_on_journey(row, journey, trajectories, position_tolerance)
            if check["state"] == "verificado":
                verified[key][number] = check.get("median_px")

    def has_own_support(number, key):
        """El recorrido tiene pareja asignada propia, verificada, con otra clave."""
        other = inverse.get(number)
        return other is not None and other != key and number in verified.get(other, {})

    duplicates = []
    unions = []
    spatial = []
    for key, numbers in sorted(verified.items()):
        if len(numbers) <= 1:
            continue
        assigned = assigned_pair.get(key)
        extra = [number for number in sorted(numbers) if number != assigned]
        unexplained = [number for number in extra if not has_own_support(number, key)]
        entry = {
            "key": key,
            "journey_numbers": sorted(numbers),
            "assigned_journey": assigned,
        }
        if unexplained:
            entry["unexplained_journeys"] = unexplained
            duplicates.append(entry)
        else:
            spatial.append({**entry, "kind": "duplicado_aparente",
                            "reason": "todos los recorridos cruzados tienen su propia pareja verificada"})
    by_journey = defaultdict(list)
    for key, numbers in verified.items():
        for number in numbers:
            by_journey[number].append(key)
    for number, keys in sorted(by_journey.items()):
        if len(keys) <= 1:
            continue
        assigned_key = inverse.get(number)
        extra_keys = sorted(key for key in keys if key != assigned_key)
        unsupported = [key for key in extra_keys
                       if assigned_pair.get(key) is None
                       or assigned_pair.get(key) not in verified.get(key, {})]
        if unsupported:
            unions.append({"journey_number": number, "keys": sorted(keys),
                           "unsupported_keys": unsupported})
        elif not any(item.get("journey_number") == number and item.get("key") in keys
                     for item in spatial):
            spatial.append({"journey_number": number, "keys": sorted(keys),
                            "kind": "union_aparente",
                            "reason": "las claves cruzadas tienen sus propias parejas verificadas"})
    return duplicates, unions, spatial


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
    human_ungrouped = 0
    human_other = defaultdict(int)
    for row in reference_rows:
        if row["borderline"] or row["indeterminate"]:
            continue
        if not row["group"]:
            human_ungrouped += 1
            continue
        if group and row["group"] != group:
            human_other[row["group"]] += 1
            continue
        human[f"{row['access'] or '?'} -> {row['destination'] or 'sin salida'}"] += 1
    system = defaultdict(int)
    system_borderline = defaultdict(int)
    system_ungrouped = 0
    system_other = defaultdict(int)
    for journey in journeys:
        jgroup = (journey.get("group") or "").strip()
        if group and jgroup != group:
            if jgroup:
                system_other[jgroup] += 1
            else:
                system_ungrouped += 1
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
        "residuals": {
            "human_ungrouped": human_ungrouped,
            "human_other_groups": dict(sorted(human_other.items())),
            "system_ungrouped": system_ungrouped,
            "system_other_groups": dict(sorted(system_other.items())),
        },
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


def _reconciliation(journeys, matrices, assignment, system_only, system_borderline, group):
    """La matriz, los excluidos y los limítrofes deben cuadrar dentro del grupo.

    La partición de todos los recorridos (asignados, solo-sistema, limítrofes)
    no depende del grupo; la matriz sí, así que su total se compara contra
    los recorridos del grupo principal, no contra el total bruto.
    """
    total = len(journeys)
    assigned_numbers = {item["journey_number"] for item in assignment.values()}
    assigned = len(assigned_numbers)
    borderline_set = set(system_borderline)
    only_set = set(system_only)
    in_group = [
        journey for journey in journeys
        if not group or (journey.get("group") or "").strip() == group]
    group_numbers = {int(journey["journey_number"]) for journey in in_group}
    matrix_total = sum(matrices["system"].values()) + sum(matrices["system_borderline"].values())
    partition_ok = total == assigned + len(only_set) + len(borderline_set) \
        and not (only_set & borderline_set)
    return {
        "journeys": total,
        "assigned": assigned,
        "system_only": len(system_only),
        "borderline": len(system_borderline),
        "in_main_group": len(in_group),
        "matrix_rows_total": matrix_total,
        "residuals_total": sum(
            matrices["residuals"]["system_other_groups"].values())
            + matrices["residuals"]["system_ungrouped"],
        "consistent": bool(
            partition_ok
            and matrix_total == len(group_numbers)
            and len(group_numbers) + sum(matrices["residuals"]["system_other_groups"].values())
                + matrices["residuals"]["system_ungrouped"] == total),
    }


def _int_or_none(value):
    if value in (None, ""):
        return None
    return int(value)
