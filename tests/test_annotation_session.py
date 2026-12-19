"""Pruebas de la herramienta de anotación humana en dos pasadas.

El núcleo (sesión y almacén) es independiente de la interfaz: cada marca
autoguarda atómico y el archivo resultante lo lee read_reference sin cambios.
"""

import csv
import json

import pytest

from carcounter.annotation_session import AnnotationSession
from carcounter.annotation_store import load_annotations, save_annotations
from carcounter.independent_evaluation import read_reference


def test_new_session_starts_empty_at_frame_one(tmp_path):
    session = AnnotationSession(tmp_path / "ref.csv", total_frames=4500)
    assert session.frame == 1
    assert session.vehicles == []
    assert session.current_vehicle() is None


def test_full_vehicle_workflow_produces_reference_readable_csv(tmp_path):
    path = tmp_path / "ref.csv"
    session = AnnotationSession(path, total_frames=4500)
    session.new_vehicle()
    session.go_to(101)
    session.mark_entry()
    session.go_to(120)
    session.set_pending_position(300, 400)
    session.add_control_point()
    session.go_to(135)
    session.set_pending_position(330, 420)
    session.add_control_point()
    session.go_to(180)
    session.mark_exit("Norte")
    session.go_to(185)
    session.mark_end()

    rows = read_reference(path)
    assert len(rows) == 1
    row = rows[0]
    assert row["key"] == "H1"
    assert row["entry_frame"] == 101
    assert row["control_points"] == [
        {"frame": 120, "x": 300.0, "y": 400.0},
        {"frame": 135, "x": 330.0, "y": 420.0},
    ]
    assert row["destination"] == "Norte"
    assert row["exit_frame"] == 180
    assert row["end_frame"] == 185


def test_every_mark_autosaves_atomically(tmp_path):
    path = tmp_path / "ref.csv"
    session = AnnotationSession(path, total_frames=4500)
    session.new_vehicle()
    assert path.exists()
    session.mark_entry()
    reloaded = load_annotations(path)
    assert reloaded[0]["entry_frame"] == 1
    # no queda archivo temporal huérfano tras el reemplazo atómico
    assert not (tmp_path / "ref.csv.tmp").exists()


def test_resume_continues_keys_and_state(tmp_path):
    path = tmp_path / "ref.csv"
    session = AnnotationSession(path, total_frames=4500)
    session.new_vehicle()
    session.mark_entry()
    # segunda sesión sobre el mismo archivo: continúa donde quedó
    resumed = AnnotationSession(path, total_frames=4500)
    assert len(resumed.vehicles) == 1
    resumed.new_vehicle()
    assert resumed.current_vehicle()["key"] == "H2"


def test_two_independent_passes_write_separate_files(tmp_path):
    """Las dos pasadas no se ven: archivos separados, mismas operaciones."""
    first = AnnotationSession(tmp_path / "referencia-pasada-1.csv", total_frames=4500)
    second = AnnotationSession(tmp_path / "referencia-pasada-2.csv", total_frames=4500)
    first.new_vehicle()
    first.go_to(100)
    first.mark_entry()
    second.new_vehicle()
    second.go_to(102)  # el segundo anotador estima otro cuadro
    second.mark_entry()
    rows1 = load_annotations(tmp_path / "referencia-pasada-1.csv")
    rows2 = load_annotations(tmp_path / "referencia-pasada-2.csv")
    assert rows1[0]["entry_frame"] == 100
    assert rows2[0]["entry_frame"] == 102


def test_control_points_need_click_position_first(tmp_path):
    session = AnnotationSession(tmp_path / "ref.csv", total_frames=4500)
    session.new_vehicle()
    with pytest.raises(ValueError, match="clic"):
        session.add_control_point()


def test_control_point_same_frame_replaces_not_duplicates(tmp_path):
    session = AnnotationSession(tmp_path / "ref.csv", total_frames=4500)
    session.new_vehicle()
    session.set_pending_position(10, 10)
    session.add_control_point()
    session.set_pending_position(20, 20)
    session.add_control_point()
    vehicle = session.current_vehicle()
    assert len(vehicle["control_points"]) == 1
    assert vehicle["control_points"][0]["x"] == 20.0


