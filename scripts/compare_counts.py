#!/usr/bin/env python3
"""Comparar tu conteo con el del sistema: abre una página local, auto por auto, sobre el video."""
import argparse
import csv
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from carcounter.annotation_seal import check_closed
from carcounter.comparison_server import make_server
from carcounter.count_comparison import Comparison
from carcounter.count_server import playback_copy
from carcounter.evaluation_clip import clip_identity
from carcounter.flight_workspace import annotation_inputs
from carcounter.journey_render import load_journey_package
from carcounter.local_server import add_server_args, serve


def open_comparison(ref, review, number, root=None):
    clip, journeys, target = annotation_inputs(ref, review, number, root)
    if not target.is_file():
        raise ValueError(f"no existe la pasada {number}")
    check_closed(target)
    with open(journeys.with_name("observaciones.csv"), newline="", encoding="utf-8") as stream:
        comparison = Comparison(target, load_journey_package(journeys), csv.DictReader(stream))
    return comparison, playback_copy(clip, target.parent, clip_identity(clip)["sha256"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, metavar="CLIENT/PROJECT/FLIGHT")
    parser.add_argument("--review", required=True, help="Paquete de la revisión")
    parser.add_argument("--pass", dest="number", type=int, default=1, help="Pasada cerrada (1 por defecto)")
    add_server_args(parser)
    args = parser.parse_args()
    try:
        comparison, video = open_comparison(args.project, args.review, args.number)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"error: {error}")
    server = make_server(comparison, video, args.port)
    serve(server, "Comparación", "Tu conteo original no se modifica. ", browser=not args.no_browser)


if __name__ == "__main__":
    main()
