"""Regresiones versionadas del quinto review del evaluador (commit 172c6d8).

Cada reproducción del informe queda como contrato permanente: derivación de
variantes, modelo y perfil contra los metadatos de corrida, controles dentro
del anillo, cierre consistente y empate rectangular. Los casos exactos del ZIP
viven en tests/fixtures/review5_*.
"""

import json
from pathlib import Path

from scripts.evaluate_independent_minute import main as evaluate_main
from tests.report_fixtures import open_journey
from tests.test_review4_regressions import (
    _criteria_status, _fixture_path, _minute_like_package, _provenance_report,
    _valid_criteria)
from tests.test_evaluator_review_regressions import _evaluation_fixture


# --- Quinto review, bloqueo 3: controles antes de la entrada ---

def test_review5_tempranos_csv_rejected_at_import():
    """tempranos.csv exacto: entrada 100, controles en 90 y 95 — los puntos
    que acreditan el recorrido van dentro del anillo, no en la aproximación."""
    import pytest
    from carcounter.independent_evaluation import read_reference
    with pytest.raises(ValueError, match="antes de la entrada"):
        read_reference(_fixture_path("review5_tempranos.csv"))


def test_review5_pre_entry_positions_never_credit_identity():
    """Aunque la referencia se construya a mano saltándose la importación,
    el cálculo filtra los puntos fuera del anillo: no hay acreditación."""
    from carcounter.evaluation_variant import evaluate_variant
    humans = [{
        "key": "H1", "group": "ligeros", "access": "Oeste", "borderline": False,
        "indeterminate": False, "entry_frame": 100, "destination": "Norte",
        "exit_frame": 160, "end_frame": 160,
        "control_points": [{"frame": 90, "x": 30, "y": 10}, {"frame": 95, "x": 30, "y": 10}],
    }]
    journeys = [{"journey_number": 1, "track_id": 10, "admission_frame": 100,
                 "access": "Oeste", "group": "ligeros", "exit_destination": "Norte",
                 "exit_frame": 160, "status": "exit_counted"}]
    rows = [{"kind": "original", "journey_number": 1, "frame": frame,
             "track_id": 10, "x": 30, "y": 10} for frame in range(85, 165)]
    result = evaluate_variant(humans, journeys, rows)
    record = result["vehicles"][0]
    assert record["status"] != "emparejado"
    assert record["control_check"]["samples"] == 0


# --- Quinto review, ajuste P1: cierre e importación comparten validación ---

def _session_with(fixture, tmp_path):
    import shutil
    from carcounter.annotation_session import AnnotationSession
    target = tmp_path / "sesion.csv"
    shutil.copy(_fixture_path(fixture), target)
    return AnnotationSession(target, total_frames=4500)


def test_review5_end_before_entry_is_pending_at_closure(tmp_path):
    """cerrar.csv exacto: fin 99 con entrada 100 — la sesión no puede cerrar limpio."""
    session = _session_with("review5_cerrar.csv", tmp_path)
    pending = session.pending_closure()
    assert pending
    assert any("fin anterior a la entrada" in reason for reason in pending[0]["reasons"])


def test_review5_control_beyond_last_visible_is_pending_at_closure(tmp_path):
    """fin.csv exacto: control en 120 con último visible 115 — discrepancia resuelta."""
    session = _session_with("review5_fin.csv", tmp_path)
    pending = session.pending_closure()
    assert pending
    assert any("fin de visibilidad" in reason for reason in pending[0]["reasons"])


def test_review5_valid_indeterminate_shows_no_missing_entry_warning():
    """El indeterminado sin entrada con motivo es un estado válido: no debe
    mostrar a la vez el aviso de entrada faltante."""
    from carcounter.annotation_session import AnnotationSession
    import tempfile
    from pathlib import Path
    target = Path(tempfile.mkdtemp()) / "sesion.csv"
    target.write_text(
        "clave,grupo_eps,clase_visible,acceso,carril,cuadro_entrada,puntos_control,"
        "destino,cuadro_salida,cuadro_fin,entrada_limitrofe,indeterminado,notas\n"
        "H1,ligeros,auto,Oeste,,,,,,,,si,no se distingue el cuadro de entrada\n",
        encoding="utf-8")
    session = AnnotationSession(target, total_frames=4500)
    warnings = session.warnings_for(session.vehicles[0])
    assert not any("sin cuadro de entrada" in warning for warning in warnings)
    assert not session.pending_closure()


# --- Quinto review, bloqueo 1: alteración de destino en la variante ---

