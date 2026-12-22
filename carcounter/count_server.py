"""Servidor local de la página de conteo: página, video por rangos y acciones."""
import shutil
import subprocess
import threading
from concurrent.futures import Future
from http.server import ThreadingHTTPServer
from pathlib import Path

import cv2
import numpy as np

from carcounter.frame_source import PlaybackSource
from carcounter.local_server import LocalHandler
from carcounter.road_view import RoadView, find_vehicle
from carcounter.visual_follower import Follower, crossed_exit, starting_angle

FPS = 30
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


def road_cache(video):
    return Path(video).with_suffix(".calle-v2.png")


class FollowDesk:
    """Un solo seguimiento activo: cada clic reemplaza al anterior."""

    def __init__(self, video, entry, exits):
        self.entry, self.exits = entry, exits
        self._lock, self._active, self._id = threading.Lock(), None, 0
        self.source = PlaybackSource(video, FPS)
        # Contar no la necesita: se prepara mientras tanto y el primer clic en Salidas la espera
        self._view = Future()
        threading.Thread(target=self._prepare, args=(road_cache(video),), daemon=True).start()

    def _prepare(self, cache):
        try:
            self._view.set_result(RoadView(self.source, [self.entry, *self.exits], cache))
        except Exception as error:
            self._view.set_exception(error)

    @property
    def view(self):
        return self._view.result()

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


    def hand(self, body):
        """Salida que cruza la recta entre dos clics de la persona, o None."""
        (first, a), (last, b) = self._spot(body["from"]), self._spot(body["to"])
        path = np.linspace(a, b, max(last - first, 0) + 1)
        for step in range(1, len(path)):
            street = crossed_exit(path[step - 1], path[step], self.exits)
            if street is not None:
                return {"outcome": {"kind": "exit", "street": street, "frame": first + step}}
        return {"outcome": None}


def make_server(counting, video, port=0, desk=None):
    desk = desk or FollowDesk(video, counting.entry, counting.exits)

    class Handler(LocalHandler):
        def get(self, path, _query):
            if path == "/":
                return self.send_web("count_cars.html")
            if path == "/player.js":
                return self.send_web("player.js")
            if path == "/api/state":
                return self.send({**counting.state(), "fps": FPS})
            if path == "/video":
                return self.send_video(video)
            self.not_found()

        def post(self, path, body):
            if path == "/api/act":
                return self.send({**counting.act(body), "fps": FPS})
            if path == "/api/follow":
                return self.send(desk.follow(body))
            if path == "/api/hand":
                return self.send(desk.hand(body))
            if path == "/api/find":
                return self.send(desk.find(body))
            if path == "/api/finish":
                return self.send({"pending": counting.finish()})
            self.not_found()

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
