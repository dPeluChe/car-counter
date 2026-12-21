"""Regresiones del tercer review del evaluador (TODO-052).

Cada caso reproduce una reproducción exacta del informe: emparejamiento sin
asignaciones forzadas, empates invariantes al orden, proximidad espacial vs
anomalías, veredicto de enlaces con identidad a ambos lados, integridad de
insumos y niveles de resultado. Los casos sintéticos del ZIP del reviewer
viven en tests/fixtures/review3_casos.json.
"""

import csv
import json

from scripts.evaluate_independent_minute import main as evaluate_main
from carcounter.evaluation_links import evaluate_recovery_links, recovery_post_link_frames
from carcounter.evaluation_variant import evaluate_variant
from tests.report_fixtures import complete_report, embed_report, open_journey
from tests.test_evaluator_review_regressions import (
    _complete_criteria, _evaluation_fixture, ref_row, write_reference)




# --- Tercer review, punto 4: emparejamiento sin asignaciones forzadas ---

def _review3_case(name):
    """Los casos exactos del ZIP del tercer review, embebidos como contrato."""
    import json
    from pathlib import Path
    fixture = Path(__file__).parent / "fixtures" / "review3_casos.json"
    return json.loads(fixture.read_text(encoding="utf-8"))[name]


def test_review3_forced_assignment_never_sacrifices_the_verified_pair():
    """Caso exacto del reviewer: A entra en 100 X=30, B en 130 X=100; J1 en
    100 X=30 y J2 en 60 X=180. A->J1 tiene error cero y B solo alcanza J1 por
    tiempo. El resultado correcto: A emparejado con J1 y B sin pareja."""
    case = _review3_case("asignacion_forzada")
    result = evaluate_variant(case["humanos"], case["recorridos"], case["observaciones"])
    by_key = {v["key"]: v for v in result["vehicles"]}
    assert by_key["A"]["status"] == "emparejado"
    assert by_key["A"]["journey_number"] == 1
    assert by_key["B"]["status"] in ("omitido", "no_evaluable")
    assert by_key["B"].get("journey_number") is None


def test_review3_permuting_rows_never_changes_metrics():
    """Los casos orden_AB y orden_BA del ZIP deben producir los mismos
    resultados: las métricas no dependen del orden de las filas."""
    ab = _review3_case("orden_AB")
    ba = _review3_case("orden_BA")
    result_ab = evaluate_variant(ab["humanos"], ab["recorridos"], ab["observaciones"])
    result_ba = evaluate_variant(ba["humanos"], ba["recorridos"], ba["observaciones"])
    def signature(result):
        return sorted((v["key"], v["status"], v.get("destination_check"))
                      for v in result["vehicles"])
    assert signature(result_ab) == signature(result_ba)


def test_review3_indistinguishable_tie_is_reported_ambiguity_not_a_coin_flip():
    """Dos trayectorias idénticas con destinos distintos: la pareja verificada
    es indistinguible y queda no evaluable en vez de salir al azar. El segundo
    humano, a 50 px de ambas, es vehiculo_distinto sin ambigüedad: su veredicto
    no depende de cuál recorrido ajeno se le compare."""
    case = _review3_case("orden_AB")
    result = evaluate_variant(case["humanos"], case["recorridos"], case["observaciones"])
    by_key = {v["key"]: v for v in result["vehicles"]}
    assert by_key["A"]["status"] == "no_evaluable"
    assert "empate" in by_key["A"].get("reason", "")
    assert by_key["B"]["status"] == "vehiculo_distinto"


def test_review3_close_vehicles_are_spatial_compatibility_not_anomalies():
    """Dos vehículos a 5 px con tolerancia 6 y parejas óptimas perfectas:
    cero duplicados y cero uniones; la verificación cruzada es compatibilidad
    espacial reportada como información."""
    case = _review3_case("cercanos")
    result = evaluate_variant(case["humanos"], case["recorridos"], case["observaciones"])
    statuses = sorted(v["status"] for v in result["vehicles"])
    assert statuses == ["emparejado", "emparejado"]
    assert result["duplicates"] == []
    assert result["unions"] == []
    assert len(result["spatial_compatibilities"]) > 0


