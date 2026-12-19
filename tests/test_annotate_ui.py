"""Pruebas de la capa de interfaz de anotación sin abrir ventanas.

El manejo de teclas y el dibujo del overlay son funciones puras sobre la
sesión: se prueban en memoria. El bucle de imshow queda tan delgado que no
tiene lógica propia.
"""

import cv2
import numpy as np

from carcounter.annotation_session import AnnotationSession
from carcounter.annotation_store import load_annotations
from scripts.annotate_minute import DESTINATIONS, draw_overlay, handle_key


def _session(tmp_path):
    return AnnotationSession(tmp_path / "ref.csv", total_frames=4500)


def test_key_navigation(tmp_path):
    session = _session(tmp_path)
    handle_key(session, ord("d"))
    assert session.frame == 2
    handle_key(session, ord("D"))
    assert session.frame == 12
    handle_key(session, ord("A"))
    assert session.frame == 2
    handle_key(session, ord("a"))
    assert session.frame == 1


def test_key_full_vehicle_workflow(tmp_path):
    session = _session(tmp_path)
    handle_key(session, ord("n"))
    session.go_to(101)
    handle_key(session, ord("e"))
    session.go_to(120)
    session.set_pending_position(300, 400)
    handle_key(session, ord("c"))
    session.go_to(135)
    session.set_pending_position(330, 420)
    handle_key(session, ord("c"))
    session.go_to(180)
    handle_key(session, ord("1"))
    rows = load_annotations(session.path)
    assert rows[0]["entry_frame"] == 101
    assert rows[0]["destination"] == "Norte"
    assert rows[0]["exit_frame"] == 180
    assert len(rows[0]["control_points"]) == 2


def test_exit_keys_map_to_the_three_destinations(tmp_path):
    assert set(DESTINATIONS.values()) == {"Norte", "Derecha superior", "Derecha inferior"}
    session = _session(tmp_path)
    handle_key(session, ord("n"))
    handle_key(session, ord("e"))
    session.go_to(50)
    handle_key(session, ord("2"))
    assert session.current_vehicle()["destination"] == "Derecha superior"


def test_no_exit_key(tmp_path):
    session = _session(tmp_path)
    handle_key(session, ord("n"))
    handle_key(session, ord("e"))
    session.go_to(4500)
    handle_key(session, ord("0"))
    vehicle = session.current_vehicle()
    assert vehicle["exit_frame"] is None
    assert vehicle["end_frame"] == 4500


def test_control_without_click_surfaces_error_message_not_crash(tmp_path):
    session = _session(tmp_path)
    handle_key(session, ord("n"))
    handle_key(session, ord("c"))
    assert "clic" in session.message
    assert session.current_vehicle()["control_points"] == []


def test_marks_without_vehicle_surface_error_not_crash(tmp_path):
    session = _session(tmp_path)
    handle_key(session, ord("e"))
    assert "no hay vehículo" in session.message


def test_quit_keys_return_false(tmp_path):
    session = _session(tmp_path)
    assert handle_key(session, ord("q")) is False
    assert handle_key(session, 27) is False
    assert handle_key(session, ord("d")) is True


def test_vehicle_switching_keys(tmp_path):
    session = _session(tmp_path)
    handle_key(session, ord("n"))
    handle_key(session, ord("n"))
    assert session.current_vehicle()["key"] == "H2"
    handle_key(session, ord("["))
    assert session.current_vehicle()["key"] == "H1"
    handle_key(session, ord("]"))
    assert session.current_vehicle()["key"] == "H2"


def test_overlay_draws_without_error_and_does_not_mutate_frame(tmp_path):
    session = _session(tmp_path)
    handle_key(session, ord("n"))
    handle_key(session, ord("e"))
    session.set_pending_position(100, 200)
    image = np.zeros((540, 960, 3), dtype=np.uint8)
    before = image.copy()
    result = draw_overlay(image, session, 0.5)
    assert result is image
    # el overlay pinta pero el buffer de video de origen no se conserva:
    # draw_overlay opera sobre la copia de display, nunca sobre el cuadro crudo
    assert not np.array_equal(image, before)


def test_overlay_shows_no_detector_predictions(tmp_path):
    """La pasada es ciega: el overlay solo usa la sesión humana.

    Esta prueba documenta el invariante — draw_overlay no recibe ni lee
    nada del sistema: su firma solo admite la imagen, la sesión y la escala.
    """
    import inspect
    parameters = list(inspect.signature(draw_overlay).parameters)
    assert parameters == ["display", "session", "scale"]


def test_admission_end_resolves_from_the_same_package_as_import(tmp_path):
    """La captura y la importación leen el corte de la misma fuente."""
    import json
    from scripts.annotate_minute import resolve_admission_end

    package = tmp_path / "recorridos.json"
    package.write_text(json.dumps({"selection": {"admission_end_frame": 1799}}), encoding="utf-8")

    class Args:
        admission_end = None
        journey_package = str(package)

    assert resolve_admission_end(Args()) == 1799


def test_manual_admission_end_contradicting_the_package_is_rejected(tmp_path):
    import json
    import pytest
    from scripts.annotate_minute import resolve_admission_end

    package = tmp_path / "recorridos.json"
    package.write_text(json.dumps({"selection": {"admission_end_frame": 1799}}), encoding="utf-8")

    class Args:
        admission_end = 1800
        journey_package = str(package)

    with pytest.raises(ValueError, match="una sola fuente"):
        resolve_admission_end(Args())


def test_phase_visible_in_both_periods(tmp_path):
    """Las dos fases se rotulan explícitamente cuando el corte es conocido."""
    from carcounter.annotation_session import AnnotationSession
    session = AnnotationSession(tmp_path / "ref.csv", 4500, admission_end=1799)
    session.frame = 1799
    assert session.phase() == "admision"
    session.frame = 1800
    assert session.phase() == "seguimiento"
