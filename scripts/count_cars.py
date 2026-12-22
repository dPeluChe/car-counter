#!/usr/bin/env python3
"""Contar autos sobre el video: abre una página local para marcar entradas y salidas de una pasada."""
import argparse
import json
import subprocess
import sys
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from carcounter.count_pass import CountPass, pass_lines
from carcounter.count_server import make_server, playback_copy
from carcounter.evaluation_clip import expected_clip_sha, record_annotation_clip
from carcounter.flight_workspace import annotation_inputs


def open_pass(ref, review, number, root=None):
    clip, journeys, target = annotation_inputs(ref, review, number, root)
    package = json.loads(journeys.read_text(encoding="utf-8"))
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
    parser.add_argument("--port", type=int, default=0, help="Puerto local; por defecto uno libre")
    parser.add_argument("--no-browser", action="store_true", help="No abrir el navegador")
    args = parser.parse_args()
    try:
        counting, video = open_pass(args.project, args.review, args.number)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"error: {error}")
    server = make_server(counting, video, args.port)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"Conteo de autos en {url}\nTodo se guarda solo. Ctrl+C para cerrar", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        pending = counting.finish()
        print(f"\n{len(counting.session.vehicles)} autos guardados; {len(pending)} por completar")


if __name__ == "__main__":
    main()