def test_review3_real_duplicate_still_confirmed_when_unexplained():
    """Un segundo recorrido sin pareja propia que verifica los mismos
    controles sigue siendo evidencia de duplicado."""
    case = _review3_case("cercanos")
    # quitar el segundo vehículo humano: el recorrido 2 queda sin explicación
    result = evaluate_variant(case["humanos"][:1], case["recorridos"], case["observaciones"])
    assert len(result["duplicates"]) == 1


# --- Tercer review, punto 5: veredicto de enlaces con identidad a ambos lados ---

def _points(frames, segment=None):
    return [{"frame": frame, "covered": True, "error_px": 1.0, "within": True,
             "segment": segment} for frame in frames]


def _recovery_points(frames, link_frame=180):
    """Puntos del evaluador real: original antes del enlace, aceptado después."""
    return _points(frames[:1], "original") + [
        {**point, "segment": "association_accepted"} for point in _points(frames[1:])]


def _link_fixture(*, base_status="emparejado", recovery_status="emparejado",
                  base_key="A", recovery_key="A", covered=(150, 200), link_frame=180,
                  base_control_state="verificado", base_points=None):
    report = {"mode": "recovery", "associations": [{"journey_number": 1, "decision": "accepted", "applied": True,
         "ended_track": 10, "candidate_track": 2}]}
    base = {"vehicles": [{
        "key": base_key, "journey_number": 1, "status": base_status,
        "destination_check": "salida_ausente",
        "control_check": {"state": base_control_state, "covered_frames": list(covered),
                          "points": _points(covered) if base_points is None else base_points},
    }]}
    recovery = {"vehicles": [{
        "key": recovery_key, "journey_number": 1, "status": recovery_status,
        "destination_check": "correcto",
        "control_check": {"state": "verificado", "covered_frames": list(covered),
                          "points": _recovery_points(covered, link_frame)},
    }]}
    frames = {1: link_frame} if link_frame is not None else {}
    return evaluate_recovery_links(report, base, recovery, post_link_frames=frames)


def test_review3_contradicted_identity_in_base_never_credits_consistent_recovery():
    """Caso `contradiccion` del ZIP: base vehiculo_distinto con la misma clave
    y recuperación emparejada con destino correcto no puede ser consistente."""
    verdicts = _link_fixture(base_status="vehiculo_distinto", base_control_state="fallido")
    assert verdicts[1]["verdict"] != "consistente"
    assert verdicts[1]["verdict"] == "no_evaluable"
    assert "contradicha" in verdicts[1]["reason"]


def test_review3_base_without_evidence_never_credits_consistent_recovery():
    """Base no_evaluable sin ningún control pre-enlace verificado: la falta de
    cobertura se distingue de la contradicción y tampoco acredita."""
    verdicts = _link_fixture(base_status="no_evaluable", base_points=[
        {"frame": 150, "covered": False}, {"frame": 200, "covered": False}])
    assert verdicts[1]["verdict"] == "no_evaluable"
    assert "contradicha" not in verdicts[1]["reason"]
    assert "previa al enlace" in verdicts[1]["reason"]


def test_review3_interrupted_base_with_pre_link_evidence_can_credit_consistent_recovery():
    """El caso real del primer minuto: la base está interrumpida (no_evaluable
    por cobertura) pero el control pre-enlace quedó verificado; con control
    posterior verificado en la recuperación el enlace es consistente."""
    verdicts = _link_fixture(base_status="no_evaluable", base_points=[
        {"frame": 150, "covered": True, "error_px": 1.0, "within": True, "segment": "original"},
        {"frame": 200, "covered": False}])
    assert verdicts[1]["verdict"] == "consistente"


def test_review3_pre_link_only_controls_never_accredit_post_link_continuity():
    """Controles únicamente anteriores al enlace: no acreditan la continuidad."""
    verdicts = _link_fixture(covered=(150, 160), link_frame=180)
    assert verdicts[1]["verdict"] == "no_evaluable"
    assert "continuidad posterior" in verdicts[1]["reason"]


def test_review3_consistent_link_requires_post_link_control_and_is_then_granted():
    verdicts = _link_fixture(covered=(150, 200), link_frame=180)
    assert verdicts[1]["verdict"] == "consistente"


