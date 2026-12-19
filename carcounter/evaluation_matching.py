"""Asignación uno a uno entre vehículos humanos y recorridos del sistema.

Regla central del segundo review (R1): un recorrido se usa una sola vez, la
elección es global y no usa el destino. La ventana de entrada solo propone
candidatos; la evidencia la jerarquizan los puntos de control.
"""

from __future__ import annotations

import numpy as np
from scipy.optimize import linear_sum_assignment

from carcounter.independent_evaluation import control_evidence

NO_CANDIDATE = 1_000_000.0
TIER_VERIFIED = 0.0
TIER_UNVERIFIABLE = 100.0
TIER_FAILED = 200.0


def _pair_cost(control, frame_delta):
    """Costo de asignación por pareja según la evidencia de control."""
    state = control["state"]
    if state == "verificado":
        return TIER_VERIFIED + control.get("median_px", 0.0)
    if state in ("sin_controles", "cobertura_insuficiente"):
        return TIER_UNVERIFIABLE + abs(frame_delta)
    return TIER_FAILED + control.get("median_px", 99.0)


def score_candidates(reference_rows, candidates_by_key, positions, *, position_tolerance=6.0):
    """Calcula la evidencia de control de cada pareja humana-recorrido."""
    scored = {}
    for row in reference_rows:
        entries = []
        for item in candidates_by_key.get(row["key"], []):
            journey = item["journey"]
            track = int(journey.get("track_id") or 0)
            control = control_evidence(
                row["control_points"], positions.get(track, {}),
                position_tolerance=position_tolerance)
            entries.append({
                **item,
                "control": control,
                "cost": _pair_cost(control, item["frame_delta"]),
            })
        scored[row["key"]] = entries
    return scored


def assign_one_to_one(reference_rows, scored):
    """Resuelve la correspondencia global uno a uno por evidencia.

    Hungarian sobre la matriz de costos: las parejas verificadas por control
    ganan siempre, las no verificables van por cuadro de entrada y las
    fallidas quedan últimas pero asignables, porque clasifican el fallo como
    de identidad y no como omisión de detección.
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
