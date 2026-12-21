"""Regresiones del octavo review: lo que a5eb4d3 aún aceptaba."""

import argparse
import json
import shutil

import pytest

from carcounter.annotation_seal import CLOSED, close, read_record, record_path, stage_content
from carcounter.annotation_store import empty_vehicle, save_annotations
from carcounter.evaluation_clip import record_annotation_clip
from carcounter.evaluation_report_check import verify_report_consistency
from carcounter.evaluation_variant import evaluate_variant
from carcounter.identity_apply import build_derived_rows, replay_recovered
from carcounter.identity_recovery import analyze_identities
from carcounter.journey_provenance import ProvenanceError
from carcounter.journey_replay import replay_counter, sample_events
from carcounter.journey_runtime import add_journey_arguments, validate_journey_args
from carcounter.output_guard import publish_texts
from scripts.verify_annotation_passes import main as passes_main
from tests.report_fixtures import complete_report
from tests.test_identity_recovery import journey as recovery_journey
from tests.test_identity_recovery import moving_track, profile_config, settings
from tests.test_independent_evaluation import journey, obs_rows, read_reference_rows, ref_row
from tests.test_review7_regressions import make_clip
from tests.test_review8_regressions import Package


# --- Alta 1: la pasada verificada es la que guardó el anotador ---

@pytest.fixture
def package(tmp_path):
    return Package(tmp_path)


def _vehicles(note):
    vehicle = empty_vehicle("H1")
    vehicle.update(entry_frame=3, end_frame=6, notes=note)
    return [vehicle]


def _annotate(package, name, note, *, closed=True):
    path = package.root / name
    record_annotation_clip(path, package.clip)
    save_annotations(path, _vehicles(note))
    if closed:
        close(path)
    return path


def _verify(package, first, second):
    return passes_main([str(first), str(second), "--origin-manifest", str(package.manifest)])


def test_annotator_saves_and_closes_a_verifiable_pass(package, capsys):
    first = _annotate(package, "a.csv", "uno")
    second = _annotate(package, "b.csv", "dos")
    assert read_record(first)["estado"] == CLOSED
    assert _verify(package, first, second) == 0
    assert "aviso" not in capsys.readouterr().err


def test_copying_another_csv_over_a_pass_is_rejected(package, capsys):
    first = _annotate(package, "a.csv", "uno")
    second = _annotate(package, "b.csv", "dos")
    other = package.root / "c.csv"
    other_clip = make_clip(package.root / "otro.avi", package.frames, shade=90)
    record_annotation_clip(other, other_clip)
    save_annotations(other, _vehicles("tres"))
    close(other)
    shutil.copyfile(other, second)
    assert _verify(package, first, second) == 2
    assert "no es el contenido" in capsys.readouterr().err
    with pytest.raises(ValueError, match="no es el contenido"):
        record_annotation_clip(second, package.clip)


@pytest.mark.parametrize("content", ["clave,grupo_eps\n", "\x00\xff texto", "otra,cosa\n1,2\n"])
def test_empty_or_unreadable_passes_are_rejected(package, content):
    first = _annotate(package, "a.csv", "uno")
    second = _annotate(package, "b.csv", "dos")
    second.write_bytes(content.encode("latin-1"))
    assert _verify(package, first, second) == 2


def test_empty_pass_with_matching_seal_is_rejected(package, capsys):
    first = _annotate(package, "a.csv", "uno")
    second = package.root / "b.csv"
    record_annotation_clip(second, package.clip)
    save_annotations(second, [])
    close(second)
    assert _verify(package, first, second) == 2
    assert "no tiene vehículos" in capsys.readouterr().err


def test_open_session_is_not_ready_to_reconcile(package, capsys):
    first = _annotate(package, "a.csv", "uno")
    second = _annotate(package, "b.csv", "dos", closed=False)
    assert _verify(package, first, second) == 2
    assert "abierta" in capsys.readouterr().err


