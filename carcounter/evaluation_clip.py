"""Identidad del clip anotado: la huella manda, las dimensiones no identifican un video."""

from __future__ import annotations

import json
from pathlib import Path

from carcounter.journey_provenance import ProvenanceError, sha256_file

CLIP_SUFFIXES = (".mp4", ".avi", ".mov", ".mkv")
RECORD_SUFFIX = ".clip.json"


def manifest_paths(origin_manifests):
    """Manifiestos a verificar; uno solo arrastra su complementario si existe."""
    manifests = [str(path) for path in origin_manifests or []]
    if len(manifests) == 1:
        complementary = Path(manifests[0]).with_name("manifiesto-complementario.json")
        if complementary.exists():
            manifests.append(str(complementary))
    return manifests


def registered_clips(manifests):
    """Piezas de video con huella: {sha256: ruta junto a su manifiesto}."""
    clips = {}
    for manifest in manifests:
        pieces = json.loads(Path(manifest).read_text(encoding="utf-8")).get("piezas") or {}
        for name, entry in pieces.items():
            if Path(name).suffix.lower() in CLIP_SUFFIXES and isinstance(entry, dict) \
                    and entry.get("sha256"):
                clips[entry["sha256"]] = Path(manifest).parent / name
    return clips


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
    registered = registered_clips(manifests)
    if clip is None:
        present = [path for path in registered.values() if path.exists()]
        if len(present) != 1:
            return None
        clip = present[0]
    record = {"path": str(clip), **clip_identity(clip),
              "verificado": False}
    if registered:
        if record["sha256"] not in registered:
            raise ProvenanceError(
                f"el clip {clip} no es el que registra el manifiesto de origen: "
                "la huella no coincide")
        record.update(verificado=True, pieza=registered[record["sha256"]].name)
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
        issues.append("el manifiesto de origen no registra la huella del clip")
    annotated = ((criteria or {}).get("referencia") or {}).get("clip_sha256") or ""
    if not annotated:
        issues.append("los criterios no registran referencia.clip_sha256: "
                      "no consta qué clip vieron las dos pasadas")
    elif annotated != clip["sha256"]:
        issues.append("la referencia se reconcilió sobre otro clip")
    return issues


def record_annotation_clip(annotation_path, video_path):
    """Deja junto a la pasada la huella del clip y rechaza retomarla con otro."""
    target = Path(str(annotation_path) + RECORD_SUFFIX)
    identity = clip_identity(video_path)
    if target.exists():
        previous = json.loads(target.read_text(encoding="utf-8"))
        if previous.get("sha256") != identity["sha256"]:
            raise ValueError(f"la pasada se empezó con otro clip ({target}): no se puede mezclar")
        return previous
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(identity, indent=2) + "\n", encoding="utf-8")
    return identity
