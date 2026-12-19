"""Flujo óptico local y apariencia para señales auxiliares de identidad."""

from __future__ import annotations

import cv2
import numpy as np


def _row_box(row):
    box = row.get("bbox")
    if box is not None:
        return tuple(float(value) for value in box)
    return tuple(float(row[key]) for key in ("x1", "y1", "x2", "y2"))


class FrameProviderError(RuntimeError):
    """El proveedor de cuadros falló; no equivale a un cuadro ausente."""


def _get_frame(provider, frame):
    if provider is None:
        return None
    try:
        image = provider.get(frame) if hasattr(provider, "get") else provider(frame)
    except Exception as error:
        raise FrameProviderError(f"cuadro {frame}: {error}") from error
    return image


def _gray(image):
    if image is None:
        return None
    if len(image.shape) == 2:
        return image
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)


def optical_flow_signal(provider, src_frame, src_row, dst_frame, dst_row, settings):
    """Flujo local de puntos dentro de la caja; devuelve error y textura."""
    if provider is None:
        return None
    if src_frame > dst_frame:
        src_frame, dst_frame = dst_frame, src_frame
        src_row, dst_row = dst_row, src_row
    if dst_frame - src_frame > settings["max_flow_frames"]:
        return {"status": "window_exceeded", "texture_points": 0, "error_px": None}
    try:
        first = _gray(_get_frame(provider, src_frame))
    except FrameProviderError as error:
        return {"status": "frame_error", "detail": str(error), "texture_points": 0, "error_px": None}
    if first is None:
        return {"status": "no_frames", "texture_points": 0, "error_px": None}
    x1, y1, x2, y2 = _row_box(src_row)
    width, height = max(1.0, x2 - x1), max(1.0, y2 - y1)
    pad = max(8, int(max(width, height) * 0.8))
    cx, cy = src_row["x"], src_row["y"]
    left, top = max(0, int(cx - pad)), max(0, int(cy - pad))
    right, bottom = min(first.shape[1], int(cx + pad)), min(first.shape[0], int(cy + pad))
    patch = first[top:bottom, left:right]
    if patch.size == 0:
        return {"status": "no_patch", "texture_points": 0, "error_px": None}
    points = cv2.goodFeaturesToTrack(patch, maxCorners=25, qualityLevel=0.01, minDistance=3)
    if points is None:
        return {"status": "no_texture", "texture_points": 0, "error_px": None}
    initial = points.reshape(-1, 2) + np.array([left, top], dtype=np.float32)
    tracked = initial.copy()
    previous = first
    for frame in range(src_frame + 1, dst_frame + 1):
        try:
            current = _gray(_get_frame(provider, frame))
        except FrameProviderError as error:
            return {"status": "frame_error", "detail": str(error), "texture_points": 0, "error_px": None}
        if current is None:
            return {"status": "no_frames", "texture_points": 0, "error_px": None}
        moved, status, _error = cv2.calcOpticalFlowPyrLK(
            previous, current, tracked.reshape(-1, 1, 2), None, winSize=(15, 15), maxLevel=2)
        valid = status.reshape(-1) == 1
        tracked = moved.reshape(-1, 2)[valid]
        initial = initial[valid]
        previous = current
        if len(tracked) == 0:
            break
    if len(tracked) == 0:
        return {"status": "no_tracking", "texture_points": 0, "error_px": None}
    displacement = np.median(tracked - initial, axis=0)
    predicted = np.array([cx, cy], dtype=np.float32) + displacement
    error = float(np.linalg.norm(predicted - np.array([dst_row["x"], dst_row["y"]], dtype=np.float32)))
    status = "ok" if len(tracked) >= settings["min_texture_points"] else "low_texture"
    return {
        "status": status, "texture_points": int(len(tracked)),
        "predicted_x": round(float(predicted[0]), 2), "predicted_y": round(float(predicted[1]), 2),
        "error_px": round(error, 2),
    }


def appearance_signal(provider, src_frame, src_row, dst_frame, dst_row):
    """Correlación de histograma HSV; solo se registra como señal auxiliar."""
    if provider is None:
        return None
    try:
        src_image = _get_frame(provider, src_frame)
        dst_image = _get_frame(provider, dst_frame)
    except FrameProviderError as error:
        return {"status": "frame_error", "detail": str(error), "score": None}
    if src_image is None or dst_image is None:
        return {"status": "no_frames", "score": None}

    def patch(image, row):
        x1, y1, x2, y2 = _row_box(row)
        cx, cy = row["x"], row["y"]
        half = max(6, int(max(x2 - x1, y2 - y1)))
        left, top = max(0, int(cx - half)), max(0, int(cy - half))
        right = min(image.shape[1], int(cx + half))
        bottom = min(image.shape[0], int(cy + half))
        region = image[top:bottom, left:right]
        if region.size == 0:
            return None
        return cv2.resize(region, (16, 16), interpolation=cv2.INTER_AREA)

    src_patch, dst_patch = patch(src_image, src_row), patch(dst_image, dst_row)
    if src_patch is None or dst_patch is None:
        return {"status": "no_patch", "score": None}
    hist_src = cv2.calcHist([cv2.cvtColor(src_patch, cv2.COLOR_BGR2HSV)], [0, 1], None,
                            [8, 8], [0, 180, 0, 256])
    hist_dst = cv2.calcHist([cv2.cvtColor(dst_patch, cv2.COLOR_BGR2HSV)], [0, 1], None,
                            [8, 8], [0, 180, 0, 256])
    cv2.normalize(hist_src, hist_src)
    cv2.normalize(hist_dst, hist_dst)
    score = cv2.compareHist(hist_src, hist_dst, cv2.HISTCMP_CORREL)
    return {"status": "ok", "score": round(float(score), 3)}




class VideoFrameProvider:
    """Lee cuadros del video por número relativo de corrida, con caché corta."""

    def __init__(self, path, start_frame=1):
        self.capture = cv2.VideoCapture(str(path))
        if not self.capture.isOpened():
            raise ValueError(f"No se pudo abrir {path}")
        self.offset = int(start_frame) - 1
        self.next_index = None
        self.cache = {}

    def get(self, frame):
        index = max(0, int(frame) + self.offset - 1)
        if index in self.cache:
            return self.cache[index]
        if self.next_index is None or not 0 <= index - self.next_index <= 250:
            self.capture.set(cv2.CAP_PROP_POS_FRAMES, index)
            self.next_index = index
        while self.next_index < index:
            if not self.capture.grab():
                return None
            self.next_index += 1
        ok, image = self.capture.read()
        if not ok:
            return None
        self.next_index = index + 1
        self.cache[index] = image
        if len(self.cache) > 8:
            self.cache.pop(next(iter(self.cache)))
        return image

    def close(self):
        self.capture.release()
