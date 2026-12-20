import numpy as np
import pytest

from carcounter.access_routes import zone_role_errors
from carcounter.app_config import AppConfig
from carcounter.counting import VehicleCounter


def counter():
    zones = {name: np.array([[x, 0], [x + 10, 0], [x + 10, 10], [x, 10]])
             for name, x in (("north_in", 0), ("north_out", 20),
                             ("south_in", 40), ("south_out", 60))}
    roles = {name: dict(role="entry" if name.endswith("_in") else "exit",
                       access="Norte" if name.startswith("north") else "Sur")
             for name in zones}
    return VehicleCounter(zones, [], min_origin_frames=2, min_dest_frames=2, zone_roles=roles)


def observe(instance, positions):
    for frame, x in positions:
        instance.set_frame(frame)
        instance.update(1, x, 5, "car", "zones")


@pytest.mark.parametrize("destination,expected", [(65, "Norte → Sur"), (25, "Norte → Norte")])
def test_entry_exit_and_same_access_return(destination, expected):
    instance = counter()
    observe(instance, list(enumerate([5, 5, 100, destination, destination, destination], 1)))
    assert instance.routes_matrix == {expected: 1}
    event = instance.counting_events[0]
    assert event["origin_zone"] == "north_in"
    assert event["destination_zone"] == ("south_out" if destination == 65 else "north_out")
    assert event["frame"] == 5
    assert instance.get_track_data()[0]["origin"] == "Norte"


@pytest.mark.parametrize("positions", [
    [25, 25, 100, 65, 65],
    [5, 100, 65, 65],
    [5, 5, 100, 45, 45],
    [5, 5, 100],
    [5, 5, 65, 100, 65],
])
def test_exit_first_unconfirmed_entry_other_entry_and_incomplete_not_counted(positions):
    instance = counter()
    observe(instance, list(enumerate(positions, 1)))
    assert not instance.counting_events


def test_intermediate_entry_does_not_replace_confirmed_origin():
    instance = counter()
    observe(instance, list(enumerate([5, 5, 45, 45, 65, 65], 1)))
    assert instance.routes_matrix == {"Norte → Sur": 1}


def test_gap_resets_unconfirmed_exit():
    instance = counter()
    observe(instance, [(1, 5), (2, 5), (3, 65), (8, 65)])
    assert not instance.counting_events
    observe(instance, [(9, 65)])
    assert instance.counting_events[0]["frame"] == 9


def directional_counter():
    zones = {
        "west_in": np.array([[0, 0], [10, 0], [10, 10], [0, 10]]),
        "ring": np.array([[15, 0], [35, 0], [35, 10], [15, 10]]),
        "east_out": np.array([[40, 0], [60, 0], [60, 10], [40, 10]]),
    }
    roles = {
        "west_in": {"role": "entry", "access": "Oeste"},
        "ring": {"role": "transit", "access": ""},
        "east_out": {"role": "exit", "access": "Este", "direction": "hacia_este"},
    }
    return VehicleCounter(zones, [], min_origin_frames=2, min_dest_frames=2, frame_size=(100, 20),
                          directions={"hacia_este": [[0, 0], [10, 0]]}, zone_roles=roles)


def test_reverse_lane_does_not_count_as_exit_when_direction_is_calibrated():
    instance = directional_counter()
    observe(instance, [(1, 5), (2, 5), (3, 20), (4, 60), (5, 55), (6, 50)])
    assert not instance.counting_events


def test_forward_lane_still_counts_with_same_directional_zone():
    instance = directional_counter()
    observe(instance, [(1, 5), (2, 5), (3, 20), (4, 45), (5, 50)])
    assert instance.routes_matrix == {"Oeste → Este": 1}


def test_transit_overlap_does_not_hide_entry_or_exit_zones():
    template = directional_counter()
    zones = {name: points.copy() for name, points in template.zones_np.items()}
    zones["ring"] = np.array([[15, 0], [65, 0], [65, 10], [15, 10]])
    instance = VehicleCounter(zones, [], min_origin_frames=2, min_dest_frames=2, frame_size=(100, 20),
                              directions=template.directions, zone_roles=template.zone_roles)
    assert instance.get_zone_for_point(45, 5) == "east_out"
    assert instance.get_zone_for_point(20, 5) == "ring"
    instance._zone_masks = None
    assert instance.get_zone_for_point(45, 5) == "east_out"


