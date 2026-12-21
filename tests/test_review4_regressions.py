"""Regresiones versionadas del cuarto review del evaluador (commit 482543d).

Cada reproducción del informe queda como contrato permanente: empates
globales, solape de enlaces, reutilización de IDs, aceptación sin acuerdo,
integridad contra manifiesto y procedencia de reportes de cero enlaces.
Los casos sintéticos exactos viven en tests/fixtures/review4_casos.json y
review4_mismatch.json, convertidos del ZIP de evidencia del reviewer.
"""

import json
from pathlib import Path

from scripts.evaluate_independent_minute import main as evaluate_main
from carcounter.evaluation_variant import evaluate_variant
from tests.report_fixtures import complete_report, embed_report
from tests.test_evaluator_review_regressions import (
    _complete_criteria, _evaluation_fixture)


def _provenance_report(tmp_path, package_path, observations, associations,
                       recovery_package=None, recovery_observations=None):
    """Reporte con la procedencia que registra la herramienta corregida."""
    import hashlib
    package = json.loads(package_path.read_text(encoding="utf-8"))
    payload = {
        "mode": "recovery", "settings": {}, "associations": associations,
        "inputs": {
            "run_id": (package.get("run") or {}).get("run_id") or "",
            "observations_sha256": hashlib.sha256(observations.read_bytes()).hexdigest(),
            "journey_package_sha256": hashlib.sha256(package_path.read_bytes()).hexdigest(),
        },
    }
    recovered = json.loads(recovery_package.read_text(encoding="utf-8"))["events"] \
        if recovery_package is not None else None
    payload = complete_report(payload, package, recovered)
    if recovery_package is not None and recovery_observations is not None:
        embed_report(recovery_package, payload)
        payload["outputs"] = {
            "observations_sha256": hashlib.sha256(recovery_observations.read_bytes()).hexdigest(),
            "journey_package_sha256": hashlib.sha256(recovery_package.read_bytes()).hexdigest(),
        }
    report = tmp_path / "report.json"
    report.write_text(json.dumps(payload), encoding="utf-8")
    return report

# --- Cuarto review, P0.5: empates globales ---

def _review4_case(name):
    import json
    from pathlib import Path
    fixture = Path(__file__).parent / "fixtures" / "review4_casos.json"
    return json.loads(fixture.read_text(encoding="utf-8"))[name]


def test_review4_global_tie_never_decides_destinations_by_key_names():
    """Caso exacto tie1/tie2: costes por fila [2,3] y [1,2], ambas asignaciones
    suman 4. Renombrar las claves sin mover ningún vehículo no puede cambiar
    los destinos: las parejas que cambian se declaran ambiguas."""
    outcomes = []
    for name in ("tie1", "tie2"):
        case = _review4_case(name)
        result = evaluate_variant(case["reference"], case["journeys"], case["rows"])
        outcomes.append(sorted((v["status"], v.get("destination_check")) for v in result["vehicles"]))
        for record in result["vehicles"]:
            assert record["status"] == "no_evaluable"
            assert "empate" in record.get("reason", "")
    assert outcomes[0] == outcomes[1]


def test_review4_global_tie_invariant_to_journey_numbering():
    """Los números del tracker tampoco pueden cambiar el resultado."""
    case = _review4_case("tie1")
    result = evaluate_variant(case["reference"], case["journeys"], case["rows"])
    renamed_journeys = [dict(journey, journey_number=journey["journey_number"] + 10,
                             track_id=journey.get("track_id", 0) + 10)
                        for journey in case["journeys"]]
    renamed_rows = [dict(row, journey_number=row["journey_number"] + 10,
                         track_id=row["track_id"] + 10)
                    for row in case["rows"]]
    result2 = evaluate_variant(case["reference"], renamed_journeys, renamed_rows)
    signature = sorted((v["status"], v.get("destination_check")) for v in result["vehicles"])
    signature2 = sorted((v["status"], v.get("destination_check")) for v in result2["vehicles"])
    assert signature == signature2


