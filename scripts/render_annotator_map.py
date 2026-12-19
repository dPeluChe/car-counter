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

import cv2
import numpy as np

ENTRY_COLOR = (60, 200, 60)
EXIT_COLORS = [(60, 160, 240), (240, 180, 60), (200, 90, 220), (90, 220, 200)]


def zone_geometry(package, minute_exits=None):
    """Geometría neutral del paquete: zonas con su rol, nada de resultados.

    ``minute_exits`` limita las salidas a las del protocolo del minuto; las
    demás líneas de la glorieta no se anotan en esta validación.
    """
    snapshot = (package.get("run") or {}).get("config_snapshot") or {}
    zones = snapshot.get("zones") or {}
    roles = snapshot.get("zone_roles") or {}
    entries = []
    exits = []
    for name, role_info in sorted(roles.items()):
        points = zones.get(name)
        if not points:
            continue
        label = (role_info.get("access") or name).strip()
        item = {"zone": name, "label": label, "points": points}
        if role_info.get("role") == "entry":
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


def _draw_zone(canvas, overlay, item, color, center, direction):
    """Polígono tenue con el borde de cruce resaltado y flecha de marcha."""
    points = np.array(item["points"], dtype=np.int32)
    cv2.fillPoly(overlay, [points], color)
    cv2.polylines(canvas, [points], True, color, 1)
    crossing = crossing_edge(item["points"], center)
    label = "ENTRADA" if direction == "entry" else "SALIDA"
    if crossing is not None:
        a, b = crossing["edge"]
        middle = crossing["middle"]
        outward = (middle[0] - center[0], middle[1] - center[1])
        length = max((outward[0] ** 2 + outward[1] ** 2) ** 0.5, 1.0)
        unit = (outward[0] / length, outward[1] / length)
        span = 60.0
        outside = (int(middle[0] + unit[0] * span), int(middle[1] + unit[1] * span))
        inside = (int(middle[0] - unit[0] * span), int(middle[1] - unit[1] * span))
        tail, tip = (outside, inside) if direction == "entry" else (inside, outside)
        cv2.line(canvas, (int(a[0]), int(a[1])), (int(b[0]), int(b[1])), color, 6)
        cv2.arrowedLine(canvas, tail, tip, color, 3, tipLength=0.15)
        cv2.putText(canvas, f"{label} {item['label']}", (int(a[0]), int(a[1])),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.1, color, 3)
    else:
        anchor = tuple(points[0])
        cv2.putText(canvas, f"{label} {item['label']}", anchor,
                    cv2.FONT_HERSHEY_SIMPLEX, 1.1, color, 3)


def render_map(frame, geometry):
    """Dibuja las líneas sobre el cuadro con rótulos ASCII (OpenCV no usa UTF-8)."""
    canvas = frame.copy()
    overlay = frame.copy()
    center = ring_center(geometry)
    for item in geometry["entries"]:
        _draw_zone(canvas, overlay, item, ENTRY_COLOR, center, "entry")
    for index, item in enumerate(geometry["exits"]):
        color = EXIT_COLORS[index % len(EXIT_COLORS)]
        _draw_zone(canvas, overlay, item, color, center, "exit")
    blended = cv2.addWeighted(overlay, 0.10, canvas, 0.90, 0)
    cv2.putText(blended, "Bordes de cruce acordados (centro del vehiculo) - sin resultados",
                (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
    return blended


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", required=True, help="recorridos.json del minuto (solo se lee la geometria)")
    parser.add_argument("--clip", required=True, help="minuto-reservado.mp4")
    parser.add_argument("--frame", type=int, default=900, help="cuadro del clip para el plano")
    parser.add_argument("--output", required=True, help="plano-lineas.png de salida")
    parser.add_argument("--zones-out", help="exporta la geometria neutral en JSON para annotate_minute --zones")
    parser.add_argument("--exits", default="Norte,Derecha superior,Derecha inferior",
                        help="salidas del protocolo, separadas por coma")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    package = json.loads(Path(args.package).read_text(encoding="utf-8"))
    exits = {part.strip() for part in args.exits.split(",") if part.strip()}
    geometry = zone_geometry(package, exits)
    if not geometry["entries"]:
        print("error: el paquete no registra ninguna zona de entrada", file=sys.stderr)
        return 2
    capture = cv2.VideoCapture(str(args.clip))
    capture.set(cv2.CAP_PROP_POS_FRAMES, args.frame - 1)
    ok, frame = capture.read()
    capture.release()
    if not ok:
        print(f"error: no se pudo leer el cuadro {args.frame} del clip", file=sys.stderr)
        return 2
    rendered = render_map(frame, geometry)
    cv2.imwrite(str(args.output), rendered)
    if args.zones_out:
        Path(args.zones_out).write_text(
            json.dumps(geometry, ensure_ascii=False, indent=2), encoding="utf-8")
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
