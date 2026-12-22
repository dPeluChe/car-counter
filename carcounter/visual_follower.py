"""Sigue un vehículo desde el clic de una persona comparando su imagen cuadro a cuadro.

No usa detecciones ni recorridos del sistema: es una ayuda visual para el conteo ciego.
Ajustado en calibración: docs/GUIDES/INSTRUCCIONES_ANOTADOR.md.
"""
import math

import cv2
import numpy as np

from carcounter.road_view import find_vehicle

SCALE = 2
CAR_BOX = (56, 30)
REACH = 5
TURNS = (-6, -3, 0, 3, 6)
MIN_SCORE, LOST_AFTER = 0.45, 20
# Detenido: sin salir de HOLD_PX en HOLD_AFTER cuadros. Ahí aprende sin moverse, para no derivar
HOLD_PX, HOLD_AFTER = 1.5, 10
# Aprende despacio y sin olvidar el inicio: en una fila lenta se resbalaba del auto
LEARNING, RECALL = 0.01, 0.005
DISTANCE_COST, TURN_COST = 0.006, 0.004
LINE_MARGIN = 6
MARGIN = SCALE * REACH
_YS, _XS = np.mgrid[-MARGIN:MARGIN + 1, -MARGIN:MARGIN + 1]
DISTANCE = DISTANCE_COST * (_XS ** 2 + _YS ** 2) / SCALE ** 2


def _warp(image, center, angle, width, height):
    c, s = math.cos(angle) / SCALE, math.sin(angle) / SCALE
    half_w, half_h = (width - 1) / 2, (height - 1) / 2
    matrix = np.array([[c, -s, center[0] - c * half_w + s * half_h],
                       [s, c, center[1] - s * half_w - c * half_h]])
    return cv2.warpAffine(image, matrix, (width, height), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                          borderMode=cv2.BORDER_REPLICATE)


def crossed_exit(before, after, exits):
    """Calle cuya línea de salida cruza el paso, en su sentido; None si ninguna."""
    step = np.subtract(after, before)
    for item in exits:
        a, b = np.array(item["line"], float)
        along = (b - a) / max(np.linalg.norm(b - a), 1e-9)
        a, b = a - along * LINE_MARGIN, b + along * LINE_MARGIN
        if np.dot(step, item["direction"]) <= 0:
            continue
        side = b - a
        denominator = step[0] * side[1] - step[1] * side[0]
        if abs(denominator) < 1e-9:
            continue
        gap = a - before
        t = (gap[0] * side[1] - gap[1] * side[0]) / denominator
        u = (gap[0] * step[1] - gap[1] * step[0]) / denominator
        if 0 < t <= 1 and 0 <= u <= 1:
            return item["street"]
    return None


def starting_angle(point, entry, exits):
    """Orientación probable del auto: la de la línea cercana o la tangente a la glorieta."""
    lines = [entry, *exits]
    middles = [np.mean(item["line"], axis=0) for item in lines]
    near = min(range(len(lines)), key=lambda index: math.dist(middles[index], point))
    if math.dist(middles[near], point) < 45:
        dx, dy = lines[near]["direction"]
    else:
        radius = np.subtract(point, np.mean(middles, axis=0))
        dx, dy = -radius[1], radius[0]
    return math.atan2(dy, dx)


def _box(length, width):
    """Ventana de comparación: chica para motos, larga para camiones; si no, la de un auto."""
    if length <= 17:
        return int(np.clip(length * 2 + 6, 20, 40)), int(np.clip(width * 2 + 6, 16, 26))
    if 34 < length <= 60 and width <= 20:
        return int(length * 2 + 4), int(np.clip(width * 2 + 4, 30, 44))
    return CAR_BOX


class Follower:
    def __init__(self, view, frame, point, angle, exits):
        now = view.at(frame)
        found = find_vehicle(now, point)
        if found is None:
            raise ValueError("ahí no veo un vehículo: haz clic justo encima de él o usa «Marcar a mano»")
        self.view, self.frame, self.exits = view, frame, exits
        self._center, length, width, seen_angle = found
        self.box, self.angle, self.length = _box(length, width), angle, length
        if seen_angle is not None and 1.5 * width < length <= 60:
            self.angle = min((seen_angle + turn for turn in (-math.pi, 0, math.pi)),
                             key=lambda option: abs(option - angle))
        self.point = self.start = now.original(self._center)
        self.velocity, self.misses, self.outcome = np.zeros(2), 0, None
        self._anchor, self._quiet = self._center, 0
        image, _, corner = now.vehicles(self._center)
        self.template = self._first = _warp(image, self._center - corner, self.angle, *self.box)

    def _locate(self, image, guess):
        best = None
        for turn in TURNS:
            angle = self.angle + math.radians(turn)
            window = _warp(image, guess, angle, self.box[0] + 2 * MARGIN, self.box[1] + 2 * MARGIN)
            scores = cv2.matchTemplate(window, self.template, cv2.TM_CCOEFF_NORMED)
            scores = scores - DISTANCE - TURN_COST * abs(turn)
            _, score, _, (left, top) = cv2.minMaxLoc(scores)
            if best is None or score > best[0]:
                best = (score, left, top, angle, window)
        return best

    @property
    def stopped(self):
        return self._quiet >= HOLD_AFTER

    def step(self):
        now = self.view.at(self.frame + 1)
        self.frame += 1
        found = guess = self._center + self.velocity
        *images, corner = now.vehicles(guess)
        # La primera ignora lo pintado en el piso; la diferencia aún distingue al auto bajo un árbol
        score, left, top, angle, window = max((self._locate(image, guess - corner) for image in images),
                                              key=lambda found: found[0])
        if score > MIN_SCORE:
            dx, dy = (left - MARGIN) / SCALE, (top - MARGIN) / SCALE
            c, s = math.cos(angle), math.sin(angle)
            found = guess + (c * dx - s * dy, s * dx + c * dy)
            self.misses = 0
            if math.dist(found, self._anchor) >= HOLD_PX:
                self._anchor, self._quiet = found, 0
            else:
                self._quiet += 1
            if self.stopped:
                found, left, top = self._anchor, MARGIN, MARGIN
            if not self.stopped or angle == self.angle:
                seen = window[top:top + self.box[1], left:left + self.box[0]]
                learned = (1 - LEARNING) * self.template + LEARNING * seen
                self.template = learned + RECALL * (self._first - learned)
                self.angle = angle
        else:
            self.misses += 1
        self.velocity = np.zeros(2) if self.stopped else 0.75 * self.velocity + 0.25 * (found - self._center)
        self._center = found
        before, self.point = self.point, now.original(found)
        street = crossed_exit(before, self.point, self.exits)
        source = self.view.source
        if street is not None:
            self.outcome = {"kind": "exit", "street": street, "frame": self.frame}
        elif self.misses >= LOST_AFTER or not (0 < self.point[0] < source.width and 0 < self.point[1] < source.height):
            self.outcome = {"kind": "lost", "frame": self.frame}

    def advance(self, count):
        """Hasta ``count`` posiciones más; se detiene al salir, perderse o acabar el video."""
        path = []
        while len(path) < count and self.outcome is None:
            if self.frame >= self.view.source.total_frames:
                self.outcome = {"kind": "end", "frame": self.frame}
                break
            self.step()
            path.append([round(float(value), 1) for value in self.point])
        return path
