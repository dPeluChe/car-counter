"""Verificación de procedencia antes de auditar, generar medios o decidir."""

from __future__ import annotations

import hashlib
from collections import defaultdict
from pathlib import Path


class ProvenanceError(ValueError):
    """Cruce de archivos de corridas incompatibles."""


def sha256_file(path, chunk=1024 * 1024):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while True:
            data = stream.read(chunk)
            if not data:
                break
            digest.update(data)
    return digest.hexdigest()


def _same_path(expected, actual):
    if not expected or not actual:
        return True
    try:
        return Path(expected).resolve() == Path(actual).resolve()
    except OSError:
        return str(expected) == str(actual)


def _canonical_json(value):
    import json
    return json.dumps(value or {}, ensure_ascii=False, sort_keys=True, default=str)


def validate_audit_inputs(package, rows, *, video_path=None, identity_report=None,
                          candidate_package=None, observations_path=None,
                          package_path=None, config=None, allow_unprovenanced=False,
                          require_coverage=False):
    """Rechaza cruces de corridas antes de calcular, exportar o guardar decisiones.

    Devuelve el estado por insumo con el modo aplicado. El formato histórico sin
    firma solo se acepta con ``allow_unprovenanced`` y queda rotulado como legacy.
    """
    errors = []
    warnings = []
    run = package.get("run") or {}
    package_run_id = run.get("run_id") or ""

    row_runs = {row.get("run_id") for row in rows if row.get("run_id")}
    if len(row_runs) > 1:
        errors.append(f"las observaciones mezclan varias corridas: {sorted(row_runs)}")
    elif row_runs and package_run_id and row_runs != {package_run_id}:
        errors.append(
            f"las observaciones ({sorted(row_runs)[0]}) no corresponden al paquete ({package_run_id})")

    unsigned = not row_runs or not package_run_id
    mode = "strict"
    if unsigned:
        if allow_unprovenanced:
            mode = "legacy"
            warnings.append("insumos sin firma de corrida aceptados en modo explícito y trazable")
        else:
            errors.append(
                "observaciones o paquete sin run_id de corrida; "
                "el formato histórico requiere --allow-unprovenanced")

    offsets = {row["source_frame"] - row["frame"] for row in rows if row.get("source_frame")}
    start_frame = run.get("start_frame")
    if len(offsets) > 1:
        errors.append("las observaciones tienen desplazamientos de cuadro inconsistentes")
    elif offsets and start_frame not in (None, ""):
        offset_start = offsets.pop() + 1
        if offset_start != int(start_frame):
            errors.append(
                f"el desplazamiento de las observaciones (inicio {offset_start}) "
                f"no coincide con start_frame del paquete ({start_frame})")
    elif not offsets:
        warnings.append("las observaciones no traen source_frame; desplazamiento no verificado")

    processed = run.get("processed_frames")
    if processed not in (None, "") and rows:
        last = max(int(row["frame"]) for row in rows)
        if last > int(processed):
            errors.append(
                f"las observaciones llegan al cuadro {last} pero la corrida procesó {processed}")

    if require_coverage:
        package_journeys = {int(journey["journey_number"]): journey
                            for journey in package.get("journeys", [])}
        rows_by_journey = defaultdict(list)
        for row in rows:
            if row.get("journey_number") not in (None, ""):
                rows_by_journey[int(row["journey_number"])].append(int(row["frame"]))
        row_journeys = set(rows_by_journey)
        missing = sorted(set(package_journeys) - row_journeys)
        foreign = sorted(row_journeys - set(package_journeys))
        if missing:
            errors.append(
                f"las observaciones no cubren {len(missing)} recorridos del paquete "
                f"({missing[:5]}{'...' if len(missing) > 5 else ''}): archivo recortado o ajeno")
        if foreign:
            errors.append(
                f"las observaciones numeran recorridos ajenos al paquete "
                f"({foreign[:5]}{'...' if len(foreign) > 5 else ''})")
        shortened = []
        for number, journey in sorted(package_journeys.items()):
            exit_frame = journey.get("exit_frame")
            if exit_frame in (None, "") or number not in rows_by_journey:
                continue
            if max(rows_by_journey[number]) < int(exit_frame):
                shortened.append(number)
        if shortened:
            errors.append(
                f"las observaciones terminan antes de la salida en los recorridos "
                f"{shortened[:5]}{'...' if len(shortened) > 5 else ''}: archivo recortado")

    video_status = "no_verificado"
    video_expected = run.get("video_sha256") or ""
    if video_path:
        if video_expected:
            if not Path(video_path).is_file():
                errors.append(f"el video no existe: {video_path}")
            elif sha256_file(video_path) != video_expected:
                errors.append("el video no corresponde a la corrida (sha256 distinto)")
            else:
                video_status = "verificado"
        else:
            warnings.append("el paquete no registra video_sha256; el video queda sin verificar")

    if identity_report:
        inputs = (identity_report.get("raw") or {}).get("inputs") or {}
        for key, actual in (("observations", observations_path), ("journey_package", package_path)):
            expected = inputs.get(key)
            if expected and actual and not _same_path(expected, actual):
                errors.append(f"el reporte de identidad se generó con otro {key}: {expected}")
            elif not expected:
                warnings.append(f"el reporte de identidad no registra su {key} de origen")

    derivation_main = (run.get("derivation") or package.get("derivation") or {})
    applied = [row for row in derivation_main.get("associations") or [] if row.get("applied")]
    if applied:
        derived_kinds = {row.get("kind", "original") for row in rows} - {"original"}
        if not derived_kinds:
            errors.append(
                "el paquete registra enlaces aplicados pero las observaciones no tienen "
                "filas derivadas: es el CSV de la corrida base, no el de la variante")

    snapshot = run.get("config_snapshot")
    if config is not None:
        if snapshot:
            different = [
                key for key in snapshot
                if _canonical_json(config.get(key)) != _canonical_json(snapshot.get(key))
            ]
            if different:
                errors.append(
                    f"el perfil no es el de la corrida; difieren: {sorted(different)}")
        elif allow_unprovenanced:
            warnings.append("la corrida no registra config_snapshot; perfil sin verificar")
        else:
            errors.append(
                "la corrida no registra config_snapshot; "
                "el formato histórico requiere --allow-unprovenanced")

    if candidate_package:
        derivation = ((candidate_package.get("run") or {}).get("derivation")
                      or candidate_package.get("derivation"))
        if derivation:
            parent = derivation.get("parent_run_id") or ""
            if parent and package_run_id and parent != package_run_id:
                errors.append(
                    f"el paquete candidato deriva de la corrida {parent}, no de {package_run_id}")
        elif allow_unprovenanced:
            warnings.append("paquete candidato sin derivación registrada, aceptado en modo explícito")
        else:
            errors.append(
                "el paquete candidato no registra corrida madre, parámetros ni asociaciones; "
                "el formato histórico requiere --allow-unprovenanced")

    if errors:
        raise ProvenanceError("; ".join(errors))
    return {
        "mode": mode,
        "run_id": package_run_id,
        "observations_run_ids": sorted(row_runs),
        "video": video_status,
        "unsigned_inputs": bool(unsigned),
        "warnings": warnings,
    }
