"""Verificaciones de aceptación de la evaluación independiente.

Criterios congelados completos, nivel del resultado (simulación vs
aceptación), manifiesto de insumos y correspondencia del reporte de
recuperación. Separado del CLI por el límite de líneas del repo.
"""

from __future__ import annotations

import hashlib

import json
from pathlib import Path

from carcounter.calibrated_copy import same_file
from carcounter.evaluation_associations import applied_links
from carcounter.journey_provenance import ProvenanceError, sha256_file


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
    if processed is not None and run.get("processed_frames") is not None \
            and int(processed) != int(run["processed_frames"]):
        mismatches.append(
            f"los criterios declaran {processed} cuadros procesados y la corrida {run['processed_frames']}")
    window = tramo.get("admision_relativa")
    selection = base_package.get("selection") or {}
    admission_end = selection.get("admission_end_frame")
    clip = run.get("processed_frames")
    if isinstance(window, (list, tuple)) and len(window) == 2:
        if admission_end is not None and int(window[1]) != int(admission_end):
            mismatches.append(
                f"la admisión de los criterios cierra en {window[1]} y la corrida en {admission_end}")
        # ambos extremos: la ventana relativa empieza en el primer cuadro del
        # clip y no se sale del procesado, incluido el último cuadro
        if int(window[0]) != 1:
            mismatches.append(
                f"la admisión de los criterios empieza en {window[0]}: la ventana "
                "relativa del tramo empieza en el cuadro 1 del clip")
        if clip is not None and not 1 <= int(window[1]) <= int(clip):
            mismatches.append(
                f"la admisión cierra en {window[1]} fuera del clip procesado de {clip} cuadros")
    followup = tramo.get("seguimiento_relativo")
    if isinstance(followup, (list, tuple)) and len(followup) == 2 and isinstance(window, (list, tuple)) and len(window) == 2:
        if int(followup[0]) != int(window[1]) + 1:
            mismatches.append(
                f"el seguimiento empieza en {followup[0]} y la admisión cierra en {window[1]}: "
                "las ventanas del tramo son contiguas por diseño")
        followup_frames = selection.get("followup_frames")
        if followup_frames is not None and int(followup[1]) != int(window[1]) + int(followup_frames):
            mismatches.append(
                f"el seguimiento cierra en {followup[1]} y la corrida extrajo exactamente "
                f"hasta el {int(window[1]) + int(followup_frames)}: el último cuadro no concilia")
        if clip is not None and not 1 <= int(followup[1]) <= int(clip):
            mismatches.append(
                f"el seguimiento cierra en {followup[1]} fuera del clip de {clip} cuadros")
    # el modelo declarado contra el que la corrida usó de verdad: la huella del
    # archivo declarado solo prueba que ese archivo existe, no que lo ejecutó
    signature = run.get("cache_signature") or {}
    model_sha = (criteria.get("modelo") or {}).get("sha256")
    signature_sha = signature.get("model_sha256")
    if model_sha and signature_sha and model_sha != signature_sha:
        mismatches.append(
            "el modelo de los criterios no es el que registró la corrida en su firma de caché")
    # el perfil declarado contra la configuración efectiva congelada en la corrida
    snapshot = run.get("config_snapshot") or {}
    profile_info = criteria.get("perfil") or {}
    profile_path = profile_info.get("archivo")
    if snapshot and profile_path:
        try:
            declared_profile = _load_json(profile_path)
        except (OSError, ValueError, KeyError, json.JSONDecodeError):
            declared_profile = None
        if declared_profile is None or not isinstance(declared_profile, dict):
            mismatches.append(
                "el perfil declarado no es una configuración legible: no puede ser "
                "la que la corrida congeló")
        else:
            # todas las llaves de ambos lados; el video se contrasta por huella
            diffs = [
                key for key in sorted((set(declared_profile) | set(snapshot)) - {"video_path"})
                if json.dumps(declared_profile.get(key), sort_keys=True)
                != json.dumps(snapshot.get(key), sort_keys=True)
            ]
            if diffs:
                mismatches.append(
                    "el perfil declarado no es la configuración que la corrida congeló: "
                    + ", ".join(diffs[:4]))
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
    if not (isinstance(followup, (list, tuple)) and len(followup) == 2):
        missing.append("tramo.seguimiento_relativo")
    for name, value in (("run.video_sha256", run.get("video_sha256")),
                        ("run.start_frame", run.get("start_frame")),
                        ("run.processed_frames", clip),
                        ("selection.admission_end_frame", admission_end),
                        ("selection.followup_frames", selection.get("followup_frames")),
                        ("run.cache_signature.model_sha256", signature_sha)):
        if value in (None, ""):
            missing.append(name)
    if not model_sha:
        missing.append("modelo.sha256")
    if not snapshot:
        missing.append("run.config_snapshot")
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


def _evaluation_manifest(args, reference_rows_count, base_rows_count, recovery_rows_count=0,
                         clip=None):
    """Huellas, conteos e identificadores de todo insumo de la evaluación.

    El manifiesto es la ficha de la medición: cualquier mezcla o recorte
    posterior se detecta comparando contra él (tercer review, punto 6).
    """
    def file_entry(path):
        path = Path(path)
        return {"path": str(path), "sha256": sha256_file(path)}

    manifest = {
        "reference": file_entry(args.reference),
        "reference_rows": reference_rows_count,
        "base_package": file_entry(args.base_package),
        "base_observations": {**file_entry(args.base_observations), "rows": base_rows_count},
    }
    if clip:
        manifest["clip"] = clip
    if args.recovery_package:
        manifest["recovery_package"] = file_entry(args.recovery_package)
        manifest["recovery_observations"] = {
            **file_entry(args.recovery_observations), "rows": recovery_rows_count}
    if args.recovery_report:
        report = _load_json(args.recovery_report)
        manifest["recovery_report"] = file_entry(args.recovery_report)
        manifest["recovery_report"]["accepted_associations"] = sorted(
            [number, candidate] for number, (_ended, candidate) in applied_links(report).items())
    if args.frozen_criteria:
        manifest["frozen_criteria"] = file_entry(args.frozen_criteria)
    return manifest


def verify_origin_manifest(manifest_path, base_package_path, base_observations_path,
                           require_inputs=True):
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
            if require_inputs:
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
    # cobertura completa: las demás piezas que existen junto al manifiesto se
    # verifican también — dos entradas correctas no prueban el resto del paquete
    base_dir = Path(manifest_path).parent
    skipped = []
    evaluated = {Path(path).name: path for path in (base_observations_path, base_package_path)}
    for name, entry in sorted(pieces.items()):
        if not isinstance(entry, dict) or not entry.get("sha256"):
            continue
        target = base_dir / name
        if name in checked and (not target.exists() or same_file(target, evaluated[name])):
            continue
        if not target.exists():
            skipped.append(name)
            continue
        if sha256_file(target) != entry["sha256"]:
            raise ProvenanceError(
                f"la integridad contra el manifiesto de origen falló: {name} "
                "no coincide con la huella registrada")
        if name not in checked:
            checked.append(name)
    return {"path": str(manifest_path), "verificados": checked,
            "ausentes": skipped,
            "schema_version": manifest.get("schema_version")}
