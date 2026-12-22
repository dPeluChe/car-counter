"""Servidor local de la página de conteo: página, video por rangos y acciones."""
import re
import shutil
import subprocess
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import cv2

from carcounter.frame_source import FrameSource
from carcounter.local_server import LocalHandler
from carcounter.road_view import RoadView, find_vehicle
from carcounter.visual_follower import Follower, starting_angle

PAGE = Path(__file__).resolve().parent / "web" / "count_cars.html"
FPS, CHUNK = 30, 1 << 20
FOLLOW_FRAMES = 60


def frame_count(path):
    capture = cv2.VideoCapture(str(path))
    try:
        return int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
    finally:
        capture.release()


def playback_copy(clip, folder, clip_sha):
    """Copia del clip para el navegador: mismos cuadros, a FPS fijo y con saltos rápidos."""
    target = Path(folder) / f"video-navegador-{clip_sha[:12]}.mp4"
    if target.is_file():
        return target
    if shutil.which("ffmpeg") is None:
        raise ValueError("falta ffmpeg para preparar el video (brew install ffmpeg)")
    partial = target.with_name(f".{target.name}")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(clip), "-an",
                    "-vf", f"setpts=N/({FPS}*TB)", "-fps_mode", "passthrough", "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", "20", "-g", "15", "-bf", "0", "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart", str(partial)], check=True)
    if frame_count(partial) != frame_count(clip):
        partial.unlink()
        raise ValueError("la copia del video no conserva todos los cuadros")
    partial.replace(target)
    return target


class FollowDesk:
    """Un solo seguimiento activo: cada clic reemplaza al anterior."""

    def __init__(self, video, entry, exits):
        self.entry, self.exits = entry, exits
        self._lock, self._active, self._id = threading.Lock(), None, 0
        self.source = FrameSource(video, cache_size=1)
        self.view = RoadView(self.source, [entry, *exits], Path(video).with_suffix(".calle.png"))

    def _spot(self, body):
        frame, point = int(body["frame"]), (float(body["x"]), float(body["y"]))
        if not (1 <= frame <= self.source.total_frames and 0 <= point[0] < self.source.width
                and 0 <= point[1] < self.source.height):
            raise ValueError("el clic quedó fuera del video")
        return frame, point

    def find(self, body):
        """Centro del vehículo junto a un punto, o None."""
        with self._lock:
            frame, point = self._spot(body)
            now = self.view.at(frame)
            found = find_vehicle(now, point)
            return {"found": None if found is None else [round(float(v), 1) for v in now.original(found[0])]}

    def follow(self, body):
        with self._lock:
            if "id" not in body:
                frame, point = self._spot(body)
                angle = starting_angle(point, self.entry, self.exits)
                self._active = Follower(self.view, frame, point, angle, self.exits)
                self._id += 1
            elif body["id"] != self._id:
                raise ValueError("ese seguimiento ya terminó")
            path = self._active.advance(FOLLOW_FRAMES)
            return {"id": self._id, "start": [round(float(v), 1) for v in self._active.start],
                    "path": path, "length": round(float(self._active.length), 1), "outcome": self._active.outcome}


def make_server(counting, video, port=0, desk=None):
    desk = desk or FollowDesk(video, counting.entry, counting.exits)

    class Handler(LocalHandler):
        def get(self, path, _query):
            if path == "/":
                return self.send(PAGE.read_bytes(), "text/html; charset=utf-8")
            if path == "/api/state":
                return self.send({**counting.state(), "fps": FPS})
            if path == "/video":
                return self._video()
            self.not_found()

        def post(self, path, body):
            if path == "/api/act":
                return self.send({**counting.act(body), "fps": FPS})
            if path == "/api/follow":
                return self.send(desk.follow(body))
            if path == "/api/find":
                return self.send(desk.find(body))
            if path == "/api/finish":
                return self.send({"pending": counting.finish()})
            self.not_found()

        def _video(self):
            size = Path(video).stat().st_size
            wanted = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
            start = int(wanted[1]) if wanted else 0
            end = min(int(wanted[2]), size - 1) if wanted and wanted[2] else size - 1
            if start > end:
                return self.send(b"", "video/mp4", 416, [("Content-Range", f"bytes */{size}")])
            self.send_response(206 if wanted else 200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            if wanted:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            with open(video, "rb") as stream:
                stream.seek(start)
                left = end - start + 1
                while left > 0 and (chunk := stream.read(min(CHUNK, left))):
                    self.wfile.write(chunk)
                    left -= len(chunk)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
