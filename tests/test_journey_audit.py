import csv
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from carcounter.journey_audit import build_cases, filter_cases, run_version
from carcounter.journey_audit_compare import (
    candidate_differences, reconcile_panel, reconcile_reference,
)
from carcounter.journey_review_store import (
    apply_decisions, current_decisions, load_store, record_decision, undo_decision,
)
from scripts.review_access_journeys import main as audit_main
from scripts.review_incomplete_tracks import main as legacy_main


def box(x1, y1, x2, y2):
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


def config():
    return {
        "counting_mode": "zones",
        "zones": {"west_in": box(0, 0, 20, 40), "east_out": box(80, 0, 100, 40),
                  "north_out": box(40, 40, 60, 60)},
        "zone_roles": {
            "west_in": {"role": "entry", "access": "Oeste", "lane": "A"},
            "east_out": {"role": "exit", "access": "Este", "lane": "A"},
            "north_out": {"role": "exit", "access": "Norte", "lane": "B"},
        },
        "settings": {"min_origin_frames": 2, "min_dest_frames": 2},
    }


def obs_row(track_id, frame, x, y, journey=None, cls="car", kind="original"):
    return {
        "frame": frame, "source_frame": frame, "track_id": track_id,
        "journey_number": journey, "kind": kind, "x": int(x), "y": int(y),
        "bbox": (x - 5, y - 5, x + 5, y + 5), "class": cls, "run_id": "run-audit",
    }


def fixture_data():
    rows = []
    for frame in range(1, 29):
        rows.append(obs_row(10, frame, 5 + (frame - 1) * 3, 20, journey=1))
    for frame in range(1, 36):
        if 16 <= frame <= 20:
            continue
        rows.append(obs_row(20, frame, 5 + (frame - 1) * 2, 20, journey=2))
    for frame in range(1, 26):
        rows.append(obs_row(30, frame, 5 + (frame - 1) * 2.2, 20, journey=3))
    for frame in range(24, 41):
        rows.append(obs_row(40, frame, 58 + (frame - 24) * 2, 20))
    journeys = [
        {"journey_number": 1, "track_id": 10, "access": "Oeste", "entry_zone": "west_in",
         "group": "ligeros", "class": "car", "status": "exit_counted", "end_reason": "exit_registered",
         "exit_destination": "Este", "exit_frame": 28, "admission_frame": 1,
         "last_observation_frame": 28, "observations": 28, "missing_frames": 0, "gap_count": 0,
         "longest_gap": 0, "max_reappearance_jump_px": 0.0, "event_count": 1},
        {"journey_number": 2, "track_id": 20, "access": "Oeste", "entry_zone": "west_in",
         "group": "ligeros", "class": "car", "status": "exit_counted", "end_reason": "exit_registered",
         "exit_destination": "Norte", "exit_frame": 35, "admission_frame": 1,
         "last_observation_frame": 35, "observations": 30, "missing_frames": 5, "gap_count": 1,
         "longest_gap": 5, "max_reappearance_jump_px": 20.0, "event_count": 1},
        {"journey_number": 3, "track_id": 30, "access": "Oeste", "entry_zone": "west_in",
         "group": "ligeros", "class": "car", "status": "incomplete", "end_reason": "track_lost",
         "exit_destination": "", "exit_frame": "", "admission_frame": 1,
         "last_observation_frame": 25, "observations": 25, "missing_frames": 0, "gap_count": 0,
         "longest_gap": 0, "max_reappearance_jump_px": 0.0, "event_count": 0},
    ]
    package = {
        "schema_version": 1,
        "journeys": journeys,
        "events": [
            {"journey_number": 1, "track_id": 10, "frame": 28, "source_frame": 28,
             "origin": "Oeste", "destination": "Este", "group": "ligeros"},
            {"journey_number": 2, "track_id": 20, "frame": 35, "source_frame": 35,
             "origin": "Oeste", "destination": "Norte", "group": "ligeros"},
        ],
        "totals": {"journeys": 3, "events": 2, "exit_counted": 2, "incomplete": 1},
        "run": {"run_id": "run-audit", "start_frame": 1, "processed_frames": 50,
                "source_fps": 10.0, "video_sha256": "a" * 64,
                "config_snapshot": config()},
    }
    identity = {
        "schema_version": 1, "mode": "diagnostic",
        "inputs": {"observations": "observaciones.csv", "journey_package": "recorridos.json"},
        "associations": [{
            "journey_number": 3, "ended_track": 30, "candidate_track": 40,
            "decision": "accepted", "cause": "simultaneous_ids", "reason": "unico_candidato_compatible",
            "warnings": ["desacuerdo_flujo"],
            "evidence": {"projection_error_px": 2.5, "direction_degrees": 5.0, "size_ratio": 1.1,
                         "flow": {"error_px": 18.6, "texture_points": 10},
                         "appearance": {"score": 0.95}},
            "alternatives": [{"track_id": 41, "reasons": ["distancia_proyectada"], "warnings": []}],
        }],
        "gap_incidents": [{
            "journey_number": 2, "track_id": 20, "from_frame": 15, "to_frame": 21,
            "gap_frames": 5, "cause": "same_id_gap", "warning": True,
            "projection_error_px": 1.0, "size_ratio": 1.0, "warnings": ["desacuerdo_flujo"],
            "reasons": [], "flow": {"error_px": 1.5, "texture_points": 10},
        }],
    }
    candidate = {
        "run": {"run_id": "run-audit", "derivation": {
            "parent_run_id": "run-audit", "mode": "recovery", "settings": {},
            "associations": [{"journey_number": 3, "ended_track": 30,
                              "candidate_track": 40, "applied": True}]}},
        "journeys": [dict(journeys[0]), dict(journeys[1]),
                     dict(journeys[2], status="exit_counted", end_reason="exit_registered",
                          exit_destination="Este", exit_frame=39, last_observation_frame=39,
                          event_count=1, recovered_track_ids=[40])],
        "events": [{"journey_number": 1}, {"journey_number": 2}, {"journey_number": 3}],
    }
    return rows, package, identity, candidate


