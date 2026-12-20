"""Diagnóstico y recuperación opcional de fragmentos de identidad."""

from __future__ import annotations

from collections import Counter, defaultdict
import csv
from pathlib import Path

from carcounter.identity_signals import (
    evaluate_candidate, evaluate_gap, exit_zone_distance, recovery_settings, track_profiles,
)

MODES = ("diagnostic", "suggestions", "recovery")
RISK_WARNINGS = {"cambio_de_carril", "sin_movimiento", "proyeccion_fuera_de_escena", "flujo_degradado"}


def _journey_map(journeys):
    if isinstance(journeys, dict):
        return {int(key): value for key, value in journeys.items()}
    return {int(row["journey_number"]): row for row in journeys}


def load_track_log(path):
    """Lee el CSV de TrackObservationLog para contrastar huecos y cambios de clase."""
    events = []
    with Path(path).open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        for row in reader:
            event = dict(row)
            for key in ("frame", "source_frame", "track_id", "last_seen_source_frame", "missing_frames"):
                if event.get(key) not in (None, ""):
                    try:
                        event[key] = int(event[key])
                    except ValueError:
                        pass
            events.append(event)
    return events


def _normalize_settings(settings):
    if settings is None:
        return recovery_settings()
    normalized = recovery_settings()
    for key, value in settings.items():
        if key not in normalized:
            raise ValueError(f"Parámetro de recuperación desconocido: {key}")
        normalized[key] = value
    return normalized


def _gap_incidents(profiles, settings, frame_provider, log_by_track, journey_by_track):
    incidents = []
    for profile in profiles.values():
        track_id = profile["track_id"]
        provider = frame_provider if track_id in journey_by_track else None
        for gap in profile["gaps"]:
            if gap["frames"] < settings["min_gap_frames"]:
                continue
            incident = evaluate_gap(
                profile, gap, settings, provider, log_by_track.get(track_id))
            incident["journey_number"] = journey_by_track.get(track_id)
            incidents.append(incident)
    incidents.sort(key=lambda row: (-row["gap_frames"], row["track_id"], row["from_frame"]))
    return incidents


def _candidate_search(ended, number, profiles, settings, config, frame_provider,
                      counted_tracks, journey_by_track, global_exits=None,
                      global_entries=None, frame_size=None):
    window_start = ended["last_frame"] - settings["before_end_frames"]
    window_end = ended["last_frame"] + settings["after_end_frames"]
    candidates = []
    for candidate in profiles.values():
        if candidate["track_id"] == ended["track_id"]:
            continue
        if not window_start <= candidate["first_frame"] <= window_end:
            continue
        if candidate["observations"] < settings["min_candidate_observations"]:
            continue
        metrics = evaluate_candidate(
            ended, candidate, settings, config=config, frame_provider=frame_provider,
            counted_tracks=counted_tracks, global_exits=global_exits,
            global_entries=global_entries, frame_size=frame_size)
        other_journey = journey_by_track.get(candidate["track_id"])
        if other_journey is not None and other_journey != number:
            metrics["rejected"] = True
            metrics["reasons"].append("otro_recorrido")
        candidates.append(metrics)
    candidates.sort(key=lambda row: (
        row["rejected"], row["evidence"]["projection_error_px"], row["track_id"]))
    return candidates


def _decide(candidates):
    plausible = [candidate for candidate in candidates if not candidate["rejected"]]
    if not plausible:
        reason = candidates[0]["reasons"][0] if candidates else "sin_candidato_en_ventana"
        return "rejected", None, reason
    if len(plausible) > 1:
        return "ambiguous", None, "multiples_candidatos_plausibles"
    chosen = plausible[0]
    risky = [warning for warning in chosen["warnings"] if warning in RISK_WARNINGS]
    if risky:
        return "review", chosen, risky[0]
    return "accepted", chosen, "unico_candidato_compatible"


