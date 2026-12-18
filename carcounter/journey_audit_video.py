"""Recortes y clips de auditoría en video limpio y marcado."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import cv2

CROP_PX = 120
MARK_COLOR = (40, 40, 240)
CLEAN_COLOR = (220, 220, 220)


class VideoAccessor:
    """Lee cuadros por frame relativo de corrida con avance secuencial y caché corta."""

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


def _box_from_moment(moment):
    if moment.get("bbox"):
        return tuple(float(value) for value in moment["bbox"])
    if moment.get("x") is None or moment.get("y") is None:
        return None
    x, y = float(moment["x"]), float(moment["y"])
    return x - 10, y - 10, x + 10, y + 10


def _crop_bounds(image, box, crop_px):
    x1, y1, x2, y2 = box
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    height, width = image.shape[:2]
    left = max(0, int(cx - crop_px))
    top = max(0, int(cy - crop_px))
    right = min(width, int(cx + crop_px))
    bottom = min(height, int(cy + crop_px))
    if right <= left or bottom <= top:
        return None
    return left, top, right, bottom


def _draw_marks(patch, box, left, top, label, focus=False):
    x1, y1, x2, y2 = box
    cv2.rectangle(patch, (int(x1) - left, int(y1) - top),
                  (int(x2) - left, int(y2) - top), MARK_COLOR, 2)
    cx, cy = int((x1 + x2) / 2) - left, int((y1 + y2) / 2) - top
    cv2.drawMarker(patch, (cx, cy), MARK_COLOR, cv2.MARKER_CROSS, 12, 2)
    if focus:
        cv2.circle(patch, (cx, cy), 14, MARK_COLOR, 1, cv2.LINE_AA)
    for color, thickness in (((255, 255, 255), 2), ((0, 0, 0), 1)):
        cv2.putText(patch, label, (4, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.42, color, thickness)
    return patch


def export_case_media(case, video_path, rows_by_journey, output_dir, *, start_frame=1,
                      final_frame=None, crop_px=CROP_PX, clips=False, clip_window=30,
                      fps=30.0):
    """Escribe recortes limpios/marcados y opcionalmente clips antes/durante/después."""
    if not video_path:
        return {"available": False, "reason": "sin_video"}
    output = Path(output_dir)
    case_dir = output / "casos" / str(case["journey_number"])
    case_dir.mkdir(parents=True, exist_ok=True)
    accessor = VideoAccessor(video_path, start_frame=start_frame)
    crops = {}
    try:
        for label, moment in case.get("moments", {}).items():
            box = _box_from_moment(moment)
            if box is None:
                continue
            image = accessor.get(moment["relative_frame"])
            if image is None:
                continue
            bounds = _crop_bounds(image, box, crop_px)
            if bounds is None:
                continue
            left, top, right, bottom = bounds
            clean = image[top:bottom, left:right].copy()
            marked = clean.copy()
            _draw_marks(marked, box, left, top,
                        f"#{case['journey_number']} ID {case['track_id']} f{moment['source_frame']}",
                        focus=label == "durante")
            clean_path = case_dir / f"{label}-limpio.jpg"
            marked_path = case_dir / f"{label}-marcado.jpg"
            cv2.imwrite(str(clean_path), clean)
            cv2.imwrite(str(marked_path), marked)
            crops[label] = {
                "clean": f"casos/{case['journey_number']}/{label}-limpio.jpg",
                "marked": f"casos/{case['journey_number']}/{label}-marcado.jpg",
            }
        media = {"available": True, "crops": crops, "clips": {}}
        if clips:
            media["clips"] = _write_clips(
                case, accessor, rows_by_journey.get(int(case["journey_number"]), []),
                case_dir, output, final_frame, crop_px, clip_window, fps)
        return media
    finally:
        accessor.close()


def _write_clips(case, accessor, journey_rows, case_dir, output, final_frame,
                 crop_px, clip_window, fps):
    if not journey_rows:
        return {}
    focus = int(case["focus_frame"])
    start = max(1, focus - int(clip_window))
    end = int(final_frame or focus + clip_window)
    end = min(end, focus + int(clip_window))
    during_box = _box_from_moment(case["moments"]["durante"])
    if during_box is None:
        return {}
    bounds = None
    writers = {}
    clips = {}
    try:
        for frame in range(start, end + 1):
            image = accessor.get(frame)
            if image is None:
                continue
            if bounds is None:
                bounds = _crop_bounds(image, during_box, crop_px)
                if bounds is None:
                    return {}
                left, top, right, bottom = bounds
                size = (right - left, bottom - top)
                for label in ("limpio", "marcado"):
                    path = case_dir / f"clip-{label}.mp4"
                    writers[label] = (cv2.VideoWriter(
                        str(path), cv2.VideoWriter_fourcc(*"mp4v"), float(fps), size), path)
            left, top, right, bottom = bounds
            clean = image[top:bottom, left:right].copy()
            if clean.size == 0:
                continue
            writers["limpio"][0].write(clean)
            end = case.get("analysis_end_frame")
            usable = [item for item in journey_rows
                      if end is None or item["frame"] <= int(end)]
            row = min(usable or journey_rows, key=lambda item: abs(item["frame"] - frame))
            box = (row["bbox"] if row.get("bbox") else
                   (row["x"] - 10, row["y"] - 10, row["x"] + 10, row["y"] + 10))
            marked = clean.copy()
            _draw_marks(marked, box, left, top,
                        f"#{case['journey_number']} ID {row['track_id']} f{frame + accessor.offset}",
                        focus=frame == focus)
            writers["marcado"][0].write(marked)
    finally:
        for writer, _path in writers.values():
            writer.release()
    for label, (_writer, path) in writers.items():
        if path.exists() and path.stat().st_size > 0:
            clips[label] = f"casos/{case['journey_number']}/{path.name}"
    return clips


def export_all_cases(cases, video_path, rows, output_dir, *, start_frame=1, final_frame=None,
                     crop_px=CROP_PX, clips=False, clip_window=30, fps=30.0):
    if not video_path:
        return {"available": False, "reason": "sin_video"}
    by_journey = defaultdict(list)
    for row in rows:
        if row.get("kind", "original") != "original":
            continue
        number = row.get("journey_number")
        if number not in (None, ""):
            by_journey[int(number)].append(row)
    for grouped in by_journey.values():
        grouped.sort(key=lambda row: row["frame"])
    media = {}
    for case in cases:
        media[str(case["journey_number"])] = export_case_media(
            case, video_path, by_journey, output_dir, start_frame=start_frame,
            final_frame=final_frame, crop_px=crop_px, clips=clips,
            clip_window=clip_window, fps=fps)
    return {"available": True, "cases": media}
