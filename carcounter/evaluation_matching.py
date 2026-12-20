"""Asignación uno a uno entre vehículos humanos y recorridos del sistema.

Regla central (R1 del segundo review, punto 4 del tercero): un recorrido se
usa una sola vez y nadie fuerza parejas. La evidencia manda en niveles:
primero se maximizan las parejas verificadas por control, después las no
verificables por cuadro de entrada y acceso, y al final las fallidas, que
clasifican el fallo como de identidad. Una pareja de un nivel nunca se
sacrifica para completar asignaciones de niveles peores: quedarse sin
pareja es un resultado legítimo. Los empates indistinguibles se declaran
ambigüedad en vez de resolverse por el orden del archivo.
"""

from __future__ import annotations

import numpy as np
from scipy.optimize import linear_sum_assignment

from carcounter.independent_evaluation import (
    control_evidence, journey_positions, journey_segments, ring_control_points)

NO_CANDIDATE = 1_000_000.0
ACCESS_CONFLICT = 100.0
TIER_ORDER = ("verificado", "no_verificable", "fallido")


def access_conflict(human_access, journey):
    """Conflicto de acceso: solo se declara cuando ambos lados lo conocen."""
    system_access = (journey.get("access") or "").strip()
    if human_access and system_access and human_access != system_access:
        return True
    return False


def _tier_of(control):
    state = control["state"]
    if state == "verificado":
        return "verificado"
    if state in ("sin_controles", "cobertura_insuficiente"):
        return "no_verificable"
    return "fallido"


def _within_tier_cost(control, frame_delta, conflict):
    """Desempate dentro del nivel: evidencia geométrica y acceso.

    El conflicto de acceso pesa más que las diferencias chicas de cuadro o
    píxeles, porque entrar por otro acceso es evidencia de otro vehículo o
    de clasificación errónea, nunca ruido. La discrepancia se reporta aparte
    aunque la pareja gane.
    """
    penalty = ACCESS_CONFLICT if conflict else 0.0
    state = control["state"]
    if state == "verificado":
        return min(control.get("median_px", 0.0), 99.0) + penalty
    if state in ("sin_controles", "cobertura_insuficiente"):
        return min(abs(frame_delta), 99.0) + penalty
    return min(control.get("median_px", 99.0), 99.0) + penalty


def score_candidates(reference_rows, candidates_by_key, trajectories, *, position_tolerance=6.0):
    """Calcula la evidencia de control y acceso de cada pareja humana-recorrido."""
    rows_by_key = {row["key"]: row for row in reference_rows}
    scored = {}
    for row in reference_rows:
        entries = []
        for item in candidates_by_key.get(row["key"], []):
            journey = item["journey"]
            control = control_evidence(
                ring_control_points(row), journey_positions(journey, trajectories),
                segments=journey_segments(journey, trajectories),
                position_tolerance=position_tolerance)
            conflict = access_conflict(rows_by_key[row["key"]]["access"], journey)
            entries.append({
                **item,
                "control": control,
                "tier": _tier_of(control),
                "within_cost": _within_tier_cost(control, item["frame_delta"], conflict),
                "access_conflict": conflict,
            })
        scored[row["key"]] = entries
    return scored


def _assign_tier(keys, numbers, edges):
    """Hungarian dentro de un nivel, sin completar con casillas prohibidas.

    Las parejas que caen en casilla prohibida se descartan después: el
    nivel asigna solo lo que tiene evidencia propia y el resto queda libre
    para los niveles siguientes o sin pareja.
    """
    if not keys or not numbers:
        return {}
    row_index = {key: i for i, key in enumerate(keys)}
    col_index = {number: j for j, number in enumerate(numbers)}
    costs = np.full((len(keys), len(numbers)), NO_CANDIDATE)
    best = {}
    for key, number, item in edges:
        i, j = row_index[key], col_index[number]
        if item["within_cost"] < costs[i, j]:
            costs[i, j] = item["within_cost"]
            best[(key, number)] = item
    rows, cols = linear_sum_assignment(costs)
    matched = {}
    for i, j in zip(rows, cols):
        if costs[i, j] >= NO_CANDIDATE:
            continue
        key, number = keys[i], numbers[j]
        matched[key] = (number, best[(key, number)])
    return matched