def test_review4_local_tie_with_single_global_solution_is_not_ambiguous():
    """El inverso pedido: A empata J1/J2 en coste, pero B solo tiene J2 —
    prohibir A->J1 baja la cardinalidad, así que A->J1 es la única solución
    global válida y no se declara ambigua."""
    humans = [
        {"key": "A", "group": "ligeros", "access": "Oeste", "borderline": False,
         "indeterminate": False, "entry_frame": 100, "destination": "Norte", "exit_frame": 200,
         "control_points": [{"frame": 140, "x": 32, "y": 90}, {"frame": 150, "x": 32, "y": 90}]},
        {"key": "B", "group": "ligeros", "access": "Oeste", "borderline": False,
         "indeterminate": False, "entry_frame": 100, "destination": "Sur", "exit_frame": 200,
         "control_points": [{"frame": 140, "x": 33, "y": 90}, {"frame": 150, "x": 33, "y": 90}]},
    ]
    journeys = [
        {"journey_number": 1, "track_id": 1, "admission_frame": 100, "access": "Oeste",
         "group": "ligeros", "exit_destination": "Norte", "exit_frame": 200},
        {"journey_number": 2, "track_id": 2, "admission_frame": 100, "access": "Oeste",
         "group": "ligeros", "exit_destination": "Sur", "exit_frame": 200},
    ]
    rows = [
        {"track_id": 1, "frame": 140, "x": 32, "y": 90, "journey_number": 1},
        {"track_id": 1, "frame": 150, "x": 32, "y": 90, "journey_number": 1},
        {"track_id": 2, "frame": 140, "x": 33, "y": 90, "journey_number": 2},
        {"track_id": 2, "frame": 150, "x": 33, "y": 90, "journey_number": 2},
    ]
    result = evaluate_variant(humans, journeys, rows)
    statuses = sorted((v["key"], v["status"], v.get("journey_number")) for v in result["vehicles"])
    assert statuses == [("A", "emparejado", 1), ("B", "emparejado", 2)]


def test_review4_overlap_never_credits_link_with_original_id_positions_only():
    """Caso exacto del solape: el ID inicial tiene filas en 140 y 150 que el
    derivado conserva; el candidato está a 8 px. El enlace no puede quedar
    consistente sin observar al candidato."""
    from carcounter.evaluation_links import evaluate_recovery_links
    before = _review4_case("before")
    after = _review4_case("after")
    enlace = _review4_case("enlace")
    eval_before = evaluate_variant(before["reference"], before["journeys"], before["rows"])
    eval_after = evaluate_variant(after["reference"], after["journeys"], after["rows"])
    verdicts = evaluate_recovery_links(
        enlace["reporte"], eval_before, eval_after,
        post_link_frames={int(key): value for key, value in enlace["link_frames"].items()})
    assert verdicts[1]["verdict"] == "no_evaluable"
    assert "aceptadas del candidato" in verdicts[1]["reason"]


def test_review4_reuse_case_positions_after_journey_end_never_accredit():
    """Caso exacto reuse: recorrido terminado en 120, filas sin número del
    mismo ID en 140 y 150 — historia ajena que no puede acreditar identidad."""
    case = _review4_case("reuse")
    result = evaluate_variant(case["reference"], case["journeys"], case["rows"])
    record = result["vehicles"][0]
    assert record["status"] != "emparejado"
    assert record["control_check"]["covered"] == 0


# --- Cuarto review, P0.1: aceptación sin acuerdo válido ---

def _criteria_status(criteria, base_package):
    import argparse
    from carcounter.evaluation_provenance import _verify_frozen_criteria, ProvenanceError
    args = argparse.Namespace(
        frozen_criteria=None, entry_before=60, entry_after=10,
        exit_tolerance=15, position_tolerance=6.0, group="ligeros")
    import json as _json
    from pathlib import Path as _Path
    import tempfile
    handle, name = tempfile.mkstemp(suffix=".json")
    import os
    os.close(handle)
    _Path(name).write_text(_json.dumps(criteria), encoding="utf-8")
    args.frozen_criteria = name
    try:
        return _verify_frozen_criteria(args, base_package), None
    except ProvenanceError as exc:
        return None, str(exc)
    finally:
        _Path(name).unlink(missing_ok=True)


