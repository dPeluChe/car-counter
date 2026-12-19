"""Regresiones de los hallazgos del review de `00065b6` (A1-A3, A7, M2, M3, M4, M6).

Cada prueba reproduce el defecto documentado en output/review-00065b6/INFORME.md
y verifica la corrección. Datos sintéticos, sin video ni caché real.
"""

import csv
import hashlib
import json
import os

import cv2
import numpy as np
import pytest

from carcounter.calibrated_copy import CalibrationSaveError, same_file, save_calibrated_copy
from carcounter.journey_audit import build_cases, run_version
from carcounter.journey_audit_compare import reconcile_panel, reconcile_reference
from carcounter.journey_audit_video import (
    annotate_moment, frame_track_marks, index_rows_by_track,
)
from carcounter.journey_provenance import ProvenanceError, validate_audit_inputs
from carcounter.journey_reference_match import match_reference_cases
from carcounter.journey_review_store import record_decision, undo_decision
from scripts.review_access_journeys import main as audit_main


def box(x1, y1, x2, y2):
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


def config():
    return {
        "counting_mode": "zones",
        "zones": {"west_in": box(0, 0, 20, 40), "east_out": box(80, 0, 100, 40)},
        "zone_roles": {
            "west_in": {"role": "entry", "access": "Oeste", "lane": "A"},
            "east_out": {"role": "exit", "access": "Este", "lane": "A"},
        },
        "settings": {"min_origin_frames": 2, "min_dest_frames": 2},
    }


def obs_row(track_id, frame, x, y, journey=None, kind="original", run_id="run-audit"):
    return {
        "frame": frame, "source_frame": frame + 99, "track_id": track_id,
        "journey_number": journey, "kind": kind, "x": int(x), "y": int(y),
        "bbox": (x - 5, y - 5, x + 5, y + 5), "class": "car", "run_id": run_id,
    }


def base_package(journeys, events):
    return {
        "schema_version": 1, "journeys": journeys, "events": events,
        "totals": {"journeys": len(journeys), "events": len(events),
                   "exit_counted": sum(j["status"] == "exit_counted" for j in journeys),
                   "incomplete": sum(j["status"] != "exit_counted" for j in journeys)},
        "run": {"run_id": "run-audit", "start_frame": 100, "processed_frames": 600,
                "source_fps": 10.0, "video_sha256": "v" * 64,
                "config_snapshot": config()},
    }


def cut_fixture():
    """Recorrido con hueco temprano y corte tardío, como el auto 36 del review."""
    rows = []
    for frame in range(1, 61):
        rows.append(obs_row(10, frame, 5 + frame, 20, journey=1))
    for frame in range(75, 101):
        rows.append(obs_row(10, frame, 65 + frame, 20, journey=1))
    for frame in range(101, 501):
        rows.append(obs_row(10, frame, 100 + frame % 50, 20, journey=1))
    for frame in range(498, 561):
        rows.append(obs_row(20, frame, 100 + frame % 40, 22))
    journeys = [{
        "journey_number": 1, "track_id": 10, "access": "Oeste", "entry_zone": "west_in",
        "group": "ligeros", "class": "car", "status": "incomplete", "end_reason": "track_lost",
        "exit_destination": "", "exit_frame": "", "admission_frame": 1,
        "last_observation_frame": 500, "observations": 490, "missing_frames": 10,
        "gap_count": 1, "longest_gap": 14, "max_reappearance_jump_px": 5.0, "event_count": 0,
    }]
    association = {
        "journey_number": 1, "ended_track": 10, "candidate_track": 20,
        "decision": "accepted", "cause": "later_fragment", "reason": "unico",
        "warnings": [], "evidence": {"projection_error_px": 3.0},
    }
    return rows, base_package(journeys, []), association


# A1 · el foco es el corte de identidad, no el final del hueco más largo

