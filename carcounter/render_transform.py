"""Transformación de coordenadas originales al lienzo del render."""

from __future__ import annotations

import cv2
import numpy as np


class RenderTransform:
    """Transforma coordenadas originales al lienzo recortado/escalado."""

    def __init__(self, crop=None, scale=1.0):
        if scale <= 0:
            raise ValueError("La escala del render debe ser positiva")
        self.crop = tuple(int(v) for v in crop) if crop else None
        if self.crop is not None:
            x1, y1, x2, y2 = self.crop
            if x1 < 0 or y1 < 0 or x2 <= x1 or y2 <= y1:
                raise ValueError("El recorte debe ser x1,y1,x2,y2 con esquinas positivas")
        self.scale = float(scale)

    def output_size(self, width, height):
        width, height = self._cropped_size(width, height)
        return max(1, int(round(width * self.scale))), max(1, int(round(height * self.scale)))

    def apply(self, frame):
        if self.crop is not None:
            x1, y1, x2, y2 = self.crop
            frame = frame[y1:min(y2, frame.shape[0]), x1:min(x2, frame.shape[1])]
            if frame.size == 0:
                raise ValueError("El recorte del render queda fuera del video")
        if self.scale == 1.0:
            return frame
        width = max(1, int(round(frame.shape[1] * self.scale)))
        height = max(1, int(round(frame.shape[0] * self.scale)))
        interpolation = cv2.INTER_AREA if self.scale < 1 else cv2.INTER_LINEAR
        return cv2.resize(frame, (width, height), interpolation=interpolation)

    def point(self, x, y):
        offset_x, offset_y = self.crop[:2] if self.crop is not None else (0, 0)
        return (int(round((x - offset_x) * self.scale)),
                int(round((y - offset_y) * self.scale)))

    def box(self, bbox):
        x1, y1, x2, y2 = bbox
        return (*self.point(x1, y1), *self.point(x2, y2))

    def polygon(self, points):
        offset_x, offset_y = self.crop[:2] if self.crop is not None else (0, 0)
        scaled = (np.asarray(points, dtype=np.float32) - (offset_x, offset_y)) * self.scale
        return np.rint(scaled).astype(np.int32)

    def _cropped_size(self, width, height):
        if self.crop is None:
            return width, height
        x1, y1, x2, y2 = self.crop
        return max(0, min(x2, width) - x1), max(0, min(y2, height) - y1)
