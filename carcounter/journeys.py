"""Seguimiento de recorridos admitidos por un acceso.

El monitor no cambia el conteo: observa el estado que ya produce
``VehicleCounter``, numera entradas confirmadas y exporta evidencia por cuadro.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path

from carcounter.constants import class_group

OBSERVATION_FIELDS = [
    "run_id", "frame", "source_frame", "time_seconds", "source_time_seconds",
    "track_id", "journey_number", "x", "y", "x1", "y1", "x2", "y2",
    "class", "group",
]

JOURNEY_FIELDS = [
    "journey_number", "track_id", "access", "entry_zone", "group", "class",
    "admission_frame", "admission_source_frame", "admission_time_seconds",
    "present_at_start", "first_seen_frame", "first_seen_source_frame",
    "status", "end_reason", "exit_destination", "exit_frame", "exit_source_frame",
    "exit_time_seconds", "analysis_end_frame", "analysis_end_source_frame",
    "last_observation_frame", "last_observation_source_frame", "observations",
    "missing_frames", "gap_count", "longest_gap", "max_step_px", "max_step_frame",
    "max_reappearance_jump_px", "max_reappearance_jump_frame",
    "last_x", "last_y", "event_count",
]


def continuity_metrics(positions):
    """Métricas de continuidad sobre posiciones (frame, x, y) ordenadas y acotadas."""
    missing = gap_count = longest_gap = 0
    max_step = max_jump = 0.0
    max_step_frame = max_jump_frame = ""
    for (frame_a, xa, ya), (frame_b, xb, yb) in zip(positions, positions[1:]):
        distance = math.hypot(xb - xa, yb - ya)
        gap = frame_b - frame_a - 1
        if gap:
            missing += gap
            gap_count += 1
            longest_gap = max(longest_gap, gap)
            if distance > max_jump:
                max_jump, max_jump_frame = distance, frame_b
        elif distance > max_step:
            max_step, max_step_frame = distance, frame_b
    return {
        "observations": len(positions), "missing_frames": missing,
        "gap_count": gap_count, "longest_gap": longest_gap,
        "max_step_px": round(max_step, 2), "max_step_frame": max_step_frame,
        "max_reappearance_jump_px": round(max_jump, 2),
        "max_reappearance_jump_frame": max_jump_frame,
    }


class JourneyObservationWriter:
    """CSV incremental con una fila por observación del tracker."""

    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.stream = path.open("w", newline="", encoding="utf-8")
        self.writer = csv.DictWriter(self.stream, fieldnames=OBSERVATION_FIELDS)
        self.writer.writeheader()

    def write(self, row):
        self.writer.writerow(row)

    def close(self):
        self.stream.close()


class AccessJourneyMonitor:
    """Numera recorridos al confirmarse una entrada y conserva sus posiciones.

    Una entrada se admite cuando el contador pasa de ``origin`` a ``transit`` (o
    cuenta en el mismo cuadro) en una zona cuyo rol es ``entry``. Eso respeta la
    regla de permanencia del perfil. La numeración de ingresos simultáneos es
    determinista: cuadro, y, x e ID.
    """

    def __init__(self, *, zone_roles, access=None, entry_zones=None, group=None,
                 admission_end_frame=None, followup_frames=None, start_frame=1,
                 fps=30.0, run_id="run", observation_path=None):
        if not zone_roles:
            raise ValueError("El seguimiento por acceso requiere zone_roles en el perfil")
        self.zone_roles = zone_roles
        self.access = access
        self.group = group
        self.admission_end_frame = admission_end_frame
        self.followup_frames = followup_frames
        self.start_frame = start_frame
        self.frame_offset = start_frame - 1
        self.fps = float(fps or 30.0)
        self.run_id = run_id

        entries = {name for name, spec in zone_roles.items() if spec.get("role") == "entry"}
        if entry_zones:
            unknown = sorted(set(entry_zones) - entries)
            if unknown:
                raise ValueError(f"Zonas de entrada desconocidas: {', '.join(unknown)}")
            selected = set(entry_zones)
        elif access:
            selected = {name for name in entries
                        if zone_roles[name].get("access", "").strip() == access}
        else:
            selected = set(entries)
        if access and not selected:
            raise ValueError(f"No hay zona de entrada para el acceso '{access}'")
        if not selected:
            raise ValueError("El perfil no tiene zonas de entrada")
        if access:
            wrong = [name for name in selected
                     if zone_roles[name].get("access", "").strip() != access]
            if wrong:
                raise ValueError(f"Las zonas no pertenecen al acceso '{access}': {', '.join(wrong)}")
        self.entry_zones = selected

        self.writer = JourneyObservationWriter(observation_path) if observation_path else None
        self.track_to_journey = {}
        self.journeys = {}
        self._positions = {}
        self._states = {}
        self._first_seen = {}
        self._next_number = 1
        self.excluded_late = []
        self._result = None

    def update(self, frame, tracked_boxes, counter):
        """Registra un cuadro ya procesado por el contador."""
        if self._result is not None:
            raise RuntimeError("El monitor de recorridos ya fue cerrado")
        rows = []
        candidates = []
        lifetimes = getattr(counter, "lifetimes", None)
        if lifetimes is not None:
            tracked_boxes = lifetimes.resolve_boxes(tracked_boxes)
        for x1, y1, x2, y2, track_id, cls_name in tracked_boxes:
            track_id = int(track_id)
            cx, cy = (int(x1) + int(x2)) // 2, (int(y1) + int(y2)) // 2
            info = counter.tracks_info.get(track_id, {})
            state = info.get("state")
            first_seen = self._first_seen.setdefault(track_id, frame)
            previous_state = self._states.get(track_id)
            if previous_state == "origin" and state in ("transit", "done"):
                candidate = self._admission_candidate(
                    frame, track_id, cx, cy, cls_name, info, first_seen)
                if candidate is not None:
                    candidates.append(candidate)
            self._states[track_id] = state
            rows.append((track_id, x1, y1, x2, y2, cls_name, cx, cy))

        for candidate in sorted(candidates, key=lambda row: (row["y"], row["x"], row["track_id"])):
            number = self._next_number
            self._next_number += 1
            candidate["journey_number"] = number
            self.track_to_journey[candidate["track_id"]] = number
            self.journeys[number] = candidate
            self._positions[number] = []

        rows.sort(key=lambda row: (row[7], row[6], row[0]))
        for track_id, x1, y1, x2, y2, cls_name, cx, cy in rows:
            number = self.track_to_journey.get(track_id)
            if number is not None:
                self._positions[number].append((frame, cx, cy))
            if self.writer is not None:
                self.writer.write(self._observation_row(
                    frame, track_id, number, cx, cy, x1, y1, x2, y2, cls_name))

    def _admission_candidate(self, frame, track_id, cx, cy, cls_name, info, first_seen):
        if track_id in self.track_to_journey:
            return None
        origin = info.get("origin")
        if origin not in self.entry_zones:
            return None
        role = self.zone_roles.get(origin, {})
        access = role.get("access", "").strip()
        if self.access and access != self.access:
            return None
        consensus_class = info.get("class", cls_name)
        group = class_group(consensus_class)
        if self.group and group != self.group:
            return None
        if self.admission_end_frame is not None and frame > self.admission_end_frame:
            self.excluded_late.append({"track_id": track_id, "frame": frame, "access": access})
            return None
        return {
            "journey_number": None, "track_id": track_id, "access": access,
            "entry_zone": origin, "group": group or "", "class": consensus_class,
            "admission_frame": frame, "x": cx, "y": cy,
            "present_at_start": first_seen == 1, "first_seen_frame": first_seen,
        }

    def _observation_row(self, frame, track_id, number, cx, cy, x1, y1, x2, y2, cls_name):
        return {
            "run_id": self.run_id, "frame": frame,
            "source_frame": frame + self.frame_offset,
            "time_seconds": round((frame - 1) / self.fps, 3),
            "source_time_seconds": round((frame + self.frame_offset - 1) / self.fps, 3),
            "track_id": track_id, "journey_number": number or "",
            "x": cx, "y": cy, "x1": int(x1), "y1": int(y1), "x2": int(x2), "y2": int(y2),
            "class": cls_name, "group": class_group(cls_name) or "",
        }

    def finish(self, final_frame, counting_events):
        """Cierra el monitor y calcula eventos/resúmenes de la muestra."""
        if self._result is not None:
            return self._result
        events_by_journey = {}
        sample_events = []
        for event in counting_events:
            number = self.track_to_journey.get(event.get("track_id"))
            if number is None:
                continue
            copied = dict(event)
            copied["journey_number"] = number
            copied["sample"] = True
            events_by_journey.setdefault(number, []).append(copied)
            sample_events.append(copied)

        rows = [self._summary_row(number, candidate, events_by_journey.get(number, []), final_frame)
                for number, candidate in sorted(self.journeys.items())]
        totals = {
            "journeys": len(rows),
            "events": len(sample_events),
            "exit_counted": sum(row["status"] == "exit_counted" for row in rows),
            "incomplete": sum(row["status"] == "incomplete" for row in rows),
            "track_lost": sum(row["end_reason"] == "track_lost" for row in rows),
            "video_end": sum(row["end_reason"] == "video_end" for row in rows),
            "present_at_start": sum(bool(row["present_at_start"]) for row in rows),
            "multiple_event_journeys": sum(row["event_count"] > 1 for row in rows),
            "excluded_after_admission": len(self.excluded_late),
        }
        self._result = {
            "schema_version": 1,
            "selection": self.selection_metadata(),
            "events": sample_events,
            "journeys": rows,
            "totals": totals,
        }
        return self._result

    def _summary_row(self, number, candidate, events, final_frame):
        first_event = events[0] if events else {}
        positions = self._positions.get(number, [])
        analysis_end = first_event.get("frame") or (positions[-1][0] if positions else candidate["admission_frame"])
        useful = [(frame, x, y) for frame, x, y in positions if frame <= analysis_end]
        metrics = self._continuity_metrics(useful)
        last_frame, last_x, last_y = useful[-1] if useful else (
            candidate["admission_frame"], candidate["x"], candidate["y"])
        if first_event:
            status, end_reason = "exit_counted", "exit_registered"
        else:
            status = "incomplete"
            end_reason = "video_end" if last_frame >= final_frame else "track_lost"
        return {
            "journey_number": number,
            "track_id": candidate["track_id"], "access": candidate["access"],
            "entry_zone": candidate["entry_zone"], "group": candidate["group"],
            "class": candidate["class"],
            "admission_frame": candidate["admission_frame"],
            "admission_source_frame": candidate["admission_frame"] + self.frame_offset,
            "admission_time_seconds": round((candidate["admission_frame"] - 1) / self.fps, 3),
            "present_at_start": candidate["present_at_start"],
            "first_seen_frame": candidate["first_seen_frame"],
            "first_seen_source_frame": candidate["first_seen_frame"] + self.frame_offset,
            "status": status, "end_reason": end_reason,
            "exit_destination": first_event.get("destination", ""),
            "exit_frame": first_event.get("frame", ""),
            "exit_source_frame": first_event.get("source_frame", ""),
            "exit_time_seconds": round((first_event["frame"] - 1) / self.fps, 3) if first_event else "",
            "analysis_end_frame": analysis_end,
            "analysis_end_source_frame": analysis_end + self.frame_offset,
            "last_observation_frame": last_frame,
            "last_observation_source_frame": last_frame + self.frame_offset,
            **metrics,
            "last_x": last_x, "last_y": last_y,
            "event_count": len(events),
        }

    @staticmethod
    def _continuity_metrics(positions):
        return continuity_metrics(positions)

    def selection_metadata(self):
        return {
            "mode": "automatic",
            "access": self.access or "all",
            "entry_zones": sorted(self.entry_zones),
            "group": self.group or "all",
            "admission_end_frame": self.admission_end_frame,
            "followup_frames": self.followup_frames,
            "ordering": "frame,y,x,track_id",
        }

    def write_summary_csv(self, path):
        if self._result is None:
            raise RuntimeError("Llama finish() antes de exportar recorridos")
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=JOURNEY_FIELDS)
            writer.writeheader()
            writer.writerows(self._result["journeys"])

    def write_package_json(self, path, run_metadata=None):
        if self._result is None:
            raise RuntimeError("Llama finish() antes de exportar recorridos")
        payload = dict(self._result)
        if run_metadata is not None:
            payload["run"] = run_metadata
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)

    def close(self):
        if self.writer is not None:
            self.writer.close()
