"""Contrato único de las asociaciones de un reporte de recuperación.

Todos los pasos de la evaluación leen los enlaces de aquí: si cada uno
interpretara ``decision`` y ``applied`` por su cuenta, un reporte contradictorio
sumaría salidas sin publicar el veredicto del enlace (sexto review, P0).
"""

from __future__ import annotations

from carcounter.journey_provenance import ProvenanceError

MODES = ("diagnostic", "suggestions", "recovery")
DECISIONS = ("accepted", "ambiguous", "review", "rejected")


def _track(row, field, label):
    try:
        return int(row[field])
    except (KeyError, TypeError, ValueError):
        raise ProvenanceError(f"{label} no declara {field}") from None


def _links(rows, source):
    """Enlaces {recorrido: (ID terminado, candidato)}; un ID o recorrido repetido se rechaza."""
    links, tracks = {}, set()
    for row in rows:
        number = _track(row, "journey_number", f"un enlace de {source}")
        label = f"el enlace del recorrido {number} en {source}"
        ended, candidate = _track(row, "ended_track", label), _track(row, "candidate_track", label)
        if number in links or ended == candidate or tracks & {ended, candidate}:
            raise ProvenanceError(f"{label} está duplicado o repite un ID ya enlazado")
        tracks |= {ended, candidate}
        links[number] = (ended, candidate)
    return links


def applied_links(report):
    """Enlaces aplicados, tras exigir que modo, decisión y aplicación digan lo mismo."""
    mode = report.get("mode")
    if mode not in MODES:
        raise ProvenanceError(f"el reporte de recuperación declara el modo {mode!r}")
    rows = report.get("associations")
    if not isinstance(rows, list):
        raise ProvenanceError("el reporte de recuperación no trae la lista de asociaciones")
    for row in rows:
        label = f"la asociación del recorrido {row.get('journey_number')}"
        decision, applied = row.get("decision"), row.get("applied")
        if decision not in DECISIONS:
            raise ProvenanceError(f"{label} declara la decisión {decision!r}")
        if not isinstance(applied, bool):
            raise ProvenanceError(f"{label} no declara si se aplicó")
        expected = mode == "recovery" and decision == "accepted"
        contradictory_status = "status" in row and (row["status"] == "applied") != expected
        if applied != expected or contradictory_status:
            raise ProvenanceError(
                f"{label} se contradice: modo {mode}, decisión {decision}, "
                f"applied={applied}, status={row.get('status')}")
    return _links([row for row in rows if row["applied"]], "el reporte")


def verify_embedded_derivation(report, recovery_package):
    """La derivación incrustada en el paquete cuenta lo mismo que el reporte."""
    derivation = (recovery_package.get("run") or {}).get("derivation") or {}
    for field in ("mode", "settings"):
        if derivation.get(field) != report.get(field):
            raise ProvenanceError(
                f"la derivación del paquete declara otro {field} que el reporte")
    rows = derivation.get("associations") or []
    if any(row.get("applied") is not True for row in rows):
        raise ProvenanceError("la derivación del paquete lista enlaces sin aplicar")
    declared, expected = _links(rows, "la derivación del paquete"), applied_links(report)
    if declared != expected:
        different = sorted(number for number in set(declared) | set(expected)
                           if declared.get(number) != expected.get(number))
        raise ProvenanceError(
            "la derivación del paquete no tiene los enlaces del reporte: "
            f"difieren los recorridos {different[:4]}")


def verify_applied_segments(report, recovery_rows):
    """Los tramos aceptados de las observaciones son exactamente los enlaces aplicados."""
    expected = {(number, candidate) for number, (_ended, candidate) in applied_links(report).items()}
    segments = {
        (int(row["journey_number"]), int(row["track_id"])) for row in recovery_rows
        if str(row.get("kind", "")).strip() == "association_accepted"
        and row.get("journey_number") not in (None, "")}
    if expected != segments:
        raise ProvenanceError(
            "el reporte de recuperación no corresponde a las observaciones derivadas: "
            f"enlaces aplicados en el reporte {sorted(expected) or 'ninguno'} vs "
            f"tramos aceptados en las observaciones {sorted(segments) or 'ninguno'}")
