"""Regresiones de R6: protección del paquete congelado y comandos de validación."""

import csv
import json

from scripts.evaluate_independent_minute import main as evaluate_main
from scripts.verify_validation_package import main as verify_main, verify_package

from tests.test_independent_evaluation import ref_row, write_reference
from tests.test_evaluator_review_regressions import _evaluation_fixture, _signed_inputs


# --- verificación de hashes del paquete congelado ---

def _package(tmp_path):
    data = tmp_path / "pkg"
    data.mkdir()
    (data / "observaciones.csv").write_text("contenido original\n", encoding="utf-8")
    import hashlib
    digest = hashlib.sha256("contenido original\n".encode()).hexdigest()
    (data / "manifiesto.json").write_text(json.dumps({
        "schema_version": 1,
        "piezas": {"observaciones.csv": {"contenido": "x", "sha256": digest}},
    }), encoding="utf-8")
    return data


def test_frozen_package_verifies_clean(tmp_path):
    data = _package(tmp_path)
    assert verify_main(["--package-dir", str(data)]) == 0


def test_frozen_package_detects_overwrite(tmp_path):
    """Caso del reviewer: un replay sobrescribió el CSV reservado por una ruta
    de salida enlazada. La verificación posterior debe detectarlo."""
    data = _package(tmp_path)
    (data / "observaciones.csv").write_text("contenido pisado por un replay\n", encoding="utf-8")
    assert verify_main(["--package-dir", str(data)]) == 1
    ok, pieces = verify_package(data)
    assert not ok
    assert pieces[0]["status"] == "modificado"


def test_frozen_package_detects_missing_piece(tmp_path):
    data = _package(tmp_path)
    (data / "observaciones.csv").unlink()
    assert verify_main(["--package-dir", str(data)]) == 1


# --- evaluación con reporte de cero enlaces ---

def _zero_link_report(tmp_path, accepted):
    report = tmp_path / "report.json"
    rows = []
    if accepted:
        rows.append({"journey_number": 1, "decision": "accepted", "candidate_track": 99,
                     "applied": True})
    else:
        rows.append({"journey_number": 28, "decision": "rejected", "candidate_track": None,
                     "applied": False})
    report.write_text(json.dumps({"associations": rows, "mode": "recovery"}), encoding="utf-8")
    return report


def test_zero_link_recovery_report_accepted_as_identical_variant(tmp_path):
    """Sin enlaces aceptados no hay archivos derivados: el evaluador admite el
    reporte solo como variante explícitamente idéntica, sin inventar salidas."""
    reference, package_path, observations = _evaluation_fixture(tmp_path)
    report = _zero_link_report(tmp_path, accepted=False)
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--recovery-report", str(report),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 0
    payload = json.loads((tmp_path / "eval" / "evaluacion.json").read_text(encoding="utf-8"))
    assert payload["recovery_variant"]["status"] == "identica_a_base"
    assert "recuperacion" not in payload["variants"]
    assert payload["recovery_links"]["rejected_count"] == 1
    markdown = (tmp_path / "eval" / "evaluacion.md").read_text(encoding="utf-8")
    assert "identica_a_base" in markdown


def test_report_with_accepted_links_still_requires_derived_package(tmp_path):
    """Un reporte con enlaces aplicados sin el paquete derivado es un error:
    la variante real no puede declararse idéntica."""
    reference, package_path, observations = _evaluation_fixture(tmp_path)
    report = _zero_link_report(tmp_path, accepted=True)
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--recovery-report", str(report),
        "--output-dir", str(tmp_path / "eval")])
    assert code != 0


# --- protección contra sobrescritura en el pipeline ---

def test_journey_outputs_reject_overwrite(tmp_path):
    """Reproducción del incidente: apuntar las salidas a archivos existentes
    se rechaza antes de gastar cómputo, salvo bandera explícita."""
    import argparse
    from carcounter.journey_runtime import add_journey_arguments, validate_journey_args

    parser = argparse.ArgumentParser()
    add_journey_arguments(parser)
    existing = tmp_path / "observaciones.csv"
    existing.write_text("evidencia congelada\n", encoding="utf-8")
    fresh = tmp_path / "nuevo" / "observaciones.csv"
    cfg = {"raw_config": {"zone_roles": {"z": {"role": "entry", "access": "Oeste"}}}}

    args = parser.parse_args([
        "--output-journey-observations-csv", str(existing),
        "--output-journeys-csv", str(tmp_path / "recorridos.csv")])
    errors = validate_journey_args(args, cfg)
    assert any("ya existe" in error for error in errors)
    assert "evidencia congelada" in existing.read_text(encoding="utf-8")

    args = parser.parse_args([
        "--output-journey-observations-csv", str(fresh),
        "--output-journeys-csv", str(tmp_path / "recorridos.csv")])
    assert not any("ya existe" in error for error in validate_journey_args(args, cfg))

    args = parser.parse_args([
        "--output-journey-observations-csv", str(existing),
        "--output-journeys-csv", str(tmp_path / "recorridos.csv"),
        "--overwrite-outputs"])
    assert not any("ya existe" in error for error in validate_journey_args(args, cfg))
