"""Aplicación reproducible de enlaces aceptados y comparación de variantes."""

from __future__ import annotations

from collections import defaultdict

from carcounter.journeys import continuity_metrics
from carcounter.journey_replay import replay_counter, sample_events

ACCEPTED_KINDS = ("original", "association_accepted")


def _journey_map(journeys):
    if isinstance(journeys, dict):
        return {int(key): value for key, value in journeys.items()}
    return {int(row["journey_number"]): row for row in journeys}


def has_track(value):
    """El ID 0 es un track válido del adaptador; solo falta si es nulo o vacío."""
    return value not in (None, "")


def build_derived_rows(rows, associations, *, kind="association_accepted", skip_overlap=True):
    """Copia las observaciones asociadas bajo su recorrido sin tocar las originales."""
    links = []
    for association in associations:
        accepted = association.get("decision") == "accepted"
        if not accepted or not has_track(association.get("candidate_track")):
            continue
        links.append({
            "number": int(association["journey_number"]),
            "primary": int(association["ended_track"]),
            "candidate": int(association["candidate_track"]),
        })
    if not links:
        return list(rows), {}
    primary_frames = defaultdict(set)
    for row in rows:
        if row.get("kind", "original") != "original":
            continue
        for link in links:
            if int(row["track_id"]) == link["primary"]:
                primary_frames[link["number"]].add(row["frame"])
    identity_map = {link["candidate"]: link["primary"] for link in links}
    derived = []
    for row in rows:
        if row.get("kind", "original") != "original":
            derived.append(row)
            continue
        link = next((item for item in links if item["candidate"] == int(row["track_id"])), None)
        if link is None:
            derived.append(row)
            continue
        if skip_overlap and row["frame"] in primary_frames[link["number"]]:
            continue
        copied = dict(row)
        copied["journey_number"] = link["number"]
        copied["kind"] = kind
        copied["source_track_id"] = link["candidate"]
        copied["base_track_id"] = link["primary"]
        primary_frames[link["number"]].add(row["frame"])
        derived.append(copied)
    return derived, identity_map


def replay_recovered(config, derived_rows, associations, *, frame_size, frame_offset=0,
                     max_frame=None):
    """Repite observaciones derivadas; los fragmentos aceptados comparten ID de conteo."""
    identity_map = {
        int(row["candidate_track"]): int(row["ended_track"])
        for row in associations
        if row.get("decision") == "accepted" and has_track(row.get("candidate_track"))
    }
    mapping = {}
    for row in derived_rows:
        if row.get("kind", "original") not in ACCEPTED_KINDS:
            continue
        number = row.get("journey_number")
        if number in (None, ""):
            continue
        track_id = int(row["track_id"])
        canonical = identity_map.get(track_id, track_id)
        previous = mapping.setdefault(canonical, int(number))
        if previous != int(number):
            raise ValueError(f"El ID {canonical} quedó asociado a dos recorridos")
    counter = replay_counter(
        config, derived_rows, frame_size=frame_size, frame_offset=frame_offset,
        max_frame=max_frame, identity_map=identity_map, kinds=ACCEPTED_KINDS)
    events = sample_events(counter, mapping)
    return counter, events


def canonical_positions(rows, number, analysis_end):
    """Secuencia canónica acotada de un recorrido derivado.

    Mismas filas que usa el replay: originales y aceptadas del recorrido hasta
    ``analysis_end``, una por cuadro y con la fila original del ID primario
    primero cuando dos comparten cuadro.
    """
    by_frame = {}
    for row in rows:
        if row.get("kind", "original") not in ACCEPTED_KINDS:
            continue
        if int(row.get("journey_number") or 0) != int(number):
            continue
        frame = int(row["frame"])
        if frame > int(analysis_end):
            continue
        key = (0 if row.get("kind", "original") == "original" else 1, int(row["track_id"]))
        current = by_frame.get(frame)
        if current is None or key < current[0]:
            by_frame[frame] = (key, row)
    ordered = sorted(by_frame.items())
    return [(frame, entry[1]["x"], entry[1]["y"]) for frame, entry in ordered]


