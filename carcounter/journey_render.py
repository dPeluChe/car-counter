"""Dibujo reusable de recorridos numerados por acceso.

Las posiciones vienen de observaciones grabadas o del monitor en vivo. El
renderer no interpola huecos ni inventa continuaciones: una ausencia cierra la
estela y una reaparición abre un segmento nuevo.
"""

from __future__ import annotations

import colorsys
import json
import math
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np

from carcounter.draw_utils import ShapeDrawer, TextStyler
from carcounter.render_transform import RenderTransform

PROPOSED_KINDS = {"proposed", "association_proposed", "propuesta", "candidato"}
ACCEPTED_ASSOCIATION_KINDS = {"accepted", "association_accepted", "aceptada"}
STATUS_LABELS = {
    "pending": "pendiente",
    "transit": "transito",
    "exit": "salida",
    "interruption": "interrupcion",
    "video_end": "fin tramo",
}
PANEL_STATUS_ORDER = ("transit", "exit", "interruption", "video_end", "pending")


def journey_color(number):
    """Color BGR estable por número; solo separa visualmente trayectorias."""
    number = int(number)
    if number < 1:
        raise ValueError("El número de recorrido debe ser positivo")
    hue = ((number - 1) * 0.6180339887498949) % 1.0
    red, green, blue = colorsys.hsv_to_rgb(hue, 0.78, 1.0)
    return int(blue * 255), int(green * 255), int(red * 255)