def test_review5_variant_copy_without_derivation_is_rejected(tmp_path):
    """Una copia del paquete base sin derivación explícita no es una variante."""
    reference, package_path, observations = _evaluation_fixture(tmp_path, run_id="run-a")
    copy_package = tmp_path / "copia.json"
    copy_package.write_text(package_path.read_text(encoding="utf-8"), encoding="utf-8")
    report = _provenance_report(tmp_path, package_path, observations, [])
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--recovery-package", str(copy_package),
        "--recovery-observations", str(observations),
        "--recovery-report", str(report),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 2


def test_review5_altered_destination_with_fabricated_report_is_rejected(tmp_path):
    """Ataque fuerte: derivación fabricada, reporte con huellas correctas de
    los insumos base y de las salidas alteradas, cero asociaciones. El diff
    base-variante del recorrido 1 no lo explica ningún enlace: se rechaza."""
    reference, package_path, observations = _evaluation_fixture(tmp_path, run_id="run-a")
    base = json.loads(package_path.read_text(encoding="utf-8"))
    altered = json.loads(package_path.read_text(encoding="utf-8"))
    altered["run"]["derivation"] = {"parent_run_id": "run-a", "mode": "recovery",
                                    "settings": {}, "associations": []}
    altered["journeys"][0]["exit_destination"] = "Derecha inferior"
    altered["events"][0]["destination"] = "Derecha inferior"
    variant = tmp_path / "recorridos-alterados.json"
    variant.write_text(json.dumps(altered), encoding="utf-8")
    report = _provenance_report(
        tmp_path, package_path, observations, [],
        recovery_package=variant, recovery_observations=observations)
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--recovery-package", str(variant),
        "--recovery-observations", str(observations),
        "--recovery-report", str(report),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 2


def test_review5_legitimate_explained_diff_is_accepted(tmp_path):
    """Control positivo: el cambio del recorrido 1 sí lo explica una asociación
    aceptada del reporte — el diff es legítimo y la evaluación corre."""
    reference, package_path, observations = _evaluation_fixture(tmp_path, run_id="run-a")
    altered = json.loads(package_path.read_text(encoding="utf-8"))
    altered["run"]["derivation"] = {
        "parent_run_id": "run-a", "mode": "recovery", "settings": {},
        "associations": [{"journey_number": 1, "track_id": 10, "ended_track": 10, "candidate_track": 951, "applied": True,
                          "decision": "accepted"}]}
    altered["recovery"] = {
        "mode": "recovery", "settings": {}, "original_totals": altered.get("totals"),
        "associations": altered["run"]["derivation"]["associations"]}
    open_journey(package_path)
    altered["journeys"][0]["exit_frame"] = 26
    altered["events"][0]["frame"] = 26
    variant = tmp_path / "recorridos-recuperados.json"
    variant.write_text(json.dumps(altered), encoding="utf-8")
    with observations.open("a", encoding="utf-8") as stream:
        stream.write("run-a,25,124,951,,,80,30,70,20,90,40,car,ligeros\n")
    lines = observations.read_text(encoding="utf-8").splitlines()
    lines[-1] = "run-a,25,124,951,1,association_accepted,80,30,70,20,90,40,car,ligeros"
    recovery_observations = tmp_path / "observaciones-recuperadas.csv"
    recovery_observations.write_text("\n".join(lines) + "\n", encoding="utf-8")
    report = _provenance_report(
        tmp_path, package_path, observations,
        [{"journey_number": 1, "track_id": 10, "ended_track": 10, "candidate_track": 951, "applied": True, "decision": "accepted"}],
        recovery_package=variant, recovery_observations=recovery_observations)
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--recovery-package", str(variant),
        "--recovery-observations", str(recovery_observations),
        "--recovery-report", str(report),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 0


# --- Quinto review, bloqueo 2: modelo/perfil sustitutos con huellas propias ---

def test_review5_substitute_model_and_profile_with_own_hashes_are_rejected(tmp_path):
    """Reproducción exacta del reviewer: modelo de texto y perfil con otro modo
    de conteo, declarando las huellas correctas de los sustitutos. Cada archivo
    valida su propia huella pero ninguno es lo que la corrida ejecutó."""
    import hashlib
    criteria = _valid_criteria()
    substitute_model = tmp_path / "modelo-falso.pt"
    substitute_model.write_text("esto no es un modelo", encoding="utf-8")
    criteria["modelo"] = {"archivo": str(substitute_model),
                          "sha256": hashlib.sha256(substitute_model.read_bytes()).hexdigest()}
    real_profile = json.loads(
        Path(_fixture_path("review5_perfil.json")).read_text(encoding="utf-8"))
    real_profile["counting_mode"] = "lines"
    substitute_profile = tmp_path / "perfil-falso.json"
    substitute_profile.write_text(json.dumps(real_profile), encoding="utf-8")
    criteria["perfil"] = {"archivo": str(substitute_profile),
                          "sha256": hashlib.sha256(substitute_profile.read_bytes()).hexdigest()}
    status, err = _criteria_status(criteria, _minute_like_package())
    assert err is not None
    assert "modelo" in err
    assert "perfil" in err


