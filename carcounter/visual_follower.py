"""Sigue un auto desde el clic de una persona comparando su imagen cuadro a cuadro.

No usa detecciones ni recorridos del sistema: es una ayuda visual para el conteo ciego.
Ajustado en calibración: docs/GUIDES/INSTRUCCIONES_ANOTADOR.md.
"""
import math

import cv2
import numpy as np

SCALE = 2
LENGTH, WIDTH = 56, 30
REACH = 5
TURNS = (-6, -3, 0, 3, 6)
MIN_SCORE, LOST_AFTER = 0.45, 20
LEARNING, DISTANCE_COST, TURN_COST = 0.02, 0.006, 0.004
LINE_MARGIN = 6


def _warp(image, center, angle, width, height):
    c, s = math.cos(angle) / SCALE, math.sin(angle) / SCALE
    half_w, half_h = (width - 1) / 2, (height - 1) / 2
    matrix = np.array([[c, -s, center[0] - c * half_w + s * half_h],
                       [s, c, center[1] - s * half_w - c * half_h]])
    return cv2.warpAffine(image, matrix, (width, height), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                          borderMode=cv2.BORDER_REPLICATE).astype(np.float32)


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


class Follower:
    def __init__(self, source, frame, point, angle, exits):
        self.source, self.frame, self.exits = source, frame, exits
        self.point, self.angle = np.array(point, float), angle
        self.velocity, self.misses = np.zeros(2), 0
        self.template = _warp(source.frame(frame), self.point, angle, LENGTH, WIDTH)
        self.outcome = None
        margin = SCALE * REACH
        ys, xs = np.mgrid[-margin:margin + 1, -margin:margin + 1]
        self._distance = DISTANCE_COST * (xs ** 2 + ys ** 2) / SCALE ** 2
        self._margin = margin

    def _locate(self, image, guess):
        margin, best = self._margin, None
        for turn in TURNS:
            angle = self.angle + math.radians(turn)
            window = _warp(image, guess, angle, LENGTH + 2 * margin, WIDTH + 2 * margin)
            scores = cv2.matchTemplate(window, self.template, cv2.TM_CCOEFF_NORMED)
            scores = scores - self._distance - TURN_COST * abs(turn)
            _, score, _, (left, top) = cv2.minMaxLoc(scores)
            if best is None or score > best[0]:
                best = (score, left, top, angle, window)
        return best

    def step(self):
        image = self.source.frame(self.frame + 1)
        self.frame += 1
        guess = self.point + self.velocity
        score, left, top, angle, window = self._locate(image, guess)
        found = guess
        if score > MIN_SCORE:
            dx, dy = (left - self._margin) / SCALE, (top - self._margin) / SCALE
            c, s = math.cos(angle), math.sin(angle)
            found = guess + (c * dx - s * dy, s * dx + c * dy)
            seen = window[top:top + WIDTH, left:left + LENGTH]
            self.template = (1 - LEARNING) * self.template + LEARNING * seen
            self.angle, self.misses = angle, 0
        else:
            self.misses += 1
        self.velocity = 0.75 * self.velocity + 0.25 * (found - self.point)
        before, self.point = self.point, found
        street = crossed_exit(before, found, self.exits)
        height, width = image.shape[:2]
        if street is not None:
            self.outcome = {"kind": "exit", "street": street, "frame": self.frame}
        elif self.misses >= LOST_AFTER or not (0 < found[0] < width and 0 < found[1] < height):
            self.outcome = {"kind": "lost", "frame": self.frame}

    def advance(self, count):
        """Hasta ``count`` posiciones más; se detiene al salir, perderse o acabar el video."""
        path = []
        while len(path) < count and self.outcome is None:
            if self.frame >= self.source.total_frames:
                self.outcome = {"kind": "end", "frame": self.frame}
                break
            self.step()
            path.append([round(float(self.point[0]), 1), round(float(self.point[1]), 1)])
        return path