def test_control_points_sorted_by_frame_regardless_of_mark_order(tmp_path):
    session = AnnotationSession(tmp_path / "ref.csv", total_frames=4500)
    session.new_vehicle()
    session.go_to(200)
    session.set_pending_position(50, 50)
    session.add_control_point()
    session.go_to(150)
    session.set_pending_position(40, 40)
    session.add_control_point()
    frames = [p["frame"] for p in session.current_vehicle()["control_points"]]
    assert frames == [150, 200]


def test_remove_last_control_point(tmp_path):
    session = AnnotationSession(tmp_path / "ref.csv", total_frames=4500)
    session.new_vehicle()
    session.set_pending_position(10, 10)
    session.add_control_point()
    removed = session.remove_last_control_point()
    assert removed["x"] == 10.0
    assert session.current_vehicle()["control_points"] == []
    with pytest.raises(ValueError, match="no tiene puntos"):
        session.remove_last_control_point()


def test_marks_require_selected_vehicle(tmp_path):
    session = AnnotationSession(tmp_path / "ref.csv", total_frames=4500)
    with pytest.raises(ValueError, match="no hay vehículo"):
        session.mark_entry()


def test_no_exit_marks_end_without_inventing_exit(tmp_path):
    path = tmp_path / "ref.csv"
    session = AnnotationSession(path, total_frames=4500)
    session.new_vehicle()
    session.mark_entry()
    session.go_to(4500)
    session.mark_no_exit()
    rows = read_reference(path)
    assert rows[0]["exit_frame"] is None
    assert rows[0]["destination"] == ""
    assert rows[0]["end_frame"] == 4500


def test_delete_requires_double_confirmation(tmp_path):
    session = AnnotationSession(tmp_path / "ref.csv", total_frames=4500)
    session.new_vehicle()
    assert session.request_delete() is None
    assert len(session.vehicles) == 1
    assert "confirma" in session.message
    removed = session.request_delete()
    assert removed["key"] == "H1"
    assert session.vehicles == []


def test_any_mark_disarms_pending_delete(tmp_path):
    session = AnnotationSession(tmp_path / "ref.csv", total_frames=4500)
    session.new_vehicle()
    session.request_delete()
    session.mark_entry()  # cualquier marca desactiva el borrado armado
    # la siguiente pulsación rearma en vez de borrar
    assert session.request_delete() is None
    assert len(session.vehicles) == 1


def test_cycle_group_and_class(tmp_path):
    session = AnnotationSession(tmp_path / "ref.csv", total_frames=4500)
    session.new_vehicle()
    assert session.cycle_group() == "pesados"
    assert session.cycle_group() == "dos_ruedas"
    assert session.cycle_group() == "ligeros"
    assert session.cycle_visible_class() == "van"
    reloaded = load_annotations(session.path)
    assert reloaded[0]["group"] == "ligeros"
    assert reloaded[0]["visible_class"] == "van"


def test_borderline_and_indeterminate_flags(tmp_path):
    path = tmp_path / "ref.csv"
    session = AnnotationSession(path, total_frames=4500)
    session.new_vehicle()
    session.toggle_borderline()
    session.mark_end()  # un limítrofe también necesita cierre para ser referencia
    rows = read_reference(path)
    assert rows[0]["borderline"] is True
    session.toggle_indeterminate()
    session.set_notes("oculto tras un camion")
    rows = read_reference(path)
    assert rows[0]["indeterminate"] is True


def test_warnings_cover_reviewer_cases(tmp_path):
    session = AnnotationSession(tmp_path / "ref.csv", total_frames=4500)
    session.new_vehicle()
    vehicle = session.current_vehicle()
    assert "sin cuadro de entrada" in session.warnings_for(vehicle)
    session.mark_entry()
    session.go_to(50)
    session.set_pending_position(10, 10)
    session.add_control_point()  # control anterior a la entrada (entrada en 1? no: entrada marcada en cuadro 1)
    warnings = session.warnings_for(session.current_vehicle())
    assert any("menos de dos puntos" in w for w in warnings)