def test_review3_refuted_alternatives_do_not_count_as_ambiguity():
    """Un candidato temporal adicional cuyos controles lo descartan no es ambigüedad."""
    report = {"mode": "recovery", "associations": [{"journey_number": 1, "decision": "accepted", "applied": True,
         "ended_track": 10, "candidate_track": 2}]}
    record = {
        "key": "A", "journey_number": 1, "status": "emparejado",
        "destination_check": "correcto",
        "control_check": {"state": "verificado", "covered_frames": [150, 200],
                          "points": _recovery_points((150, 200))},
        "alternatives": [{"journey_number": 7, "control_state": "fallido", "frame_delta": 3}],
    }
    base = {"vehicles": [dict(record, destination_check="salida_ausente",
                              control_check={"state": "verificado", "covered_frames": [150],
                                             "points": _points((150,), "original")})]}
    verdicts = evaluate_recovery_links(report, base, {"vehicles": [record]},
                                       post_link_frames={1: 180})
    assert verdicts[1]["verdict"] == "consistente"


def test_review3_unrefuted_alternative_is_declared_ambiguity():
    record = {
        "key": "A", "journey_number": 1, "status": "emparejado",
        "destination_check": "correcto",
        "control_check": {"state": "verificado", "covered_frames": [150, 200],
                          "points": _recovery_points((150, 200))},
        "alternatives": [{"journey_number": 7, "control_state": "cobertura_insuficiente", "frame_delta": 3}],
    }
    report = {"mode": "recovery", "associations": [{"journey_number": 1, "decision": "accepted", "applied": True,
         "ended_track": 10, "candidate_track": 2}]}
    base = {"vehicles": [dict(record, destination_check="salida_ausente",
                              control_check={"state": "verificado", "covered_frames": [150],
                                             "points": _points((150,), "original")})]}
    verdicts = evaluate_recovery_links(report, base, {"vehicles": [record]},
                                       post_link_frames={1: 180})
    assert verdicts[1]["verdict"] == "no_evaluable"
    assert "ambig" in verdicts[1]["reason"]


def test_review3_recovery_positions_contradicting_identity_refute_the_link():
    verdicts = _link_fixture(recovery_status="vehiculo_distinto")
    assert verdicts[1]["verdict"] == "refutado"


def test_review3_destination_verdict_published_separately_from_link_verdict():
    verdicts = _link_fixture()
    assert "destination" in verdicts[1]
    assert verdicts[1]["destination"]["base_check"] == "salida_ausente"
    assert verdicts[1]["destination"]["recovery_check"] == "correcto"
    assert verdicts[1]["destination"]["improved"] is True


def test_review3_post_link_frames_from_real_accepted_rows():
    rows = [
        {"kind": "numbered", "journey_number": "14", "frame": "1800"},
        {"kind": "association_accepted", "journey_number": "14", "frame": "1825"},
        {"kind": "association_accepted", "journey_number": "14", "frame": "1826"},
        {"kind": "association_rejected", "journey_number": "", "frame": "1900"},
    ]
    assert recovery_post_link_frames(rows) == {14: 1825}


# --- Tercer review, puntos 6 y 7: integridad de insumos y niveles ---

def _recovery_variant(tmp_path, package_path, observations, *, accepted=()):
    """Paquete derivado y observaciones con tramos aceptados coherentes."""
    base = json.loads(package_path.read_text(encoding="utf-8"))
    base["run"]["derivation"] = {
        "parent_run_id": base["run"]["run_id"], "mode": "recovery", "settings": {},
        "associations": [
            {"journey_number": number, "track_id": 10, "ended_track": 10, "candidate_track": candidate, "applied": True,
             "decision": "accepted"}
            for number, candidate in accepted],
    }
    base["recovery"] = {
        "mode": "recovery", "settings": {}, "original_totals": base.get("totals"),
        "associations": base["run"]["derivation"]["associations"]}
    recovery_package = tmp_path / "recorridos-recuperados.json"
    recovery_package.write_text(json.dumps(base), encoding="utf-8")
    with observations.open("a", encoding="utf-8") as stream:
        for _number, candidate in accepted:
            stream.write(f"{base['run']['run_id']},25,124,{candidate},,,80,30,70,20,90,40,car\n")
    lines = observations.read_text(encoding="utf-8").splitlines()
    header, rows = lines[0], lines[1:-len(accepted) or None]
    for number, candidate in accepted:
        rows.append(f"{base['run']['run_id']},25,124,{candidate},{number},association_accepted,"
                    f"80,30,70,20,90,40,car")
    recovery_observations = tmp_path / "observaciones-recuperadas.csv"
    recovery_observations.write_text("\n".join([header] + rows) + "\n", encoding="utf-8")
    return recovery_package, recovery_observations


