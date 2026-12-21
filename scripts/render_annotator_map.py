"""Genera el plano neutral del anotador: líneas de entrada/salida sobre un cuadro.

El plano es material de anotación, no una predicción: muestra dónde están
definidas las líneas de cruce que el anotador debe usar, sin ningún resultado
del sistema. También exporta la geometría sola (sin recorridos ni eventos)
para que la herramienta de anotación pueda dibujar las mismas líneas con
``--zones`` sin tocar el paquete de resultados.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2
import numpy as np

from carcounter.draw_utils import TextStyler
from carcounter.flight_workspace import annotation_inputs, exit_destinations
from carcounter.street_marks import mark_code, travel_direction

ENTRY_COLOR = (60, 200, 60)
EXIT_COLORS = [(220, 90, 230), (40, 150, 255), (255, 190, 60), (60, 230, 230), (90, 90, 255),
               (200, 255, 120), (255, 120, 160)]


def zone_geometry(package, minute_exits=None):
    """Geometría neutral del paquete: zonas con su rol, nada de resultados.

    ``minute_exits`` limita las salidas; sin él van todas las del perfil.
    """
    snapshot = (package.get("run") or {}).get("config_snapshot") or {}
    zones = snapshot.get("zones") or {}
    roles = snapshot.get("zone_roles") or {}
    marks = {mark_code(mark): mark for mark in (snapshot.get("street_marks") or {}).get("marks", [])}
    access = (package.get("selection") or {}).get("access")
    entries = []
    exits = []
    for name, role_info in sorted(roles.items()):
        points = zones.get(name)
        if not points:
            continue
        label = (role_info.get("access") or name).strip()
        item = {"zone": name, "label": label, "points": points}
        if name in marks:
            item["mark"] = marks[name]
        if role_info.get("role") == "entry" and access in (None, "all", label):
            entries.append(item)
        elif role_info.get("role") == "exit" and (minute_exits is None or label in minute_exits):
            exits.append(item)
    return {"entries": entries, "exits": exits}


def ring_center(geometry):
    """Centro aproximado de la glorieta: centroide de todos los vértices.

    La línea de cruce acordada de cada zona es el borde del polígono más
    cercano a este centro: la bocacalle física donde la calle se abre al
    anillo. No usa ningún resultado del sistema.
    """
    points = [point for item in geometry["entries"] + geometry["exits"]
              for point in item["points"]]
    if not points:
        return None
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    return (sum(xs) / len(xs), sum(ys) / len(ys))


def crossing_edge(points, center):
    """Borde del polígono más cercano al centro: la línea de la bocacalle.

    Devuelve el par de vértices del borde y su punto medio; la regla
    congelada de anotación mide el cruce sobre este borde, no sobre el
    polígono entero.
    """
    if center is None or len(points) < 2:
        return None
    best = None
    count = len(points)
    for index in range(count):
        a, b = points[index], points[(index + 1) % count]
        middle = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
        distance = ((middle[0] - center[0]) ** 2 + (middle[1] - center[1]) ** 2) ** 0.5
        if best is None or distance < best[0]:
            best = (distance, (a, b), middle)
    if best is None:
        return None
    return {"edge": best[1], "middle": best[2]}


def _outward(edge, center):
    """Normal unitaria del borde, del anillo hacia la calle."""
    (ax, ay), (bx, by) = edge
    length = max(((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5, 1.0)
    nx, ny = (by - ay) / length, (ax - bx) / length
    middle = ((ax + bx) / 2.0, (ay + by) / 2.0)
    away = (middle[0] - center[0]) * nx + (middle[1] - center[1]) * ny
    return (nx, ny) if away >= 0 else (-nx, -ny)


def _badge(canvas, position, text, color):
    cv2.circle(canvas, position, 19, (20, 20, 20), -1)
    cv2.circle(canvas, position, 19, color, 3)
    scale = 0.8 if len(text) == 1 else 0.6
    (width, height), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 2)
    cv2.putText(canvas, text, (position[0] - width // 2, position[1] + height // 2),
                cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 2)


def _draw_zone(canvas, item, color, center, direction, code):
    """Polígono fino, borde de cruce grueso, flecha de marcha y la tecla del anotador."""
    if "mark" in item:
        a, b = item["mark"]["line"]
        x, y = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        ux, uy = travel_direction(item["mark"])
        if direction == "entry":
            ux, uy = -ux, -uy
    else:
        cv2.polylines(canvas, [np.array(item["points"], dtype=np.int32)], True, color, 1)
        crossing = crossing_edge(item["points"], center)
        a, b = crossing["edge"]
        x, y = crossing["middle"]
        ux, uy = _outward(crossing["edge"], center)
    outside = (int(x + ux * 45), int(y + uy * 45))
    inside = (int(x - ux * 35), int(y - uy * 35))
    tail, tip = (outside, inside) if direction == "entry" else (inside, outside)
    cv2.line(canvas, (int(a[0]), int(a[1])), (int(b[0]), int(b[1])), color, 5)
    cv2.arrowedLine(canvas, tail, tip, color, 2, tipLength=0.2)
    _badge(canvas, (int(x + ux * 72), int(y + uy * 72)), code, color)


def _code(item, key):
    return mark_code(item["mark"]) if "mark" in item else key


def _draw_legend(canvas, rows):
    widths = [cv2.getTextSize(f"{code}  {TextStyler.ascii_text(text)}", cv2.FONT_HERSHEY_SIMPLEX, 0.72, 2)[0][0]
              for code, text, _color in rows]
    cv2.rectangle(canvas, (0, 0), (max([470] + [width + 76 for width in widths]), 62 + 34 * len(rows)),
                  (20, 20, 20), -1)
    cv2.putText(canvas, "Bordes de cruce (centro del vehiculo)", (14, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.68, (255, 255, 255), 2)
    for index, (mark, text, color) in enumerate(rows):
        y = 68 + 34 * index
        cv2.line(canvas, (14, y - 7), (48, y - 7), color, 6)
        cv2.putText(canvas, f"{mark}  {TextStyler.ascii_text(text)}", (62, y),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.72, (255, 255, 255), 2)


def render_map(frame, geometry, keys=None):
    """Líneas sobre el cuadro; ``keys`` es {salida: tecla} del anotador."""
    canvas = frame.copy()
    center = ring_center(geometry)
    rows = []
    for item in geometry["entries"]:
        code = _code(item, "E")
        _draw_zone(canvas, item, ENTRY_COLOR, center, "entry", code)
        rows.append((code, f"ENTRADA {item['label']}", ENTRY_COLOR))
    exits = []
    for index, item in enumerate(geometry["exits"]):
        exits.append(((keys or {}).get(item["label"], str(index + 1)), item))
    for index, (key, item) in enumerate(sorted(exits, key=lambda pair: pair[0])):
        color = EXIT_COLORS[index % len(EXIT_COLORS)]
        code = _code(item, key)
        _draw_zone(canvas, item, color, center, "exit", code)
        legend = f"SALIDA {item['label']}" + (f" (tecla {key})" if "mark" in item else "")
        rows.append((code, legend, color))
    _draw_legend(canvas, rows)
    return canvas


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", metavar="CLIENT/PROJECT/FLIGHT",
                        help="vuelo: con --review deja el plano junto a las pasadas")
    parser.add_argument("--review", help="paquete de anotación enlazado en reviews/ del vuelo")
    parser.add_argument("--package", help="recorridos.json del minuto (solo se lee la geometria)")
    parser.add_argument("--clip", help="minuto-reservado.mp4")
    parser.add_argument("--frame", type=int, default=900, help="cuadro del clip para el plano")
    parser.add_argument("--output", help="plano-lineas.png de salida")
    parser.add_argument("--zones-out", help="exporta la geometria neutral en JSON")
    parser.add_argument("--exits", help="solo estas salidas, separadas por coma; por defecto, todas")
    args = parser.parse_args(argv)
    if args.project:
        if not args.review or args.package or args.clip or args.output:
            parser.error("--project requiere --review y no admite --package, --clip ni --output")
        try:
            clip, package, target = annotation_inputs(args.project, args.review, 1)
        except (OSError, ValueError) as error:
            parser.error(str(error))
        args.clip, args.package = str(clip), str(package)
        args.output = str(target.with_name("plano-lineas.png"))
    elif not (args.package and args.clip and args.output):
        parser.error("se requieren --package, --clip y --output, o --project con --review")
    return args


def main(argv=None):
    args = parse_args(argv)
    package = json.loads(Path(args.package).read_text(encoding="utf-8"))
    exits = {part.strip() for part in args.exits.split(",") if part.strip()} if args.exits else None
    geometry = zone_geometry(package, exits)
    if not geometry["entries"] or not geometry["exits"]:
        print("error: el paquete no registra zonas de entrada y salida", file=sys.stderr)
        return 2
    keys = {name: key for key, name in exit_destinations(package).items()}
    capture = cv2.VideoCapture(str(args.clip))
    capture.set(cv2.CAP_PROP_POS_FRAMES, args.frame - 1)
    ok, frame = capture.read()
    capture.release()
    if not ok:
        print(f"error: no se pudo leer el cuadro {args.frame} del clip", file=sys.stderr)
        return 2
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(args.output), render_map(frame, geometry, keys)):
        print(f"error: no se pudo escribir {args.output}", file=sys.stderr)
        return 2
    if args.zones_out:
        Path(args.zones_out).write_text(
            json.dumps(geometry, ensure_ascii=False, indent=2), encoding="utf-8")
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
