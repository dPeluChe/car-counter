"""Sigue la cámara: lleva cada cuadro al encuadre donde se marcaron las calles."""
import cv2
import numpy as np

from carcounter.profile_reference import reference_frame

POINTS, MIN_KEPT, MIN_AGREE = 800, 40, .5
LK = dict(winSize=(21, 21), maxLevel=3, flags=cv2.OPTFLOW_USE_INITIAL_FLOW)


class CameraLost(RuntimeError):
    """El cuadro ya no se puede relacionar con el encuadre marcado."""


def _apply(matrix, points):
    return cv2.perspectiveTransform(np.asarray(points, np.float64).reshape(-1, 1, 2), matrix)


class CameraPath:
    """Homografía por cuadro, siempre contra la misma referencia: el error no se acumula."""

    def __init__(self, reference, frame_number=None, patience=30):
        self.frame_number, self.patience = frame_number, patience
        self._reference = cv2.cvtColor(reference, cv2.COLOR_BGR2GRAY)
        height, width = self._reference.shape
        points = cv2.goodFeaturesToTrack(self._reference, POINTS, .005, max(5, width // 140))
        if points is None or len(points) < MIN_KEPT:
            raise CameraLost("el cuadro de referencia no tiene detalle suficiente para seguir la cámara")
        self._points = points
        self._corners = np.float64([[0, 0], [width, 0], [0, height], [width, height]])
        self._to_frame = self._to_reference = np.eye(3)
        self.max_shift, self.estimated, self.missed, self._missing = 0.0, 0, 0, 0

    def update(self, frame):
        matrix = self._estimate(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))
        if matrix is None:
            self.missed += 1
            self._missing += 1
            if not self.estimated or self._missing > self.patience:
                raise CameraLost("la cámara cambió de encuadre o no hay detalle para seguirla")
            return
        self.estimated, self._missing = self.estimated + 1, 0
        self._to_frame, self._to_reference = matrix, np.linalg.inv(matrix)
        shift = np.linalg.norm(_apply(matrix, self._corners)[:, 0] - self._corners, axis=1).max()
        self.max_shift = max(self.max_shift, float(shift))

    def _estimate(self, gray):
        guess = _apply(self._to_frame, self._points).astype(np.float32)
        moved, found, _ = cv2.calcOpticalFlowPyrLK(self._reference, gray, self._points, guess, **LK)
        back, returned, _ = cv2.calcOpticalFlowPyrLK(gray, self._reference, moved, self._points.copy(), **LK)
        kept = ((found[:, 0] == 1) & (returned[:, 0] == 1)
                & (np.linalg.norm(back - self._points, axis=2)[:, 0] < .7))
        if kept.sum() < MIN_KEPT:
            return None
        matrix, agree = cv2.findHomography(self._points[kept], moved[kept], cv2.RANSAC, 1.5)
        if matrix is None or agree.mean() < MIN_AGREE or agree.sum() < MIN_KEPT:
            return None
        return matrix

    def to_reference(self, x, y):
        return tuple(float(value) for value in _apply(self._to_reference, [(x, y)])[0, 0])

    def to_frame(self, polygons):
        """Polígonos o trazos marcados, en las coordenadas del cuadro actual."""
        return {name: np.rint(_apply(self._to_frame, points)[:, 0]).astype(np.int32)
                for name, points in polygons.items() if len(points)}

    def box_to_reference(self, x, y, box):
        """El punto llevado al encuadre marcado y su caja desplazada con él, sin deformarla."""
        to_x, to_y = self.to_reference(x, y)
        x1, y1, x2, y2 = box
        return to_x, to_y, (x1 + to_x - x, y1 + to_y - y, x2 + to_x - x, y2 + to_y - y)

    def lines_to_frame(self, lines):
        ends = self.to_frame({i: (line["pt1"], line["pt2"]) for i, line in enumerate(lines)})
        return [{**line, "pt1": tuple(ends[i][0].tolist()), "pt2": tuple(ends[i][1].tolist())}
                for i, line in enumerate(lines)]

    def summary(self):
        return {"reference_frame": self.frame_number, "frames": self.estimated + self.missed,
                "frames_without_estimate": self.missed, "max_shift_px": round(self.max_shift, 1)}


def open_camera_path(config, video, fps):
    """Referencia: el cuadro donde se marcaron las calles."""
    frame = (config.get("street_marks") or {}).get("frame")
    if not frame:
        raise ValueError("para seguir la cámara el perfil necesita calles marcadas (make mark)")
    return CameraPath(reference_frame(video, frame), frame, patience=max(1, round(fps or 30)))