def _contested(keys, numbers, edges, matched):
    """Claves y recorridos que cambian en algún óptimo global de igual coste.

    Fija cada pareja alternativa y resuelve el resto: si se conservan la
    cardinalidad y el coste, esa pareja era igual de defendible. Es una
    propiedad del conjunto de óptimos, así que no depende de los nombres de
    las claves ni de cuál óptimo devolvió el solver.
    """
    best_cost = sum(item["within_cost"] for _number, item in matched.values())
    contested_keys, contested_numbers = set(), set()
    for key, number, item in edges:
        if key in matched and matched[key][0] == number:
            continue
        rest = _assign_tier(
            [other for other in keys if other != key],
            [other for other in numbers if other != number],
            [edge for edge in edges if edge[0] != key and edge[1] != number])
        cost = item["within_cost"] + sum(other["within_cost"] for _n, other in rest.values())
        if len(rest) + 1 != len(matched) or abs(cost - best_cost) >= 1e-6:
            continue
        alternative = {key: number, **{other: n for other, (n, _item) in rest.items()}}
        for other in set(alternative) | set(matched):
            current = matched[other][0] if other in matched else None
            if alternative.get(other) != current:
                contested_keys.add(other)
                contested_numbers |= {alternative.get(other), current} - {None}
    return contested_keys, contested_numbers


def _indifferent(entries, disputed):
    """La clave ve igual a todos los recorridos en disputa: da lo mismo cuál quede libre."""
    seen = {item["journey_number"]: (item["tier"], item["within_cost"])
            for item in entries if item["journey_number"] in disputed}
    return len(seen) == len(disputed) and len(set(seen.values())) == 1


def assign_one_to_one(reference_rows, scored):
    """Resuelve la correspondencia uno a uno por niveles de evidencia.

    Devuelve la asignación, el índice inverso, las parejas ambiguas, las claves
    que perdieron un empate y, por clave sin identidad firme, los recorridos
    entre los que no se puede decidir. Una clave en disputa no baja al nivel
    siguiente, y un recorrido en disputa solo baja para claves que ven igual a
    todos los disputados: lo contrario dependería del orden del archivo.
    """
    keys = sorted(row["key"] for row in reference_rows
                  if not row["borderline"] and not row["indeterminate"])
    numbers = sorted({
        item["journey_number"] for entries in scored.values() for item in entries})
    if not keys or not numbers:
        return {}, {}, set(), set(), {}
    edges_by_tier = {tier: [] for tier in TIER_ORDER}
    for key in keys:
        for item in scored.get(key, []):
            edges_by_tier[item["tier"]].append((key, item["journey_number"], item))
    assignment = {}
    ambiguous = set()
    tied_unassigned = set()
    disputed = set()
    undecided = {}
    free_keys = list(keys)
    free_numbers = list(numbers)
    for tier in TIER_ORDER:
        edges = [(key, number, item) for key, number, item in edges_by_tier[tier]
                 if key in free_keys and number in free_numbers
                 and (number not in disputed or _indifferent(scored[key], disputed))]
        if not edges:
            continue
        matched = _assign_tier(free_keys, free_numbers, edges)
        contested_keys, contested_numbers = _contested(free_keys, free_numbers, edges, matched)
        ambiguous |= contested_keys & set(matched)
        tied_unassigned |= contested_keys - set(matched)
        for key, (_number, item) in matched.items():
            assignment[key] = item
            if item["journey_number"] in disputed:
                undecided[key] = sorted(disputed)
        for key in contested_keys:
            options = {number for other, number, _item in edges
                       if other == key and number in contested_numbers}
            undecided[key] = sorted(options | disputed if options & disputed else options)
        disputed |= contested_numbers
        used = {number for number, _item in matched.values()}
        free_keys = [key for key in free_keys if key not in matched and key not in contested_keys]
        free_numbers = [number for number in free_numbers if number not in used]
    reverse = {}
    for key, item in assignment.items():
        reverse.setdefault(item["journey_number"], []).append(key)
    return assignment, reverse, ambiguous, tied_unassigned, undecided