def test_interrupted_save_is_recovered_on_reopen(package):
    path = _annotate(package, "a.csv", "uno")
    before = path.read_bytes()
    stage_content(path, "contenido que nunca llegó a escribirse\n")
    record = record_annotation_clip(path, package.clip)
    assert record["guardados_interrumpidos"] == 1
    assert path.read_bytes() == before
    close(path)


def test_external_change_needs_a_declared_migration(package, capsys):
    first = _annotate(package, "a.csv", "uno")
    second = _annotate(package, "b.csv", "dos")
    with second.open("a", encoding="utf-8") as stream:
        stream.write("H2,ligeros,auto,Oeste,,5,,,,7,,,editado a mano\n")
    with pytest.raises(ValueError, match="migrate-clip-record"):
        record_annotation_clip(second, package.clip)
    record = record_annotation_clip(second, package.clip, migration="revisor: corrección de H2")
    assert record["procedencia"] == "declarada"
    close(second)
    assert _verify(package, first, second) == 0
    assert "corrección de H2" in capsys.readouterr().err


def test_identical_contents_are_not_two_independent_passes(package, capsys):
    first = _annotate(package, "a.csv", "igual")
    second = _annotate(package, "b.csv", "igual")
    assert _verify(package, first, second) == 2
    assert "mismo contenido" in capsys.readouterr().err


def test_legacy_record_without_seal_needs_migration(package):
    path = _annotate(package, "a.csv", "uno")
    record = json.loads(record_path(path).read_text(encoding="utf-8"))
    for name in ("csv_sha256", "csv_sha256_anterior", "estado"):
        record.pop(name, None)
    record_path(path).write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(ValueError, match="sello de contenido"):
        record_annotation_clip(path, package.clip)
    reopened = record_annotation_clip(path, package.clip, migration="pasada previa al sello")
    assert reopened["migracion_contenido"]["vehiculos_previos"] == 1
    close(path)


# --- Alta 2: dos empates independientes no se funden ---

def _two_ties(order, gap):
    reference = read_reference_rows([
        ref_row("A", 100, exit_frame=200, grupo_eps="ligeros",
                puntos_control="140:30:90;150:30:90"),
        ref_row("B", 100, exit_frame=200, grupo_eps="dos_ruedas",
                puntos_control=f"140:{30 + gap}:90;150:{30 + gap}:90")])
    places = [("ligeros", 30, 10), ("ligeros", 30, 11),
              ("dos_ruedas", 30 + gap, 12), ("dos_ruedas", 30 + gap, 13)]
    journeys, rows = [], []
    for number, (group, x, track) in zip(order, places):
        journeys.append(journey(number, 100, exit_frame=200, track_id=track, group=group))
        rows += obs_rows(number, range(95, 210), x=x, y=90, track_id=track)
    return evaluate_variant(reference, journeys, rows)


@pytest.mark.parametrize("gap", [5, 7])
@pytest.mark.parametrize("order", [(1, 2, 3, 4), (4, 3, 2, 1), (2, 4, 1, 3)])
def test_independent_ties_keep_their_group_surplus(order, gap):
    result = _two_ties(order, gap)
    assert result["system_only_by_group"] == {"dos_ruedas": 1, "ligeros": 1}
    assert result["indicators"]["main"]["system_only"] == 1
    assert result["indicators"]["mixed"]["system_only"] == 0


# --- Media 1: cada decisión del reporte habla del ID de la base ---

BASE = {"journeys": [{"journey_number": 1, "track_id": 410}], "events": []}
ROWS = [{"track_id": "410"}, {"track_id": "1048"}, {"track_id": "1055"}]


def _rejected(**changes):
    link = {"journey_number": 1, "track_id": 410, "ended_track": 410, "candidate_track": None,
            "decision": "rejected", "applied": False,
            "alternatives": [{"track_id": 1048}, {"track_id": 1055}], **changes}
    return complete_report({"mode": "recovery", "associations": [link]}, BASE)


def test_rejected_decision_on_the_base_id_is_consistent():
    assert verify_report_consistency(_rejected(), BASE, ROWS) == "base"


