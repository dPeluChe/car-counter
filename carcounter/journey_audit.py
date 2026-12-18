"""Casos de auditoría por recorrido, riesgo, filtros y contexto de video."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from carcounter.journey_render import journeys_by_number, load_journey_package


def run_version(package, config_path=None, config=None):
    run = package.get("run") or {}
    payload = {
        "run_id": run.get("run_id") or "",
        "video_sha256": run.get("video_sha256") or "",
        "config_sha256": _config_sha256(config_path, config),
        "start_frame": run.get("start_frame"),
        "processed_frames": run.get("processed_frames"),
    }
    return payload


def _config_sha256(config_path, config):
    if config_path and Path(config_path).is_file():
        return hashlib.sha256(Path(config_path).read_bytes()).hexdigest()
    if config is not None:
        encoded = json.dumps(config, ensure_ascii=False, sort_keys=True).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()
    return ""


def load_identity_report(path):
    if not path:
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    associations = {int(row["journey_number"]): row for row in data.get("associations", [])}
    gaps = {}
    for incident in data.get("gap_incidents", []):
        number = incident.get("journey_number")
        if number in (None, ""):
            continue
        number = int(number)
        current = gaps.get(number)
        if current is None or incident.get("gap_frames", 0) > current.get("gap_frames", 0):
            gaps[number] = incident
    return {"raw": data, "associations": associations, "gaps": gaps}


def load_candidate_package(path):
    if not path:
        return {}
    return load_journey_package(path)


def _int_or_none(value):
    if value in (None, ""):
        return None
    return int(value)


def _original_rows(rows):
    return [row for row in rows if row.get("kind", "original") == "original"]


def _gaps(rows):
    gaps = []
    for index in range(1, len(rows)):
        difference = rows[index]["frame"] - rows[index - 1]["frame"]
        if difference > 1:
            gaps.append({
                "from_frame": rows[index - 1]["frame"], "to_frame": rows[index]["frame"],
                "frames": difference - 1,
            })
    return gaps


def _nearest_row(rows, frame):
    if not rows:
        return None
    return min(rows, key=lambda row: (abs(row["frame"] - frame), row["frame"]))


def _moment(row, frame, start_frame):
    exact = row is not None and row.get("frame") == frame
    source = row.get("source_frame") if exact else None
    if source is None:
        source = frame + start_frame - 1
    return {
        "relative_frame": int(frame), "source_frame": int(source),
        "x": int(row["x"]) if row is not None else None,
        "y": int(row["y"]) if row is not None else None,
        "bbox": list(row["bbox"]) if row is not None and row.get("bbox") else None,
        "row_frame": int(row["frame"]) if row is not None else None,
    }


def _risk(case, association):
    reasons, score = [], 0
    if case["status"] != "exit_counted":
        score += 100
        reasons.append("sin_salida")
    if case["event_count"] > 1:
        score += 90
        reasons.append("eventos_multiples")
    if association:
        decision = association.get("decision")
        if decision in ("ambiguous", "review"):
            score += 80
            reasons.append(f"identidad_{decision}")
        elif decision == "accepted":
            score += 50
            reasons.append("continuacion_aceptada")
        for warning in association.get("warnings") or []:
            score += 10
            reasons.append(f"aviso_{warning}")
    if case["longest_gap_frames"] >= 10:
        score += 40 + min(case["longest_gap_frames"], 40)
        reasons.append("hueco_largo")
    elif case["longest_gap_frames"] > 0:
        score += 10 + case["longest_gap_frames"]
        reasons.append("hueco")
    if case["max_reappearance_jump_px"] >= 15:
        score += 30
        reasons.append("salto_reaparicion")
    if case["missing_frames"]:
        score += min(case["missing_frames"], 20)
    if score == 0:
        reasons = ["sin_alertas"]
    return score, reasons


def build_cases(package, rows, config, *, identity_report=None, candidate_package=None,
                window_frames=15, gap_threshold=10, jump_threshold=15):
    """Construye un caso por recorrido, ordenado por riesgo, incluidos los sin alertas."""
    identity_report = identity_report or {}
    associations = identity_report.get("associations") or {}
    report_gaps = identity_report.get("gaps") or {}
    candidate_map = candidate_package or {}
    run = package.get("run") or {}
    start_frame = int(run.get("start_frame") or 1)
    offset = start_frame - 1
    original = _original_rows(rows)
    if not original:
        raise ValueError("No hay observaciones originales para auditar")
    final_frame = int(run.get("processed_frames") or max(row["frame"] for row in original))
    by_journey, by_track = {}, {}
    for row in original:
        by_track.setdefault(int(row["track_id"]), []).append(row)
        number = row.get("journey_number")
        if number not in (None, ""):
            by_journey.setdefault(int(number), []).append(row)
    for grouped in (by_journey, by_track):
        for track_rows in grouped.values():
            track_rows.sort(key=lambda row: row["frame"])
    roles = (config or {}).get("zone_roles") or {}
    cases = []
    for number, journey in sorted(journeys_by_number(package).items()):
        track_rows = by_journey.get(number, [])
        analysis_end = _int_or_none(journey.get("analysis_end_frame"))
        if analysis_end is not None:
            track_rows = [row for row in track_rows if row["frame"] <= analysis_end]
        gaps = _gaps(track_rows)
        longest_gap = max(gaps, key=lambda gap: gap["frames"], default=None)
        longest_gap_frames = longest_gap["frames"] if longest_gap else int(journey.get("longest_gap") or 0)
        association = associations.get(number)
        entry_zone = journey.get("entry_zone") or ""
        lane = ((roles.get(entry_zone) or {}).get("lane") or "")
        exit_frame = _int_or_none(journey.get("exit_frame"))
        last_frame = _int_or_none(journey.get("last_observation_frame"))
        if last_frame is None:
            last_frame = track_rows[-1]["frame"] if track_rows else _int_or_none(journey.get("analysis_end_frame")) or 1
        if longest_gap and (longest_gap_frames >= gap_threshold or exit_frame is None):
            focus_kind, focus_frame = "gap", longest_gap["to_frame"]
        elif exit_frame is not None:
            focus_kind, focus_frame = "exit", exit_frame
        else:
            focus_kind, focus_frame = "last", last_frame
        before = max(1, focus_frame - int(window_frames))
        after = min(final_frame, focus_frame + int(window_frames))
        moments = {}
        for label, frame in (("antes", before), ("durante", focus_frame), ("despues", after)):
            row = _nearest_row(track_rows, frame)
            moments[label] = _moment(row, frame, start_frame)
        candidate_track = association.get("candidate_track") if association else None
        candidate_rows = by_track.get(int(candidate_track), []) if candidate_track not in (None, "") else []
        candidate_info = None
        if candidate_track not in (None, "") and candidate_rows:
            first, last = candidate_rows[0], candidate_rows[-1]
            candidate_info = {
                "track_id": int(candidate_track), "first_frame": first["frame"],
                "last_frame": last["frame"], "observations": len(candidate_rows),
                "start": _moment(first, first["frame"], start_frame),
                "end": _moment(last, last["frame"], start_frame),
            }
        case = {
            "journey_number": number, "track_id": int(journey.get("track_id") or 0),
            "access": journey.get("access") or "", "lane": lane,
            "entry_zone": entry_zone, "group": journey.get("group") or "",
            "class": journey.get("class") or "", "status": journey.get("status") or "",
            "end_reason": journey.get("end_reason") or "",
            "exit_destination": journey.get("exit_destination") or "",
            "exit_frame": exit_frame, "admission_frame": _int_or_none(journey.get("admission_frame")),
            "last_observation_frame": last_frame,
            "observations": len(track_rows) or int(journey.get("observations") or 0),
            "missing_frames": int(journey.get("missing_frames") or 0),
            "gap_count": len(gaps) or int(journey.get("gap_count") or 0),
            "longest_gap_frames": longest_gap_frames,
            "longest_gap": longest_gap,
            "gaps": gaps,
            "max_reappearance_jump_px": float(journey.get("max_reappearance_jump_px") or 0),
            "max_step_px": float(journey.get("max_step_px") or 0),
            "max_jump_px": max(float(journey.get("max_step_px") or 0),
                               float(journey.get("max_reappearance_jump_px") or 0)),
            "analysis_end_frame": analysis_end,
            "event_count": int(journey.get("event_count") or 0),
            "identity": association,
            "identity_cause": association.get("cause") if association else "",
            "identity_decision": association.get("decision") if association else "",
            "candidate_track": int(candidate_track) if candidate_track not in (None, "") else None,
            "candidate": candidate_info,
            "recovery_gap": report_gaps.get(number),
            "candidate_result": candidate_map.get(number),
            "focus_kind": focus_kind, "focus_frame": focus_frame,
            "moments": moments,
        }
        if association:
            cause = association.get("cause") or "unknown"
        elif case["status"] != "exit_counted":
            cause = case["end_reason"] or "sin_salida"
        elif longest_gap_frames > 0 or case["max_reappearance_jump_px"] >= jump_threshold:
            cause = "hueco_mismo_id"
        else:
            cause = "sin_alertas"
        case["cause"] = cause
        score, reasons = _risk(case, association)
        case["risk_score"] = score
        case["risk_reasons"] = reasons
        cases.append(case)
    cases.sort(key=lambda case: (-case["risk_score"], case["journey_number"]))
    return cases


def filter_cases(cases, *, access=None, lane=None, destination=None, numbers=None,
                 track_ids=None, cause=None):
    """Filtra sin descartar casos sin alertas cuando no hay filtros."""
    number_set = {int(value) for value in (numbers or [])}
    track_set = {int(value) for value in (track_ids or [])}
    filtered = []
    for case in cases:
        if access and case["access"].casefold() != str(access).casefold():
            continue
        if lane and case["lane"].casefold() != str(lane).casefold():
            continue
        if destination and case["exit_destination"].casefold() != str(destination).casefold():
            continue
        if number_set and int(case["journey_number"]) not in number_set:
            continue
        if track_set and int(case["track_id"]) not in track_set:
            continue
        if cause and case["cause"].casefold() != str(cause).casefold():
            continue
        filtered.append(case)
    return filtered