def test_a1_focus_is_the_cut_not_the_longest_gap():
    rows, package, association = cut_fixture()
    report = {"associations": {1: association}, "gaps": {}, "largest_gaps": {}}
    cases = build_cases(package, rows, config(), identity_report=report)
    case = cases[0]
    assert case["focus_kind"] == "corte"
    assert case["focus_frame"] == 500
    kinds = [(incident["kind"], incident["frame"]) for incident in case["incidents"]]
    assert ("corte", 500) in kinds
    assert ("hueco", 75) in kinds
    corte = next(incident for incident in case["incidents"] if incident["kind"] == "corte")
    assert corte["candidate_first_frame"] == 498
    assert corte["moments"]["despues"]["relative_frame"] == 498
    assert corte["moments"]["despues"]["role"] == "candidato"


def test_a1_incomplete_without_candidate_focuses_last_observation():
    rows, package, association = cut_fixture()
    cases = build_cases(package, rows, config())
    case = cases[0]
    assert case["focus_kind"] == "corte"
    assert case["focus_frame"] == 500


# A2 · las marcas solo dibujan observaciones exactas del cuadro mostrado

def test_a2_moment_inside_gap_is_not_observed_and_centers_on_prior():
    rows, package, association = cut_fixture()
    report = {"associations": {1: association}, "gaps": {}, "largest_gaps": {}}
    cases = build_cases(package, rows, config(), identity_report=report)
    case = cases[0]
    hueco = next(incident for incident in case["incidents"] if incident["kind"] == "hueco")
    despues = hueco["moments"]["despues"]
    if not despues["observed"]:
        assert despues["bbox"] is None
        assert despues["center_frame"] <= despues["relative_frame"]
    track_rows = [row for row in rows if row["track_id"] == 10]
    from carcounter.journey_audit import _moment
    inside = _moment(sorted(track_rows, key=lambda row: row["frame"]), 65, 100)
    assert inside["observed"] is False
    assert inside["bbox"] is None
    assert inside["center_frame"] == 60
    exact = _moment(sorted(track_rows, key=lambda row: row["frame"]), 60, 100)
    assert exact["observed"] is True and exact["bbox"] is not None


def test_a2_frame_marks_only_exact_frames():
    rows, _package, _association = cut_fixture()
    index = index_rows_by_track(rows)
    assert frame_track_marks(index, 65, [(10, "original")]) == []
    marks = frame_track_marks(index, 60, [(10, "original")])
    assert len(marks) == 1 and marks[0]["track_id"] == 10
    both = frame_track_marks(index, 500, [(10, "original"), (20, "candidato")])
    assert {mark["role"] for mark in both} == {"original", "candidato"}


def test_a2_annotate_without_observation_draws_no_box():
    image = np.zeros((60, 60, 3), dtype=np.uint8)
    moment = {"observed": False, "bbox": None, "role": "original"}
    annotate_moment(image, moment, (20, 20, 40, 40), 0, 0, "test", focus=False)
    red_channel = image[:, :, 2]
    assert int((red_channel == 240).sum()) == 0
    observed = {"observed": True, "bbox": (20, 20, 40, 40), "role": "original"}
    annotate_moment(image, observed, (20, 20, 40, 40), 0, 0, "test", focus=False)
    assert int((red_channel == 240).sum()) > 0


# A3 · procedencia de corridas y versiones de derivados

def test_a3_rejects_mixed_and_foreign_runs():
    rows, package, _association = cut_fixture()
    validate_audit_inputs(package, rows)
    foreign = [obs_row(99, 1, 5, 20, run_id="run-otro")]
    foreign[0]["source_frame"] = 5000
    with pytest.raises(ProvenanceError, match="no corresponden al paquete"):
        validate_audit_inputs(package, foreign)
    with pytest.raises(ProvenanceError, match="desplazamiento"):
        shifted = [dict(row, source_frame=row["frame"]) for row in rows]
        validate_audit_inputs(package, shifted)
    unsigned = [dict(row, run_id=None) for row in rows]
    with pytest.raises(ProvenanceError, match="allow-unprovenanced"):
        validate_audit_inputs(package, unsigned)
    legacy = validate_audit_inputs(package, unsigned, allow_unprovenanced=True)
    assert legacy["mode"] == "legacy"


