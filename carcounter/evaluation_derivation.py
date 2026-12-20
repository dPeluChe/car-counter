"""Cadena de derivación de las variantes de la evaluación independiente.

La variante de recuperación debe demostrar de dónde salió: derivación
explícita de la corrida base, reporte con huellas de insumos y salidas,
conciliación por evento y diff explicado por las asociaciones aceptadas.
El recálculo completo vive en evaluation_rederivation.
Separado de evaluation_provenance por el límite de líneas del repo.
"""

from __future__ import annotations

from carcounter.journey_provenance import ProvenanceError, sha256_file


def verify_variant_diff(base_package, recovery_package, report):
    """Toda diferencia entre la base y la variante la explica el reporte.

    La huella de un archivo solo acredita que coincide consigo mismo: quien
    altera un destino puede registrar la huella del archivo alterado. La
    derivación se demuestra comparando contenidos: los cambios de salida,
    destino, cuadro o estado de un recorrido solo son legítimos cuando una
    asociación aceptada del reporte involucra ese recorrido, y los eventos
    de más deben pertenecer a recorridos enlazados (quinto review, bloqueo 1).
    """
    accepted = {
        int(row["journey_number"])
        for row in report.get("associations") or []
        if row.get("applied") or row.get("decision") == "accepted"
    }
    base_journeys = {int(j["journey_number"]): j for j in base_package.get("journeys") or []}
    variant_journeys = {int(j["journey_number"]): j for j in recovery_package.get("journeys") or []}
    if set(base_journeys) != set(variant_journeys):
        extra = sorted(set(variant_journeys) - set(base_journeys))[:4]
        missing = sorted(set(base_journeys) - set(variant_journeys))[:4]
        raise ProvenanceError(
            f"la variante no conserva los recorridos de la base: de más {extra}, de menos {missing}")
    unexplained = []
    fields = ("exit_destination", "exit_frame", "status")
    # un enlace añade una salida; nunca cambia quién entró, por dónde ni su grupo
    fixed = ("track_id", "access", "group", "admission_frame", "present_at_start")
    for number, journey in sorted(variant_journeys.items()):
        base = base_journeys[number]
        changed = [field for field in fields
                   if (journey.get(field) or None) != (base.get(field) or None)]
        if number in accepted:
            changed = []
        changed += [field for field in fixed if journey.get(field) != base.get(field)]
        if changed:
            detail = ", ".join(f"{field} {base.get(field)}→{journey.get(field)}" for field in changed)
            unexplained.append(f"recorrido {number}: {detail}")
    base_events = {}
    for event in base_package.get("events") or []:
        number = event.get("journey_number")
        if number not in (None, ""):
            base_events[int(number)] = base_events.get(int(number), 0) + 1
    variant_events = {}
    for event in recovery_package.get("events") or []:
        number = event.get("journey_number")
        if number not in (None, ""):
            variant_events[int(number)] = variant_events.get(int(number), 0) + 1
    for number in sorted(set(variant_events) | set(base_events)):
        delta = variant_events.get(number, 0) - base_events.get(number, 0)
        if delta != 0 and number not in accepted:
            unexplained.append(
                f"recorrido {number}: {delta:+d} eventos sin enlace que lo explique")
    if unexplained:
        raise ProvenanceError(
            "la variante tiene cambios que el reporte de recuperación no explica: "
            + "; ".join(unexplained[:4]))


def verify_report_outputs(report, recovery_package_path, recovery_observations_path):
    """Las huellas de las salidas derivadas registradas en el reporte.

    La cadena completa: el reporte consumió exactamente estos insumos base
    (verify_report_provenance) y produjo exactamente estos derivados; si el
    paquete o las observaciones de la variante no coinciden con lo registrado,
    alguien los alteró después de la derivación (quinto review, bloqueo 1).
    """
    outputs = report.get("outputs") or {}
    if not outputs:
        raise ProvenanceError(
            "el reporte no registra las huellas de sus salidas derivadas: "
            "la variante no puede acreditar que es lo que la herramienta produjo")
    for key, target in (("observations_sha256", recovery_observations_path),
                        ("journey_package_sha256", recovery_package_path)):
        declared = (outputs.get(key) or "").strip()
        if not declared:
            raise ProvenanceError(f"el reporte no registra outputs.{key}")
        actual = sha256_file(target)
        if declared != actual:
            raise ProvenanceError(
                f"la variante derivada no es la que produjo el reporte ({key} no coincide): "
                "fue alterada después de la derivación")