def _valid_criteria():
    """Documento completo y firmado que sí merece nivel aceptación."""
    import hashlib
    profile = Path(_fixture_path("review5_perfil.json"))
    model = Path(_fixture_path("review5_modelo.txt"))
    return {
        "schema_version": 1,
        "estado": "acordado",
        "tramo": {
            "video_sha256": "sha-del-video",
            "cuadro_inicial_fuente": 10800,
            "cuadros_procesados": 4500,
            "admision_relativa": [1, 1799],
            "seguimiento_relativo": [1800, 4500],
        },
        "perfil": {"archivo": str(profile),
                   "sha256": hashlib.sha256(profile.read_bytes()).hexdigest()},
        "modelo": {"archivo": str(model),
                   "sha256": hashlib.sha256(model.read_bytes()).hexdigest()},
        "tolerancias_propuestas": {
            "admision_antes_del_cruce_cuadros": 60,
            "admision_despues_del_cruce_cuadros": 10,
            "cuadro_salida": 15,
            "posicion_control_mediana_px": 6.0,
        },
        "reglas": {"grupo_principal": "ligeros"},
        "acuerdo_humano": {"revisor": "revisor humano", "fecha": "2026-12-19",
                           "alcance": "minuto reservado completo"},
        "referencia": {"sha256": "sha-de-la-referencia"},
    }


def _minute_like_package():
    """Paquete con los metadatos de corrida que la verificación completa exige:
    firma de caché con el modelo y snapshot con el perfil de prueba."""
    import hashlib
    model_sha = hashlib.sha256(Path(_fixture_path("review5_modelo.txt")).read_bytes()).hexdigest()
    snapshot = json.loads(Path(_fixture_path("review5_perfil.json")).read_text(encoding="utf-8"))
    return {"run": {"start_frame": 10800, "processed_frames": 4500,
                    "video_sha256": "sha-del-video",
                    "cache_signature": {"model_sha256": model_sha},
                    "config_snapshot": snapshot},
            "selection": {"admission_end_frame": 1799, "followup_frames": 2701}}


def test_review4_whitespace_reviewer_is_not_a_signature():
    """'   ' en el revisor no es firma: el nivel nunca puede ser aceptación."""
    from carcounter.evaluation_provenance import _result_level
    criteria = _valid_criteria()
    del criteria["referencia"]
    criteria["acuerdo_humano"]["revisor"] = "   "
    status, err = _criteria_status(criteria, _minute_like_package())
    assert err is None
    assert not status["firmado"]
    import tempfile, json as _json
    from pathlib import Path as _Path
    handle, ref = tempfile.mkstemp(suffix=".csv")
    import os
    os.close(handle)
    level = _result_level(status, ref, _write_tmp(criteria))
    assert level["nivel"] == "provisional"
    _Path(ref).unlink(missing_ok=True)


def _write_tmp(criteria):
    import tempfile, json as _json
    from pathlib import Path as _Path
    handle, name = tempfile.mkstemp(suffix=".json")
    import os
    os.close(handle)
    _Path(name).write_text(_json.dumps(criteria), encoding="utf-8")
    return name


def test_review4_pending_state_never_reaches_acceptance():
    """Estado propuesto_pendiente con revisor relleno: sigue sin ser acuerdo."""
    from carcounter.evaluation_provenance import _result_level
    criteria = _valid_criteria()
    del criteria["referencia"]
    criteria["estado"] = "propuesto_pendiente_de_acuerdo_humano"
    status, err = _criteria_status(criteria, _minute_like_package())
    assert err is None
    level = _result_level(status, "referencia.csv", _write_tmp(criteria))
    assert level["nivel"] == "provisional"
    assert any("acordado" in reason for reason in level["razones"])


def test_review4_missing_date_or_scope_blocks_acceptance():
    from carcounter.evaluation_provenance import _result_level
    for field in ("fecha", "alcance"):
        criteria = _valid_criteria()
        del criteria["referencia"]
        criteria["acuerdo_humano"][field] = ""
        status, err = _criteria_status(criteria, _minute_like_package())
        assert err is None
        level = _result_level(status, "referencia.csv", _write_tmp(criteria))
        assert level["nivel"] == "provisional"
        assert any(field in reason for reason in level["razones"])


def test_review4_fabricated_segment_or_artifact_hashes_are_rejected():
    """El documento fabricado del reviewer: tramo imposible y huellas falsas."""
    import json
    from pathlib import Path
    fabricated = json.loads(
        Path("tests/fixtures/review4_mismatch.json").read_text(encoding="utf-8"))
    _status, err = _criteria_status(fabricated, _minute_like_package())
    assert err is not None
    assert "99" in err and "4500" in err
    assert "perfil" in err and "modelo" in err