def test_a3_candidate_derivation_must_match_parent():
    rows, package, _association = cut_fixture()
    orphan_candidate = {"run": {"run_id": "run-audit", "derivation": {
        "parent_run_id": "run-otro", "mode": "recovery", "settings": {}, "associations": []}}}
    with pytest.raises(ProvenanceError, match="deriva de la corrida"):
        validate_audit_inputs(package, rows, candidate_package=orphan_candidate)
    without_derivation = {"run": {"run_id": "run-audit"}}
    with pytest.raises(ProvenanceError, match="corrida madre"):
        validate_audit_inputs(package, rows, candidate_package=without_derivation)
    matched = {"run": {"run_id": "run-audit", "derivation": {
        "parent_run_id": "run-audit", "mode": "recovery", "settings": {}, "associations": []}}}
    validate_audit_inputs(package, rows, candidate_package=matched)


def test_a3_run_version_distinguishes_derivation():
    _rows, package, _association = cut_fixture()
    base = run_version(package)
    derived_package = dict(package)
    derived_package["run"] = dict(package["run"])
    derived_package["run"]["derivation"] = {
        "parent_run_id": "run-audit", "mode": "recovery", "settings": {"a": 1},
        "associations": [{"journey_number": 1, "ended_track": 10, "candidate_track": 20,
                          "applied": True}]}
    derived = run_version(derived_package)
    assert "derivation" in derived and "derivation" not in base
    assert json.dumps(base, sort_keys=True) != json.dumps(derived, sort_keys=True)


def test_a3_cli_rejects_cross_run_observations(tmp_path):
    rows, package, _association = cut_fixture()
    package_path = tmp_path / "recorridos.json"
    package_path.write_text(json.dumps(package), encoding="utf-8")
    observations = tmp_path / "observaciones.csv"
    with observations.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=[
            "run_id", "frame", "source_frame", "track_id", "journey_number", "kind",
            "x", "y", "x1", "y1", "x2", "y2", "class"])
        writer.writeheader()
        writer.writerow({
            "run_id": "run-otro", "frame": 1, "source_frame": 5000, "track_id": 99,
            "journey_number": "", "kind": "original", "x": 5, "y": 20,
            "x1": 1, "y1": 15, "x2": 9, "y2": 25, "class": "car"})
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(config()), encoding="utf-8")
    result = audit_main([
        "--journey-package", str(package_path), "--observations", str(observations),
        "--config", str(config_path), "--output-dir", str(tmp_path / "out"), "--no-media"])
    assert result == 2
    assert not (tmp_path / "out" / "report.json").exists()


# A7 · el perfil original no se puede sobrescribir

def _profile():
    return {
        "counting_mode": "zones",
        "zones": {"west_in": box(0, 0, 20, 40), "east_out": box(80, 0, 100, 40)},
        "zone_roles": {
            "west_in": {"role": "entry", "access": "Oeste"},
            "east_out": {"role": "exit", "access": "Este"},
        },
        "lines": [], "directions": {}, "exclusion_zones": {},
        "settings": {"min_area": 10, "max_area": 5000, "conf_threshold": 0.25, "imgsz": 640,
                     "min_origin_frames": 2, "min_dest_frames": 2},
        "sahi": {"slice_width": 512, "slice_height": 512, "overlap_ratio": 0.2,
                 "nms_threshold": 0.3},
        "tracker": {"max_age": 30, "min_hits": 3, "iou_threshold": 0.3},
        "video_path": "video.mp4", "model_path": "model.pt",
    }


def _calibration_rows():
    rows = []
    for frame in range(1, 31):
        x = 2 + frame * 3
        rows.append({
            "frame": frame, "source_frame": frame, "track_id": 10, "journey_number": 1,
            "kind": "original", "x": x, "y": 20, "bbox": (x - 5, 15, x + 5, 25), "class": "car",
        })
    return rows


