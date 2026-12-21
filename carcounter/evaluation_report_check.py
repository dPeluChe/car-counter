"""Contraste de un reporte de recuperación consigo mismo y con la corrida base.

Un reporte que declara recuperaciones que sus asociaciones no explican no es
evidencia de nada, aunque el evaluador no llegue a sumarlas (séptimo review).
"""

from __future__ import annotations

import json
from collections import Counter

from carcounter.evaluation_associations import DECISIONS, applied_links
from carcounter.evaluation_rederivation import derive_events
from carcounter.identity_apply import recovery_variants
from carcounter.journey_provenance import ProvenanceError


def _comparable(events):
    """Eventos sin su folio: dos salidas del mismo cuadro pueden numerarse al revés."""
    return sorted(json.dumps({key: value for key, value in event.items() if key != "event_id"},
                             sort_keys=True) for event in events)


def _section(report, name, kind):
    value = report.get(name)
    if not isinstance(value, kind) or isinstance(value, bool):
        raise ProvenanceError(f"el reporte de recuperación no registra {name}")
    return value


def _pending_journeys(base_package):
    return sorted(int(row["journey_number"]) for row in base_package.get("journeys") or []
                  if row.get("exit_frame") in (None, "")
                  and row.get("end_reason") != "exit_registered")


def _expected_summary(base_package, associations, gaps):
    decisions = Counter(row["decision"] for row in associations)
    return {
        "journeys_analyzed": len(base_package.get("journeys") or []),
        "incomplete_journeys": len(_pending_journeys(base_package)),
        "associations": len(associations), **{name: decisions[name] for name in DECISIONS},
        "gap_incidents": len(gaps), "gap_warnings": sum(bool(row.get("warning")) for row in gaps),
        "causes": dict(Counter(row.get("cause") for row in associations)),
    }


def _require_equal(label, expected, actual):
    expected = json.loads(json.dumps(expected))
    changed = sorted(key for key in set(expected) | set(actual)
                     if expected.get(key) != actual.get(key))
    if changed:
        raise ProvenanceError(
            f"el reporte se contradice en {label}: "
            + "; ".join(f"{key} declara {actual.get(key)} y sus datos dan {expected.get(key)}"
                        for key in changed[:3]))


def _track_key(value):
    """ID exacto como texto: 0 y negativos valen, fracciones y booleanos no."""
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        raise ProvenanceError(f"el reporte usa {value!r} como ID de track")
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).strip()
    if not text.lstrip("-").isdigit():
        raise ProvenanceError(f"el reporte usa {value!r} como ID de track: no es un entero")
    return str(int(text))


def _verify_identities(associations, base_package, base_rows):
    """Cada decisión, también la rechazada, habla del ID que la base dejó sin salida.

    Los candidatos deben existir en las observaciones base cuando se tienen
    (octavo review: un ID inventado pasaba con la misma decisión).
    """
    origin = {int(row["journey_number"]): _track_key(row.get("track_id"))
              for row in base_package.get("journeys") or []}
    observed = {_track_key(row.get("track_id")) for row in base_rows or []} - {None}
    for row in associations:
        number = int(row["journey_number"])
        for field in ("track_id", "ended_track"):
            if field not in row and origin.get(number) is not None:
                raise ProvenanceError(
                    f"la asociación del recorrido {number} no declara {field}; la base "
                    f"registra el ID {origin.get(number)}")
            if field in row and _track_key(row[field]) != origin.get(number):
                raise ProvenanceError(
                    f"la asociación del recorrido {number} declara {field}={row[field]} "
                    f"y la base registra el ID {origin.get(number)}")
        tracks = [row.get("candidate_track")] + [
            item.get("track_id") for item in row.get("alternatives") or []
            if isinstance(item, dict)]
        unknown = sorted({_track_key(track) for track in tracks} - {None} - observed)
        if observed and unknown:
            raise ProvenanceError(
                f"la asociación del recorrido {number} cita IDs que no aparecen en las "
                f"observaciones base: {', '.join(unknown[:3])}")


def verify_report_consistency(report, base_package, base_rows, recovery_package=None):
    """Asociaciones, resumen, conteos y eventos deben contar la misma historia.

    Devuelve cómo se comprobaron los eventos: ``base`` sin enlaces aceptados,
    ``variante`` con paquete derivado, ``recalculados`` para la hipótesis de
    diagnóstico o sugerencias, o ``sin_recalculo`` si la base no guarda zonas.
    """
    applied = applied_links(report)
    associations = report["associations"]
    gaps = _section(report, "gap_incidents", list)
    summary, variants = _section(report, "summary", dict), _section(report, "variants", dict)
    recovered = _section(report, "recovered_events", list)
    original = base_package.get("events") or []
    numbers = sorted(int(row["journey_number"]) for row in associations)
    if numbers != _pending_journeys(base_package):
        raise ProvenanceError(
            f"el reporte decide sobre los recorridos {numbers} y la base deja sin salida "
            f"{_pending_journeys(base_package)}")
    _verify_identities(associations, base_package, base_rows)
    _require_equal("summary", _expected_summary(base_package, associations, gaps), summary)
    _require_equal("los conteos", {
        "original_event_count": len(original), "recovered_event_count": len(recovered),
    }, {name: _section(report, name, int)
        for name in ("original_event_count", "recovered_event_count")})
    _require_equal("variants", recovery_variants(original, recovered, associations, gaps), variants)
    if not applied and report.get("outputs"):
        raise ProvenanceError("el reporte registra salidas derivadas sin enlaces aplicados")
    accepted = any(row["decision"] == "accepted" for row in associations)
    if recovery_package is not None:
        source, expected = "variante", recovery_package.get("events") or []
    elif not accepted:
        source, expected = "base", original
    else:
        derivation = derive_events(base_package, base_rows, associations)
        if derivation is None:
            return "sin_recalculo"
        source, expected = "recalculados", derivation[1]
    if _comparable(recovered) != _comparable(json.loads(json.dumps(expected))):
        raise ProvenanceError(
            "los eventos recuperados del reporte no son los que producen sus asociaciones")
    return source
