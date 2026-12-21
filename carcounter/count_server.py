"""Servidor local de la página de conteo: página, video por rangos y acciones."""
import re
import shutil
import subprocess
from http.server import ThreadingHTTPServer
from pathlib import Path

import cv2

from carcounter.local_server import LocalHandler

PAGE = Path(__file__).resolve().parent / "web" / "count_cars.html"
FPS, CHUNK = 30, 1 << 20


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


def make_server(counting, video, port=0):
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