def _resolve_competition(records):
    by_candidate = defaultdict(list)
    for record in records:
        if record["decision"] == "accepted":
            by_candidate[record["selected"]["track_id"]].append(record)
    for claims in by_candidate.values():
        if len(claims) > 1:
            for record in claims:
                record["decision"] = "ambiguous"
                record["reason"] = "competencia_por_candidato"
    accepted = [record for record in records if record["decision"] == "accepted"]
    accepted.sort(key=lambda record: (
        record["selected"]["evidence"]["projection_error_px"], record["journey_number"]))
    used_ended, used_started = set(), set()
    edges = {}
    for record in accepted:
        ended = record["ended_track"]
        candidate = record["selected"]["track_id"]
        reason = None
        if ended in used_ended or candidate in used_started:
            reason = "reutilizacion_de_fragmento"
        elif ended in used_started or candidate in used_ended:
            reason = "reutilizacion_de_fragmento"
        else:
            cursor = candidate
            while cursor in edges:
                cursor = edges[cursor]
                if cursor == ended:
                    reason = "ciclo"
                    break
        if reason:
            record["decision"] = "ambiguous"
            record["reason"] = reason
            continue
        used_ended.add(ended)
        used_started.add(candidate)
        edges[ended] = candidate


def _fragment_cause(journey, ended, record, gap_by_track, settings, config, final_frame):
    if (journey.get("end_reason") == "video_end"
            or ended["last_frame"] >= final_frame - settings["end_margin_frames"]):
        return "end_of_segment"
    selected = record.get("selected")
    relation = selected
    if relation is None:
        plausible = [candidate for candidate in record["candidates"] if not candidate["rejected"]]
        relation = plausible[0] if len(plausible) == 1 else None
    if relation is not None:
        return "simultaneous_ids" if relation["first_frame"] <= ended["last_frame"] else "later_fragment"
    gap = gap_by_track.get(ended["track_id"])
    if gap:
        return "vehicle_change_same_id" if gap["cause"] == "vehicle_change_same_id" else "same_id_gap"
    nearest, distance = exit_zone_distance(
        config, ended["last_row"]["x"], ended["last_row"]["y"])
    if nearest and distance <= settings["lane_margin_px"]:
        return "exit_outside_polygon"
    return "unknown"