def test_review4_signed_complete_criteria_pass_integrity():
    """El documento completo firmado no tiene contradicciones ni faltantes."""
    status, err = _criteria_status(_valid_criteria(), _minute_like_package())
    assert err is None
    assert status["verificado"] and status["firmado"]
    assert status["fecha"] and status["alcance"]


# --- Cuarto review, P0.3: procedencia de reportes de cero enlaces ---

def test_review4_foreign_zero_link_report_never_declared_identical(tmp_path):
    """Reproducción exacta: reporte de otra corrida, sin enlaces, con conteos
    inventados — no puede declararse idéntico a la base."""
    reference, package_path, observations = _evaluation_fixture(tmp_path)
    foreign = tmp_path / "reporte-ajeno.json"
    foreign.write_text(json.dumps({
        "associations": [],
        "original_event_count": 1234,
        "inputs": {"run_id": "otra-corrida", "observations": "otro.csv",
                   "journey_package": "otro.json"},
    }), encoding="utf-8")
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--recovery-report", str(foreign),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 2
    assert not (tmp_path / "eval" / "evaluacion.json").exists()


def test_review4_zero_link_report_without_run_id_is_not_evidence(tmp_path):
    """Sin run_id el reporte no puede acreditar procedencia: se rechaza."""
    reference, package_path, observations = _evaluation_fixture(tmp_path)
    report = tmp_path / "reporte-sin-runid.json"
    report.write_text(json.dumps({"mode": "recovery", "settings": {}, "associations": [], "inputs": {}}), encoding="utf-8")
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--recovery-report", str(report),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 2


def test_review4_zero_link_report_with_matching_provenance_passes(tmp_path):
    """El caso legítimo: reporte de esta corrida, cero enlaces, conteos cuadrados."""
    reference, package_path, observations = _evaluation_fixture(tmp_path)
    report = _provenance_report(tmp_path, package_path, observations, [])
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--recovery-report", str(report),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 0
    payload = json.loads((tmp_path / "eval" / "evaluacion.json").read_text(encoding="utf-8"))
    assert payload["recovery_variant"]["status"] == "identica_a_base"


def test_review4_report_with_invented_event_count_is_rejected(tmp_path):
    """Conteos que no cuadran con el paquete base: reporte ajeno."""
    reference, package_path, observations = _evaluation_fixture(tmp_path)
    report = _provenance_report(tmp_path, package_path, observations, [])
    payload = json.loads(report.read_text(encoding="utf-8"))
    payload["original_event_count"] = 1234
    report.write_text(json.dumps(payload), encoding="utf-8")
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--recovery-report", str(report),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 2


# --- Cuarto review, bloque de captura: archivos exactos del ZIP ---

def _fixture_path(name):
    from pathlib import Path
    return Path(__file__).parent / "fixtures" / name


def test_review4_control_points_after_exit_are_rejected_at_import():
    """late.csv exacto: entrada 20, salida 30, controles en 31 y 32 — la
    posición posterior a la salida nunca es evidencia de identidad."""
    import pytest
    from carcounter.independent_evaluation import read_reference
    with pytest.raises(ValueError, match="después de la salida"):
        read_reference(_fixture_path("review4_late.csv"))


def test_review4_indeterminate_without_entry_imports_with_motive():
    """indet.csv exacto: sin cuadro de entrada pero con motivo — importa como
    indeterminado fuera del denominador principal."""
    from carcounter.independent_evaluation import read_reference
    rows = read_reference(_fixture_path("review4_indet.csv"))
    assert len(rows) == 1
    row = rows[0]
    assert row["indeterminate"]
    assert row["entry_frame"] is None
    assert "no se distingue" in (row.get("notes") or "")


def test_review4_entry_at_1800_becomes_borderline_automatically(tmp_path):
    """captura.csv exacto: H1 entra en 1799 y se conserva; H2 entra en 1800
    y la importación lo marca limítrofe sin intervención."""
    from carcounter.independent_evaluation import read_reference
    rows = read_reference(_fixture_path("review4_captura.csv"), admission_end=1799)
    by_key = {row["key"]: row for row in rows}
    assert by_key["H1"]["entry_frame"] == 1799
    assert not by_key["H1"]["borderline"]
    assert by_key["H2"]["borderline"]
    assert by_key["H2"].get("auto_borderline")

