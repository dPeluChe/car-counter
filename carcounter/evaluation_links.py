"""Veredicto de enlaces de recuperación contra la referencia humana.

Separado de la evaluación de variantes. Tercer review, punto 5: el enlace
exige evidencia de la misma identidad a ambos lados — una identidad
contradicha en la base no puede acreditar continuidad —, la continuidad
posterior requiere controles después del enlace, y el veredicto del enlace
se publica aparte del veredicto del destino.
"""

from __future__ import annotations

from carcounter.evaluation_associations import applied_links


def evaluate_recovery_links(report, base_evaluation, recovery_evaluation, *,
                            post_link_frames=None):
    """Veredicto de cada enlace aplicado según la referencia humana.

    `post_link_frames` relaciona cada recorrido con el primer cuadro del
    tramo aceptado; sin él no se puede distinguir la cobertura posterior al
    enlace y ningún enlace se acredita. Un enlace es consistente solo con la
    misma clave humana emparejada y verificada en ambas variantes, sin
    ambigüedad no refutada y con al menos un control cubierto posterior al
    enlace. La identidad contradicha se distingue de la falta de cobertura
    en la razón, nunca acredita.
    """
    post_link_frames = post_link_frames or {}

    def records_by_journey(evaluation):
        records = {}
        for record in evaluation["vehicles"]:
            number = record.get("journey_number")
            if number is None:
                continue
            if number in records:
                raise ValueError(f"dos registros humanos comparten el recorrido {number}")
            records[number] = record
        return records

    base_records = records_by_journey(base_evaluation)
    undecided = {number for evaluation in (base_evaluation, recovery_evaluation)
                 for record in evaluation["vehicles"]
                 for number in record.get("journey_candidates") or []}
    recovery_records = records_by_journey(recovery_evaluation)
    evaluations = {}
    links = applied_links(report) if report else {}
    for association in (report or {}).get("associations", []):
        number = int(association["journey_number"])
        if number not in links or not association["applied"]:
            continue
        base = base_records.get(number)
        recovered = recovery_records.get(number)
        entry = {
            "candidate_track": association.get("candidate_track"),
            "verdict": "sin_cobertura_humana",
        }
        if recovered is not None:
            entry["human_key"] = recovered["key"]
            entry["destination"] = _destination_verdict(base, recovered)
            entry["verdict"], entry["reason"] = _link_verdict(
                number, association, base, recovered, post_link_frames)
        elif number in undecided:
            entry["verdict"] = "no_evaluable"
            entry["reason"] = "emparejamiento ambiguo: el recorrido es uno de varios candidatos"
        evaluations[number] = entry
    return evaluations


def recovery_post_link_frames(rows):
    """Primer cuadro del tramo aceptado por recorrido, desde las observaciones."""
    frames = {}
    for row in rows:
        if str(row.get("kind", "")).strip() != "association_accepted":
            continue
        number = row.get("journey_number")
        frame = row.get("frame")
        if not number or frame is None:
            continue
        number = int(number)
        frame = int(frame)
        if number not in frames or frame < frames[number]:
            frames[number] = frame
    return frames


def _link_verdict(number, association, base, recovered, post_link_frames):
    """El veredicto del enlace: continuidad de identidad, nada más.

    La base acredita la identidad previa al enlace — el recorrido interrumpido
    no puede cubrir controles posteriores y eso no es falta de evidencia —; la
    recuperación acredita la posterior con al menos un control verificado
    dentro de tolerancia después del enlace.
    """
    if base is None:
        return "no_evaluable", "el recorrido no tiene vehículo humano en la base"
    if base["key"] != recovered["key"]:
        return "no_evaluable", (f"la base vincula el recorrido con {base['key']} y la "
                                f"recuperación con {recovered['key']}: la identidad no es estable")
    if base.get("status") == "vehiculo_distinto":
        return "no_evaluable", ("la identidad del recorrido está contradicha en la base: "
                                "el tramo previo al enlace no es el vehículo humano y la "
                                "continuidad no puede acreditarse")
    if recovered.get("status") == "vehiculo_distinto":
        return "refutado", ("las posiciones del tramo recuperado contradicen la identidad "
                            "del vehículo humano: el enlace une recorridos distintos")
    if recovered.get("status") != "emparejado":
        return "no_evaluable", "sin evidencia de control suficiente en la recuperación"
    ambiguity = _unrebutted_ambiguity(base) or _unrebutted_ambiguity(recovered)
    if ambiguity:
        return "no_evaluable", ambiguity
    link_frame = post_link_frames.get(number)
    if link_frame is None:
        link_frame = association.get("link_frame")
    if link_frame is None:
        return "no_evaluable", ("sin referencia temporal del enlace: no se puede distinguir "
                                "la cobertura posterior de la anterior")
    if base.get("status") != "emparejado" and not _verified_points(
            base, before=link_frame, segments=("original", "preadmission")):
        return "no_evaluable", ("sin evidencia de identidad previa al enlace en la base: "
                                "ningún control anterior quedó verificado dentro de tolerancia")
    if not _verified_points(recovered, since=link_frame, segments=("association_accepted",)):
        return "no_evaluable", ("la continuidad posterior exige un control verificado sobre "
                                "filas aceptadas del candidato; las posiciones del ID original "
                                "en el solape no validan al candidato")
    return "consistente", "identidad verificada a ambos lados con control posterior al enlace"


def _verified_points(record, *, before=None, since=None, segments=None):
    """Controles cubiertos dentro de tolerancia en el tramo y segmento pedidos.

    El segmento es la procedencia de la posición: la evidencia previa al
    enlace debe venir del ID original y la posterior de las filas aceptadas
    del candidato; un control verificado en el solape sobre filas originales
    no acredita al candidato (cuarto review, P0.4).
    """
    points = (record.get("control_check") or {}).get("points") or []
    return any(
        point.get("covered") and point.get("within")
        and (before is None or point["frame"] < before)
        and (since is None or point["frame"] >= since)
        and (segments is None or point.get("segment") in segments
             or (point.get("segment") is None and segments == ("original", "preadmission")))
        for point in points
    )


def _unrebutted_ambiguity(record):
    """Ambigüedad real: empate declarado o alternativas que los controles no descartan."""
    if record.get("pairing_ambiguous"):
        return "emparejamiento ambiguo: empate indistinguible declarado"
    unrebutted = [alt for alt in record.get("alternatives", [])
                  if alt.get("control_state") != "fallido" and not alt.get("refuted")]
    if unrebutted:
        numbers = ", ".join(str(alt["journey_number"]) for alt in unrebutted)
        return f"emparejamiento ambiguo: candidatos no descartados por controles ({numbers})"
    return None


def _destination_verdict(base, recovered):
    """El destino se publica aparte del enlace: son mediciones distintas."""
    base_check = (base or {}).get("destination_check")
    recovery_check = recovered.get("destination_check")
    return {
        "base_check": base_check,
        "recovery_check": recovery_check,
        "outcome": recovery_check or "sin_veredicto",
        "improved": (recovery_check in ("correcto", "correcto_desfasado")
                     and base_check in (None, "salida_ausente")),
    }
