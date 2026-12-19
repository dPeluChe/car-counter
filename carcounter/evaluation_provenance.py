"""Verificaciones de aceptación de la evaluación independiente.

Criterios congelados completos, nivel del resultado (simulación vs
aceptación), manifiesto de insumos y correspondencia del reporte de
recuperación. Separado del CLI por el límite de líneas del repo.
"""

from __future__ import annotations

import hashlib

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
    processed = tramo.get("cuadros_procesados")
    if processed is not None and run.get("processed_frames") is not None             and int(processed) != int(run["processed_frames"]):
        mismatches.append(
            f"los criterios declaran {processed} cuadros procesados y la corrida {run['processed_frames']}")
    window = tramo.get("admision_relativa")
    selection = base_package.get("selection") or {}
    admission_end = selection.get("admission_end_frame")
    if isinstance(window, (list, tuple)) and len(window) == 2 and admission_end is not None:
        if int(window[1]) != int(admission_end):
            mismatches.append(
                f"la admisión de los criterios cierra en {window[1]} y la corrida en {admission_end}")
    artifact_errors, artifact_missing = _verify_declared_artifacts(criteria)
    mismatches.extend(artifact_errors)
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
    if processed is None:
        missing.append("tramo.cuadros_procesados")
    if not (isinstance(window, (list, tuple)) and len(window) == 2):
        missing.append("tramo.admision_relativa")
    missing.extend(artifact_missing)
    agreement = criteria.get("acuerdo_humano") or {}
    return {
        "path": str(args.frozen_criteria),
        "estado": criteria.get("estado") or "",
        "firmado": bool((agreement.get("revisor") or "").strip()),
        "revisor": (agreement.get("revisor") or "").strip(),
        "fecha": (agreement.get("fecha") or "").strip(),
        "alcance": (agreement.get("alcance") or "").strip(),
        "referencia registrada": bool((criteria.get("referencia") or {}).get("sha256")),
        "verificado": not missing,
        "incompleto": missing,
    }


def _verify_declared_artifacts(criteria):
    """Huellas del perfil y del modelo declaradas en los criterios.

    Un archivo declarado cuya huella no coincide es una contradicción dura;
    un archivo ausente deja el campo incompleto y la evaluación provisional,
    porque no hay forma de saber con qué se corrió (cuarto review, P0.1).
    """
    errors, missing = [], []
    for section in ("perfil", "modelo"):
        declared = criteria.get(section) or {}
        digest = (declared.get("sha256") or "").strip()
        if not digest:
            missing.append(f"{section}.sha256")
            continue
        target = (declared.get("archivo") or "").strip()
        if not target or not Path(target).exists():
            missing.append(f"{section}.archivo verificable")
            continue
        actual = hashlib.sha256(Path(target).read_bytes()).hexdigest()
        if actual != digest:
            errors.append(
                f"el {section} declarado en los criterios no es el archivo {target}")
    return errors, missing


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
        if criteria_status.get("estado") != "acordado":
            state = criteria_status.get("estado") or "vacío"
            reasons.append(
                f"el estado de los criterios es {state!r}; la aceptación exige 'acordado'")
        if not criteria_status.get("firmado"):
            reasons.append("los criterios no tienen acuerdo humano firmado")
        if not criteria_status.get("fecha"):
            reasons.append("el acuerdo humano no registra fecha")
        if not criteria_status.get("alcance"):
            reasons.append("el acuerdo humano no registra alcance")
        if not criteria_status.get("referencia registrada"):
            reasons.append("los criterios no registran el sha256 de la referencia reconciliada")
        else:
            criteria = _load_json(criteria_path)
            expected = (criteria.get("referencia") or {}).get("sha256") or ""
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


def verify_origin_manifest(manifest_path, base_package_path, base_observations_path):
    """Huellas y conteos contra un manifiesto de origen independiente.

    El manifiesto congelado del paquete de validación registra sha256 y filas
    de las observaciones y del paquete de recorridos. En modo estricto la
    comparación precede a cualquier cálculo: un archivo recortado o
    reemplazado se rechaza antes de evaluar (cuarto review, P0.2).
    """
    manifest = _load_json(manifest_path)
    pieces = manifest.get("piezas") or {}
    problems = []
    checked = []
    for path, kind in ((base_observations_path, "observaciones"),
                       (base_package_path, "recorridos")):
        name = Path(path).name
        entry = pieces.get(name)
        if not isinstance(entry, dict) or not entry.get("sha256"):
            problems.append(f"el manifiesto no registra huella para {name}")
            continue
        digest = sha256_file(path)
        if digest != entry["sha256"]:
            problems.append(
                f"{name}: la huella no coincide con el manifiesto de origen "
                f"(archivo recortado o reemplazado)")
            continue
        checked.append(name)
        rows_expected = entry.get("filas")
        if rows_expected is not None and kind == "observaciones":
            with open(path, encoding="utf-8") as stream:
                count = sum(1 for _ in stream) - 1
            if count != int(rows_expected):
                problems.append(
                    f"{name}: {count} filas frente a las {rows_expected} del manifiesto")
        journeys_expected = entry.get("recorridos")
        if journeys_expected is not None and kind == "recorridos":
            payload = _load_json(path)
            if len(payload.get("journeys") or []) != int(journeys_expected):
                problems.append(
                    f"{name}: recorridos distintos de los {journeys_expected} del manifiesto")
    if problems:
        raise ProvenanceError(
            "la integridad contra el manifiesto de origen falló: " + "; ".join(problems))
    return {"path": str(manifest_path), "verificados": checked,
            "schema_version": manifest.get("schema_version")}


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


