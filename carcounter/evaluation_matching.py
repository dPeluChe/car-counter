"""Asignación uno a uno entre vehículos humanos y recorridos del sistema.

Regla central del segundo review (R1): un recorrido se usa una sola vez, la
elección es global y no usa el destino. La ventana de entrada solo propone
candidatos; la evidencia la jerarquizan los puntos de control, y el acceso
pesa dentro de cada nivel: una entrada desde otro acceso no es la misma
evidencia que una entrada desde el acceso anotado.
"""

from __future__ import annotations

import numpy as np
from scipy.optimize import linear_sum_assignment

from carcounter.independent_evaluation import control_evidence, journey_positions

NO_CANDIDATE = 1_000_000.0
TIER_VERIFIED = 0.0
TIER_UNVERIFIABLE = 1_000.0
TIER_FAILED = 2_000.0
ACCESS_CONFLICT = 100.0


def access_conflict(human_access, journey):
    """Conflicto de acceso: solo se declara cuando ambos lados lo conocen."""
    system_access = (journey.get("access") or "").strip()
    if human_access and system_access and human_access != system_access:
        return True
    return False


def _pair_cost(control, frame_delta, conflict):
    """Costo de asignación por pareja según la evidencia de control y acceso.

    Los niveles separan la evidencia (verificado < no verificable < fallido);
    dentro de cada nivel el conflicto de acceso pesa más que las diferencias
    geométricas chicas, porque entrar por otro acceso es evidencia de otro
    vehículo o de clasificación errónea, nunca ruido.
    """
    penalty = ACCESS_CONFLICT if conflict else 0.0
    state = control["state"]
    if state == "verificado":
        return TIER_VERIFIED + min(control.get("median_px", 0.0), 99.0) + penalty
    if state in ("sin_controles", "cobertura_insuficiente"):
        return TIER_UNVERIFIABLE + min(abs(frame_delta), 99.0) + penalty
    return TIER_FAILED + min(control.get("median_px", 99.0), 99.0) + penalty


def score_candidates(reference_rows, candidates_by_key, trajectories, *, position_tolerance=6.0):
    """Calcula la evidencia de control y acceso de cada pareja humana-recorrido."""
    rows_by_key = {row["key"]: row for row in reference_rows}
    scored = {}
    for row in reference_rows:
        entries = []
        for item in candidates_by_key.get(row["key"], []):
            journey = item["journey"]
            control = control_evidence(
                row["control_points"], journey_positions(journey, trajectories),
                position_tolerance=position_tolerance)
            conflict = access_conflict(rows_by_key[row["key"]]["access"], journey)
            entries.append({
                **item,
                "control": control,
                "access_conflict": conflict,
                "cost": _pair_cost(control, item["frame_delta"], conflict),
            })
        scored[row["key"]] = entries
    return scored


def assign_one_to_one(reference_rows, scored):
    """Resuelve la correspondencia global uno a uno por evidencia.

    Hungarian sobre la matriz de costos: las parejas verificadas por control
    ganan siempre, las no verificables van por cuadro de entrada y acceso, y
    las fallidas quedan últimas pero asignables, porque clasifican el fallo
    como de identidad y no como omisión de detección.
    """
    keys = [row["key"] for row in reference_rows
            if not row["borderline"] and not row["indeterminate"]]
    journey_numbers = sorted({
        item["journey_number"] for entries in scored.values() for item in entries})
    if not keys or not journey_numbers:
        return {}, {}
    column = {number: index for index, number in enumerate(journey_numbers)}
    costs = np.full((len(keys), len(journey_numbers)), NO_CANDIDATE)
    best = {}
    for row_index, key in enumerate(keys):
        for item in scored.get(key, []):
            col = column[item["journey_number"]]
            if item["cost"] < costs[row_index, col]:
                costs[row_index, col] = item["cost"]
                best[(key, item["journey_number"])] = item
    rows, cols = linear_sum_assignment(costs)
    assignment = {}
    for row_index, col in zip(rows, cols):
        if costs[row_index, col] >= NO_CANDIDATE:
            continue
        key = keys[row_index]
        number = journey_numbers[col]
        assignment[key] = best[(key, number)]
    reverse = {}
    for key, item in assignment.items():
        reverse.setdefault(item["journey_number"], []).append(key)
    return assignment, reverse
