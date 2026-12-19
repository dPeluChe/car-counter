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


def _assign_tier(keys, numbers, edges, forbid=None):
    """Hungarian dentro de un nivel, sin completar con casillas prohibidas.

    Las parejas que caen en casilla prohibida se descartan después: el
    nivel asigna solo lo que tiene evidencia propia y el resto queda libre
    para los niveles siguientes o sin pareja. ``forbid`` excluye una pareja
    concreta para el análisis de sensibilidad de empates globales.
    """
    row_index = {key: i for i, key in enumerate(keys)}
    col_index = {number: j for j, number in enumerate(numbers)}
    costs = np.full((len(keys), len(numbers)), NO_CANDIDATE)
    best = {}
    for key, number, item in edges:
        i, j = row_index[key], col_index[number]
        if item["within_cost"] < costs[i, j]:
            costs[i, j] = item["within_cost"]
            best[(key, number)] = item
    if forbid is not None:
        forbidden_cost = costs[row_index[forbid[0]], col_index[forbid[1]]]
        if forbidden_cost < NO_CANDIDATE:
            costs[row_index[forbid[0]], col_index[forbid[1]]] = NO_CANDIDATE
    rows, cols = linear_sum_assignment(costs)
    matched = {}
    for i, j in zip(rows, cols):
        if costs[i, j] >= NO_CANDIDATE:
            continue
        key, number = keys[i], numbers[j]
        matched[key] = (number, best[(key, number)])
    return matched


def _global_tie_keys(free_keys, free_numbers, edges, matched):
    """Parejas del nivel que cambian en otro óptimo global de igual coste.

    Una pareja es firme solo si ninguna asignación de igual cardinalidad e
    igual coste total puede prescindir de ella; si al prohibirla aparece
    otro óptimo equivalente, la pareja era una moneda al aire y se declara
    ambigua (cuarto review, P0.5). Un empate local con una sola solución
    global válida no es ambiguo: prohibir la pareja baja la cardinalidad.
    """
    if not matched:
        return set()
    base_cost = sum(item["within_cost"] for _number, item in matched.values())
    cardinality = len(matched)
    ambiguous = set()
    for key, (number, _item) in matched.items():
        alternative = _assign_tier(free_keys, free_numbers, edges, forbid=(key, number))
        if len(alternative) != cardinality:
            continue
        alt_cost = sum(alt_item["within_cost"] for _n, alt_item in alternative.values())
        if abs(alt_cost - base_cost) < 1e-6:
            ambiguous.add(key)
    return ambiguous


def assign_one_to_one(reference_rows, scored):
    """Resuelve la correspondencia uno a uno por niveles de evidencia.

    Devuelve la asignación, el índice inverso y las parejas ambiguas: dos
    opciones indistinguibles se declaran, nunca se desempatan por el orden
    de las filas del archivo.
    """
    keys = sorted(row["key"] for row in reference_rows
                  if not row["borderline"] and not row["indeterminate"])
    numbers = sorted({
        item["journey_number"] for entries in scored.values() for item in entries})
    if not keys or not numbers:
        return {}, {}, set(), set()
    edges_by_tier = {tier: [] for tier in TIER_ORDER}
    for key in keys:
        for item in scored.get(key, []):
            edges_by_tier[item["tier"]].append((key, item["journey_number"], item))
    assignment = {}
    ambiguous = set()
    free_keys = list(keys)
    free_numbers = list(numbers)
    for tier in TIER_ORDER:
        edges = [(key, number, item) for key, number, item in edges_by_tier[tier]
                 if key in free_keys and number in free_numbers]
        if not edges:
            continue
        matched = _assign_tier(free_keys, free_numbers, edges)
        ambiguous |= _global_tie_keys(list(free_keys), list(free_numbers), edges, matched)
        for key, (number, item) in matched.items():
            assignment[key] = item
        free_keys = [key for key in free_keys if key not in matched]
        used = {number for number, _item in matched.values()}
        free_numbers = [number for number in free_numbers if number not in used]
    reverse = {}
    for key, item in assignment.items():
        reverse.setdefault(item["journey_number"], []).append(key)
    # los perdedores del empate: claves sin asignación cuya mejor opción era el
    # recorrido que ganó otra clave ambigua al mismo coste. También son
    # participantes del empate — quedan sin asignación firme, nunca omitidas
    # por el orden del archivo (quinto review, ajuste del empate rectangular)
    tied_unassigned = set()
    winners = {key: item for key, item in assignment.items() if key in ambiguous}
    for key in keys:
        if key in assignment:
            continue
        for item in scored.get(key, []):
            number = item["journey_number"]
            for winner_key, winner_item in winners.items():
                if (winner_item["journey_number"] == number
                        and winner_item["tier"] == item["tier"]
                        and winner_item["within_cost"] == item["within_cost"]):
                    tied_unassigned.add(key)
    return assignment, reverse, ambiguous, tied_unassigned


def _find_ambiguous_ties(keys, scored, assignment):
    """Empates indistinguibles en la pareja asignada.

    Hay ambigüedad cuando la clave tiene otro candidato con el mismo coste
    dentro del nivel, o cuando el recorrido asignado empataría con otra
    clave al mismo coste: cualquiera de las dos lecturas sería igual de
    defendible y el veredicto no puede depender de una moneda al aire.
    """
    ambiguous = set()
    for key, item in assignment.items():
        cost = item["within_cost"]
        tier = item["tier"]
        rivals = [other for other in scored.get(key, [])
                  if other is not item and other["tier"] == tier
                  and other["within_cost"] == cost]
        if rivals:
            ambiguous.add(key)
            continue
        number = item["journey_number"]
        for other_key in keys:
            if other_key == key:
                continue
            for other in scored.get(other_key, []):
                if (other["journey_number"] == number and other["tier"] == tier
                        and other["within_cost"] == cost):
                    ambiguous.add(key)
                    break
    return ambiguous
