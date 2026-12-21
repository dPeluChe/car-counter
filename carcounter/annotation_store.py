"""Modelo y almacenamiento de la referencia humana del minuto reservado.

Una fila por vehículo en el formato de `referencia-pasada-N.csv`. El almacén
escribe atómico después de cada marca: un cierre accidental no pierde trabajo.
Nada aquí lee resultados del sistema: la anotación es ciega por diseño.
"""

from __future__ import annotations

import csv
import io
from pathlib import Path

from carcounter.annotation_seal import stage_content

REFERENCE_FIELDS = [
    "clave", "grupo_eps", "clase_visible", "acceso", "carril", "cuadro_entrada",
    "puntos_control", "destino", "cuadro_salida", "cuadro_fin",
    "entrada_limitrofe", "indeterminado", "notas",
]

GROUPS = ["ligeros", "pesados", "dos_ruedas"]
VISIBLE_CLASSES = ["auto", "van", "combi", "pickup", "moto", "remolque", "otro"]


def empty_vehicle(key, access="Oeste"):
    return {
        "key": key, "group": "ligeros", "visible_class": "auto", "access": access, "lane": "",
        "entry_frame": None, "control_points": [], "destination": "", "exit_frame": None,
        "end_frame": None, "borderline": False, "indeterminate": False, "notes": "",
    }


def _yesno(value):
    return "si" if value else ""


def _bool(value):
    return str(value or "").strip().lower() in ("si", "sí", "yes", "true", "1")


def control_points_to_text(points):
    return ";".join(
        f"{point['frame']}:{point['x']:g}:{point['y']:g}" for point in points)


def control_points_from_text(text):
    points = []
    for chunk in str(text or "").split(";"):
        chunk = chunk.strip()
        if not chunk:
            continue
        frame, x, y = chunk.split(":")
        points.append({"frame": int(frame), "x": float(x), "y": float(y)})
    return points


def vehicle_to_row(vehicle):
    return {
        "clave": vehicle["key"],
        "grupo_eps": vehicle["group"],
        "clase_visible": vehicle["visible_class"],
        "acceso": vehicle["access"],
        "carril": vehicle.get("lane", ""),
        "cuadro_entrada": vehicle["entry_frame"] if vehicle["entry_frame"] is not None else "",
        "puntos_control": control_points_to_text(vehicle["control_points"]),
        "destino": vehicle["destination"],
        "cuadro_salida": vehicle["exit_frame"] if vehicle["exit_frame"] is not None else "",
        "cuadro_fin": vehicle["end_frame"] if vehicle["end_frame"] is not None else "",
        "entrada_limitrofe": _yesno(vehicle["borderline"]),
        "indeterminado": _yesno(vehicle["indeterminate"]),
        "notas": vehicle.get("notes", ""),
    }


def row_to_vehicle(row):
    entry = row.get("cuadro_entrada")
    exit_frame = row.get("cuadro_salida")
    end_frame = row.get("cuadro_fin")
    return {
        "key": row["clave"],
        "group": row.get("grupo_eps") or "ligeros",
        "visible_class": row.get("clase_visible") or "auto",
        "access": row.get("acceso") or "Oeste",
        "lane": row.get("carril", ""),
        "entry_frame": int(entry) if entry not in ("", None) else None,
        "control_points": control_points_from_text(row.get("puntos_control")),
        "destination": row.get("destino", ""),
        "exit_frame": int(exit_frame) if exit_frame not in ("", None) else None,
        "end_frame": int(end_frame) if end_frame not in ("", None) else None,
        "borderline": _bool(row.get("entrada_limitrofe")),
        "indeterminate": _bool(row.get("indeterminado")),
        "notes": row.get("notas", ""),
    }


def load_annotations(path):
    path = Path(path)
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        missing = {"clave"} - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f"{path} no es una referencia de anotación válida")
        return [row_to_vehicle(row) for row in reader if row.get("clave")]


def save_annotations(path, vehicles):
    """Escritura atómica y sellada: el registro del clip conoce el contenido nuevo."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=REFERENCE_FIELDS)
    writer.writeheader()
    for vehicle in vehicles:
        writer.writerow(vehicle_to_row(vehicle))
    text = buffer.getvalue()
    stage_content(path, text)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", newline="", encoding="utf-8") as stream:
        stream.write(text)
    temporary.replace(path)