def updated_journeys(journeys, events, associations, derived_rows=None, *, fps=30.0):
    """Resumen derivado que conserva los recorridos originales y agrega la salida recuperada.

    Los recorridos con evento o enlace se recalculan sobre la secuencia
    canónica acotada (admisión a salida, fragmentos unidos, un punto por
    cuadro), de modo que observaciones, último punto y huecos describen al
    vehículo completo y no al fragmento anterior. Sin las filas derivadas el
    resumen de un recorrido recuperado sería incompleto y se rechaza.
    """
    journey_map = _journey_map(journeys)
    events_by_number = defaultdict(list)
    for event in events:
        events_by_number[int(event["journey_number"])].append(event)
    links = {
        int(row["journey_number"]): row for row in associations
        if row.get("decision") == "accepted" and has_track(row.get("candidate_track"))
    }
    if links and derived_rows is None:
        raise ValueError("Las filas derivadas son obligatorias para resumir recorridos recuperados")
    updated = []
    for number, original in sorted(journey_map.items()):
        row = dict(original)
        found = events_by_number.get(number, [])
        frame_offset = int(original.get("admission_source_frame") or 0) - int(original.get("admission_frame") or 0)
        if found and row.get("exit_frame") in (None, ""):
            event = found[0]
            row.update({
                "status": "exit_counted", "end_reason": "exit_registered",
                "exit_destination": event.get("destination", ""),
                "exit_frame": event["frame"], "exit_source_frame": event.get("source_frame", ""),
                "exit_time_seconds": round((event["frame"] - 1) / float(fps), 3),
                "analysis_end_frame": event["frame"],
                "analysis_end_source_frame": event.get("source_frame", ""),
                "event_count": len(found),
            })
            if number in links:
                row["recovered_track_ids"] = [int(links[number]["candidate_track"])]
                row["recovery_status"] = "recovered"
        elif number in links:
            row["recovered_track_ids"] = [int(links[number]["candidate_track"])]
            row["recovery_status"] = "pending"
        if (number in links or found) and derived_rows is not None:
            end = row.get("analysis_end_frame")
            if end in (None, "") and row.get("last_observation_frame") not in (None, ""):
                end = row["last_observation_frame"]
            positions = canonical_positions(derived_rows, number, int(end)) if end not in (None, "") else []
            if positions:
                metrics = continuity_metrics(positions)
                last_frame, last_x, last_y = positions[-1]
                row.update(metrics)
                row["last_x"], row["last_y"] = last_x, last_y
                row["last_observation_frame"] = last_frame
                row["last_observation_source_frame"] = last_frame + frame_offset
        updated.append(row)
    return updated


def _by_journey(events):
    grouped = defaultdict(list)
    for event in events:
        grouped[int(event["journey_number"])].append(event)
    return grouped


def recovery_variants(original_events, recovered_events, associations, gap_incidents):
    """Compara sin recuperación, sugerencias y recuperación sobre la misma caché."""
    before, after = _by_journey(original_events), _by_journey(recovered_events)
    gained = sorted(set(after) - set(before))
    lost = sorted(set(before) - set(after))
    changed = sorted(
        number for number in set(before) & set(after)
        if before[number][0].get("destination") != after[number][0].get("destination")
        or before[number][0].get("frame") != after[number][0].get("frame"))
    ties = sorted(number for number, events in after.items() if len(events) > 1)
    accepted = [row for row in associations if row["decision"] == "accepted"]
    confirmed = [row["journey_number"] for row in accepted if row["journey_number"] in gained]
    pending = [row["journey_number"] for row in accepted if row["journey_number"] not in gained]
    return {
        "sin_recuperacion": {
            "events": len(original_events), "journeys_with_event": len(before),
        },
        "solo_sugerencias": {
            "events": len(original_events), "journeys_with_event": len(before),
            "suggested_links": len(accepted),
        },
        "recuperacion": {
            "events": len(recovered_events), "journeys_with_event": len(after),
            "gained_events": len(gained), "gained_journeys": gained,
            "lost_events": len(lost), "lost_journeys": lost,
            "changed_journeys": changed, "ties": ties,
            "links_confirmed_by_exit": confirmed, "links_pending": pending,
        },
        "links": {
            "accepted": len(accepted),
            "ambiguous": sum(row["decision"] == "ambiguous" for row in associations),
            "review": sum(row["decision"] == "review" for row in associations),
            "rejected": sum(row["decision"] == "rejected" for row in associations),
        },
        "gap_warnings": sum(bool(row["warning"]) for row in gap_incidents),
    }
