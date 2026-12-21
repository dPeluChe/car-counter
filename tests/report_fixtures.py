"""Reportes de recuperación sintéticos con las mismas secciones que escribe la herramienta."""

import json
from collections import Counter

from carcounter.identity_apply import recovery_variants


def complete_report(payload, package, recovered=None, *, fill_identity=True):
    """Añade resumen, variantes, conteos e IDs de origen coherentes con las asociaciones."""
    original = package.get("events") or []
    recovered = original if recovered is None else recovered
    rows = [dict(row) for row in payload["associations"]]
    payload = {**payload, "associations": rows}
    origin = {int(row["journey_number"]): row.get("track_id") for row in package["journeys"]}
    for row in rows if fill_identity else ():
        if origin.get(int(row["journey_number"])) not in (None, ""):
            row.setdefault("track_id", origin[int(row["journey_number"])])
            row.setdefault("ended_track", origin[int(row["journey_number"])])
    decisions = Counter(row["decision"] for row in rows)
    pending = [row for row in package["journeys"]
               if row.get("exit_frame") in (None, "") and row.get("end_reason") != "exit_registered"]
    return json.loads(json.dumps({
        "gap_incidents": [],
        "summary": {
            "journeys_analyzed": len(package["journeys"]), "incomplete_journeys": len(pending),
            "associations": len(rows), "gap_incidents": 0, "gap_warnings": 0,
            **{name: decisions[name] for name in ("accepted", "ambiguous", "review", "rejected")},
            "causes": dict(Counter(row.get("cause") for row in rows))},
        "variants": recovery_variants(original, recovered, rows, []),
        "original_event_count": len(original), "recovered_event_count": len(recovered),
        "recovered_events": recovered, **payload}))


def open_journey(package_path):
    """Deja el recorrido 1 de la base sin salida, que es lo que un enlace puede recuperar."""
    package = json.loads(package_path.read_text(encoding="utf-8"))
    package["journeys"][0].update(exit_destination="", exit_frame="", status="incomplete")
    package["events"] = []
    package_path.write_text(json.dumps(package), encoding="utf-8")


def embed_report(package_path, report):
    """La sección recovery del paquete derivado repite el resumen del reporte."""
    package = json.loads(package_path.read_text(encoding="utf-8"))
    if "recovery" in package:
        for name in ("summary", "variants"):
            package["recovery"].setdefault(name, report[name])
        package_path.write_text(json.dumps(package), encoding="utf-8")
