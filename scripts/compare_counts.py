#!/usr/bin/env python3
"""Comparar tu conteo con el del sistema: abre una página local, auto por auto, sobre el video."""
import argparse
import csv
import json
import subprocess
import sys
import webbrowser
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from carcounter.annotation_seal import check_closed
from carcounter.count_comparison import Comparison
from carcounter.count_server import FPS, playback_copy
from carcounter.evaluation_clip import clip_identity
from carcounter.flight_workspace import annotation_inputs
from carcounter.local_server import LocalHandler

PAGE = Path(__file__).resolve().parents[1] / "carcounter" / "web" / "compare_counts.html"


def open_comparison(ref, review, number, root=None):
    clip, journeys, target = annotation_inputs(ref, review, number, root)
    if not target.is_file():
        raise ValueError(f"no existe la pasada {number}")
    check_closed(target)
    with open(journeys.with_name("observaciones.csv"), newline="", encoding="utf-8") as stream:
        observations = list(csv.DictReader(stream))
    comparison = Comparison(target, json.loads(journeys.read_text(encoding="utf-8")), observations)
    return comparison, playback_copy(clip, target.parent, clip_identity(clip)["sha256"])


def make_server(comparison, video, port=0):
    class Handler(LocalHandler):
        def get(self, path, _query):
            if path == "/":
                return self.send(PAGE.read_bytes(), "text/html; charset=utf-8")
            if path == "/api/state":
                return self.send({**comparison.state(), "fps": FPS})
            if path == "/video":
                return self.send_video(video)
            self.not_found()

        def post(self, path, body):
            if path == "/api/note":
                return self.send({**comparison.note(body), "fps": FPS})
            self.not_found()

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, metavar="CLIENT/PROJECT/FLIGHT")
    parser.add_argument("--review", required=True, help="Paquete de la revisión")
    parser.add_argument("--pass", dest="number", type=int, default=1, help="Pasada cerrada (1 por defecto)")
    parser.add_argument("--port", type=int, default=0, help="Puerto local; por defecto uno libre")
    parser.add_argument("--no-browser", action="store_true", help="No abrir el navegador")
    args = parser.parse_args()
    try:
        comparison, video = open_comparison(args.project, args.review, args.number)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"error: {error}")
    server = make_server(comparison, video, args.port)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"Comparación en {url}\nTu conteo original no se modifica. Ctrl+C para cerrar", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
