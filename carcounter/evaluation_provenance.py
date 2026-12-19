"""Verificaciones de aceptación de la evaluación independiente.

Criterios congelados completos, nivel del resultado (simulación vs
aceptación), manifiesto de insumos y correspondencia del reporte de
recuperación. Separado del CLI por el límite de líneas del repo.
"""

from __future__ import annotations

import json
from pathlib import Path

from carcounter.journey_provenance import ProvenanceError, sha256_file
from carcounter.journey_replay import read_observation_rows


def _load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _verify_frozen_criteria(args, base_package):
    """La evaluación de aceptación debe usar las tolerancias y el tramo acordados.

    Compara los parámetros efectivos contra el documento de criterios y el
    tramo contra la corrida base: video, cuadro inicial y grupo principal.
    """
    criteria = _load_json(args.frozen_criteria)
    tolerances = criteria.get("tolerancias") or criteria.get("tolerancias_propuestas") or {}
    expected = {
        "--entry-before": (tolerances.get("admision_antes_del_cruce_cuadros"), args.entry_before),
        "--entry-after": (tolerances.get("admision_despues_del_cruce_cuadros"), args.entry_after),
        "--exit-tolerance": (tolerances.get("cuadro_salida"), args.exit_tolerance),
        "--position-tolerance": (tolerances.get("posicion_control_mediana_px"), args.position_tolerance),
    }
    mismatches = [
        f"{flag}: criterios {frozen} != evaluación {actual}"
        for flag, (frozen, actual) in expected.items()
        if frozen is not None and float(frozen) != float(actual)
    ]
    group_rule = (criteria.get("reglas") or {}).get("grupo_principal")
    if group_rule and group_rule != args.group:
        mismatches.append(f"--group: criterios {group_rule} != evaluación {args.group}")
    run = base_package.get("run") or {}
    tramo = criteria.get("tramo") or {}
    video_sha = tramo.get("video_sha256")
    if video_sha and run.get("video_sha256") and video_sha != run["video_sha256"]:
        mismatches.append("el video de los criterios no es el video de la corrida base")
    start = tramo.get("cuadro_inicial_fuente")
    if start is not None and run.get("start_frame") not in (None, "") and int(start) != int(run["start_frame"]):
        mismatches.append(
            f"el cuadro inicial de los criterios ({start}) no es el de la corrida ({run['start_frame']})")
    if mismatches:
        raise ProvenanceError("los criterios congelados no coinciden: " + "; ".join(mismatches))
    schema = criteria.get("schema_version")
    if schema != 1:
        raise ProvenanceError(
            f"los criterios declaran schema_version {schema!r}; esta evaluación solo apoya la 1")
    missing = []
    for key in ("admision_antes_del_cruce_cuadros", "admision_despues_del_cruce_cuadros",
                "cuadro_salida", "posicion_control_mediana_px"):
        if tolerances.get(key) is None:
            missing.append(f"tolerancias.{key}")
    if not group_rule:
        missing.append("reglas.grupo_principal")
    if not video_sha:
        missing.append("tramo.video_sha256")
    if start is None:
        missing.append("tramo.cuadro_inicial_fuente")
    agreement = criteria.get("acuerdo_humano") or {}
    return {
        "path": str(args.frozen_criteria),
        "estado": criteria.get("estado") or "",
        "firmado": bool(agreement.get("revisor")),
        "revisor": agreement.get("revisor") or "",
        "referencia registrada": bool((criteria.get("referencia") or {}).get("sha256")),
        "verificado": not missing,
        "incompleto": missing,
    }


def _result_level(criteria_status, reference_path, criteria_path):
    """Nivel del resultado: aceptación solo con criterios firmados y referencia registrada.

    El documento de criterios registra el sha256 de la referencia reconciliada
    cuando las dos pasadas se acuerdan; sin esa firma y ese hash, el resultado
    es provisional y no puede leerse como veredicto de aceptación (R4).
    """
    reasons = []
    if criteria_status is None:
        reasons.append("no se verificó ningún documento de criterios congelados")
    else:
        if not criteria_status.get("verificado"):
            missing = criteria_status.get("incompleto") or []
            detail = f" (faltan: {', '.join(missing)})" if missing else ""
            reasons.append(f"el documento de criterios está incompleto{detail}: "
                           "la evaluación es una simulación, no una aceptación")
        if not criteria_status.get("firmado"):
            reasons.append("los criterios no tienen acuerdo humano firmado")
        if not criteria_status.get("referencia registrada"):
            reasons.append("los criterios no registran el sha256 de la referencia reconciliada")
        else:
            criteria = _load_json(criteria_path)
            expected = (criteria.get("referencia") or {}).get("sha256") or ""
            import hashlib
            digest = hashlib.sha256(Path(reference_path).read_bytes()).hexdigest()
            if expected != digest:
                reasons.append(
                    "la referencia evaluada no es la reconciliada registrada en los criterios")
    if reasons:
        return {"nivel": "provisional", "razones": reasons}
    return {"nivel": "aceptacion", "razones": []}


def _evaluation_manifest(args, reference_rows_count):
    """Huellas, conteos e identificadores de todo insumo de la evaluación.

    El manifiesto es la ficha de la medición: cualquier mezcla o recorte
    posterior se detecta comparando contra él (tercer review, punto 6).
    """
    def file_entry(path):
        path = Path(path)
        return {"path": str(path), "sha256": sha256_file(path)}

    def csv_entry(path):
        entry = file_entry(path)
        entry["rows"] = sum(1 for _ in read_observation_rows(path))
        return entry

    manifest = {
        "reference": file_entry(args.reference),
        "reference_rows": reference_rows_count,
        "base_package": file_entry(args.base_package),
        "base_observations": csv_entry(args.base_observations),
    }
    if args.recovery_package:
        manifest["recovery_package"] = file_entry(args.recovery_package)
        manifest["recovery_observations"] = csv_entry(args.recovery_observations)
    if args.recovery_report:
        report = _load_json(args.recovery_report)
        manifest["recovery_report"] = file_entry(args.recovery_report)
        manifest["recovery_report"]["accepted_associations"] = sorted(
            [int(row["journey_number"]), int(row.get("candidate_track") or 0)]
            for row in report.get("associations", [])
            if row.get("applied") or row.get("decision") == "accepted")
    if args.frozen_criteria:
        manifest["frozen_criteria"] = file_entry(args.frozen_criteria)
    return manifest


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
    """La variante de recuperación debe derivar de la misma corrida base."""
    base_run = (base_package.get("run") or {}).get("run_id") or ""
    recovery_run = recovery_package.get("run") or {}
    derivation = recovery_run.get("derivation") or recovery_package.get("derivation") or {}
    parent = derivation.get("parent_run_id") or ""
    if base_run and parent and parent != base_run:
        raise ProvenanceError(
            f"el paquete de recuperación deriva de la corrida {parent}, no de {base_run}")
    if base_run and not parent and not recovery_run.get("run_id") == base_run:
        raise ProvenanceError(
            "el paquete de recuperación no registra derivación de la corrida base")


