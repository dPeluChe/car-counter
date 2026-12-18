#!/usr/bin/env python
"""Regenera el video numerado de recorridos sin repetir inferencia.

Ejemplo:
  env/bin/python -m scripts.render_access_journeys \
    --video assets/glorieta_normal.mp4 --observations observaciones.csv \
    --journey-package recorridos.json --output recorridos-render.mp4
"""

from __future__ import annotations

import argparse
import json
import signal
import sys

from carcounter.journey_video import RENDER_STYLES, render_access_journey_video


def parse_crop(text):
    try:
        values = tuple(int(part) for part in text.split(","))
    except ValueError as error:
        raise argparse.ArgumentTypeError("el recorte debe ser x1,y1,x2,y2") from error
    if len(values) != 4:
        raise argparse.ArgumentTypeError("el recorte debe ser x1,y1,x2,y2")
    return values


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", required=True, help="Video original del que salieron las observaciones")
    parser.add_argument("--observations", required=True, help="CSV exportado con --output-journey-observations-csv")
    parser.add_argument("--journey-package", required=True,
                        help="Paquete JSON exportado con --output-journey-events-json")
    parser.add_argument("--output", required=True, help="Video MP4 de salida")
    parser.add_argument("--output-json", default=None, help="Manifiesto del render")
    parser.add_argument("--config", default=None,
                        help="Perfil alternativo para zonas; por defecto usa config_snapshot del paquete")
    parser.add_argument("--start-frame", type=int, default=None,
                        help="Frame original base 1 donde inicia el render; no puede preceder la corrida")
    parser.add_argument("--max-frames", type=int, default=None,
                        help="Cuadros originales a leer, incluidos los omitidos por --frame-step")
    parser.add_argument("--frame-step", type=int, default=1,
                        help="Escribir 1 de cada N cuadros manteniendo fps de salida proporcional")
    parser.add_argument("--scale", type=float, default=1.0, help="Escala del lienzo de salida")
    parser.add_argument("--crop", type=parse_crop, default=None,
                        help="Recorte en coordenadas originales: x1,y1,x2,y2")
    parser.add_argument("--style", choices=RENDER_STYLES, default="full",
                        help="full: zonas+cajas; boxes/zones: solo una capa; clean: imagen limpia")
    parser.add_argument("--trail-length", type=int, default=45,
                        help="Observaciones recientes conservadas en cada estela")
    parser.add_argument("--no-panel", dest="show_panel", action="store_false",
                        help="Ocultar el panel de acceso/estado")
    parser.add_argument("--side-panel", action="store_true",
                        help="Reservar el panel en una franja lateral fuera del video recortado")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    interrupted = {"value": False}

    def mark_interrupt(_signum, _frame):
        interrupted["value"] = True

    def stop_after_current_frame(_written, _source_frame):
        if interrupted["value"]:
            raise KeyboardInterrupt
        return True

    previous_handler = signal.signal(signal.SIGINT, mark_interrupt)
    try:
        result = render_access_journey_video(
            video_path=args.video, observations_path=args.observations,
            journey_package_path=args.journey_package, output_path=args.output,
            output_json=args.output_json, config_path=args.config,
            start_frame=args.start_frame, max_frames=args.max_frames,
            frame_step=args.frame_step, scale=args.scale, crop=args.crop,
            style=args.style, show_panel=args.show_panel, trail_length=args.trail_length,
            side_panel=args.side_panel, progress_callback=stop_after_current_frame,
        )
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    finally:
        signal.signal(signal.SIGINT, previous_handler)
    print(
        "render recorridos: estado={status} escritos={frames_written}/{frames_read} "
        "inicio={render_start_frame} fps={output_fps:.3f} "
        "equivalencia={frame_equivalence}".format(**result)
    )
    if result["status"] == "cancelled":
        return 130
    return 0 if result["status"] == "completed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