def test_review5_shifted_windows_with_matching_end_are_rejected(tmp_path):
    """El truco del reviewer: mover el inicio de admisión y ambos extremos del
    seguimiento dejando el cierre de admisión intacto. La contigüidad y los
    límites del clip lo delatan."""
    criteria = _valid_criteria()
    criteria["tramo"]["admision_relativa"] = [900, 1799]
    criteria["tramo"]["seguimiento_relativo"] = [2000, 2300]
    status, err = _criteria_status(criteria, _minute_like_package())
    assert err is not None
    assert "seguimiento" in err


def test_review5_legitimate_complete_criteria_still_verify(tmp_path):
    """Control positivo: el documento auténtico con las ventanas reales,
    el modelo de la firma de caché y el perfil del snapshot sigue verificando."""
    status, err = _criteria_status(_valid_criteria(), _minute_like_package())
    assert err is None
    assert status["verificado"] and status["firmado"]


# --- Quinto review, ajuste P1: empate rectangular ---

def _tie_scenario(first_key, second_key):
    """Dos humanos indistinguibles sobre un solo recorrido, como empate-parcial.json."""
    from tests.test_independent_evaluation import ref_row, journey, obs_rows, read_reference_rows
    reference_rows = read_reference_rows([
        ref_row(first_key, 100, exit_frame=200, puntos_control="140:30:10;150:30:10"),
        ref_row(second_key, 102, exit_frame=200, puntos_control="140:32:12;150:32:12"),
    ])
    journeys = [journey(1, 100, exit_frame=200)]
    rows = obs_rows(1, range(95, 210), x=31, y=11)
    return reference_rows, journeys, rows


def test_review5_rectangular_tie_leaves_both_without_firm_assignment():
    """Los dos participantes del empate quedan sin asignación firme y el
    déficit agregado es de una unidad, sean cuales sean las claves."""
    from carcounter.evaluation_variant import evaluate_variant
    for first, second in (("A", "B"), ("B", "A")):
        reference_rows, journeys, rows = _tie_scenario(first, second)
        result = evaluate_variant(reference_rows, journeys, rows)
        statuses = {record["key"]: record["status"] for record in result["vehicles"]}
        assert statuses == {first: "no_evaluable", second: "no_evaluable"}
        assert result["counts"].get("deficit_empates") == 1


def test_review5_rectangular_tie_is_key_order_invariant():
    """El caso exacto del reviewer: permutar los nombres no cambia el agregado."""
    from carcounter.evaluation_variant import evaluate_variant
    aggregates = []
    for first, second in (("A", "B"), ("Z", "Y")):
        reference_rows, journeys, rows = _tie_scenario(first, second)
        result = evaluate_variant(reference_rows, journeys, rows)
        aggregates.append((
            result["counts"].get("no_evaluable", 0),
            result["counts"].get("omitido", 0),
            result["counts"].get("deficit_empates", 0),
        ))
    assert aggregates[0] == aggregates[1] == (2, 0, 1)


def test_review5_one_human_against_two_journeys_is_also_declared():
    """Un humano frente a dos recorridos indistinguibles: la pareja existe pero
    no es firme — no_evaluable sin déficit, porque el humano sí tiene recorrido."""
    from carcounter.evaluation_variant import evaluate_variant
    from tests.test_independent_evaluation import ref_row, journey, obs_rows, read_reference_rows
    reference_rows = read_reference_rows([
        ref_row("H1", 100, exit_frame=200, puntos_control="140:30:10;150:30:10"),
    ])
    journeys = [journey(1, 100, exit_frame=200), journey(2, 101, exit_frame=200)]
    rows = obs_rows(1, range(95, 210), x=31, y=11) + obs_rows(2, range(95, 210), x=31, y=11, track_id=99)
    result = evaluate_variant(reference_rows, journeys, rows)
    record = result["vehicles"][0]
    assert record["status"] == "no_evaluable"
    assert record["pairing_ambiguous"]
    assert "deficit_empates" not in result["counts"]
