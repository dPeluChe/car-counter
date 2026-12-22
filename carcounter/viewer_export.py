"""Exporta la simulación del visor: la página dibuja cada cuadro y ffmpeg los une en un MP4."""
import shutil
import subprocess
import threading
from datetime import datetime

FPS = 30


class Exporter:
    """Un video a la vez; empezar otro o cancelar descarta el que quedó a medias."""

    def __init__(self):
        self._lock = threading.Lock()
        self._process = self._partial = None
        self._next = 0

    def start(self, folder):
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise ValueError("falta ffmpeg para exportar: instálalo con brew install ffmpeg")
        with self._lock:
            self._discard()
            folder.mkdir(exist_ok=True)
            self._partial = folder / f"simulacion-{datetime.now():%Y%m%d-%H%M%S}.parcial.mp4"
            self._next = 0
            self._process = subprocess.Popen(
                [ffmpeg, "-y", "-loglevel", "error", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(FPS), "-i", "-",
                 "-vf", "scale=out_range=tv,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                 "-threads", "4", "-movflags", "+faststart", str(self._partial)], stdin=subprocess.PIPE)

    def add(self, number, image):
        with self._lock:
            if self._process is None or number != self._next:
                raise ValueError("la exportación se interrumpió: empieza de nuevo")
            self._process.stdin.write(image)
            self._next += 1

    def finish(self):
        with self._lock:
            if self._process is None or not self._next:
                raise ValueError("no hay un video por terminar")
            process, partial = self._process, self._partial
            process.stdin.close()
            code = process.wait(timeout=120)
            self._process = None
            if code:
                partial.unlink(missing_ok=True)
                raise ValueError("ffmpeg no pudo crear el video")
            return partial.rename(partial.with_name(partial.name.replace(".parcial", "")))

    def cancel(self):
        with self._lock:
            self._discard()

    def _discard(self):
        if self._process is not None:
            self._process.kill()
            self._process.wait()
            self._partial.unlink(missing_ok=True)
            self._process = None