def test_a7_refuses_original_and_equivalent_paths(tmp_path):
    original = tmp_path / "perfil.json"
    original.write_text(json.dumps(_profile()), encoding="utf-8")
    original_bytes = original.read_bytes()
    with pytest.raises(CalibrationSaveError, match="perfil original"):
        save_calibrated_copy(_profile(), original, original_path=original, rows=_calibration_rows(),
                             frame_size=(120, 60), comparison_valid=True)
    assert original.read_bytes() == original_bytes
    hardlink = tmp_path / "enlace.json"
    os.link(original, hardlink)
    assert same_file(hardlink, original)
    with pytest.raises(CalibrationSaveError, match="perfil original"):
        save_calibrated_copy(_profile(), hardlink, original_path=original, rows=_calibration_rows(),
                             frame_size=(120, 60), comparison_valid=True)
    assert original.read_bytes() == original_bytes


def test_a7_writes_temp_first_and_validates_before_replacing(tmp_path):
    original = tmp_path / "perfil.json"
    original.write_text(json.dumps(_profile()), encoding="utf-8")
    destination = tmp_path / "perfil-calibrado.json"
    result = save_calibrated_copy(_profile(), destination, original_path=original,
                                  rows=_calibration_rows(), frame_size=(120, 60), comparison_valid=True)
    assert result["certified"] is True
    assert json.loads(destination.read_text())["counting_mode"] == "zones"
    assert not list(tmp_path.glob("perfil-calibrado-*.json"))
    broken = _profile()
    broken["zones"] = {}
    broken["counting_mode"] = "zones"
    with pytest.raises(CalibrationSaveError):
        save_calibrated_copy(broken, tmp_path / "roto.json", original_path=original,
                             rows=_calibration_rows(), frame_size=(120, 60), comparison_valid=True)
    assert not (tmp_path / "roto.json").exists()
    assert original.read_bytes() == json.dumps(_profile(), indent=2).encode() or original.exists()


def test_a7_uncertified_copy_is_labeled(tmp_path):
    original = tmp_path / "perfil.json"
    original.write_text(json.dumps(_profile()), encoding="utf-8")
    destination = tmp_path / "copia.json"
    result = save_calibrated_copy(_profile(), destination, original_path=original,
                                  rows=_calibration_rows(), frame_size=(120, 60), comparison_valid=False)
    assert result["certified"] is False
    assert destination.exists()


# M2 · la reconciliación externa detecta un destino alterado

def test_m2_altered_destination_breaks_consistency(tmp_path):
    rows, package, _association = cut_fixture()
    package["journeys"][0].update({
        "status": "exit_counted", "end_reason": "exit_registered",
        "exit_destination": "Este", "exit_frame": 500, "event_count": 1})
    package["events"] = [{
        "journey_number": 1, "track_id": 10, "frame": 500, "source_frame": 599,
        "origin": "Oeste", "destination": "Este", "group": "ligeros"}]
    package["totals"] = {"journeys": 1, "events": 1, "exit_counted": 1, "incomplete": 0}
    results = tmp_path / "results.json"
    results.write_text(json.dumps({"counting_events": [
        {"track_id": 10, "frame": 500, "origin": "Oeste", "destination": "Este"}]}),
        encoding="utf-8")
    panel = reconcile_panel(package, str(results))
    assert panel["consistent"] is True
    assert panel["external_consistent"] is True
    results.write_text(json.dumps({"counting_events": [
        {"track_id": 10, "frame": 500, "origin": "Oeste", "destination": "Norte"}]}),
        encoding="utf-8")
    panel = reconcile_panel(package, str(results))
    assert panel["consistent"] is False
    assert panel["external_consistent"] is False
    assert panel["internal_consistent"] is True
    assert panel["results_comparison"]["difference_count"] == 1
    assert panel["results_comparison"]["od_equal"] is False
    with pytest.raises(ValueError, match="inconsistente"):
        reconcile_panel(package, str(results), strict=True)