def write_fixture(tmp_path, *, with_video=True):
    rows, package, identity, candidate = fixture_data()
    video_path = None
    if with_video:
        video_path = tmp_path / "video.avi"
        writer = cv2.VideoWriter(str(video_path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (120, 80))
        for index in range(55):
            image = np.zeros((80, 120, 3), dtype=np.uint8)
            image[:, :] = (index * 3 % 255, 80, 120)
            cv2.circle(image, (20 + index, 40), 8, (255, 255, 255), -1)
            writer.write(image)
        writer.release()
        package["run"]["video_sha256"] = hashlib.sha256(video_path.read_bytes()).hexdigest()
    observations = tmp_path / "observaciones.csv"
    fields = ["run_id", "frame", "source_frame", "track_id", "journey_number", "kind",
              "x", "y", "x1", "y1", "x2", "y2", "class"]
    with observations.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            x1, y1, x2, y2 = row["bbox"]
            writer.writerow({**{k: row[k] for k in ("run_id", "frame", "source_frame", "track_id", "kind", "x", "y", "class")},
                             "journey_number": row["journey_number"] or "",
                             "x1": int(x1), "y1": int(y1), "x2": int(x2), "y2": int(y2)})
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(config()), encoding="utf-8")
    package_path = tmp_path / "recorridos.json"
    package_path.write_text(json.dumps(package), encoding="utf-8")
    identity["inputs"] = {
        "observations": str(observations), "journey_package": str(package_path)}
    identity_path = tmp_path / "identidad.json"
    identity_path.write_text(json.dumps(identity), encoding="utf-8")
    candidate_path = tmp_path / "recorridos-recuperados.json"
    candidate_path.write_text(json.dumps(candidate), encoding="utf-8")
    return {
        "rows": rows, "package": package, "identity": identity, "candidate": candidate,
        "observations": observations, "config": config_path, "package_path": package_path,
        "identity_path": identity_path, "candidate_path": candidate_path, "video": video_path,
    }