def verify_report_provenance(report, base_package, base_package_path, base_observations_path):
    """El reporte debe acreditar que nació de exactamente estos insumos base.

    Un reporte sin run_id o con huellas ausentes no puede demostrar su
    procedencia y no es evidencia del minuto; uno con run_id o huellas
    distintos es ajeno. Los conteos de eventos deben cuadrar con el paquete
    base (cuarto review, P0.3).
    """
    inputs = report.get("inputs") or {}
    base_run = (base_package.get("run") or {}).get("run_id") or ""
    report_run = (inputs.get("run_id") or "").strip()
    if not report_run:
        raise ProvenanceError(
            "el reporte de recuperación no registra el run_id de sus insumos: "
            "no puede acreditar procedencia de esta corrida")
    if base_run and report_run != base_run:
        raise ProvenanceError(
            f"el reporte de recuperación nació de la corrida {report_run}, no de {base_run}")
    for key, target in (("observations_sha256", base_observations_path),
                        ("journey_package_sha256", base_package_path)):
        declared = (inputs.get(key) or "").strip()
        if not declared:
            raise ProvenanceError(
                f"el reporte no registra {key}: no puede acreditar procedencia")
        actual = sha256_file(target)
        if declared != actual:
            raise ProvenanceError(
                f"el reporte consumió otros insumos ({key} no coincide): es ajeno a esta evaluación")
    base_events = len(base_package.get("events") or [])
    declared_events = report.get("original_event_count")
    if declared_events is not None and int(declared_events) != base_events:
        raise ProvenanceError(
            f"el reporte declara {declared_events} eventos originales y el paquete base "
            f"tiene {base_events}: no corresponden")


def _verify_report_correspondence(report, recovery_rows):
    """El reporte debe ser el que produjo exactamente estas observaciones derivadas.

    Los enlaces aceptados del reporte y los tramos aceptados de las
    observaciones son dos caras del mismo hecho: si difieren, el reporte es
    ajeno aunque comparta la corrida base (tercer review, punto 6).
    """
    accepted_report = {
        (int(row["journey_number"]), int(row.get("candidate_track") or 0))
        for row in report.get("associations", [])
        if row.get("applied") or row.get("decision") == "accepted"
    }
    accepted_rows = {
        (int(row["journey_number"]), int(row["track_id"]))
        for row in recovery_rows
        if str(row.get("kind", "")).strip() == "association_accepted"
        and row.get("journey_number") not in (None, "")
    }
    if accepted_report != accepted_rows:
        raise ProvenanceError(
            "el reporte de recuperación no corresponde a las observaciones derivadas: "
            f"enlaces aceptados en el reporte {sorted(accepted_report) or 'ninguno'} vs "
            f"tramos aceptados en las observaciones {sorted(accepted_rows) or 'ninguno'}")


def _verify_recovery_derivation(base_package, recovery_package):
    """La variante de recuperación debe demostrar su derivación de la corrida base.

    Toda variante exige derivación explícita: una copia del paquete base con
    el mismo run_id no es una variante, es una falsificación potencial
    (quinto review, bloqueo 1). El modo cero enlaces no produce paquete
    derivado y se declara idéntico por el flujo del reporte, nunca por aquí.
    """
    base_run = (base_package.get("run") or {}).get("run_id") or ""
    recovery_run = recovery_package.get("run") or {}
    derivation = recovery_run.get("derivation") or recovery_package.get("derivation") or {}
    parent = derivation.get("parent_run_id") or ""
    if base_run and not parent:
        raise ProvenanceError(
            "la variante no registra derivación explícita de la corrida base: "
            "sin ella no hay forma de saber si es una copia alterada")
    if base_run and parent and parent != base_run:
        raise ProvenanceError(
            f"el paquete de recuperación deriva de la corrida {parent}, no de {base_run}")


def reconcile_package_events(package, label):
    """Cada salida del paquete debe conciliar con su evento único, no con totales.

    Un destino alterado en el recorrido deja de conciliar con el evento que
    lo produjo; la conciliación agregada por destino no lo vería cuando otro
    recorrido compensa la cuenta (quinto review, bloqueo 1).
    """
    events_by_journey = {}
    for event in package.get("events") or []:
        number = event.get("journey_number")
        if number not in (None, ""):
            events_by_journey.setdefault(int(number), []).append(event)
    counted = {int(journey["journey_number"]) for journey in package.get("journeys") or []
               if journey.get("status") == "exit_counted"}
    mismatches = [f"recorrido {number}: evento sin salida en el recorrido"
                  for number in sorted(set(events_by_journey) - counted)]
    for journey in package.get("journeys") or []:
        if journey.get("status") != "exit_counted":
            continue
        number = int(journey["journey_number"])
        events = events_by_journey.get(number) or []
        if not events:
            mismatches.append(f"recorrido {number}: salida sin evento")
            continue
        if len(events) > 1:
            mismatches.append(f"recorrido {number}: {len(events)} eventos para una sola salida")
        event = events[0]
        if (event.get("destination") or "") != (journey.get("exit_destination") or ""):
            mismatches.append(
                f"recorrido {number}: destino {journey.get('exit_destination')} "
                f"contra evento {event.get('destination')}")
        if journey.get("exit_frame") not in (None, "") and event.get("frame") not in (None, ""):
            if int(event["frame"]) != int(journey["exit_frame"]):
                mismatches.append(
                    f"recorrido {number}: cuadro de salida {journey['exit_frame']} "
                    f"contra evento {event['frame']}")
    if mismatches:
        raise ProvenanceError(
            f"la conciliación por evento del paquete {label} falló: " + "; ".join(mismatches[:4]))
