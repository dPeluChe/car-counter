"""Recálculo de la variante de recuperación desde las observaciones base.

Las huellas y el diff solo comparan declaraciones. Aquí se aplican los enlaces
del reporte a la base y se exige el mismo resultado, campo por campo.
"""

from __future__ import annotations

import json

from carcounter.identity_apply import build_derived_rows, replay_recovered, updated_journeys
from carcounter.journey_provenance import ProvenanceError
from carcounter.journey_replay import infer_frame_offset

ROW_FIELDS = ("frame", "source_frame", "track_id", "journey_number", "kind", "x", "y", "bbox",
              "class", "group", "source_track_id", "base_track_id",
              "run_id", "time_seconds", "source_time_seconds")


def _mask_size(config, rows):
    """Tamaño que cubre zonas y observaciones: el paquete no registra el del video."""
    points = [point for zone in (config.get("zones") or {}).values() for point in zone]
    points += [(row["x"], row["y"]) for row in rows]
    return (int(max(x for x, _y in points)) + 2, int(max(y for _x, y in points)) + 2)


def _journeys_by_number(journeys):
    return {int(row["journey_number"]): row for row in json.loads(json.dumps(journeys))}


def derive_events(base_package, base_rows, associations):
    """Aplica los enlaces aceptados a la base: (filas, eventos), o None sin zonas congeladas."""
    config = (base_package.get("run") or {}).get("config_snapshot") or {}
    if not config.get("zones") or config.get("counting_mode", "zones") != "zones":
        return None
    derived, _identity_map = build_derived_rows(base_rows, associations)
    _counter, events = replay_recovered(
        config, derived, associations, frame_size=_mask_size(config, derived),
        frame_offset=infer_frame_offset(base_rows))
    return derived, events


def _changed_fields(expected, actual):
    return sorted(key for key in set(expected) | set(actual) if expected.get(key) != actual.get(key))


def _check_rows(expected, actual):
    if len(expected) != len(actual):
        raise ProvenanceError(
            f"la variante tiene {len(actual)} observaciones y la derivación produce {len(expected)}")
    for want, got in zip(expected, actual):
        if any(want.get(field) != got.get(field) for field in ROW_FIELDS):
            raise ProvenanceError(
                "las observaciones de la variante no son las que produce la derivación: "
                f"cuadro {got['frame']}, ID {got['track_id']}, recorrido {got.get('journey_number')}")


def _check_recovery_section(base_package, recovery_package, report):
    recovery = recovery_package.get("recovery") or {}
    expected = {field: report.get(field)
                for field in ("mode", "settings", "summary", "variants", "associations")}
    expected["original_totals"] = base_package.get("totals")
    changed = _changed_fields(expected, recovery)
    if changed:
        raise ProvenanceError(
            "la sección recovery de la variante no es la del reporte: " + ", ".join(changed))


def verify_rederivation(base_package, base_rows, recovery_package, recovery_rows, report):
    """Repite la derivación y rechaza cualquier diferencia con la variante entregada.

    Sin ``config_snapshot`` de zonas no hay con qué repetirla: devuelve el motivo
    y el resultado no puede pasar de provisional.
    """
    if recovery_package.get("selection") != base_package.get("selection"):
        raise ProvenanceError("la variante declara otra selección de recorridos que la base")
    base_run = base_package.get("run") or {}
    recovery_run = {key: value for key, value in (recovery_package.get("run") or {}).items()
                    if key != "derivation"}
    if recovery_run != {key: value for key, value in base_run.items() if key != "derivation"}:
        raise ProvenanceError("la variante altera los metadatos de la corrida base")
    _check_recovery_section(base_package, recovery_package, report)
    associations = report["associations"]
    derivation = derive_events(base_package, base_rows, associations)
    if derivation is None:
        return {"recalculada": False,
                "razon": "la corrida base no registra un config_snapshot de zonas: "
                         "la variante no se pudo recalcular"}
    derived, events = derivation
    _check_rows(derived, recovery_rows)
    if json.loads(json.dumps(events)) != (recovery_package.get("events") or []):
        raise ProvenanceError("los eventos de la variante no son los que produce la derivación")
    expected = _journeys_by_number(updated_journeys(
        base_package["journeys"], events, associations, derived,
        fps=base_run.get("source_fps") or report.get("exit_time_fps") or 30.0))
    actual = _journeys_by_number(recovery_package["journeys"])
    if len(recovery_package["journeys"]) != len(expected) or set(actual) != set(expected):
        raise ProvenanceError("la variante no tiene los recorridos que produce la derivación")
    altered = [f"recorrido {number}: {', '.join(changed[:4])}"
               for number in sorted(expected)
               if (changed := _changed_fields(expected[number], actual[number]))]
    totals = {
        "journeys": len(expected), "events": len(events),
        "exit_counted": sum(row.get("status") == "exit_counted" for row in expected.values()),
        "incomplete": sum(row.get("status") == "incomplete" for row in expected.values())}
    if recovery_package.get("totals") != totals:
        raise ProvenanceError("los totales de la variante no son los que produce la derivación")
    if altered:
        raise ProvenanceError(
            "la variante no es la que produce la derivación: " + "; ".join(altered[:4]))
    return {"recalculada": True, "observaciones": len(derived), "eventos": len(events)}
