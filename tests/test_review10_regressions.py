"""Regresiones del noveno review: lo que 7bd0c60 aún aceptaba."""

import json
import shutil

import pytest

from carcounter.annotation_seal import CLOSED, DRAFT, close, read_record, record_path, stage_content
from carcounter.annotation_session import AnnotationSession
from carcounter.annotation_store import empty_vehicle, save_annotations
from carcounter.evaluation_clip import record_annotation_clip
from carcounter.evaluation_report_check import verify_report_consistency
from carcounter.journey_provenance import ProvenanceError
from scripts.annotate_minute import handle_key
from scripts.verify_annotation_passes import main as passes_main
from tests.report_fixtures import complete_report
from tests.test_review8_regressions import Package


@pytest.fixture
def package(tmp_path):
    return Package(tmp_path)


def _complete(key, note):
    vehicle = empty_vehicle(key)
    vehicle.update(entry_frame=3, end_frame=6, notes=note)
    return vehicle


def _session_pass(package, name, vehicles):
    """Abre la pasada como el anotador, guarda y sale con q (dos veces si hay avisos)."""
    path = package.root / name
    record_annotation_clip(path, package.clip)
    session = AnnotationSession(path, package.frames)
    session.vehicles = vehicles
    session._save("prueba")
    while handle_key(session, ord("q")):
        pass
    close(path, session.pending_closure())
    return path


def _verify(package, first, second):
    return passes_main([str(first), str(second), "--origin-manifest", str(package.manifest)])


# --- Media 1: un borrador forzado no está listo para reconciliar ---

def test_forced_quit_with_pending_is_a_draft(package, capsys):
    good = _session_pass(package, "a.csv", [_complete("H1", "uno")])
    draft = _session_pass(package, "b.csv", [empty_vehicle("H1")])
    record = read_record(draft)
    assert record["estado"] == DRAFT and record["pendientes"][0]["key"] == "H1"
    assert _verify(package, good, draft) == 2
    assert "borrador" in capsys.readouterr().err


def test_reopening_and_fixing_a_draft_makes_it_complete(package):
    good = _session_pass(package, "a.csv", [_complete("H1", "uno")])
    draft = _session_pass(package, "b.csv", [empty_vehicle("H1")])
    fixed = _session_pass(package, "b.csv", [_complete("H1", "dos")])
    assert fixed == draft and read_record(draft)["estado"] == CLOSED
    assert _verify(package, good, draft) == 0


def test_legitimate_indeterminate_closes_complete(package):
    good = _session_pass(package, "a.csv", [_complete("H1", "uno")])
    vehicle = empty_vehicle("H1")
    vehicle.update(indeterminate=True, notes="ocluido por un camión")
    other = _session_pass(package, "b.csv", [vehicle])
    assert read_record(other)["estado"] == CLOSED
    assert _verify(package, good, other) == 0


def test_closed_record_with_rows_the_evaluator_rejects_is_not_verified(package, capsys):
    good = _session_pass(package, "a.csv", [_complete("H1", "uno")])
    bad = package.root / "b.csv"
    record_annotation_clip(bad, package.clip)
    save_annotations(bad, [empty_vehicle("H1")])
    close(bad)
    assert _verify(package, good, bad) == 2
    assert "evaluador" in capsys.readouterr().err


# --- Media 2: IDs ausentes o fraccionarios ---

BASE = {"journeys": [{"journey_number": 1, "track_id": "410"}], "events": []}
ROWS = [{"track_id": "410"}, {"track_id": "0"}, {"track_id": "-70001"}]


def _report(**changes):
    link = {"journey_number": 1, "track_id": 410, "ended_track": 410, "candidate_track": None,
            "decision": "rejected", "applied": False, "alternatives": [], **changes}
    for name, value in changes.items():
        if value is ...:
            link.pop(name)
    return complete_report({"mode": "recovery", "associations": [link]}, BASE,
                           fill_identity=False)


@pytest.mark.parametrize("changes", [
    {"track_id": ..., "ended_track": ...}, {"track_id": ...}, {"ended_track": ...},
    {"track_id": 410.9, "ended_track": 410.9}, {"ended_track": "410.9"},
    {"track_id": True}, {"alternatives": [{"track_id": 0.5}]}])
def test_missing_or_fractional_ids_are_rejected(changes):
    with pytest.raises(ProvenanceError):
        verify_report_consistency(_report(**changes), BASE, ROWS)


@pytest.mark.parametrize("changes", [
    {}, {"track_id": "410", "ended_track": 410.0},
    {"alternatives": [{"track_id": 0}, {"track_id": -70001}]}])
def test_exact_integer_ids_including_zero_and_negative_pass(changes):
    assert verify_report_consistency(_report(**changes), BASE, ROWS) == "base"


# --- Baja: un CSV ausente no borra la huella de su registro ---

def test_missing_csv_keeps_the_sealed_record(package, tmp_path):
    path = _session_pass(package, "a.csv", [_complete("H1", "uno")])
    copy = tmp_path / "copia"
    copy.mkdir()
    shutil.copy(record_path(path), record_path(copy / "a.csv"))
    before = record_path(copy / "a.csv").read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="restaura el CSV"):
        record_annotation_clip(copy / "a.csv", package.clip)
    assert record_path(copy / "a.csv").read_text(encoding="utf-8") == before
    shutil.copy(path, copy / "a.csv")
    assert record_annotation_clip(copy / "a.csv", package.clip)["csv_sha256"] is not None


def test_interrupted_first_save_without_csv_is_still_recovered(package):
    path = package.root / "nueva.csv"
    record_annotation_clip(path, package.clip)
    stage_content(path, "nunca escrito\n")
    record = record_annotation_clip(path, package.clip)
    assert record["guardados_interrumpidos"] == 1 and record["csv_sha256"] is None
    assert json.loads(record_path(path).read_text(encoding="utf-8"))["guardado_pendiente"] is False


def _keys(monkeypatch, keys):
    import scripts.annotate_minute as annotator
    pending = list(keys)
    for name in ("namedWindow", "resizeWindow", "setMouseCallback", "imshow", "destroyAllWindows"):
        monkeypatch.setattr(annotator.cv2, name, lambda *args, **kwargs: None)
    monkeypatch.setattr(annotator.cv2, "waitKey", lambda _delay=0: ord(pending.pop(0)))
    return annotator.main


def test_annotator_double_quit_leaves_a_draft(package, monkeypatch, capsys):
    target = package.root / "pasada.csv"
    annotate = _keys(monkeypatch, "nqq")
    assert annotate(["--video", str(package.clip), "--output", str(target),
                     "--journey-package", str(package.package)]) == 0
    assert read_record(target)["estado"] == DRAFT
    assert "borrador" in capsys.readouterr().err
