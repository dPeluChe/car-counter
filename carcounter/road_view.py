"""Video sin pavimento: compensa el movimiento de la cámara y resta la calle vacía."""
import math
from pathlib import Path

import cv2
import numpy as np

SAMPLES, MARGIN = 300, 130
STEADY, RUN_CREDIT, BINS = 12, 3, 32
CONTRAST = 25
# Diferencia con la calle desde la que un píxel empieza a ser, y ya es del todo, vehículo
OPAQUE = (12, 35)


def road_cache(video):
    """Subir la versión al cambiar ``empty_road``, el muestreo o el lector del video."""
    return Path(video).with_suffix(".calle-v2.png")


def empty_road(views):
    """Calle vacía por píxel: el tono que más veces reaparece, no el que más dura.

    Una fila detenida en el semáforo dura mucho pero es un solo episodio; el pavimento vuelve
    a verse entre auto y auto.
    """
    tone = np.stack([cv2.cvtColor(view, cv2.COLOR_BGR2GRAY) for view in views])
    credit, run = np.ones(tone.shape, bool), np.zeros(tone.shape[1:], np.int16)
    for index in range(1, len(tone)):
        run = np.where(cv2.absdiff(tone[index], tone[index - 1]) > STEADY, 0, run + 1)
        credit[index] = run < RUN_CREDIT
    width, pixels = 256 // BINS, np.arange(tone[0].size)
    votes = np.zeros((BINS, tone[0].size), np.float32)
    for shade, counts in zip(tone, credit):
        keep = counts.ravel()
        votes[(shade.ravel() // width)[keep], pixels[keep]] += 1
    votes = votes.reshape(BINS, *tone.shape[1:])
    padded = np.pad(votes, ((1, 1), (0, 0), (0, 0)))
    best = (padded[:-2] + 2 * padded[1:-1] + padded[2:]).argmax(axis=0) * width + width // 2
    total, count = np.zeros(views[0].shape, np.float32), np.zeros(best.shape, np.float32)
    for index, view in enumerate(views):
        same = (np.abs(tone[index].astype(np.int16) - best) <= width) & credit[index]
        total += view * same[..., None]
        count += same
    road = total / np.maximum(count, 1)[..., None]
    empty = count == 0
    if empty.any():
        road[empty] = np.median(np.stack([view[empty] for view in views]), axis=0)
    return road.astype(np.uint8)


def sampled(capture, count, step):
    """(desfase, imagen) de uno de cada step cuadros desde donde está el video, sin decodificar los demás."""
    for offset in range(count):
        if offset % step:
            if not capture.grab():
                return
            continue
        ok, image = capture.read()
        if not ok:
            return
        yield offset, image


class CameraSteady:
    """Movimiento de cada cuadro respecto a uno de referencia."""

    def __init__(self, reference):
        self._reference = reference
        self._features = cv2.goodFeaturesToTrack(reference, 500, 0.01, 12)
        self._still = np.float64([[1, 0, 0], [0, 1, 0]])

    def motion(self, image):
        if self._features is None:
            return self._still
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        moved, found, _ = cv2.calcOpticalFlowPyrLK(self._reference, gray, self._features, None,
                                                   winSize=(15, 15), maxLevel=2)
        keep = found[:, 0] == 1
        if keep.sum() < 10:
            return self._still
        motion, _ = cv2.estimateAffinePartial2D(moved[keep], self._features[keep], ransacReprojThreshold=1.0)
        return self._still if motion is None else motion


class RoadView:
    """Coordenadas ``fijas``: las del cuadro de referencia, recortadas a la zona de estudio."""

    def __init__(self, source, lines, cache=None):
        self.source = source
        points = np.array([point for item in lines for point in item["line"]])
        low = np.maximum(points.min(axis=0) - MARGIN, 0).astype(int)
        high = np.minimum(points.max(axis=0) + MARGIN, (source.width, source.height)).astype(int)
        self.offset, self._area = low.astype(float), (slice(low[1], high[1]), slice(low[0], high[0]))
        middle = max(1, source.total_frames // 2)
        self._reference = cv2.cvtColor(self._cut(middle), cv2.COLOR_BGR2GRAY)
        self._motion = CameraSteady(self._reference).motion
        self.road = self._load(cache)
        self.pavement = np.median(self.road.reshape(-1, 3), axis=0)

    def _cut(self, frame):
        return self.source.frame(frame)[self._area]

    def _load(self, cache):
        if cache and Path(cache).is_file():
            road = cv2.imread(str(cache))
            if road is not None and road.shape[:2] == self._reference.shape:
                return road.astype(np.float32)
        total = self.source.total_frames
        frames = np.unique(np.linspace(1, total, min(SAMPLES, total)).astype(int))
        views = []
        for frame in frames:
            image = self._cut(int(frame))
            views.append(cv2.warpAffine(image, self._motion(image), image.shape[1::-1],
                                        borderMode=cv2.BORDER_REPLICATE))
        road = empty_road(views)
        if cache:
            partial = Path(cache).with_name(f".{Path(cache).name}")
            cv2.imwrite(str(partial), road)
            partial.replace(cache)
        return road.astype(np.float32)

    def at(self, frame):
        image = self._cut(frame)
        return RoadFrame(self, image, self._motion(image))


class RoadFrame:
    def __init__(self, view, image, motion):
        self.view, self.image, self.motion = view, image, motion

    def fixed(self, point):
        return self.motion[:, :2] @ (np.asarray(point, float) - self.view.offset) + self.motion[:, 2]

    def original(self, point):
        return np.linalg.solve(self.motion[:, :2], np.asarray(point, float) - self.motion[:, 2]) + self.view.offset

    def _patches(self, center, radius=70):
        """(imagen, diferencia con la calle vacía, esquina) alrededor de un punto fijo."""
        x, y = int(center[0]) - radius, int(center[1]) - radius
        motion, side = self.motion.copy(), 2 * radius
        motion[:, 2] -= (x, y)
        now = cv2.warpAffine(self.image, motion, (side, side), borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
        height, width = self.view.road.shape[:2]
        if 0 <= x <= width - side and 0 <= y <= height - side:
            road = self.view.road[y:y + side, x:x + side]
        else:
            road = cv2.warpAffine(self.view.road, np.float32([[1, 0, -x], [0, 1, -y]]), (side, side),
                                  borderMode=cv2.BORDER_REPLICATE)
        return now, now - road, np.array((x, y), float)

    def around(self, center, radius=70):
        """(diferencia con la calle vacía, esquina) alrededor de un punto fijo."""
        return self._patches(center, radius)[1:]

    def vehicles(self, center):
        """(solo los vehículos, sin restarles lo pintado en el piso; diferencia con la calle vacía; esquina)."""
        now, difference, corner = self._patches(center)
        low, high = OPAQUE
        solid = np.clip((np.abs(difference).max(axis=2, keepdims=True) - low) / (high - low), 0, 1)
        return (solid * (now - self.view.pavement)).astype(np.float32), difference, corner


def find_vehicle(frame, point, reach=22, spread=7.0):
    """(centro fijo, largo, ancho, ángulo o None) del vehículo junto al clic; None si solo hay calle."""
    center = frame.fixed(point)
    difference, corner = frame.around(center)
    energy = np.abs(difference).max(axis=2)
    # Tope bajo: un auto blanco vecino no debe ganarle a una moto oscura más cercana al clic
    smooth = cv2.GaussianBlur(np.minimum(energy, CONTRAST), (0, 0), 2.0)
    ys, xs = np.mgrid[:energy.shape[0], :energy.shape[1]]
    local = center - corner
    away = np.hypot(xs - local[0], ys - local[1])
    weight = np.where(away <= reach, smooth * np.exp(-away ** 2 / (2 * spread ** 2)), 0)
    y, x = np.unravel_index(weight.argmax(), weight.shape)
    if smooth[y, x] < 9:
        return None
    peak = np.array((x, y), float) + corner
    _, labels = cv2.connectedComponents((energy > 20).astype(np.uint8), connectivity=4)
    near = labels[np.hypot(xs - x, ys - y) < 4]
    near = near[near > 0]
    if not len(near):
        return peak, 8.0, 5.0, None
    ys, xs = np.nonzero(labels == np.bincount(near).argmax())
    (cx, cy), (length, width), angle = cv2.minAreaRect(np.float32(np.c_[xs, ys]))
    if width > length:
        length, width, angle = width, length, angle + 90
    alone = length <= 36 and width <= 18
    return (np.array((cx, cy)) + corner if alone else peak), length, width, math.radians(angle)
