#!/usr/bin/env python3
"""Marcador de calles: abre una página local para trazar orígenes (O) y destinos (D) de un vuelo."""
import argparse
import json
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2

from carcounter import projects, street_flow, street_marks
from carcounter.flight_workspace import flight_refs, flight_video, require_flight

PAGE = Path(__file__).resolve().parents[1] / "carcounter" / "web" / "mark_streets.html"
MAX_BODY = 1_000_000


class Workspace:
    """Video abierto y muestras de sentido, compartidos entre peticiones."""

    def __init__(self, root=None):
        self.root = root
        self._lock = threading.Lock()
        self._path, self._capture, self._flows = None, None, {}

    def _open(self, ref):
        path = flight_video(ref, root=self.root)
        if path != self._path:
            if self._capture is not None:
                self._capture.release()
            self._path, self._capture = None, None
            capture = cv2.VideoCapture(path)
            if not capture.isOpened():
                raise ValueError("no se puede abrir el video: revisa que el disco esté conectado")
            self._path, self._capture = path, capture
        return self._capture

    def size(self, ref):
        with self._lock:
            capture = self._open(ref)
            return tuple(int(capture.get(prop)) for prop in (
                cv2.CAP_PROP_FRAME_WIDTH, cv2.CAP_PROP_FRAME_HEIGHT, cv2.CAP_PROP_FRAME_COUNT))

    def frame(self, ref, number):
        with self._lock:
            capture = self._open(ref)
            capture.set(cv2.CAP_PROP_POS_FRAMES, max(0, number - 1))
            read, image = capture.read()
        if not read:
            raise ValueError(f"no se pudo leer el cuadro {number}")
        return cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()

    def flow(self, ref):
        cache = street_flow.flow_cache(ref, self.root)
        if cache is None:
            return None
        with self._lock:
            if cache not in self._flows:
                self._flows[cache] = street_flow.flow_samples(cache)
            return self._flows[cache]

    def describe(self, ref):
        width, height, frames = self.size(ref)
        marks, draft = street_marks.load_marks(ref, self.root)
        cache = street_flow.flow_cache(ref, self.root)
        frame = marks.get("frame") or (street_flow.cache_start_frame(cache) if cache else 1)
        base = street_marks.base_config(ref, self.root)
        return {"width": width, "height": height, "frames": frames, "draft": draft,
                "marks": {**marks, "frame": min(frame, max(frames, 1))}, "has_flow": cache is not None,
                "roi": base.get("settings", {}).get("inference_roi"),
                "exclusions": len(base.get("exclusion_zones") or {}),
                "profile": projects.load(ref, self.root)[1].get("profile")}

    def check(self, ref, data):
        errors = street_marks.marks_errors(data)
        samples = self.flow(ref) if not errors else None
        return {"errors": errors, "checks": [] if samples is None else
                [street_flow.check_mark(mark, samples) for mark in data["marks"]]}

    def save(self, ref, data):
        path, errors, warnings = street_marks.save_marks(ref, data, self.size(ref)[0], self.root)
        return {"profile": path.stem if path else None, "errors": errors, "warnings": warnings}


def make_handler(workspace):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def _send(self, body, kind="application/json", status=200):
            if not isinstance(body, bytes):
                body = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _allowed(self):
            port = self.server.server_address[1]
            if self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}"):
                return True
            self._send({"error": "origen no permitido"}, status=403)
            return False

        def _run(self, action):
            try:
                action()
            except (ValueError, OSError, KeyError) as error:
                self._send({"error": str(error)}, status=400)

        def do_GET(self):
            if self._allowed():
                self._run(self._get)

        def do_POST(self):
            if self._allowed():
                self._run(self._post)

        def _get(self):
            url = urlparse(self.path)
            query = {key: values[0] for key, values in parse_qs(url.query).items()}
            if url.path == "/":
                return self._send(PAGE.read_bytes(), "text/html; charset=utf-8")
            if url.path == "/api/flights":
                return self._send(flight_refs(workspace.root))
            ref = require_flight(query.get("ref", ""))
            if url.path == "/api/flight":
                return self._send(workspace.describe(ref))
            if url.path == "/api/frame":
                return self._send(workspace.frame(ref, int(query.get("n", "1"))), "image/jpeg")
            if url.path == "/api/flow":
                samples = workspace.flow(ref)
                return self._send([] if samples is None else street_flow.flow_arrows(samples))
            self._send({"error": "no existe"}, status=404)

        def _post(self):
            # Exigir JSON obliga a otras páginas a pedir permiso CORS, que aquí nunca se da
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self._send({"error": "se espera JSON"}, status=415)
            size = int(self.headers.get("Content-Length") or 0)
            if not 0 < size <= MAX_BODY:
                return self._send({"error": "tamaño inválido"}, status=413)
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError("se espera un objeto JSON")
            ref, data = require_flight(body.get("ref", "")), body.get("marks")
            if self.path == "/api/check":
                return self._send(workspace.check(ref, data))
            if self.path == "/api/save":
                return self._send(workspace.save(ref, data))
            if self.path == "/api/draft":
                if not isinstance(data, dict):
                    raise ValueError("marcas inválidas")
                street_marks.save_draft(ref, data, workspace.root)
                return self._send({"ok": True})
            self._send({"error": "no existe"}, status=404)

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", metavar="CLIENT/PROJECT/FLIGHT", help="Vuelo a abrir; sin él se elige en la página")
    parser.add_argument("--port", type=int, default=0, help="Puerto local; por defecto uno libre")
    parser.add_argument("--no-browser", action="store_true", help="No abrir el navegador")
    args = parser.parse_args()
    if args.project:
        try:
            projects.load(require_flight(args.project))
        except ValueError as error:
            raise SystemExit(f"error: {error}")
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(Workspace()))
    url = f"http://127.0.0.1:{server.server_address[1]}/" + (f"#{args.project}" if args.project else "")
    print(f"Marcador de calles en {url}\nCtrl+C para cerrar", flush=True)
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
