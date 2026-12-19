"""Casos de auditoría por recorrido, riesgo, filtros y contexto de video."""

from __future__ import annotations

from bisect import bisect_right
import hashlib
import json
from pathlib import Path

from carcounter.journey_render import journeys_by_number, load_journey_package

INCIDENT_PRIORITY = {"corte": 0, "hueco": 1, "fin_tramo": 2, "ultimo": 3, "salida": 4}


def run_version(package, config_path=None, config=None):
    run = package.get("run") or {}
    payload = {
        "run_id": run.get("run_id") or "",
        "video_sha256": run.get("video_sha256") or "",
        "config_sha256": _config_sha256(config_path, config),
        "start_frame": run.get("start_frame"),
        "processed_frames": run.get("processed_frames"),
    }
    derivation = run.get("derivation") or package.get("derivation")
    if derivation:
        payload["derivation"] = derivation_digest(derivation)
    return payload


def derivation_digest(derivation):
    """Huella corta de la derivación: madre, parámetros y asociaciones aplicadas."""
    payload = {
        "parent_run_id": derivation.get("parent_run_id") or "",
        "mode": derivation.get("mode") or "",
        "settings": derivation.get("settings") or {},
        "associations": [
            {
                "journey_number": row.get("journey_number"),
                "ended_track": row.get("ended_track"),
                "candidate_track": row.get("candidate_track"),
                "applied": bool(row.get("applied")),
            }
            for row in derivation.get("associations") or []
        ],
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:16]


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
        gaps.setdefault(int(number), []).append(incident)
    for incidents in gaps.values():
        incidents.sort(key=lambda row: (row.get("from_frame") or 0, row.get("to_frame") or 0))
    largest = {}
    for number, incidents in gaps.items():
        largest[number] = max(incidents, key=lambda row: row.get("gap_frames", 0))
    return {"raw": data, "associations": associations, "gaps": gaps, "largest_gaps": largest}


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


def _moment(rows, frame, start_frame, *, role="original"):
    """Posición observada solo si hay fila exacta; la anterior solo centra el recorte."""
    source = frame + start_frame - 1
    moment = {
        "relative_frame": int(frame), "source_frame": int(source), "role": role,
        "observed": False, "track_id": None,
        "x": None, "y": None, "bbox": None,
        "center_x": None, "center_y": None, "center_bbox": None, "center_frame": None,
    }
    if not rows:
        return moment
    frames = [row["frame"] for row in rows]
    position = bisect_right(frames, frame) - 1
    exact = rows[position] if position >= 0 and frames[position] == frame else None
    if exact is not None:
        center = exact
    elif position >= 0:
        center = rows[position]
    else:
        center = rows[0]
    moment["center_x"] = int(center["x"])
    moment["center_y"] = int(center["y"])
    moment["center_bbox"] = list(center["bbox"]) if center.get("bbox") else None
    moment["center_frame"] = int(center["frame"])
    moment["track_id"] = int(center["track_id"])
    if exact is not None:
        moment["observed"] = True
        moment["x"] = int(exact["x"])
        moment["y"] = int(exact["y"])
        moment["bbox"] = list(exact["bbox"]) if exact.get("bbox") else None
    return moment


def _incident_moments(incident, track_rows, candidate_rows, start_frame, window, final_frame):
    kind = incident["kind"]
    focus = int(incident["frame"])
    if kind == "corte" and incident.get("candidate_first_frame") is not None:
        triple = (
            ("antes", max(1, focus - int(window)), track_rows, "original"),
            ("durante", focus, track_rows, "original"),
            ("despues", int(incident["candidate_first_frame"]), candidate_rows, "candidato"),
        )
    elif kind == "hueco" and incident.get("gap"):
        gap = incident["gap"]
        triple = (
            ("antes", int(gap["from_frame"]), track_rows, "original"),
            ("durante", int(gap["to_frame"]), track_rows, "original"),
            ("despues", min(final_frame, int(gap["to_frame"]) + int(window)), track_rows, "original"),
        )
    else:
        before = max(1, focus - int(window))
        after = min(final_frame, focus + int(window))
        triple = (
            ("antes", before, track_rows, "original"),
            ("durante", focus, track_rows, "original"),
            ("despues", after, track_rows, "original"),
        )
    return {
        label: _moment(rows, frame, start_frame, role=role)
        for label, frame, rows, role in triple
    }


