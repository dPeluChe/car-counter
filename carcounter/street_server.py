"""Servidor local del marcador de calles."""
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import cv2

from carcounter import projects, street_flow, street_marks
from carcounter.detection_cache import cache_start_frame
from carcounter.flight_workspace import flight_refs, flight_video, require_flight
from carcounter.geometry import inference_roi
from carcounter.local_server import LocalHandler

PAGE = Path(__file__).resolve().parent / "web" / "mark_streets.html"


class Workspace:
    """Video abierto y muestras de sentido, compartidos entre peticiones."""

    def __init__(self, root=None):
        self.root = root
        self._lock, self._flow_lock = threading.Lock(), threading.Lock()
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
        with self._flow_lock:
            if cache not in self._flows:
                self._flows[cache] = street_flow.flow_samples(cache)
            return self._flows[cache]

    def describe(self, ref):
        width, height, frames = self.size(ref)
        marks, draft = street_marks.load_marks(ref, self.root)
        cache = street_flow.flow_cache(ref, self.root)
        frame = marks.get("frame") or (cache_start_frame(cache) if cache else 1)
        base = street_marks.base_config(ref, self.root)
        return {"width": width, "height": height, "frames": frames, "draft": draft,
                "marks": {**marks, "frame": min(frame, max(frames, 1))}, "has_flow": cache is not None,
                "roi": inference_roi(base),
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
    class Handler(LocalHandler):
        def get(self, path, query):
            if path == "/":
                return self.send(PAGE.read_bytes(), "text/html; charset=utf-8")
            if path == "/api/flights":
                return self.send(flight_refs(workspace.root))
            ref = require_flight(query.get("ref", ""))
            if path == "/api/flight":
                return self.send(workspace.describe(ref))
            if path == "/api/frame":
                return self.send(workspace.frame(ref, int(query.get("n", "1"))), "image/jpeg")
            if path == "/api/flow":
                samples = workspace.flow(ref)
                return self.send([] if samples is None else street_flow.flow_arrows(samples))
            self.not_found()

        def post(self, path, body):
            ref, data = require_flight(body.get("ref", "")), body.get("marks")
            if path == "/api/check":
                return self.send(workspace.check(ref, data))
            if path == "/api/save":
                return self.send(workspace.save(ref, data))
            if path == "/api/draft":
                if not isinstance(data, dict):
                    raise ValueError("marcas inválidas")
                street_marks.save_draft(ref, data, workspace.root)
                return self.send({"ok": True})
            self.not_found()

    return Handler


def make_server(port=0, root=None):
    return ThreadingHTTPServer(("127.0.0.1", port), make_handler(Workspace(root)))