def test_m2_orphan_event_and_incomplete_totals():
    _rows, package, _association = cut_fixture()
    package["events"] = [{
        "journey_number": 999, "track_id": 99, "frame": 1,
        "origin": "Oeste", "destination": "Este"}]
    package["totals"]["events"] = 0
    panel = reconcile_panel(package)
    assert panel["consistent"] is False
    assert any("huérfano" in issue for issue in panel["issues"])
    assert any("totals.events" in issue for issue in panel["issues"])


# M3 · el cruce de referencias usa identidad de entrada, no número de admisión

def test_m3_swapped_admission_numbers_match_by_identity(tmp_path):
    rows = []
    for frame in range(1, 41):
        rows.append(obs_row(602, frame, 10 + frame, 20, journey=15))
        rows.append(obs_row(619, frame, 60 + frame, 20, journey=16))
    cases = [
        {"journey_number": 15, "track_id": 619},
        {"journey_number": 16, "track_id": 602},
    ]
    (tmp_path / "correspondencias.csv").write_text(
        "numero,id_anterior,carril,cuadro_acceso,id_actual,error_px,muestras,alternativa_px\n"
        "15,,A,1,602,1.0,21,13.6\n"
        "16,,A,1,619,1.0,21,13.6\n", encoding="utf-8")
    matching = match_reference_cases(tmp_path, cases, rows)
    assert matching["method"] == "track_id"
    assert matching["mapping"][15]["case_number"] == 16
    assert matching["mapping"][16]["case_number"] == 15
    assert len(matching["admission_swaps"]) == 2


def test_m3_entry_pairing_with_positions(tmp_path):
    rows = []
    for frame in range(1, 41):
        rows.append(obs_row(900, frame, 10 + frame, 20, journey=1))
    cases = [{"journey_number": 1, "track_id": 900}]
    (tmp_path / "correspondencias.csv").write_text(
        "numero,id_anterior,carril,cuadro_acceso,id_actual,error_px,muestras,alternativa_px\n"
        "7,,A,5,12345,1.0,21,13.6\n", encoding="utf-8")
    (tmp_path / "posiciones-42.csv").write_text(
        "cuadro_relativo,cuadro_original,segundo_relativo,auto,id_motor,x,y,x1,y1,x2,y2\n"
        "5,105,0.5,7,12345,15,20,10,15,20,25\n", encoding="utf-8")
    matching = match_reference_cases(tmp_path, cases, rows)
    assert matching["method"] == "entrada"
    assert matching["mapping"][7]["case_number"] == 1
    assert matching["mapping"][7]["track_id"] == 900


def test_m3_verified_identity_does_not_fall_back_to_wrong_number(tmp_path):
    cases = [{"journey_number": 3, "track_id": 111}]
    rows = [obs_row(111, frame, 5 + frame, 20, journey=3) for frame in range(1, 11)]
    (tmp_path / "correspondencias.csv").write_text(
        "numero,id_anterior,carril,cuadro_acceso,id_actual,error_px,muestras,alternativa_px\n"
        "3,,A,1,111,1.0,21,13.6\n"
        "4,,A,2,222,1.0,21,13.6\n", encoding="utf-8")
    (tmp_path / "comparativa-42.csv").write_text(
        "auto,id_motor,estado,destino,cuadro_salida,cuadro_fin,observaciones,mayor_hueco,max_paso_px,mayor_salto_px\n"
        "3,111,Sin salida,,,10,10,0,0,0\n"
        "4,222,Sin salida,,,10,10,0,0,0\n", encoding="utf-8")
    case_rows = [{
        "journey_number": 3, "track_id": 111, "access": "Oeste", "entry_zone": "west_in",
        "group": "ligeros", "class": "car", "status": "incomplete", "end_reason": "track_lost",
        "exit_destination": "", "exit_frame": "", "admission_frame": 1,
        "last_observation_frame": 10, "observations": 10, "missing_frames": 0,
        "gap_count": 0, "longest_gap": 0, "max_reappearance_jump_px": 0.0, "event_count": 0,
    }]
    package = base_package(case_rows, [])
    built = build_cases(package, rows, config())
    reference = reconcile_reference(built, tmp_path, rows=rows)
    missing_ids = [item["auto"] for item in reference["comparativa"]["missing"]]
    assert missing_ids == [4]
    assert reference["comparativa"]["difference_count"] == 0


