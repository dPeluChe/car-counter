"""Vínculo entre una pasada y su contenido: el registro del clip sella el CSV.

El anotador sella cada guardado y el cierre; el verificador exige que el CSV
sea el último sellado y que la sesión esté cerrada (octavo review). Detalle
en docs/RESEARCH/REVIEW8_FIXES_2026_12_21.md.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from carcounter.output_guard import publish_texts

RECORD_SUFFIX = ".clip.json"
OPEN, CLOSED, DRAFT = "abierta", "cerrada", "borrador"


def record_path(annotation):
    return Path(str(annotation) + RECORD_SUFFIX)


def read_record(annotation):
    target = record_path(annotation)
    if not target.exists():
        return None
    return json.loads(target.read_text(encoding="utf-8"))


def write_record(annotation, record):
    publish_texts({record_path(annotation): json.dumps(record, ensure_ascii=False, indent=2) + "\n"})


def content_sha(annotation):
    path = Path(annotation)
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def stage_content(annotation, text):
    """Antes de reemplazar el CSV: el registro espera el contenido nuevo.

    Si el reemplazo no llega a ocurrir, el CSV sigue siendo el anterior sellado
    y al reabrir se reconoce como guardado interrumpido.
    """
    record = read_record(annotation)
    if record is None:
        return
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if record.get("csv_sha256") == digest and record.get("estado") == OPEN:
        return
    record.update(csv_sha256_anterior=record.get("csv_sha256"), csv_sha256=digest, estado=OPEN,
                  guardado_pendiente=True)
    write_record(annotation, record)


def reopen(annotation, record, *, rows, migration=""):
    """Reabre una pasada sellada: el CSV debe ser el que dejó el anotador."""
    current = content_sha(annotation)
    pending_save = record.get("guardado_pendiente") is True
    if current is None and record.get("csv_sha256") and not pending_save:
        raise ValueError(
            f"falta {annotation} y su registro sella un contenido: restaura el CSV junto a "
            f"{record_path(annotation).name}; el registro se conserva sin cambios")
    if "csv_sha256" not in record:
        if rows and not migration:
            raise ValueError(
                f"{annotation} tiene {rows} vehículos sin sello de contenido; confirma que son "
                "los de esta pasada con --migrate-clip-record \"quién y por qué\"")
        if rows:
            record["migracion_contenido"] = {"motivo": migration, "vehiculos_previos": rows,
                                             "csv_sha256": current, "fecha": _now()}
    elif (pending_save and current == record.get("csv_sha256_anterior")
          and current != record["csv_sha256"]):
        record["guardados_interrumpidos"] = record.get("guardados_interrumpidos", 0) + 1
    elif current != record["csv_sha256"]:
        if not migration:
            raise ValueError(
                f"{annotation} no es el contenido que guardó el anotador (copia o sustitución "
                "externa); recupera el original o declara el cambio con --migrate-clip-record")
        record.setdefault("cambios_declarados", []).append(
            {"motivo": migration, "csv_sha256_sellado": record["csv_sha256"],
             "csv_sha256": current, "fecha": _now()})
        record["procedencia"] = "declarada"
    record.update(csv_sha256=current, csv_sha256_anterior=None, estado=OPEN,
                  guardado_pendiente=False)
    write_record(annotation, record)
    return record


def close(annotation, pending=()):
    """Cierre de la sesión: completa solo sin pendientes; si no, queda como borrador."""
    record = read_record(annotation)
    if record is None:
        return None
    if content_sha(annotation) != record.get("csv_sha256"):
        raise ValueError(f"{annotation} cambió fuera del anotador: no se cierra la pasada")
    pending = [dict(item) for item in pending]
    record.update(estado=DRAFT if pending else CLOSED, cerrada_en=_now(), pendientes=pending,
                  csv_sha256_anterior=None, guardado_pendiente=False)
    write_record(annotation, record)
    return record


def check_closed(annotation):
    """Registro de una pasada lista para reconciliar; ValueError si no lo está."""
    record = read_record(annotation)
    if record is None:
        raise ValueError(f"{annotation} no tiene registro de clip ({record_path(annotation).name})")
    if "csv_sha256" not in record:
        raise ValueError(f"{annotation} no tiene sello de contenido: reábrela con el anotador")
    if content_sha(annotation) != record["csv_sha256"]:
        raise ValueError(f"{annotation} no es el contenido que selló el anotador")
    if record.get("estado") == DRAFT:
        detail = "; ".join(f"{item['key']} ({', '.join(item['reasons'][:2])})"
                           for item in record.get("pendientes", [])[:3])
        raise ValueError(f"{annotation} se cerró como borrador con pendientes: {detail}; "
                         "reábrela y resuélvelos")
    if record.get("estado") != CLOSED:
        raise ValueError(f"{annotation} tiene la sesión abierta o interrumpida: ciérrala "
                         "desde el anotador con q")
    return record