def test_review3_foreign_recovery_report_is_rejected_even_sharing_base_run(tmp_path):
    """Reproducción exacta del reviewer: reporte de otra recuperación aunque
    la corrida base sea la misma. Los enlaces del reporte no corresponden a
    los tramos aceptados de las observaciones."""
    reference, package_path, observations = _evaluation_fixture(tmp_path)
    recovery_package, recovery_observations = _recovery_variant(
        tmp_path, package_path, observations, accepted=[(1, 951)])
    foreign_report = tmp_path / "reporte-ajeno.json"
    foreign_report.write_text(json.dumps({"mode": "recovery", "settings": {}, "associations": [
        {"journey_number": 7, "ended_track": 10, "candidate_track": 444, "applied": True, "decision": "accepted"},
    ]}), encoding="utf-8")
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--recovery-package", str(recovery_package),
        "--recovery-observations", str(recovery_observations),
        "--recovery-report", str(foreign_report),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 2
    assert not (tmp_path / "eval" / "evaluacion.json").exists()


def test_review3_empty_recovery_report_rejected_when_rows_have_accepted_links(tmp_path):
    """Reporte sin enlaces aceptados pero observaciones con tramos aceptados:
    no corresponden, se rechaza."""
    reference, package_path, observations = _evaluation_fixture(tmp_path)
    recovery_package, recovery_observations = _recovery_variant(
        tmp_path, package_path, observations, accepted=[(1, 951)])
    empty_report = tmp_path / "reporte-vacio.json"
    empty_report.write_text(json.dumps({"mode": "recovery", "settings": {}, "associations": []}), encoding="utf-8")
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--recovery-package", str(recovery_package),
        "--recovery-observations", str(recovery_observations),
        "--recovery-report", str(empty_report),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 2


def _provenance_report(tmp_path, package_path, observations, associations,
                       recovery_package=None, recovery_observations=None):
    """Reporte con la procedencia que registra la herramienta corregida."""
    import hashlib, json as _json
    package = _json.loads(package_path.read_text(encoding="utf-8"))
    payload = {
        "mode": "recovery", "settings": {}, "associations": associations,
        "inputs": {
            "run_id": (package.get("run") or {}).get("run_id") or "",
            "observations_sha256": hashlib.sha256(observations.read_bytes()).hexdigest(),
            "journey_package_sha256": hashlib.sha256(package_path.read_bytes()).hexdigest(),
        },
    }
    recovered = _json.loads(recovery_package.read_text(encoding="utf-8"))["events"] \
        if recovery_package is not None else None
    payload = complete_report(payload, package, recovered)
    if recovery_package is not None and recovery_observations is not None:
        embed_report(recovery_package, payload)
        payload["outputs"] = {
            "observations_sha256": hashlib.sha256(recovery_observations.read_bytes()).hexdigest(),
            "journey_package_sha256": hashlib.sha256(recovery_package.read_bytes()).hexdigest(),
        }
    report = tmp_path / "report.json"
    report.write_text(_json.dumps(payload), encoding="utf-8")
    return report


def test_review3_matching_report_and_rows_pass_correspondence(tmp_path):
    reference, package_path, observations = _evaluation_fixture(tmp_path)
    recovery_package, recovery_observations = _recovery_variant(
        tmp_path, package_path, observations, accepted=[(1, 951)])
    open_journey(package_path)
    report = _provenance_report(tmp_path, package_path, observations, [
        {"journey_number": 1, "track_id": 10, "ended_track": 10, "candidate_track": 951, "applied": True, "decision": "accepted"},
    ], recovery_package=recovery_package, recovery_observations=recovery_observations)
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--recovery-package", str(recovery_package),
        "--recovery-observations", str(recovery_observations),
        "--recovery-report", str(report),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 0


