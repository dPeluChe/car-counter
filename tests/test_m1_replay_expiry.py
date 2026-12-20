import numpy as np
import pytest

from carcounter.journey_replay import replay_counter


def zones_config():
    return {
        "counting_mode": "zones",
        "zones": {
            "west_in": [[0, 0], [10, 0], [10, 10], [0, 10]],
            "ring": [[15, 0], [35, 0], [35, 10], [15, 10]],
            "east_out": [[40, 0], [100, 0], [100, 10], [40, 10]],
        },
        "zone_roles": {
            "west_in": {"role": "entry", "access": "Oeste"},
            "ring": {"role": "transit", "access": ""},
            "east_out": {"role": "exit", "access": "Este"},
        },
        "settings": {"min_origin_frames": 2, "min_dest_frames": 2},
    }


def row(track_id, frame, x, y=5):
    return {"frame": frame, "source_frame": frame, "track_id": track_id,
            "journey_number": None, "kind": "original", "x": x, "y": y,
            "bbox": (x - 2, y - 2, x + 2, y + 2), "class": "car"}


def test_m1_replay_purges_like_live_execution():
    # Reproducción del review: el ID reaparece 297 cuadros después; en ejecución
    # se purga a los 200 y el replay debe comportarse igual.
    rows = [row(1, 1, 5), row(1, 2, 6), row(1, 3, 35), row(1, 300, 85), row(1, 301, 88)]
    counter = replay_counter(zones_config(), rows, frame_size=(110, 20))
    assert not counter.counting_events


def test_m1_short_gaps_still_count():
    rows = [row(1, 1, 5), row(1, 2, 6), row(1, 3, 35)]
    rows += [row(1, 100 + index, 85 + index) for index in range(3)]
    counter = replay_counter(zones_config(), rows, frame_size=(110, 20))
    assert len(counter.counting_events) == 1


def test_m1_rejects_unsupported_counting_modes():
    for mode in ("lines", "directions"):
        config = zones_config()
        config["counting_mode"] = mode
        with pytest.raises(ValueError, match="modo zones"):
            replay_counter(config, [row(1, 1, 5)], frame_size=(110, 20))


def test_m1_overlap_dedup_prefers_primary_track_row():
    # El candidato 9 se fusiona al primario 1; en el cuadro 50 ambos tienen fila
    # y debe contar la del primario (x=20 en ring), no la del candidato.
    rows = [row(1, 1, 5), row(1, 2, 6)]
    rows += [row(1, frame, 20) for frame in range(3, 60)]
    rows += [row(9, 50, 85)]
    rows += [row(9, frame, 86) for frame in range(60, 64)]
    counter = replay_counter(zones_config(), rows, frame_size=(110, 20),
                             identity_map={9: 1})
    positions = [point for point in counter.trails[1]]
    assert (85, 5) not in positions  # la fila del candidato no contaminó el cuadro 50
    assert len(counter.counting_events) == 1


def directional_config():
    config = zones_config()
    config["zone_roles"]["east_out"] = {"role": "exit", "access": "Este", "direction": "hacia_este"}
    config["directions"] = {"hacia_este": [[0, 0], [10, 0]]}
    return config


def test_m1_combined_direction_overlap_and_expiry():
    # directions + identity_map en el mismo merge: el fragmento recuperado cruza
    # en sentido correcto y suma; el reverse solapado no suma; el ID caducado tampoco.
    config = directional_config()
    rows = [row(1, 1, 5), row(1, 2, 6), row(1, 3, 35)]
    # el primario desaparece en el 3 y el candidato 9 continúa en sentido correcto
    rows += [row(9, frame, 40 + frame) for frame in range(4, 12)]
    # un segundo vehículo en sentido contrario dentro de la salida nunca suma
    rows += [row(2, 1, 5), row(2, 2, 6)]
    rows += [row(2, frame, x) for frame, x in zip(range(20, 30), [60, 59, 58, 57, 56, 55, 54, 53, 52, 51])]
    # un tercero caduca tras 200 cuadros ausente y reaparece en la salida
    rows += [row(3, 1, 5), row(3, 2, 6), row(3, 3, 35), row(3, 300, 85), row(3, 301, 88)]
    counter = replay_counter(config, rows, frame_size=(110, 20), identity_map={9: 1})
    events = counter.counting_events
    assert len(events) == 1
    assert events[0]["track_id"] == 1
    assert events[0]["origin"] == "Oeste"
    assert events[0]["destination"] == "Este"