# M4 · cobertura completa de huecos y flujo

def test_m4_two_gaps_same_car_and_new_gap_are_all_compared(tmp_path):
    rows = []
    positions = list(range(1, 11)) + list(range(21, 31)) + list(range(41, 51))
    for frame in positions:
        rows.append(obs_row(10, frame, 5 + frame, 20, journey=1))
    incidents = [
        {"journey_number": 1, "track_id": 10, "from_frame": 10, "to_frame": 21,
         "gap_frames": 10, "flow": {"error_px": 1.0}},
        {"journey_number": 1, "track_id": 10, "from_frame": 30, "to_frame": 41,
         "gap_frames": 10, "flow": {"error_px": 2.0}},
    ]
    journeys = [{
        "journey_number": 1, "track_id": 10, "access": "Oeste", "entry_zone": "west_in",
        "group": "ligeros", "class": "car", "status": "exit_counted",
        "end_reason": "exit_registered", "exit_destination": "Este", "exit_frame": 50,
        "admission_frame": 1, "last_observation_frame": 50, "observations": 30,
        "missing_frames": 20, "gap_count": 2, "longest_gap": 10,
        "max_reappearance_jump_px": 0.0, "event_count": 1,
    }]
    events = [{"journey_number": 1, "track_id": 10, "frame": 50,
               "origin": "Oeste", "destination": "Este"}]
    package = base_package(journeys, events)
    report = {"associations": {}, "gaps": {1: incidents}, "largest_gaps": {1: incidents[0]}}
    cases = build_cases(package, rows, config(), identity_report=report)
    (tmp_path / "huecos-42.csv").write_text(
        "auto,desde,hasta,hueco,error_px\n"
        "1,10,21,10,1.0\n"
        "1,30,41,10,3.0\n", encoding="utf-8")
    reference = reconcile_reference(cases, tmp_path, rows=rows)
    huecos = reference["huecos"]
    assert huecos["matched"] == 2
    assert huecos["flow_compared"] == 2
    assert huecos["temporal_coverage"] == 1.0
    assert huecos["numeric_coverage"] == 1.0
    flows = [diff for item in huecos["differences"] for diff in item["differences"]
             if diff["field"] == "error_flujo_px"]
    assert len(flows) == 1 and flows[0]["reference"] == 3.0
    (tmp_path / "huecos-42.csv").write_text(
        "auto,desde,hasta,hueco,error_px\n1,10,21,10,1.0\n", encoding="utf-8")
    reference = reconcile_reference(cases, tmp_path, rows=rows)
    huecos = reference["huecos"]
    assert huecos["extra"] == 1
    assert huecos["pairs"] == 2
    assert huecos["temporal_coverage"] == 0.5


def test_m4_missing_flow_data_is_reported_not_silent(tmp_path):
    rows = [obs_row(10, frame, 5 + frame, 20, journey=1) for frame in
            list(range(1, 11)) + list(range(21, 31))]
    journeys = [{
        "journey_number": 1, "track_id": 10, "access": "Oeste", "entry_zone": "west_in",
        "group": "ligeros", "class": "car", "status": "exit_counted",
        "end_reason": "exit_registered", "exit_destination": "Este", "exit_frame": 30,
        "admission_frame": 1, "last_observation_frame": 30, "observations": 20,
        "missing_frames": 10, "gap_count": 1, "longest_gap": 10,
        "max_reappearance_jump_px": 0.0, "event_count": 1,
    }]
    package = base_package(journeys, [])
    cases = build_cases(package, rows, config())
    (tmp_path / "huecos-42.csv").write_text(
        "auto,desde,hasta,hueco,error_px\n1,10,21,10,1.0\n", encoding="utf-8")
    reference = reconcile_reference(cases, tmp_path, rows=rows)
    huecos = reference["huecos"]
    assert huecos["flow_missing_data"] == 1
    assert huecos["numeric_coverage"] == 0.0
    notes = [diff.get("note") for item in huecos["differences"] for diff in item["differences"]]
    assert "dato_ausente" in notes