@pytest.mark.parametrize("changes", [
    {"track_id": 999999, "ended_track": 999999}, {"ended_track": 1048},
    {"track_id": 1055}, {"alternatives": [{"track_id": 777}]}, {"candidate_track": 777}])
def test_decision_about_another_id_is_rejected(changes):
    with pytest.raises(ProvenanceError, match="declara|no aparecen"):
        verify_report_consistency(_rejected(**changes), BASE, ROWS)


# --- Media 2: el ID 0 es un candidato válido ---

@pytest.mark.parametrize("candidate", [20, 0, -70001])
def test_zero_and_negative_candidates_are_applied_end_to_end(candidate):
    rows = (moving_track(10, range(1, 31), 5, 60, journey=1)
            + moving_track(candidate, range(29, 46), 58, 90))
    config = profile_config()
    report = analyze_identities(rows, {1: recovery_journey(1, 10)}, config, mode="recovery",
                                settings=settings())
    association = report["associations"][0]
    assert association["candidate_track"] == candidate and association["applied"] is True
    derived, identity_map = build_derived_rows(rows, report["associations"])
    assert identity_map == {candidate: 10}
    _counter, recovered = replay_recovered(
        config, derived, report["associations"], frame_size=(120, 60), frame_offset=100)
    assert [event["journey_number"] for event in recovered] == [1]
    assert sample_events(
        replay_counter(config, rows, frame_size=(120, 60), frame_offset=100), {10: 1}) == []


# --- Media 3 y 4: salidas del pipeline ---

def _pipeline_args(tmp_path, *extra):
    parser = argparse.ArgumentParser()
    add_journey_arguments(parser)
    for flag in ("--output-json", "--output-track-events-csv", "--output"):
        parser.add_argument(flag)
    return parser.parse_args(list(extra))


def test_two_pipeline_outputs_cannot_share_a_path(tmp_path):
    target = str(tmp_path / "salida.json")
    args = _pipeline_args(tmp_path, "--output-json", target, "--output-journey-events-json",
                          target, "--overwrite-outputs")
    errors = validate_journey_args(args, {"raw_config": {"zone_roles": {"a": "entry"}}})
    assert any("mismo archivo" in error for error in errors)


def test_track_events_log_is_protected_evidence(tmp_path):
    log = tmp_path / "eventos.csv"
    log.write_text("CENTINELA\n", encoding="utf-8")
    config = {"raw_config": {}, "config_path": None}
    args = _pipeline_args(tmp_path, "--output-track-events-csv", str(log))
    assert any("--output-track-events-csv" in error for error in validate_journey_args(args, config))
    allowed = _pipeline_args(tmp_path, "--output-track-events-csv", str(log), "--overwrite-outputs")
    assert validate_journey_args(allowed, config) == []
    clash = _pipeline_args(tmp_path, "--output-track-events-csv", str(log), "--overwrite-outputs",
                           "--output-json", str(log))
    assert validate_journey_args(clash, config)
    assert log.read_text(encoding="utf-8") == "CENTINELA\n"


# --- Baja: publicar es todo o nada ---

def test_directory_target_publishes_nothing(tmp_path):
    (tmp_path / "evaluacion.md").mkdir()
    with pytest.raises(OSError):
        publish_texts({tmp_path / "evaluacion.md": "md", tmp_path / "evaluacion.json": "{}"})
    assert not (tmp_path / "evaluacion.json").exists()


def test_failed_replacement_restores_previous_outputs(tmp_path, monkeypatch):
    first, second = tmp_path / "a.md", tmp_path / "b.json"
    first.write_text("antes", encoding="utf-8")
    second.write_text("antes", encoding="utf-8")
    calls = []
    original = type(first).replace

    def failing(self, target):
        calls.append(target)
        if len(calls) == 2:
            raise OSError("disco lleno")
        return original(self, target)

    monkeypatch.setattr(type(first), "replace", failing)
    with pytest.raises(OSError):
        publish_texts({first: "nuevo", second: "nuevo"})
    monkeypatch.undo()
    assert first.read_text(encoding="utf-8") == second.read_text(encoding="utf-8") == "antes"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["a.md", "b.json"]