def test_review3_truncated_one_row_observations_are_rejected(tmp_path):
    """Reproducción exacta del reviewer: los CSV recortados a una fila no
    pueden pasar como insumos de la evaluación."""
    reference, package_path, observations = _evaluation_fixture(tmp_path)
    lines = observations.read_text(encoding="utf-8").splitlines()
    truncated = tmp_path / "observaciones-recortadas.csv"
    truncated.write_text("\n".join(lines[:2]) + "\n", encoding="utf-8")
    # el recorrido 1 sale en el cuadro 25 y el CSV termina en el 1: recortado
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(truncated),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 2
    assert not (tmp_path / "eval" / "evaluacion.json").exists()


def test_review3_truncated_csv_missing_journeys_is_rejected(tmp_path):
    """Recorte real: paquete con dos recorridos y observaciones que solo
    cubren uno — el archivo está recortado o es ajeno."""
    reference, package_path, observations = _evaluation_fixture(tmp_path)
    package = json.loads(package_path.read_text(encoding="utf-8"))
    package["journeys"].append({"journey_number": 2, "track_id": 20, "admission_frame": 1,
                                "exit_destination": "Sur", "exit_frame": 25,
                                "status": "exit_counted", "access": "Oeste", "group": "ligeros"})
    package_path.write_text(json.dumps(package), encoding="utf-8")
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 2


def test_review3_empty_reference_template_is_a_hard_error(tmp_path):
    """Reproducción del reviewer: la plantilla vacía no puede evaluarse."""
    reference, package_path, observations = _evaluation_fixture(tmp_path)
    empty_reference = tmp_path / "referencia-vacia.csv"
    empty_reference.write_text(reference.read_text(encoding="utf-8").splitlines()[0] + "\n",
                               encoding="utf-8")
    code = evaluate_main([
        "--reference", str(empty_reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 2
    assert not (tmp_path / "eval" / "evaluacion.json").exists()


def test_review3_empty_criteria_document_is_never_verified(tmp_path):
    """Reproducción del reviewer: un documento de criterios vacío no puede
    marcarse verificado y el resultado queda en simulación."""
    reference, package_path, observations = _evaluation_fixture(tmp_path)
    criteria = tmp_path / "criterios.json"
    criteria.write_text(json.dumps({"schema_version": 1}), encoding="utf-8")
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--frozen-criteria", str(criteria),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 0
    payload = json.loads((tmp_path / "eval" / "evaluacion.json").read_text(encoding="utf-8"))
    assert payload["frozen_criteria"]["verificado"] is False
    assert payload["frozen_criteria"]["incompleto"]
    assert payload["resultado"]["nivel"] == "provisional"
    assert any("simulación" in reason or "incompleto" in reason
               for reason in payload["resultado"]["razones"])


def test_review3_evaluation_manifest_records_hashes_rows_and_associations(tmp_path):
    """El manifiesto de la evaluación lleva huellas, conteos y asociaciones."""
    reference, package_path, observations = _evaluation_fixture(tmp_path)
    recovery_package, recovery_observations = _recovery_variant(
        tmp_path, package_path, observations, accepted=[(1, 951)])
    open_journey(package_path)
    report = _provenance_report(tmp_path, package_path, observations, [
        {"journey_number": 1, "track_id": 10, "ended_track": 10, "candidate_track": 951, "applied": True, "decision": "accepted"},
    ], recovery_package=recovery_package, recovery_observations=recovery_observations)
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--recovery-package", str(recovery_package),
        "--recovery-observations", str(recovery_observations),
        "--recovery-report", str(report),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 0
    payload = json.loads((tmp_path / "eval" / "evaluacion.json").read_text(encoding="utf-8"))
    manifest = payload["manifest"]
    import hashlib
    assert manifest["reference"]["sha256"] == hashlib.sha256(reference.read_bytes()).hexdigest()
    assert manifest["base_observations"]["rows"] == 30
    assert manifest["recovery_observations"]["rows"] == 30
    assert manifest["recovery_report"]["accepted_associations"] == [[1, 951]]
    assert manifest["reference_rows"] == 1


def test_review3_evaluation_never_overwrites_a_previous_one(tmp_path):
    """La evaluación es evidencia: reejecutar en el mismo directorio se rechaza."""
    reference, package_path, observations = _evaluation_fixture(tmp_path)
    args = [
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--output-dir", str(tmp_path / "eval")]
    assert evaluate_main(args) == 0
    assert evaluate_main(args) == 2
    assert evaluate_main(args + ["--overwrite"]) == 0