def test_navigation_clamped_to_clip(tmp_path):
    session = AnnotationSession(tmp_path / "ref.csv", total_frames=100)
    session.jump(500)
    assert session.frame == 100
    session.jump(-500)
    assert session.frame == 1


def test_roundtrip_preserves_notes_and_lane(tmp_path):
    path = tmp_path / "ref.csv"
    session = AnnotationSession(path, total_frames=4500)
    vehicle = session.new_vehicle()
    vehicle["lane"] = "A"
    session.set_notes("oclusión parcial tras el camión")
    session.mark_entry()
    reloaded = load_annotations(path)
    assert reloaded[0]["notes"] == "oclusión parcial tras el camión"
    assert reloaded[0]["lane"] == "A"


# --- Regresiones del tercer review: el clic no se reutiliza ---

def test_review3_one_click_cannot_create_two_controls(tmp_path):
    """Secuencia exacta del reviewer: clic en 50, control, avanzar a 60 y
    pulsar control sin tocar el ratón. El segundo debe exigir clic nuevo."""
    session = AnnotationSession(tmp_path / "p.csv", 100)
    session.new_vehicle()
    session.go_to(50)
    session.set_pending_position(410, 370)
    session.add_control_point()
    session.jump(10)
    try:
        session.add_control_point()
        raise AssertionError("un control sin clic nuevo no debió guardarse")
    except ValueError as error:
        assert "clic" in str(error)
    vehicle = session.current_vehicle()
    assert len(vehicle["control_points"]) == 1


def test_review3_new_vehicle_does_not_inherit_the_click(tmp_path):
    """El clic de H1 no puede producir un control de H2."""
    session = AnnotationSession(tmp_path / "p.csv", 100)
    session.new_vehicle()
    session.set_pending_position(410, 370)
    session.new_vehicle()
    try:
        session.add_control_point()
        raise AssertionError("el clic de otro vehículo no debió servir")
    except ValueError:
        pass
    assert session.current_vehicle()["control_points"] == []


def test_review3_stopped_vehicle_same_coords_with_two_independent_clicks(tmp_path):
    """Un vehículo detenido puede tener dos controles iguales, pero cada uno
    con su propio clic."""
    session = AnnotationSession(tmp_path / "p.csv", 100)
    session.new_vehicle()
    session.go_to(50)
    session.set_pending_position(410, 370)
    session.add_control_point()
    session.jump(10)
    session.set_pending_position(410, 370)
    session.add_control_point()
    points = session.current_vehicle()["control_points"]
    assert len(points) == 2
    assert points[0]["x"] == points[1]["x"] == 410


def test_review3_control_correction_requires_fresh_click_and_replaces(tmp_path):
    """Corregir un control: clic nuevo en el mismo cuadro sustituye al anterior."""
    session = AnnotationSession(tmp_path / "p.csv", 100)
    session.new_vehicle()
    session.go_to(50)
    session.set_pending_position(410, 370)
    session.add_control_point()
    session.set_pending_position(415, 372)
    session.add_control_point()
    points = session.current_vehicle()["control_points"]
    assert len(points) == 1
    assert points[0]["x"] == 415


def test_review3_cursor_restored_on_reopen(tmp_path):
    """Al reabrir, la sesión vuelve al cuadro y vehículo donde quedó."""
    session = AnnotationSession(tmp_path / "p.csv", 100)
    session.new_vehicle()
    session.go_to(77)
    session.jump(1)  # persiste cursor vía navegación
    reopened = AnnotationSession(tmp_path / "p.csv", 100)
    assert reopened.frame == 78
    assert reopened.current_vehicle()["key"] == "H1"


def test_review3_admission_phase_and_late_entry_warning(tmp_path):
    """La sesión distingue admisión de seguimiento y avisa la entrada tardía."""
    session = AnnotationSession(tmp_path / "p.csv", 4500, admission_end=1799)
    session.new_vehicle()
    assert session.phase() == "admision"
    session.go_to(2040)
    assert session.phase() == "seguimiento"
    session.mark_entry()
    warnings = session.warnings_for(session.current_vehicle())
    assert any("cierre" in warning or "limitrofe" in warning for warning in warnings)