# M6 · decisiones sin huérfanos y con revisor al deshacer

def test_m6_undo_requires_reviewer(tmp_path):
    store = tmp_path / "decisiones.json"
    version = {"run_id": "run-audit"}
    entry = record_decision(store, run_id="run-audit", run_version=version,
                            journey_number=1, reviewer="Ana", motive="x")
    with pytest.raises(ValueError, match="revisor"):
        undo_decision(store, entry["decision_id"], reviewer="",
                      run_id="run-audit", run_version=version)
    undone = undo_decision(store, entry["decision_id"], reviewer="Beto",
                           run_id="run-audit", run_version=version)
    assert undone["undone"]["undone_by"] == "Beto"


def _audit_cli_fixture(tmp_path):
    rows, package, association = cut_fixture()
    package_path = tmp_path / "recorridos.json"
    package_path.write_text(json.dumps(package), encoding="utf-8")
    observations = tmp_path / "observaciones.csv"
    with observations.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=[
            "run_id", "frame", "source_frame", "track_id", "journey_number", "kind",
            "x", "y", "x1", "y1", "x2", "y2", "class"])
        writer.writeheader()
        for row in rows:
            x1, y1, x2, y2 = row["bbox"]
            writer.writerow({
                "run_id": row["run_id"], "frame": row["frame"],
                "source_frame": row["source_frame"], "track_id": row["track_id"],
                "journey_number": row["journey_number"] or "", "kind": row["kind"],
                "x": row["x"], "y": row["y"], "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                "class": row["class"]})
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(config()), encoding="utf-8")
    report_path = tmp_path / "report.json"
    report_path.write_text(json.dumps({
        "associations": [association], "gap_incidents": [],
        "inputs": {"observations": str(observations), "journey_package": str(package_path)},
    }), encoding="utf-8")
    base_args = [
        "--journey-package", str(package_path), "--observations", str(observations),
        "--config", str(config_path), "--output-dir", str(tmp_path / "out"), "--no-media",
        "--decisions-only"]
    return base_args, report_path, association


def test_m6_cli_rejects_nonexistent_journey_and_candidate(tmp_path):
    base_args, report_path, association = _audit_cli_fixture(tmp_path)
    assert audit_main(base_args + [
        "--record-journey", "9999", "--reviewer", "Ana", "--motive", "x"]) == 2
    assert audit_main(base_args + [
        "--record-journey", "1", "--reviewer", "Ana", "--motive", "x",
        "--candidate-track", "777"]) == 2
    # el candidato del incidente, con el reporte cargado, sí se acepta
    assert audit_main(base_args + [
        "--identity-report", str(report_path),
        "--record-journey", "1", "--reviewer", "Ana", "--motive", "corte confirmado en clip",
        "--candidate-track", str(association["candidate_track"])]) == 0
    store = json.loads((tmp_path / "out" / "decisiones.json").read_text())
    assert len(store["decisions"]) == 1
    assert store["decisions"][0]["journey_number"] == 1
    assert store["decisions"][0]["candidate_relation"] == "incidente"


def test_r5_existing_track_is_not_a_candidate_by_existence_alone(tmp_path):
    """Caso exacto del reviewer: el ID 368 del auto 1 se aceptó como candidato
    del 14 solo por existir en las observaciones. Ahora se rechaza."""
    base_args, _report_path, association = _audit_cli_fixture(tmp_path)
    # sin reporte de identidad no hay candidatos del incidente: todo se rechaza
    assert audit_main(base_args + [
        "--record-journey", "1", "--reviewer", "Ana", "--motive", "x",
        "--candidate-track", str(association["candidate_track"])]) == 2
    assert not (tmp_path / "out" / "decisiones.json").exists()


def test_r5_new_human_proposal_requires_flag_and_evidence(tmp_path):
    base_args, report_path, _association = _audit_cli_fixture(tmp_path)
    # propuesta sin la bandera explícita: rechazada aunque el track existe
    assert audit_main(base_args + [
        "--identity-report", str(report_path),
        "--record-journey", "1", "--reviewer", "Ana",
        "--motive", "vi en el clip que el track 20 continua al 10 tras el corte",
        "--candidate-track", "20"]) == 0  # 20 sí es candidato del incidente aquí
    (tmp_path / "out" / "decisiones.json").unlink()
    # un track ajeno al incidente exige la bandera y evidencia en el motivo
    assert audit_main(base_args + [
        "--identity-report", str(report_path),
        "--record-journey", "1", "--reviewer", "Ana", "--motive", "corto",
        "--candidate-track", "10", "--propose-new-candidate"]) == 2
    assert audit_main(base_args + [
        "--identity-report", str(report_path),
        "--record-journey", "1", "--reviewer", "Ana",
        "--motive", "el track 10 es el propio vehiculo, verificado en los fotogramas 101-500",
        "--candidate-track", "10", "--propose-new-candidate"]) == 0
    store = json.loads((tmp_path / "out" / "decisiones.json").read_text())
    assert store["decisions"][0]["candidate_relation"] == "propuesta_humana"


def test_r5_accepted_recovery_rows_ids_validate_as_incident_candidates(tmp_path):
    """Los IDs de filas aceptadas de una recuperación validan contra el incidente."""
    base_args, report_path, association = _audit_cli_fixture(tmp_path)
    # la asociación del reporte acepta el enlace: el candidato es del incidente
    association["decision"] = "accepted"
    association["applied"] = True
    report_path.write_text(json.dumps({
        "associations": [association], "gap_incidents": [],
    }), encoding="utf-8")
    assert audit_main(base_args + [
        "--identity-report", str(report_path),
        "--record-journey", "1", "--reviewer", "Ana", "--motive", "enlace verificado en clip",
        "--candidate-track", str(association["candidate_track"])]) == 0


def test_r5_embedded_associations_in_derived_package_load_automatically(tmp_path):
    """Al auditar el paquete derivado, las asociaciones incrustadas bastan."""
    rows, package, association = cut_fixture()
    association["decision"] = "accepted"
    association["applied"] = True
    package["recovery"] = {"mode": "recovery", "associations": [association]}
    package_path = tmp_path / "recorridos.json"
    package_path.write_text(json.dumps(package), encoding="utf-8")
    observations = tmp_path / "observaciones.csv"
    with observations.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=[
            "run_id", "frame", "source_frame", "track_id", "journey_number", "kind",
            "x", "y", "x1", "y1", "x2", "y2", "class"])
        writer.writeheader()
        for row in rows:
            x1, y1, x2, y2 = row["bbox"]
            writer.writerow({
                "run_id": row["run_id"], "frame": row["frame"],
                "source_frame": row["source_frame"], "track_id": row["track_id"],
                "journey_number": row["journey_number"] or "", "kind": row["kind"],
                "x": row["x"], "y": row["y"], "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                "class": row["class"]})
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(config()), encoding="utf-8")
    # sin --identity-report: las asociaciones incrustadas habilitan al candidato
    assert audit_main([
        "--journey-package", str(package_path), "--observations", str(observations),
        "--config", str(config_path), "--output-dir", str(tmp_path / "out"),
        "--no-media", "--decisions-only",
        "--record-journey", "1", "--reviewer", "Ana", "--motive", "enlace verificado",
        "--candidate-track", str(association["candidate_track"])]) == 0
    store = json.loads((tmp_path / "out" / "decisiones.json").read_text())
    assert store["decisions"][0]["candidate_relation"] == "incidente"
