"""Identidad del clip anotado: la huella manda, las dimensiones no identifican un video."""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

from carcounter.annotation_seal import OPEN, RECORD_SUFFIX, content_sha, reopen, write_record
from carcounter.evaluation_manifests import hashed_pieces, load_manifest, plan_manifests
from carcounter.journey_provenance import ProvenanceError, sha256_file

CLIP_SUFFIXES = (".mp4", ".avi", ".mov", ".mkv")


def is_clip(name):
    return Path(name).suffix.lower() in CLIP_SUFFIXES


def package_clip(manifests):
    """El único video con huella del paquete: (ruta, sha256, manifiesto), o None.

    Dos videos distintos no dicen cuál es el tramo, vengan del paquete o de un
    auxiliar: se rechaza en vez de elegir.
    """
    found, digests = None, set()
    for manifest in manifests.paths:
        for name, digest in hashed_pieces(load_manifest(manifest)).items():
            if not is_clip(name):
                continue
            digests.add(digest)
            if found is None and manifest in manifests.package:
                found = (Path(manifest).parent / name, digest, manifest)
    if len(digests) > 1:
        raise ProvenanceError(
            "los manifiestos registran más de un video: el clip del tramo no es inequívoco")
    return found


def clip_identity(path):
    import cv2
    capture = cv2.VideoCapture(str(path))
    try:
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
    finally:
        capture.release()
    if width < 1 or height < 1:
        raise ValueError(f"no se pudo leer el clip {path}")
    return {"sha256": sha256_file(path), "width": width, "height": height, "frames": frames}


def resolve_clip(clip, manifests, *, total_frames=None):
    """Clip que usará la evaluación: el indicado o, sin él, la pieza del manifiesto.

    Una copia idéntica en otra ruta es el mismo clip; otro video con las mismas
    dimensiones y cuadros no lo es.
    """
    registered = package_clip(manifests)
    if clip is None:
        if registered is None or not registered[0].exists():
            return None
        clip = registered[0]
    record = {"path": str(clip), **clip_identity(clip), "verificado": False}
    if registered:
        piece, digest, manifest = registered
        if record["sha256"] != digest:
            raise ProvenanceError(
                f"el clip {clip} no es el que registra el manifiesto de origen: "
                "la huella no coincide")
        record.update(verificado=True, pieza=piece.name, manifiesto=manifest)
    if total_frames and record["frames"] != int(total_frames):
        raise ProvenanceError(
            f"el clip tiene {record['frames']} cuadros y el paquete registra "
            f"{total_frames}: no son el mismo tramo")
    return record


def clip_acceptance_issues(clip, criteria):
    """Motivos por los que el clip no permite un resultado de aceptación."""
    if clip is None:
        return ["falta el clip anotado: no se verificó contra qué video se anotó"]
    issues = []
    if not clip["verificado"]:
        issues.append("el paquete de origen no registra la huella del clip")
    annotated = ((criteria or {}).get("referencia") or {}).get("clip_sha256") or ""
    if not annotated:
        issues.append("los criterios no registran referencia.clip_sha256: "
                      "no consta qué clip vieron las dos pasadas")
    elif annotated != clip["sha256"]:
        issues.append("la referencia se reconcilió sobre otro clip")
    return issues


def _annotated_rows(path):
    """Filas con algún dato; una plantilla solo con encabezado no tiene ninguna."""
    path = Path(path)
    if not path.exists():
        return 0
    with path.open(newline="", encoding="utf-8-sig") as stream:
        rows = list(csv.reader(stream))
    return sum(any(cell.strip() for cell in row) for row in rows[1:])


def segment_bounds(package):
    """Fin de admisión y cuadros del tramo: los mismos al verificar y al evaluar."""
    selection = package.get("selection") or {}
    run = package.get("run") or {}
    total = run.get("processed_frames") or run.get("requested_max_frames")
    return {"admission_end": selection.get("admission_end_frame"),
            "total_frames": int(total) if total else None}


def expected_clip_sha(journey_package=None, origin_manifest=None):
    """Huella oficial del clip: la del manifiesto dado o la del que acompaña al paquete."""
    if origin_manifest is None and journey_package is not None:
        beside = Path(journey_package).with_name("manifiesto.json")
        origin_manifest = beside if beside.exists() else None
    if origin_manifest is None:
        return None
    registered = package_clip(plan_manifests([origin_manifest]))
    if registered is None:
        raise ValueError(f"{origin_manifest} no registra la huella del clip")
    return registered[1]


def record_annotation_clip(annotation_path, video_path, *, expected_sha=None, migration=None):
    """Deja junto a la pasada la huella del clip y rechaza retomarla con otro.

    Solo una pasada sin marcas demuestra con qué clip empezó. Para una que ya
    tiene filas hace falta ``migration``, y la huella queda como declarada.
    """
    target = Path(str(annotation_path) + RECORD_SUFFIX)
    identity = clip_identity(video_path)
    if expected_sha and identity["sha256"] != expected_sha:
        raise ValueError(f"{video_path} no es el clip que registra el manifiesto del paquete")
    if target.exists():
        previous = json.loads(target.read_text(encoding="utf-8"))
        if previous.get("sha256") != identity["sha256"]:
            raise ValueError(f"la pasada se empezó con otro clip ({target}): no se puede mezclar")
        return reopen(annotation_path, previous, rows=_annotated_rows(annotation_path),
                      migration=(migration or "").strip())
    rows = _annotated_rows(annotation_path)
    migration = (migration or "").strip()
    if rows and not migration:
        raise ValueError(
            f"{annotation_path} ya tiene {rows} vehículos y no registra con qué clip se anotó; "
            "confírmalo con --migrate-clip-record \"quién y por qué\" o empieza un archivo nuevo")
    identity["procedencia"] = "declarada" if rows else "registrada_al_iniciar"
    identity["pieza_verificada"] = bool(expected_sha)
    if rows:
        identity["migracion"] = {
            "motivo": migration, "vehiculos_previos": rows,
            "csv_sha256": sha256_file(annotation_path),
            "fecha": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    identity.update(csv_sha256=content_sha(annotation_path), estado=OPEN)
    target.parent.mkdir(parents=True, exist_ok=True)
    write_record(annotation_path, identity)
    return identity