def test_ring_only_and_partial_crossing_do_not_count():
    instance = directional_counter()
    observe(instance, [(1, 5), (2, 5), (3, 20), (4, 25), (5, 30), (6, 20)])
    assert not instance.counting_events

    partial = directional_counter()
    observe(partial, [(1, 5), (2, 5), (3, 20), (4, 45), (5, 25)])
    assert not partial.counting_events


def test_roles_roundtrip_and_incomplete_mapping_rejected():
    instance = counter()
    config = dict(zones={name: points.tolist() for name, points in instance.zones_np.items()},
                  zone_roles=instance.zone_roles)
    assert AppConfig.from_dict(config).to_dict()["zone_roles"] == instance.zone_roles
    assert not zone_role_errors(instance.zones_np, instance.zone_roles)
    roles = {"north_in": dict(role="entry", access="")}
    assert len(zone_role_errors(instance.zones_np, roles)) == 3
    with pytest.raises(ValueError):
        VehicleCounter(instance.zones_np, [], zone_roles=roles)


def test_a5_slow_reverse_does_not_count_until_direction_is_reliable():
    # Reproducción del review: pasos de 1 px hacia el oeste dentro de la salida.
    instance = directional_counter()
    observe(instance, [(1, 5), (2, 5), (3, 20)] +
            [(4 + index, x) for index, x in enumerate([60, 59, 58, 57, 56, 55, 54])])
    assert not instance.counting_events


def test_a5_slow_forward_counts_once_direction_is_reliable():
    instance = directional_counter()
    observe(instance, [(1, 5), (2, 5), (3, 20)] +
            [(4 + index, x) for index, x in enumerate([41, 42, 43, 44, 45, 46, 47])])
    assert instance.routes_matrix == {"Oeste → Este": 1}
    # la salida se registra recién cuando el desplazamiento es fiable, no antes
    assert instance.counting_events[0]["frame"] >= 9


def test_a5_stopped_vehicle_stays_pending_and_never_counts():
    instance = directional_counter()
    positions = [(1, 5), (2, 5), (3, 20)] + [(4 + index, 42) for index in range(10)]
    observe(instance, positions)
    assert not instance.counting_events
    info = instance.tracks_info[1]
    assert info["dest_frames"] >= 2  # la permanencia se cumple, pero el destino queda pendiente


def test_a5_stopped_after_forward_progress_counts():
    # Entró avanzando 8 px dentro de la zona y se detuvo: la evidencia ya existe.
    instance = directional_counter()
    positions = [(1, 5), (2, 5), (3, 20), (4, 41), (5, 45), (6, 49)]
    positions += [(7 + index, 49) for index in range(5)]
    observe(instance, positions)
    assert instance.routes_matrix == {"Oeste → Este": 1}


def test_a5_reverse_then_forward_resumption_can_count():
    # Retrocede al entrar (pendiente), luego retoma el sentido correcto con avance neto.
    instance = directional_counter()
    positions = [(1, 5), (2, 5), (3, 20)]
    positions += [(4 + index, x) for index, x in enumerate([50, 49, 48, 49, 50, 51, 52, 53, 54, 55])]
    observe(instance, positions)
    assert instance.routes_matrix == {"Oeste → Este": 1}


def test_a5_oscillation_stays_pending():
    instance = directional_counter()
    positions = [(1, 5), (2, 5), (3, 20)]
    positions += [(4 + index, x) for index, x in enumerate([50, 51, 50, 51, 50, 51, 50, 51])]
    observe(instance, positions)
    assert not instance.counting_events


def test_a5_profiles_without_vector_keep_geometric_rule():
    instance = counter()  # sin vectores de sentido
    observe(instance, [(1, 5), (2, 5), (3, 100)] +
            [(4 + index, x) for index, x in enumerate([65, 64, 63, 62])])
    assert instance.routes_matrix == {"Norte → Sur": 1}
