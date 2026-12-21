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


def _tie_components(undecided):
    """Empates independientes entre sí: (claves, recorridos candidatos)."""
    pending = dict(undecided)
    while pending:
        key, numbers = pending.popitem()
        members, numbers = {key}, set(numbers)
        while linked := [other for other, seen in pending.items() if numbers & set(seen)]:
            for other in linked:
                members.add(other)
                numbers |= set(pending.pop(other))
        yield members, numbers


def _verified_pairs(reference_rows, journeys, trajectories, position_tolerance):
    """Clave -> recorridos cuyas posiciones verifican sus controles."""
    verified = {}
    for row in reference_rows:
        if not row["control_points"] or row["borderline"] or row["indeterminate"]:
            continue
        numbers = {
            int(journey["journey_number"]) for journey in journeys
            if _control_on_journey(row, journey, trajectories, position_tolerance)["state"]
            == "verificado"}
        if numbers:
            verified[row["key"]] = numbers
    return verified


def _always_left_out(options, ties, side):
    """Opciones en disputa de las que al menos una queda sin soporte en todo óptimo.

    Cada empate solo puede dar tantas parejas verificadas como ``capacity``; si
    hay más opciones que parejas, alguna sobra sin importar cuál eligió el solver.
    """
    out = set()
    for tie in ties:
        involved = options & tie[side]
        if len(involved) > tie["capacity"]:
            out |= involved
    return out


def evidence_anomalies(reference_rows, assignment, journeys, trajectories, position_tolerance,
                       undecided):
    """Duplicados y uniones confirmados, separados de la proximidad espacial.

    Duplicado confirmado: un recorrido sin mejor explicación verifica los
    controles del mismo vehículo humano que otro recorrido. Unión confirmada:
    un recorrido verifica los controles de dos vehículos y al menos uno no
    tiene otro soporte verificado. Cuando los recorridos o las claves cruzadas
    tienen sus propias parejas verificadas, la verificación cruzada es
    compatibilidad espacial y se reporta como información, nunca como anomalía
    (punto 4 del tercer review). Las parejas en disputa no explican nada por sí
    mismas: solo cuenta lo que se cumple en cualquiera de los óptimos.
    """
    rows_by_key = {row["key"]: row for row in reference_rows}
    verified = _verified_pairs(reference_rows, journeys, trajectories, position_tolerance)
    firm = {key: int(item["journey_number"]) for key, item in assignment.items()
            if key not in undecided}
    inverse = {number: key for key, number in firm.items()}
    ties = [{"keys": members, "numbers": numbers,
             "capacity": sum(key in assignment and assignment[key]["tier"] == "verificado"
                             for key in members)}
            for members, numbers in _tie_components(undecided)]
    contested_keys = set(undecided)
    contested_numbers = {number for tie in ties for number in tie["numbers"]}

    duplicates, unions, spatial = [], [], []
    for key, numbers in sorted(verified.items()):
        if len(numbers) <= 1:
            continue
        unexplained = {number for number in numbers - contested_numbers - {firm.get(key)}
                       if number not in verified.get(inverse.get(number), ())}
        unexplained |= _always_left_out(numbers, ties, "numbers")
        entry = {"key": key, "group": row_group(rows_by_key[key]),
                 "journey_numbers": sorted(numbers), "assigned_journey": firm.get(key)}
        if key in undecided:
            entry["assigned_candidates"] = undecided[key]
        if unexplained:
            duplicates.append({**entry, "unexplained_journeys": sorted(unexplained)})
        else:
            spatial.append({**entry, "kind": "duplicado_aparente",
                            "reason": "los recorridos cruzados tienen o pueden tener su propia "
                                      "pareja verificada"})
    by_journey = defaultdict(set)
    for key, numbers in verified.items():
        for number in numbers:
            by_journey[number].add(key)
    for number, keys in sorted(by_journey.items()):
        if len(keys) <= 1:
            continue
        unsupported = {key for key in keys - contested_keys - {inverse.get(number)}
                       if firm.get(key) not in verified[key]}
        unsupported |= _always_left_out(keys, ties, "keys")
        if unsupported:
            unions.append({"journey_number": number, "keys": sorted(keys),
                           "groups": sorted({row_group(rows_by_key[key]) for key in keys}),
                           "unsupported_keys": sorted(unsupported)})
        else:
            spatial.append({"journey_number": number, "keys": sorted(keys),
                            "kind": "union_aparente",
                            "reason": "las claves cruzadas tienen o pueden tener su propia "
                                      "pareja verificada"})
    return duplicates, unions, spatial


def _group_or_mixed(names):
    names = set(names)
    return names.pop() if len(names) == 1 else MIXED


def tie_deficit_by_group(reference_rows, tied_unassigned, undecided):
    """Vehículos sin recorrido tras un empate, por grupo.

    Quién pierde un empate es arbitrario: si los participantes son de grupos
    distintos el déficit no es de ninguno y se cuenta como mixto.
    """
    groups = {row["key"]: row_group(row) for row in reference_rows}
    deficit = defaultdict(int)
    for members, _numbers in _tie_components(undecided):
        losers = len(members & tied_unassigned)
        if losers:
            deficit[_group_or_mixed(groups[member] for member in members)] += losers
    return dict(sorted(deficit.items()))


def system_only_by_group(system_only, undecided, journey_groups):
    """Recorridos sin referencia por grupo: los firmes y el excedente de cada empate.

    Cuál de los empatados sobra lo decide el solver. Si son de grupos distintos,
    el excedente es mixto; atribuirlo dependería de la numeración.
    """
    contested = {number for numbers in undecided.values() for number in numbers}
    groups = defaultdict(int)
    for number in system_only:
        if number not in contested:
            groups[journey_groups[number]] += 1
    for _members, numbers in _tie_components(undecided):
        surplus = len(numbers & set(system_only))
        if surplus:
            groups[_group_or_mixed(journey_groups[number] for number in numbers)] += surplus
    return dict(sorted(groups.items()))


def anomaly_indicators(duplicates, unions, deficit, system_groups, group):
    """Conteos del grupo principal, los que no se pueden atribuir y el total global."""
    def in_group(name):
        return not group or name in ("", group)

    return {
        "main": {
            "duplicates": sum(in_group(entry["group"]) for entry in duplicates),
            "unions": sum(any(in_group(name) for name in entry["groups"]) for entry in unions),
            "tie_deficit": sum(count for name, count in deficit.items() if in_group(name)),
            "system_only": sum(count for name, count in system_groups.items()
                               if not group or name == group),
        },
        "mixed": {
            "tie_deficit": deficit.get(MIXED, 0) if group else 0,
            "system_only": system_groups.get(MIXED, 0) if group else 0,
        },
        "total": {
            "duplicates": len(duplicates), "unions": len(unions),
            "tie_deficit": sum(deficit.values()), "system_only": sum(system_groups.values()),
        },
    }
