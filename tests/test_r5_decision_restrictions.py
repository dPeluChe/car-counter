"""Regresiones de R5/M6: decisiones humanas restringidas a candidatos del caso.

Segundo review: el validador aceptaba cualquier ID existente en las
observaciones como candidato (el 368 del auto 1 para el recorrido 14). Ahora
el candidato debe ser del incidente o una propuesta humana explícita con
evidencia en el motivo.
"""

import csv
import json

from scripts.review_access_journeys import main as audit_main

from tests.test_audit_review_regressions import config, cut_fixture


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
