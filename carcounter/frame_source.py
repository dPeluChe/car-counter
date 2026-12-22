"""Lectura de cuadros de un clip con caché para navegación de anotación.

Numeración basada en 1: el cuadro N del clip es el cuadro relativo N de la
corrida. Avanzar de a un cuadro decodifica en secuencia; saltos atrás cortos
se sirven de la caché; saltos largos reubican el decodificador. Nunca escribe
nada: el video es solo lectura para la anotación ciega.
"""

from __future__ import annotations

from collections import OrderedDict

import cv2


class FrameSource:
    def __init__(self, video_path, cache_size=120):
        self.video_path = str(video_path)
        self.capture = cv2.VideoCapture(self.video_path)
        if not self.capture.isOpened():
            raise ValueError(f"no se pudo abrir el video: {video_path}")
        self.total_frames = int(self.capture.get(cv2.CAP_PROP_FRAME_COUNT))
        if self.total_frames < 1:
            raise ValueError(f"{video_path} no reporta cuadros")
        self.width = int(self.capture.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.height = int(self.capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self.cache_size = int(cache_size)
        self._cache = OrderedDict()
        self._position = 0  # último cuadro decodificado, basado en 1

    def frame(self, number):
        number = max(1, min(self.total_frames, int(number)))
        cached = self._cache.get(number)
        if cached is not None:
            self._cache.move_to_end(number)
            return cached.copy()
        if number <= self._position or number - self._position > 240:
            self.capture.set(cv2.CAP_PROP_POS_FRAMES, number - 1)
            self._position = number - 1
        frame = None
        while self._position < number:
            if self._position < number - 1:
                ok = self.capture.grab()
            else:
                ok, frame = self.capture.read()
            if not ok:
                break
            self._position += 1
        if frame is None or self._position != number:
            raise ValueError(f"no se pudo leer el cuadro {number} de {self.video_path}")
        self._cache[number] = frame.copy()
        self._cache.move_to_end(number)
        while len(self._cache) > self.cache_size:
            self._cache.popitem(last=False)
        return frame

    def close(self):
        self.capture.release()

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()
