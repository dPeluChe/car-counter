"""Recortes y clips de auditoría en video limpio y marcado."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import cv2

CROP_PX = 120
ORIGINAL_COLOR = (40, 40, 240)
CANDIDATE_COLOR = (30, 180, 255)
ABSENCE_COLOR = (200, 200, 200)
ROLE_COLORS = {"original": ORIGINAL_COLOR, "candidato": CANDIDATE_COLOR}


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


def index_rows_by_track(rows):
    """track_id -> {frame: row} solo con filas originales."""
    indexed = {}
    for row in rows:
        if row.get("kind", "original") != "original":
            continue
        indexed.setdefault(int(row["track_id"]), {})[int(row["frame"])] = row
    return indexed


def frame_track_marks(index, frame, tracks):
    """Marcas de un cuadro: solo observaciones exactas de ese cuadro.

    ``tracks`` es una lista de pares (track_id, role) en orden de dibujo.
    Nunca devuelve posiciones de otros cuadros.
    """
    marks = []
    for track_id, role in tracks:
        if track_id in (None, ""):
            continue
        row = (index.get(int(track_id)) or {}).get(int(frame))
        if row is None:
            continue
        box = tuple(float(value) for value in row["bbox"]) if row.get("bbox") else (
            float(row["x"]) - 10, float(row["y"]) - 10, float(row["x"]) + 10, float(row["y"]) + 10)
        marks.append({"track_id": int(track_id), "role": role, "bbox": box,
                      "x": int(row["x"]), "y": int(row["y"])})
    return marks


def _center_box(moment):
    if moment.get("center_bbox"):
        return tuple(float(value) for value in moment["center_bbox"])
    if moment.get("center_x") is None or moment.get("center_y") is None:
        return None
    x, y = float(moment["center_x"]), float(moment["center_y"])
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


def _draw_box(patch, box, left, top, color, focus=False):
    x1, y1, x2, y2 = box
    cv2.rectangle(patch, (int(x1) - left, int(y1) - top),
                  (int(x2) - left, int(y2) - top), color, 2)
    cx, cy = int((x1 + x2) / 2) - left, int((y1 + y2) / 2) - top
    cv2.drawMarker(patch, (cx, cy), color, cv2.MARKER_CROSS, 12, 2)
    if focus:
        cv2.circle(patch, (cx, cy), 14, color, 1, cv2.LINE_AA)


def _draw_text(patch, label, line=0, color=(255, 255, 255)):
    y = 16 + line * 14
    for stroke, thickness in (((0, 0, 0), 2), (color, 1)):
        cv2.putText(patch, label, (4, y), cv2.FONT_HERSHEY_SIMPLEX, 0.42, stroke, thickness)


def annotate_moment(patch, moment, box, left, top, label, *, focus=False):
    """Dibuja la caja solo si el momento tiene observación exacta de ese cuadro."""
    if moment.get("observed") and moment.get("bbox"):
        observed = tuple(float(value) for value in moment["bbox"])
        color = ROLE_COLORS.get(moment.get("role") or "original", ORIGINAL_COLOR)
        _draw_box(patch, observed, left, top, color, focus=focus)
    else:
        _draw_text(patch, "sin observacion en este cuadro", line=1, color=ABSENCE_COLOR)
    _draw_text(patch, label, line=0)
    return patch


def annotate_clip_frame(patch, marks, left, top, label, *, focus_frame_hit=False, legend=""):
    """Marca las observaciones exactas del cuadro; rotula cuando no hay ninguna."""
    for mark in marks:
        color = ROLE_COLORS.get(mark["role"], ORIGINAL_COLOR)
        _draw_box(patch, mark["bbox"], left, top, color, focus=focus_frame_hit)
    line = 1
    if legend:
        _draw_text(patch, legend, line=line, color=ABSENCE_COLOR)
        line += 1
    if not marks:
        _draw_text(patch, "sin observacion", line=line, color=ABSENCE_COLOR)
    _draw_text(patch, label, line=0)
    return patch


def _incident_keys(incidents):
    counts = defaultdict(int)
    for incident in incidents:
        counts[incident["kind"]] += 1
    seen = defaultdict(int)
    keys = []
    for incident in incidents:
        kind = incident["kind"]
        seen[kind] += 1
        keys.append(kind if counts[kind] == 1 else f"{kind}-{seen[kind]}")
    return keys


def _clip_span(incident, final_frame, clip_window):
    endpoints = [int(incident["frame"])]
    if incident.get("candidate_first_frame") is not None:
        endpoints.append(int(incident["candidate_first_frame"]))
    if incident.get("gap"):
        endpoints = [int(incident["gap"]["from_frame"]), int(incident["gap"]["to_frame"])]
    start = max(1, min(endpoints) - int(clip_window))
    end = max(endpoints) + int(clip_window)
    if final_frame:
        end = min(int(final_frame), end)
    return start, max(start, end)


def export_case_media(case, video_path, rows_by_track, output_dir, *, start_frame=1,
                      final_frame=None, crop_px=CROP_PX, clips=False, clip_window=30,
                      fps=30.0):
    """Escribe recortes por incidente y clip del incidente principal."""
    if not video_path:
        return {"available": False, "reason": "sin_video"}
    output = Path(output_dir)
    case_dir = output / "casos" / str(case["journey_number"])
    case_dir.mkdir(parents=True, exist_ok=True)
    accessor = VideoAccessor(video_path, start_frame=start_frame)
    try:
        incidents = case.get("incidents") or [{
            "kind": case.get("focus_kind") or "ultimo", "frame": case.get("focus_frame"),
            "moments": case.get("moments") or {},
        }]
        keys = _incident_keys(incidents)
        multiple = len(incidents) > 1
        incident_media = {}
        for key, incident in zip(keys, incidents):
            prefix = f"{key}-" if multiple else ""
            crops = {}
            for label, moment in (incident.get("moments") or {}).items():
                box = _center_box(moment)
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
                role = moment.get("role") or "original"
                tag = "cand " if role == "candidato" else ""
                annotate_moment(
                    marked, moment, box, left, top,
                    f"#{case['journey_number']} {tag}ID {moment.get('track_id') or case['track_id']} "
                    f"f{moment['source_frame']}",
                    focus=label == "durante")
                clean_path = case_dir / f"{prefix}{label}-limpio.jpg"
                marked_path = case_dir / f"{prefix}{label}-marcado.jpg"
                for write_path, image in ((clean_path, clean), (marked_path, marked)):
                    if not cv2.imwrite(str(write_path), image):
                        raise RuntimeError(f"No se pudo escribir el recorte {write_path}")
                crops[label] = {
                    "clean": f"casos/{case['journey_number']}/{prefix}{label}-limpio.jpg",
                    "marked": f"casos/{case['journey_number']}/{prefix}{label}-marcado.jpg",
                    "observed": bool(moment.get("observed")),
                }
            entry = {"kind": incident["kind"], "frame": incident["frame"], "crops": crops}
            incident_media[key] = entry
        primary_key = keys[0]
        primary = incidents[0]
        media = {
            "available": True,
            "crops": incident_media[primary_key]["crops"],
            "incidents": incident_media,
            "primary_incident": primary_key,
            "clips": {},
        }
        if clips:
            clip_result = _write_clips(
                case, primary, accessor, rows_by_track, case_dir, final_frame, crop_px,
                clip_window, fps)
            media["clips"] = clip_result.get("files") or {}
            media["clip_span"] = clip_result.get("span")
            if clip_result.get("unreadable_frames"):
                media["degraded"] = True
                media["unreadable_frames"] = clip_result["unreadable_frames"]
        return media
    finally:
        accessor.close()


def _write_clips(case, incident, accessor, rows_by_track, case_dir, final_frame,
                 crop_px, clip_window, fps):
    moments = incident.get("moments") or {}
    during_box = _center_box(moments.get("durante") or {})
    if during_box is None:
        return {}
    start, end = _clip_span(incident, final_frame, clip_window)
    focus = int(incident["frame"])
    tracks = [(case["track_id"], "original")]
    candidate_track = incident.get("candidate_track")
    if candidate_track in (None, ""):
        candidate_track = case.get("candidate_track")
    if candidate_track not in (None, ""):
        tracks.append((int(candidate_track), "candidato"))
    bounds = None
    writers = {}
    clips = {}
    unreadable = []
    try:
        for frame in range(start, end + 1):
            image = accessor.get(frame)
            if image is None:
                unreadable.append(frame)
                continue
            if bounds is None:
                bounds = _crop_bounds(image, during_box, crop_px)
                if bounds is None:
                    return {}
                left, top, right, bottom = bounds
                size = (right - left, bottom - top)
                for label in ("limpio", "marcado"):
                    path = case_dir / f"clip-{label}.mp4"
                    writer = cv2.VideoWriter(
                        str(path), cv2.VideoWriter_fourcc(*"mp4v"), float(fps), size)
                    if not writer.isOpened():
                        raise RuntimeError(f"No se pudo abrir el clip para escritura: {path}")
                    writers[label] = (writer, path)
            left, top, right, bottom = bounds
            clean = image[top:bottom, left:right].copy()
            if clean.size == 0:
                continue
            writers["limpio"][0].write(clean)
            marks = frame_track_marks(rows_by_track, frame, tracks)
            marked = clean.copy()
            legend = ""
            if len(tracks) > 1:
                legend = f"rojo=ID {case['track_id']} naranja=cand {int(tracks[1][0])}"
            annotate_clip_frame(
                marked, marks, left, top,
                f"#{case['journey_number']} f{frame + accessor.offset}",
                focus_frame_hit=frame == focus, legend=legend)
            writers["marcado"][0].write(marked)
    finally:
        for writer, _path in writers.values():
            writer.release()
    for label, (_writer, path) in writers.items():
        if path.exists() and path.stat().st_size > 0:
            clips[label] = f"casos/{case['journey_number']}/{path.name}"
    result = {"files": clips, "span": {"start": start, "end": end, "focus": focus}}
    if unreadable:
        result["unreadable_frames"] = unreadable
    return result


def export_all_cases(cases, video_path, rows, output_dir, *, start_frame=1, final_frame=None,
                     crop_px=CROP_PX, clips=False, clip_window=30, fps=30.0):
    if not video_path:
        return {"available": False, "reason": "sin_video"}
    rows_by_track = index_rows_by_track(rows)
    media = {}
    errors = {}
    for case in cases:
        number = str(case["journey_number"])
        try:
            media[number] = export_case_media(
                case, video_path, rows_by_track, output_dir, start_frame=start_frame,
                final_frame=final_frame, crop_px=crop_px, clips=clips,
                clip_window=clip_window, fps=fps)
        except (OSError, RuntimeError, ValueError) as error:
            errors[number] = str(error)
            media[number] = {"available": False, "reason": f"error_escritura: {error}",
                             "degraded": True}
    result = {"available": True, "cases": media}
    degraded = [number for number, entry in media.items() if entry.get("degraded")]
    if degraded:
        result["degraded_cases"] = sorted(degraded, key=int)
    if errors:
        result["write_errors"] = errors
    return result