def test_cases_include_all_risks_and_filters_work():
    rows, package, identity, candidate = fixture_data()
    report = {"associations": {3: identity["associations"][0]},
              "gaps": {2: identity["gap_incidents"]},
              "largest_gaps": {2: identity["gap_incidents"][0]}}
    cases = build_cases(package, rows, config(), identity_report=report,
                        candidate_package={3: candidate["journeys"][2]})
    assert [case["journey_number"] for case in cases] == [3, 2, 1]
    assert cases[0]["risk_score"] > cases[1]["risk_score"] > cases[2]["risk_score"]
    assert cases[2]["risk_reasons"] == ["sin_alertas"]
    assert cases[0]["candidate"]["track_id"] == 40
    assert cases[1]["longest_gap"] == {"from_frame": 15, "to_frame": 21, "frames": 5}
    assert cases[0]["moments"]["durante"]["source_frame"] == 25
    assert filter_cases(cases, access="Oeste", lane="A") == cases
    assert [case["journey_number"] for case in filter_cases(cases, destination="Norte")] == [2]
    assert [case["journey_number"] for case in filter_cases(cases, cause="sin_alertas")] == [1]
    assert [case["journey_number"] for case in filter_cases(cases, numbers=[3], track_ids=[30])] == [3]
    assert filter_cases(cases, destination="Sur") == []


def test_decisions_are_separate_reviewed_only_explicit_and_undo_restores_previous(tmp_path):
    store_path = tmp_path / "decisiones.json"
    version = {"run_id": "run-audit", "video_sha256": "a" * 64}
    first = record_decision(
        store_path, run_id="run-audit", run_version=version, journey_number=3,
        reviewer="Ana", motive="continuación compatible", decision="needs_review")
    assert first["reviewed"] is False and first["active"] is True
    second = record_decision(
        store_path, run_id="run-audit", run_version=version, journey_number=3,
        reviewer="Ana", motive="revisado en video", decision="confirmed", reviewed=True)
    assert second["reviewed"] is True and second["supersedes"] == first["decision_id"]
    assert current_decisions(load_store(store_path, run_id="run-audit", run_version=version))[3]["decision"] == "confirmed"
    undone = undo_decision(store_path, second["decision_id"], reviewer="Ana",
                           run_id="run-audit", run_version=version)
    assert undone["restored"]["decision_id"] == first["decision_id"]
    reopened = load_store(store_path, run_id="run-audit", run_version=version)
    assert current_decisions(reopened)[3]["decision"] == "needs_review"
    assert len(reopened["history"]) == 3
    with pytest.raises(ValueError, match="corrida"):
        load_store(store_path, run_id="otra-corrida")
    with pytest.raises(ValueError, match="versión"):
        load_store(store_path, run_id="run-audit", run_version={"run_id": "run-audit", "video_sha256": "b" * 64})
    with pytest.raises(ValueError, match="revisor"):
        record_decision(store_path, run_id="run-audit", run_version=version,
                        journey_number=1, reviewer="", motive="x")
    with pytest.raises(ValueError, match="motivo"):
        record_decision(store_path, run_id="run-audit", run_version=version,
                        journey_number=1, reviewer="Ana", motive="")
    cases = [{"journey_number": 1}, {"journey_number": 3}]
    applied = apply_decisions(cases, reopened)
    assert applied[0]["reviewed"] is False and applied[0]["review_status"] == "pending"
    assert applied[1]["review_status"] == "needs_review" and applied[1]["reviewed"] is False


