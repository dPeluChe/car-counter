#!/usr/bin/env python3
"""Contar autos sobre el video: abre una página local para marcar entradas y salidas de una pasada."""
import argparse
import subprocess
import sys
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from carcounter.count_pass import CountPass, pass_lines
from carcounter.count_server import make_server, playback_copy
from carcounter.evaluation_clip import expected_clip_sha, record_annotation_clip
from carcounter.flight_workspace import annotation_inputs
from carcounter.journey_render import load_journey_package
from carcounter.local_server import add_server_args, serve


def open_pass(ref, review, number, root=None):
    clip, journeys, target = annotation_inputs(ref, review, number, root)
    package = load_journey_package(journeys)
    pass_lines(package, (package.get("selection") or {}).get("access"))
    identity = record_annotation_clip(target, clip, expected_sha=expected_clip_sha(str(journeys)))
    print("Preparando el video (la primera vez tarda cerca de un minuto)...", flush=True)
    video = playback_copy(clip, target.parent, identity["sha256"])
    counting = CountPass(target, package, identity["frames"], (identity["width"], identity["height"]))
    return counting, video


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, metavar="CLIENT/PROJECT/FLIGHT")
    parser.add_argument("--review", required=True, help="Paquete de la revisión")
    parser.add_argument("--pass", dest="number", type=int, default=1, help="Número de pasada (1 por defecto)")
    add_server_args(parser)
    args = parser.parse_args()
    cv2.setNumThreads(2)
    try:
        counting, video = open_pass(args.project, args.review, args.number)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"error: {error}")
    server = make_server(counting, video, args.port)
    try:
        serve(server, "Conteo de autos", "Todo se guarda solo. ", browser=not args.no_browser)
    finally:
        pending = counting.finish()
        print(f"\n{len(counting.session.vehicles)} autos guardados; {len(pending)} por completar")


if __name__ == "__main__":
    main()