def _build_incidents(*, association, candidate_rows, exit_frame, last_frame, end_reason,
                     gaps, gap_threshold, track_rows, start_frame, window, final_frame):
    """Una ficha por incidente: el corte de identidad se separa de los huecos."""
    incidents = []
    if association:
        cut_frame = track_rows[-1]["frame"] if track_rows else last_frame
        candidate_first = candidate_rows[0]["frame"] if candidate_rows else None
        candidate_last = candidate_rows[-1]["frame"] if candidate_rows else None
        incidents.append({
            "kind": "corte", "frame": int(cut_frame),
            "ended_track": association.get("ended_track"),
            "candidate_track": association.get("candidate_track"),
            "candidate_first_frame": candidate_first,
            "candidate_last_frame": candidate_last,
        })
    elif exit_frame is None:
        kind = "corte" if end_reason == "track_lost" else (
            "fin_tramo" if end_reason == "video_end" else "ultimo")
        incidents.append({"kind": kind, "frame": int(last_frame)})
    for gap in gaps:
        if gap["frames"] >= gap_threshold:
            incidents.append({"kind": "hueco", "frame": int(gap["to_frame"]), "gap": gap})
    if exit_frame is not None:
        incidents.append({"kind": "salida", "frame": int(exit_frame)})
    if not incidents:
        incidents.append({"kind": "ultimo", "frame": int(last_frame)})
    for incident in incidents:
        incident["moments"] = _incident_moments(
            incident, track_rows, candidate_rows, start_frame, window, final_frame)
    incidents.sort(key=lambda row: (INCIDENT_PRIORITY.get(row["kind"], 9), row["frame"]))
    return incidents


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
    largest_report_gaps = identity_report.get("largest_gaps") or {}
    candidate_map = candidate_package or {}
    run = package.get("run") or {}
    start_frame = int(run.get("start_frame") or 1)
    original = _original_rows(rows)
    if not original:
        raise ValueError("No hay observaciones originales para auditar")
    final_frame = int(run.get("processed_frames") or max(row["frame"] for row in original))
    # La secuencia auditada es la canónica: originales más aceptadas, un punto por
    # cuadro y la fila original primero, igual que el replay y el resumen derivado.
    canonical = [row for row in rows
                 if row.get("kind", "original") in ("original", "association_accepted")]
    by_journey, by_track = {}, {}
    for row in canonical:
        by_track.setdefault(int(row["track_id"]), []).append(row)
        number = row.get("journey_number")
        if number not in (None, ""):
            by_journey.setdefault(int(number), []).append(row)
    for number, grouped_rows in by_journey.items():
        deduped = {}
        for row in grouped_rows:
            priority = 0 if row.get("kind", "original") == "original" else 1
            current = deduped.get(row["frame"])
            if current is None or (priority, int(row["track_id"])) < current[0]:
                deduped[row["frame"]] = ((priority, int(row["track_id"])), row)
        by_journey[number] = [entry[1] for _frame, entry in sorted(deduped.items())]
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
        candidate_track = association.get("candidate_track") if association else None
        candidate_rows = by_track.get(int(candidate_track), []) if candidate_track not in (None, "") else []
        incidents = _build_incidents(
            association=association, candidate_rows=candidate_rows, exit_frame=exit_frame,
            last_frame=last_frame, end_reason=journey.get("end_reason") or "",
            gaps=gaps, gap_threshold=gap_threshold, track_rows=track_rows,
            start_frame=start_frame, window=window_frames, final_frame=final_frame)
        primary = incidents[0]
        candidate_info = None
        if candidate_track not in (None, "") and candidate_rows:
            first, last = candidate_rows[0], candidate_rows[-1]
            candidate_info = {
                "track_id": int(candidate_track), "first_frame": first["frame"],
                "last_frame": last["frame"], "observations": len(candidate_rows),
                "start": _moment(candidate_rows, first["frame"], start_frame, role="candidato"),
                "end": _moment(candidate_rows, last["frame"], start_frame, role="candidato"),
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
            "recovery_gap": largest_report_gaps.get(number),
            "recovery_gaps": report_gaps.get(number) or [],
            "candidate_result": candidate_map.get(number),
            "focus_kind": primary["kind"], "focus_frame": primary["frame"],
            "moments": primary["moments"],
            "incidents": incidents,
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
