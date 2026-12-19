"""Veredicto de enlaces de recuperación contra la referencia humana (R3).

Separado de la evaluación de variantes: un enlace solo puede acreditarse
para la misma clave humana en ambas variantes, con control suficiente y sin
ambigüedad.
"""

from __future__ import annotations


def evaluate_recovery_links(report, base_evaluation, recovery_evaluation):
    """Veredicto de cada enlace aplicado según la referencia humana.

    Un enlace solo puede acreditarse para la misma clave humana en ambas
    variantes, con control suficiente y sin ambigüedad; cualquier otra
    combinación es no evaluable o refuta. Que el número de recorrido coincida
    no basta: la identidad del vehículo emparejado debe ser estable.
    """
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
    recovery_records = records_by_journey(recovery_evaluation)
    evaluations = {}
    for association in (report or {}).get("associations", []):
        applied = association.get("applied")
        if applied is None:
            applied = association.get("decision") == "accepted"
        if not applied:
            continue
        number = int(association["journey_number"])
        base = base_records.get(number)
        recovered = recovery_records.get(number)
        entry = {
            "candidate_track": association.get("candidate_track"),
            "verdict": "sin_cobertura_humana",
        }
        if recovered is not None:
            entry["human_key"] = recovered["key"]
            entry["base_destination_check"] = (base or {}).get("destination_check")
            entry["recovery_destination_check"] = recovered.get("destination_check")
            base_key = (base or {}).get("key")
            if base is None:
                entry["verdict"] = "no_evaluable"
                entry["reason"] = "el recorrido no tiene vehículo humano en la base"
            elif base_key != recovered["key"]:
                entry["verdict"] = "no_evaluable"
                entry["reason"] = (f"la base vincula el recorrido con {base_key} y la "
                                   f"recuperación con {recovered['key']}: la identidad no es estable")
            elif recovered.get("status") != "emparejado":
                entry["verdict"] = "no_evaluable"
                entry["reason"] = "sin evidencia de control suficiente en la recuperación"
            elif recovered.get("competing_candidates"):
                entry["verdict"] = "no_evaluable"
                entry["reason"] = "emparejamiento ambiguo"
            else:
                base_check = base.get("destination_check")
                recovered_check = recovered.get("destination_check")
                if (recovered_check in ("correcto", "correcto_desfasado")
                        and base_check in (None, "salida_ausente")):
                    entry["verdict"] = "consistente"
                elif recovered_check in ("destino_incorrecto", "salida_espuria"):
                    entry["verdict"] = "refutado"
                else:
                    entry["verdict"] = "sin_veredicto"
        evaluations[number] = entry
    return evaluations