def analyze_identities(rows, journeys, config, *, mode="diagnostic", settings=None,
                       frame_provider=None, track_log=None, final_frame=None,
                       global_exits=None, global_entries=None, frame_size=None):
    """Evalúa fragmentos sin destino y candidatos; nunca cambia el aforo por sí solo.

    ``global_exits`` y ``global_entries`` son los IDs con salida registrada o
    entrada confirmada en la corrida completa (no solo la muestra): un candidato
    así ya representa a otro vehículo y se excluye antes de decidir.
    """
    if mode not in MODES:
        raise ValueError(f"Modo de recuperación desconocido: {mode}")
    settings = _normalize_settings(settings)
    journey_map = _journey_map(journeys)
    original_rows = [row for row in rows if row.get("kind", "original") == "original"]
    if not original_rows:
        raise ValueError("No hay observaciones originales para analizar")
    final_frame = final_frame or max(row["frame"] for row in original_rows)
    profiles = track_profiles(original_rows, projection_frames=settings["projection_frames"])
    journey_by_track = {int(row["track_id"]): number for number, row in journey_map.items()
                        if row.get("track_id") not in (None, "")}
    counted_tracks = {
        int(row["track_id"]) for row in journey_map.values()
        if row.get("track_id") not in (None, "")
        and (row.get("exit_frame") not in (None, "") or row.get("end_reason") == "exit_registered")
    }
    if track_log is None:
        log_events = []
    elif isinstance(track_log, (str, Path)):
        log_events = load_track_log(track_log)
    else:
        log_events = list(track_log)
    log_by_track = defaultdict(list)
    for event in log_events:
        if event.get("track_id") is not None:
            try:
                log_by_track[int(event["track_id"])].append(event)
            except (TypeError, ValueError):
                continue
    gap_incidents = _gap_incidents(
        profiles, settings, frame_provider, log_by_track, journey_by_track)
    gap_by_track = {}
    for incident in gap_incidents:
        current = gap_by_track.get(incident["track_id"])
        if current is None or incident["gap_frames"] > current["gap_frames"]:
            gap_by_track[incident["track_id"]] = incident

    records = []
    for number, journey in sorted(journey_map.items()):
        if journey.get("exit_frame") not in (None, "") or journey.get("end_reason") == "exit_registered":
            continue
        track_id = journey.get("track_id")
        ended = profiles.get(int(track_id)) if track_id not in (None, "") else None
        if ended is None:
            records.append({
                "journey_number": number, "track_id": track_id, "ended_track": track_id,
                "candidates": [], "decision": "rejected", "selected": None,
                "reason": "sin_observaciones_del_track",
            })
            continue
        if (journey.get("end_reason") == "video_end"
                or ended["last_frame"] >= final_frame - settings["end_margin_frames"]):
            records.append({
                "journey_number": number, "track_id": track_id, "ended_track": ended["track_id"],
                "candidates": [], "decision": "rejected", "selected": None,
                "reason": "fin_del_tramo",
            })
            continue
        candidates = _candidate_search(
            ended, number, profiles, settings, config, frame_provider,
            counted_tracks, journey_by_track, global_exits=global_exits,
            global_entries=global_entries, frame_size=frame_size)
        decision, selected, reason = _decide(candidates)
        records.append({
            "journey_number": number, "track_id": track_id, "ended_track": ended["track_id"],
            "candidates": candidates, "decision": decision, "selected": selected, "reason": reason,
        })
    _resolve_competition(records)

    associations = []
    for record in records:
        number = record["journey_number"]
        journey = journey_map[number]
        ended = profiles.get(int(record["ended_track"]))
        selected = record.get("selected")
        if record["decision"] != "accepted":
            selected = record.get("selected") if record["decision"] == "review" else None
        candidate_track = selected["track_id"] if selected else None
        if candidate_track is None and record["decision"] == "ambiguous":
            plausible = [c for c in record["candidates"] if not c["rejected"]]
            if len(plausible) == 1:
                candidate_track = plausible[0]["track_id"]
        cause = (_fragment_cause(journey, ended, record, gap_by_track, settings, config, final_frame)
                 if ended is not None else "unknown")
        if record["decision"] == "accepted":
            status = "applied" if mode == "recovery" else (
                "suggested" if mode == "suggestions" else "diagnostic")
        else:
            status = record["decision"]
        alternatives = [
            candidate for candidate in record["candidates"]
            if selected is None or candidate["track_id"] != selected["track_id"]
        ]
        associations.append({
            "journey_number": number, "track_id": record["track_id"],
            "ended_track": record["ended_track"], "candidate_track": candidate_track,
            "decision": record["decision"], "status": status,
            "applied": bool(mode == "recovery" and record["decision"] == "accepted"),
            "cause": cause, "reason": record["reason"],
            "warnings": selected["warnings"] if selected else [],
            "evidence": selected["evidence"] if selected else None,
            "alternatives": alternatives,
        })

    accepted_links = [row for row in associations if row["decision"] == "accepted"]
    summary = {
        "journeys_analyzed": len(journey_map),
        "incomplete_journeys": len(records),
        "associations": len(associations),
        "accepted": len(accepted_links),
        "ambiguous": sum(row["decision"] == "ambiguous" for row in associations),
        "review": sum(row["decision"] == "review" for row in associations),
        "rejected": sum(row["decision"] == "rejected" for row in associations),
        "gap_incidents": len(gap_incidents),
        "gap_warnings": sum(bool(row["warning"]) for row in gap_incidents),
        "causes": dict(Counter(row["cause"] for row in associations)),
    }
    return {
        "schema_version": 1, "mode": mode, "settings": settings,
        "final_frame": final_frame, "summary": summary,
        "associations": associations, "accepted_links": accepted_links,
        "gap_incidents": gap_incidents,
    }
