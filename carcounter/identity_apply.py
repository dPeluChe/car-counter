"""Aplicación reproducible de enlaces aceptados y comparación de variantes."""

from __future__ import annotations

from collections import defaultdict

from carcounter.journey_replay import replay_counter, sample_events

ACCEPTED_KINDS = ("original", "association_accepted")


def _journey_map(journeys):
    if isinstance(journeys, dict):
        return {int(key): value for key, value in journeys.items()}
    return {int(row["journey_number"]): row for row in journeys}


def build_derived_rows(rows, associations, *, kind="association_accepted", skip_overlap=True):
    """Copia las observaciones asociadas bajo su recorrido sin tocar las originales."""
    links = []
    for association in associations:
        if association.get("decision") != "accepted" or not association.get("candidate_track"):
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
        if row.get("decision") == "accepted" and row.get("candidate_track")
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


def updated_journeys(journeys, events, associations, *, fps=30.0):
    """Resumen derivado que conserva los recorridos originales y agrega la salida recuperada."""
    journey_map = _journey_map(journeys)
    events_by_number = defaultdict(list)
    for event in events:
        events_by_number[int(event["journey_number"])].append(event)
    links = {
        int(row["journey_number"]): row for row in associations
        if row.get("decision") == "accepted" and row.get("candidate_track")
    }
    updated = []
    for number, original in sorted(journey_map.items()):
        row = dict(original)
        found = events_by_number.get(number, [])
        if found and row.get("exit_frame") in (None, ""):
            event = found[0]
            row.update({
                "status": "exit_counted", "end_reason": "exit_registered",
                "exit_destination": event.get("destination", ""),
                "exit_frame": event["frame"], "exit_source_frame": event.get("source_frame", ""),
                "exit_time_seconds": round((event["frame"] - 1) / float(fps), 3),
                "analysis_end_frame": event["frame"],
                "analysis_end_source_frame": event.get("source_frame", ""),
                "last_observation_frame": event["frame"],
                "last_observation_source_frame": event.get("source_frame", ""),
                "event_count": len(found),
            })
            if number in links:
                row["recovered_track_ids"] = [int(links[number]["candidate_track"])]
                row["recovery_status"] = "recovered"
        elif number in links:
            row["recovered_track_ids"] = [int(links[number]["candidate_track"])]
            row["recovery_status"] = "pending"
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
