"""Duplicados, uniones y déficit de empates, con su grupo.

Los indicadores del grupo principal no mezclan anomalías de otro grupo; el
total global se conserva para conciliar (sexto review).
"""

from __future__ import annotations

from collections import defaultdict

from carcounter.independent_evaluation import (
    control_evidence, journey_positions, journey_segments, ring_control_points)

MIXED = "mixto"


def row_group(row):
    return row["group"] or ""


def _control_on_journey(row, journey, trajectories, position_tolerance):
    return control_evidence(
        ring_control_points(row), journey_positions(journey, trajectories),
        position_tolerance=position_tolerance,
        segments=journey_segments(journey, trajectories))


def evidence_anomalies(reference_rows, assignment, journeys, trajectories, position_tolerance,
                       undecided):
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
            "group": row_group(rows_by_key[key]),
            "journey_numbers": sorted(numbers),
            "assigned_journey": assigned,
        }
        if key in undecided:
            entry["assigned_journey"] = None
            entry["assigned_candidates"] = undecided[key]
        if unexplained:
            entry["unexplained_journeys"] = (
                sorted(set(unexplained) | set(undecided[key])) if key in undecided else unexplained)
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
                           "groups": sorted({row_group(rows_by_key[key]) for key in keys}),
                           "unsupported_keys": sorted(set(unsupported) | set(keys) & set(undecided))
                           })
        elif not any(item.get("journey_number") == number and item.get("key") in keys
                     for item in spatial):
            spatial.append({"journey_number": number, "keys": sorted(keys),
                            "kind": "union_aparente",
                            "reason": "las claves cruzadas tienen sus propias parejas verificadas"})
    return duplicates, unions, spatial


def tie_deficit_by_group(reference_rows, tied_unassigned, undecided):
    """Vehículos sin recorrido tras un empate, por grupo.

    Quién pierde un empate es arbitrario: si los participantes son de grupos
    distintos el déficit no es de ninguno y se cuenta como mixto.
    """
    groups = {row["key"]: row_group(row) for row in reference_rows}
    pending = dict(undecided)
    deficit = defaultdict(int)
    while pending:
        key, numbers = pending.popitem()
        members, numbers = {key}, set(numbers)
        while linked := [other for other, seen in pending.items() if numbers & set(seen)]:
            for other in linked:
                members.add(other)
                numbers |= set(pending.pop(other))
        losers = len(members & tied_unassigned)
        if losers:
            involved = {groups[member] for member in members}
            deficit[involved.pop() if len(involved) == 1 else MIXED] += losers
    return dict(sorted(deficit.items()))


def anomaly_indicators(duplicates, unions, deficit, system_groups, group):
    """Conteos del grupo principal y globales, con el mismo denominador que cada uno declara."""
    def in_group(name):
        return not group or name in ("", group)

    return {
        "main": {
            "duplicates": sum(in_group(entry["group"]) for entry in duplicates),
            "unions": sum(any(in_group(name) for name in entry["groups"]) for entry in unions),
            "tie_deficit": sum(count for name, count in deficit.items() if in_group(name)),
            "system_only": sum(not group or name == group for name in system_groups),
        },
        "total": {
            "duplicates": len(duplicates), "unions": len(unions),
            "tie_deficit": sum(deficit.values()), "system_only": len(system_groups),
        },
    }