def load_journey_package(path):
    """Lee el paquete de recorridos y valida la tabla usada por el render."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("journeys"), list):
        raise ValueError(f"{path}: se requiere el paquete --output-journey-events-json con 'journeys'")
    numbers = []
    for row in data["journeys"]:
        if not isinstance(row, dict) or not row.get("journey_number"):
            raise ValueError(f"{path}: cada recorrido requiere journey_number")
        numbers.append(int(row["journey_number"]))
    if len(numbers) != len(set(numbers)):
        raise ValueError(f"{path}: números de recorrido repetidos")
    return data


def journeys_by_number(package):
    return {int(row["journey_number"]): row for row in package.get("journeys", [])}


def _optional_int(value):
    if value in (None, ""):
        return None
    return int(value)


def journey_status_at(row, frame, active=False):
    """Estado visible de un recorrido en un cuadro relativo."""
    exit_frame = _optional_int(row.get("exit_frame"))
    last_frame = (_optional_int(row.get("last_observation_frame"))
                  or _optional_int(row.get("analysis_end_frame"))
                  or _optional_int(row.get("admission_frame")))
    admission = _optional_int(row.get("admission_frame")) or 1
    if exit_frame is not None and frame >= exit_frame:
        key = "exit"
    elif row.get("end_reason") == "track_lost" and last_frame is not None and frame > last_frame:
        key = "interruption"
    elif row.get("end_reason") == "video_end" and last_frame is not None and frame >= last_frame:
        key = "video_end"
    elif frame < admission:
        key = "pending"
    else:
        key = "transit"
    return {
        "key": key, "label": STATUS_LABELS[key], "active": bool(active),
        "destination": (row.get("exit_destination") or "") if key == "exit" else "",
    }


def status_counts(statuses):
    counts = {key: 0 for key in PANEL_STATUS_ORDER}
    for status in statuses.values():
        counts[status["key"]] = counts.get(status["key"], 0) + 1
    return counts


class JourneyOverlay:
    """Mantiene estelas por recorrido y dibuja puntos, cortes y panel."""

    def __init__(self, *, access="", fps=30.0, start_frame=1, trail_length=45,
                 transform=None, show_boxes=False, show_panel=True, journeys=None,
                 provisional=False):
        if trail_length < 2:
            raise ValueError("La estela del render debe cubrir al menos dos observaciones")
        self.access = access or "todos"
        self.fps = float(fps or 30.0)
        self.start_frame = int(start_frame or 1)
        self.trail_length = int(trail_length)
        self.transform = transform or RenderTransform()
        self.show_boxes = bool(show_boxes)
        self.show_panel = bool(show_panel)
        self.journey_rows = {
            int(number): row for number, row in (journeys or {}).items()
        }
        self.history = defaultdict(list)
        self.lost_marks = defaultdict(list)
        self._open_segment = {}
        self._segment_number = defaultdict(int)
        self._last_point = {}
        self.current_observations = {}
        self.statuses = {}
        self.frame_number = 0
        self.source_frame = None
        self.provisional = bool(provisional)

    def update(self, frame_number, observations, statuses=None, source_frame=None):
        """Absorbe un cuadro completo; debe llamarse aunque no haya observaciones."""
        frame_number = int(frame_number)
        if frame_number < self.frame_number:
            raise ValueError("Los cuadros del render deben avanzar en orden")
        self.frame_number = frame_number
        self.source_frame = source_frame
        self.current_observations = {}
        active = set()
        for row in observations:
            number = row.get("journey_number")
            if number in (None, ""):
                continue
            number = int(number)
            series = self._series_key(row, number)
            active.add(series)
            self.current_observations[series] = row
            if not self._open_segment.get(series):
                self._segment_number[series] += 1
                self._open_segment[series] = True
            point = {
                "frame": frame_number, "x": int(row["x"]), "y": int(row["y"]),
                "kind": row.get("kind") or "original",
                "segment": self._segment_number[series],
            }
            self.history[series].append(point)
            self.history[series] = self.history[series][-self.trail_length:]
            self._last_point[series] = point
        for series in list(self._open_segment):
            if series in active or not self._open_segment[series]:
                continue
            last = self._last_point.get(series)
            if last is not None and not self._closed_after_end(series[0], frame_number):
                self.lost_marks[series].append(dict(last, lost_frame=frame_number))
                self.lost_marks[series] = self.lost_marks[series][-4:]
            self._open_segment[series] = False
        self.statuses = dict(statuses or {})

    def _closed_after_end(self, number, frame_number):
        row = self.journey_rows.get(int(number)) or {}
        end = _optional_int(row.get("analysis_end_frame"))
        return (end is not None and frame_number > end
                and row.get("end_reason") in ("exit_registered", "video_end"))

    @staticmethod
    def _series_key(row, number):
        kind = row.get("kind") or "original"
        if kind in PROPOSED_KINDS:
            category = "proposed"
        elif kind in ACCEPTED_ASSOCIATION_KINDS:
            category = "accepted"
        else:
            category = "original"
        return int(number), int(row.get("track_id") or 0), category

    def draw(self, frame):
        self.draw_annotations(frame)
        if self.show_panel:
            self.draw_panel(frame)

    def draw_annotations(self, frame):
        series_keys = sorted(set(self.history) | set(self.current_observations))
        radius = max(6, int(round(9 * self.transform.scale)))
        label_positions = self._spread_current_labels(frame.shape[1], frame.shape[0], radius)
        for series in series_keys:
            number = series[0]
            color = journey_color(number)
            self._draw_trail(frame, series, color)
            self._draw_lost_marks(frame, series)
            row = self.current_observations.get(series)
            if row is not None:
                self._draw_current(frame, number, row, color, label_positions.get(series))

    def draw_panel(self, frame, *, x0=None, width=None):
        self._draw_panel(frame, x0=x0, width=width)

    def _spread_current_labels(self, width, height, radius):
        if not self.current_observations:
            return {}
        items = sorted(self.current_observations)
        positions = {}
        for series in items:
            x, y = self.transform.point(self.current_observations[series]["x"],
                                        self.current_observations[series]["y"])
            positions[series] = [float(x), float(y)]
        minimum = radius * 2 + 3
        for _iteration in range(18):
            moved = False
            for left_index, left in enumerate(items):
                for right in items[left_index + 1:]:
                    dx = positions[right][0] - positions[left][0]
                    dy = positions[right][1] - positions[left][1]
                    distance = math.hypot(dx, dy)
                    if distance >= minimum:
                        continue
                    if distance < 0.1:
                        angle = math.radians((left[0] * 37 + right[0] * 19 + left[1] * 11) % 360)
                        dx, dy, distance = math.cos(angle), math.sin(angle), 1.0
                    push = (minimum - distance) / 2 + 0.4
                    ux, uy = dx / distance, dy / distance
                    positions[left][0] -= ux * push
                    positions[left][1] -= uy * push
                    positions[right][0] += ux * push
                    positions[right][1] += uy * push
                    moved = True
            for point in positions.values():
                point[0] = max(0.0, min(float(width - 1), point[0]))
                point[1] = max(0.0, min(float(height - 1), point[1]))
            if not moved:
                break
        return {series: (int(round(point[0])), int(round(point[1])))
                for series, point in positions.items()}

    def trail_segments(self, number):
        segments = []
        for series in sorted(key for key in self.history if key[0] == number):
            local = []
            for point in self.history.get(series, []):
                if not local or local[-1][0] != point["segment"]:
                    local.append((point["segment"], []))
                local[-1][1].append((point["x"], point["y"]))
            segments.extend(points for _segment, points in local)
        return segments

    def lost_mark_count(self, number):
        return sum(len(marks) for series, marks in self.lost_marks.items() if series[0] == number)

    def _draw_trail(self, frame, series, color):
        points = self.history.get(series, [])
        for previous, current in zip(points, points[1:]):
            continuous = (previous["segment"] == current["segment"]
                          and current["frame"] == previous["frame"] + 1)
            if not continuous:
                continue
            start = self.transform.point(previous["x"], previous["y"])
            end = self.transform.point(current["x"], current["y"])
            if current["kind"] in PROPOSED_KINDS:
                self._dashed_line(frame, start, end, color)
            else:
                cv2.line(frame, start, end, color, 2, cv2.LINE_AA)

    @staticmethod
    def _dashed_line(frame, start, end, color):
        x1, y1 = start
        x2, y2 = end
        length = max(1.0, float(np.hypot(x2 - x1, y2 - y1)))
        pieces = max(1, int(length // 4))
        for index in range(0, pieces, 2):
            t0 = index / pieces
            t1 = min(1.0, (index + 1) / pieces)
            cv2.line(frame, (round(x1 + (x2 - x1) * t0), round(y1 + (y2 - y1) * t0)),
                     (round(x1 + (x2 - x1) * t1), round(y1 + (y2 - y1) * t1)),
                     color, 1, cv2.LINE_AA)

    def _draw_lost_marks(self, frame, series):
        for mark in self.lost_marks.get(series, []):
            if self.frame_number - mark["lost_frame"] > self.trail_length:
                continue
            x, y = self.transform.point(mark["x"], mark["y"])
            radius = max(5, int(round(7 * self.transform.scale)))
            color = (35, 35, 255)
            cv2.line(frame, (x - radius, y - radius), (x + radius, y + radius), color, 2, cv2.LINE_AA)
            cv2.line(frame, (x - radius, y + radius), (x + radius, y - radius), color, 2, cv2.LINE_AA)

    def _draw_current(self, frame, number, row, color, label_position=None):
        anchor = self.transform.point(row["x"], row["y"])
        x, y = label_position or anchor
        radius = max(6, int(round(9 * self.transform.scale)))
        kind = row.get("kind") or "original"
        if self.show_boxes and row.get("bbox"):
            ShapeDrawer.bbox(frame, *self.transform.box(row["bbox"]), color, thickness=2)
        if (x, y) != anchor:
            cv2.line(frame, anchor, (x, y), (15, 15, 15), 3, cv2.LINE_AA)
            cv2.line(frame, anchor, (x, y), color, 1, cv2.LINE_AA)
            cv2.circle(frame, anchor, 3, (15, 15, 15), -1, cv2.LINE_AA)
            cv2.circle(frame, anchor, 2, color, -1, cv2.LINE_AA)
        if kind in PROPOSED_KINDS:
            cv2.circle(frame, (x, y), radius, (20, 20, 20), -1, cv2.LINE_AA)
            cv2.circle(frame, (x, y), radius, color, 2, cv2.LINE_AA)
        else:
            cv2.circle(frame, (x, y), radius + 1, (15, 15, 15), -1, cv2.LINE_AA)
            cv2.circle(frame, (x, y), radius, color, -1, cv2.LINE_AA)
            if kind in ACCEPTED_ASSOCIATION_KINDS:
                cv2.circle(frame, (x, y), radius + 2, (240, 240, 240), 1, cv2.LINE_AA)
        blue, green, red = color
        luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
        text_color = (20, 20, 20) if luminance > 130 and kind not in PROPOSED_KINDS else (245, 245, 245)
        TextStyler.centered(frame, str(number), x, y, text_color, scale=0.42, thickness=1)

    def _draw_panel(self, frame, *, x0=None, width=None):
        height, frame_width = frame.shape[:2]
        rows = sorted(self.statuses.items())
        pad = max(5, int(round(8 * self.transform.scale)))
        header_h = max(62, int(round(86 * self.transform.scale)))
        panel_w = width or min(max(250, int(frame_width * 0.25)), 400, max(120, frame_width - 2 * pad))
        available = max(18, height - header_h - 3 * pad)
        row_h = max(11, min(20, available // max(1, min(len(rows), 60))))
        row_scale = max(0.3, min(0.42, row_h * 0.027))
        max_rows = max(1, available // row_h)
        visible = rows[:max_rows]
        panel_h = min(height - 2 * pad, header_h + row_h * len(visible) + 2 * pad + (12 if len(rows) > max_rows else 0))
        x0 = max(0, frame_width - panel_w - pad) if x0 is None else x0
        y0 = pad
        ShapeDrawer.panel_bg(frame, x0, y0, panel_w, panel_h, (12, 12, 12), 0.68, (75, 75, 75))
        x = x0 + pad
        y = y0 + pad + 12
        title = f"ACCESO {self.access}"
        if self.provisional:
            title += "  PROVISIONAL"
        TextStyler.draw(frame, title, (x, y), (240, 240, 240), scale=0.44, thickness=1)
        source = self.source_frame if self.source_frame is not None else self.frame_number + self.start_frame - 1
        seconds = max(0.0, (source - 1) / self.fps) if self.fps else 0.0
        y += 17
        TextStyler.draw(frame, f"cuadro {self.frame_number}  original {source}  t {seconds:0.1f}s",
                        (x, y), (190, 190, 190), scale=0.34)
        counts = status_counts(self.statuses)
        first_counts = "  ".join(f"{STATUS_LABELS[key]} {counts.get(key, 0)}" for key in PANEL_STATUS_ORDER[:2])
        second_counts = "  ".join(f"{STATUS_LABELS[key]} {counts.get(key, 0)}" for key in PANEL_STATUS_ORDER[2:5])
        y += 16
        TextStyler.draw(frame, first_counts, (x, y), (190, 190, 190), scale=0.31)
        y += 14
        TextStyler.draw(frame, second_counts, (x, y), (190, 190, 190), scale=0.31)
        y += 5
        for number, status in visible:
            y += row_h
            color = journey_color(number)
            cv2.circle(frame, (x + 5, y - 3), 4, color, -1, cv2.LINE_AA)
            destination = f" {status['destination']}" if status.get("destination") else ""
            active = " sin senal" if status["key"] == "transit" and not status.get("active") else ""
            label = f"{number:02d} {status['label']}{destination}{active}"
            TextStyler.draw(frame, label[:38], (x + 14, y), (225, 225, 225), scale=row_scale)
        if len(rows) > max_rows:
            y += 12
            TextStyler.draw(frame, f"+{len(rows) - max_rows} recorridos", (x, y), (180, 180, 180), scale=0.3)
        if self.provisional:
            y += 12
            TextStyler.draw(frame, "estados provisionales: el cierre lo define el render offline",
                            (x, y), (150, 180, 220), scale=0.28)


def runtime_observations(tracked_boxes, monitor):
    """Convierte cajas vivas en observaciones numeradas por el monitor."""
    rows = []
    for x1, y1, x2, y2, track_id, cls_name in tracked_boxes:
        number = monitor.track_to_journey.get(int(track_id))
        if number is None:
            continue
        rows.append({
            "track_id": int(track_id), "journey_number": number, "kind": "original",
            "x": (int(x1) + int(x2)) // 2, "y": (int(y1) + int(y2)) // 2,
            "bbox": (int(x1), int(y1), int(x2), int(y2)), "class": cls_name,
        })
    return rows


def runtime_statuses(monitor, counting_events, frame_number, active_numbers):
    events_by_track = {}
    for event in counting_events:
        events_by_track.setdefault(event.get("track_id"), event)
    statuses = {}
    for number, candidate in sorted(monitor.journeys.items()):
        event = events_by_track.get(candidate["track_id"], {})
        row = {
            "admission_frame": candidate["admission_frame"],
            "exit_frame": event.get("frame", ""),
            "exit_destination": event.get("destination", ""),
            "end_reason": "",
        }
        statuses[number] = journey_status_at(row, frame_number, active=number in active_numbers)
    return statuses
