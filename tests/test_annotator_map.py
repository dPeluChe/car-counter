"""Plano neutral del anotador: bordes de cruce y geometría sin resultados."""

import numpy as np

from scripts.render_annotator_map import crossing_edge, render_map, ring_center


def _geometry():
    return {
        "entries": [{"zone": "z_oeste", "label": "Oeste",
                     "points": [[100, 400], [200, 400], [200, 500], [100, 500]]}],
        "exits": [{"zone": "z_norte", "label": "Norte",
                   "points": [[700, 100], [800, 100], [800, 200], [700, 200]]}],
    }


def test_ring_center_is_centroid_of_all_vertices():
    center = ring_center(_geometry())
    xs = [100, 200, 200, 100, 700, 800, 800, 700]
    ys = [400, 400, 500, 500, 100, 100, 200, 200]
    assert center == (sum(xs) / 8, sum(ys) / 8)


def test_ring_center_empty_geometry_returns_none():
    assert ring_center({"entries": [], "exits": []}) is None


def test_crossing_edge_is_the_border_nearest_the_ring_center():
    # centro de la glorieta al este de la zona oeste: el borde x=200 es la bocacalle
    geometry = _geometry()
    center = (500.0, 450.0)
    crossing = crossing_edge(geometry["entries"][0]["points"], center)
    a, b = crossing["edge"]
    xs = sorted([a[0], b[0]])
    assert xs == [200, 200]
    assert crossing["middle"] == (200.0, 450.0)


def test_crossing_edge_without_center_returns_none():
    assert crossing_edge([[0, 0], [1, 0], [1, 1]], None) is None


def test_render_map_draws_without_system_results():
    frame = np.zeros((600, 1000, 3), dtype=np.uint8)
    rendered = render_map(frame, _geometry())
    assert rendered.shape == frame.shape
    # el borde de cruce resaltado pinta píxeles del color de entrada
    green = (rendered[:, :, 1] > 150) & (rendered[:, :, 0] < 120)
    assert green.sum() > 50


def test_map_has_no_prediction_content():
    """El plano no lleva recorridos ni eventos: solo geometría de zonas."""
    from scripts.render_annotator_map import zone_geometry
    package = {
        "run": {"config_snapshot": {
            "zones": {"z1": [[0, 0], [10, 0], [10, 10]]},
            "zone_roles": {"z1": {"role": "entry", "access": "Oeste"}},
        }},
        "events": [{"secret": "no debe aparecer"}],
        "journeys": [{"journey_number": 1}],
    }
    geometry = zone_geometry(package)
    assert "events" not in geometry and "journeys" not in geometry
    assert geometry["entries"][0]["label"] == "Oeste"


def test_arrow_points_out_across_the_edge():
    from scripts.render_annotator_map import _outward
    assert _outward(((10, 0), (10, 20)), (0, 0)) == (1.0, 0.0)
    assert _outward(((10, 20), (10, 0)), (50, 10)) == (-1.0, 0.0)