def test_reference_candidate_and_panel_reconciliation(tmp_path):
    rows, package, identity, candidate = fixture_data()
    cases = build_cases(package, rows, config(),
                        identity_report={"associations": {3: identity["associations"][0]},
                                         "gaps": {2: identity["gap_incidents"]},
                                         "largest_gaps": {2: identity["gap_incidents"][0]}},
                        candidate_package={3: candidate["journeys"][2]})
    reference_dir = tmp_path / "ref"
    reference_dir.mkdir()
    (reference_dir / "comparativa-42.csv").write_text(
        "auto,id_motor,estado,destino,cuadro_salida,cuadro_fin,observaciones,mayor_hueco,max_paso_px,mayor_salto_px\n"
        "1,10,Salida,Este,28,28,28,0,0,0\n"
        "2,20,Salida,Norte,35,35,30,5,0,20\n"
        "3,30,Sin salida,,,25,25,0,0,0\n", encoding="utf-8")
    (reference_dir / "cortes.csv").write_text(
        "auto,id_motor,fin,id_posible,inicio_posible,diferencia_cuadros,error_proyeccion_px,cuadro_zona\n"
        "3,30,25,40,24,-1,2.5,39\n", encoding="utf-8")
    (reference_dir / "huecos-42.csv").write_text(
        "auto,desde,hasta,hueco,error_px\n2,15,21,5,1.5\n", encoding="utf-8")
    reference = reconcile_reference(cases, reference_dir)
    assert reference["available"]
    assert reference["comparativa"]["matched"] == 3
    assert reference["comparativa"]["difference_count"] == 0
    assert reference["cortes"]["difference_count"] == 0
    assert reference["huecos"]["matched"] == 1
    assert reference["huecos"]["difference_count"] == 0
    differences = candidate_differences(package, candidate)
    assert differences["changed"] == 1 and differences["rows"][0]["journey_number"] == 3
    panel = reconcile_panel(package)
    assert panel["consistent"] is True
    assert panel["od_matrix"] == {"Oeste": {"Este": 1, "Norte": 1}}


def test_cli_generates_crops_clips_report_and_preserves_source(tmp_path):
    fixture = write_fixture(tmp_path)
    before_hashes = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (fixture["package_path"], fixture["observations"], fixture["config"])
    }
    output = tmp_path / "auditoria"
    args = [
        "--journey-package", str(fixture["package_path"]),
        "--observations", str(fixture["observations"]),
        "--config", str(fixture["config"]),
        "--identity-report", str(fixture["identity_path"]),
        "--candidate-package", str(fixture["candidate_path"]),
        "--video", str(fixture["video"]),
        "--output-dir", str(output),
        "--window-frames", "3", "--clip-window", "3", "--crop-px", "30",
        "--export-clips",
    ]
    assert legacy_main(args) == 0
    report = json.loads((output / "report.json").read_text())
    assert report["summary"]["cases_total"] == 3
    assert report["summary"]["reviewed_true"] == 0
    assert all(case["reviewed"] is False for case in report["cases"])
    assert report["panel"]["consistent"] is True
    case3 = next(case for case in report["cases"] if case["journey_number"] == 3)
    assert case3["media"]["available"] is True
    for label in ("antes", "durante", "despues"):
        assert (output / case3["media"]["crops"][label]["clean"]).exists()
        assert (output / case3["media"]["crops"][label]["marked"]).exists()
    assert (output / "casos" / "3" / "clip-limpio.mp4").exists()
    assert (output / "casos" / "3" / "clip-marcado.mp4").exists()
    assert (output / "casos" / "3" / "reporte.md").exists()
    assert (output / "casos.csv").exists()
    after_hashes = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (fixture["package_path"], fixture["observations"], fixture["config"])
    }
    assert before_hashes == after_hashes

    record = audit_main(args + [
        "--record-journey", "3", "--reviewer", "Ana", "--motive", "confirmado en video",
        "--reviewed", "--decisions-only"])
    assert record == 0
    assert (output / "decisiones.json").exists()
    assert legacy_main(args + ["--no-media"]) == 0
    updated = json.loads((output / "report.json").read_text())
    case3 = next(case for case in updated["cases"] if case["journey_number"] == 3)
    assert case3["reviewed"] is True and case3["review_status"] == "confirmed"
    assert updated["summary"]["reviewed_true"] == 1
    assert next(case for case in updated["cases"] if case["journey_number"] == 1)["reviewed"] is False
    decision_id = case3["decision"]["decision_id"]
    assert audit_main(args + ["--undo-decision", decision_id, "--reviewer", "Ana",
                              "--decisions-only"]) == 0
    assert legacy_main(args + ["--no-media", "--journey-number", "3"]) == 0
    filtered = json.loads((output / "report.json").read_text())
    assert filtered["summary"]["cases_filtered"] == 1
    assert filtered["cases"][0]["reviewed"] is False
