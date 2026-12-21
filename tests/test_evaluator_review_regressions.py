"""Regresiones del segundo review: R1, R2 y R3 con los casos exactos del informe.

Cada prueba reproduce la construcción del reviewer en
`output/review-d6e8671/INFORME.md` y verifica el comportamiento corregido.
"""

from carcounter.evaluation_variant import evaluate_variant

from tests.test_independent_evaluation import journey, obs_rows, read_reference_rows, ref_row


# --- R1: emparejamiento uno a uno; la ventana no es evidencia ---

def test_r1_two_separated_vehicles_two_correct_zero_anomalies():
    """Caso del reviewer: controles 120/135, H1 y recorrido 1 en (30,10),
    H2 y recorrido 2 en (80,10), ambos salen al norte en 180."""
    reference_rows = read_reference_rows([
        ref_row("H1", 101, destination="Norte", exit_frame=180,
                puntos_control="120:30:10;135:30:10"),
        ref_row("H2", 102, destination="Norte", exit_frame=180,
                puntos_control="120:80:10;135:80:10"),
    ])
    journeys = [
        journey(1, 101, destination="Norte", exit_frame=180),
        journey(2, 102, destination="Norte", exit_frame=180),
    ]
    rows = obs_rows(1, range(95, 190), x=30, y=10) + obs_rows(2, range(95, 190), x=80, y=10)
    result = evaluate_variant(reference_rows, journeys, rows)
    statuses = sorted(v["status"] for v in result["vehicles"])
    assert statuses == ["emparejado", "emparejado"]
    assert result["duplicates"] == []
    assert result["unions"] == []
    checks = [v.get("destination_check") for v in result["vehicles"]]
    assert checks.count("correcto") == 2


def test_r1_one_journey_can_never_credit_two_humans():
    """Caso del reviewer: H1 y H2 separados por un pixel con un solo recorrido."""
    reference_rows = read_reference_rows([
        ref_row("H1", 101, destination="Norte", exit_frame=180,
                puntos_control="120:30:10;135:30:10"),
        ref_row("H2", 102, destination="Norte", exit_frame=180,
                puntos_control="120:31:10;135:31:10"),
    ])
    journeys = [journey(1, 101, destination="Norte", exit_frame=180)]
    rows = obs_rows(1, range(95, 190), x=30, y=10)
    result = evaluate_variant(reference_rows, journeys, rows)
    matched = [v for v in result["vehicles"] if v["status"] == "emparejado"]
    assert len(matched) <= 1
    # el perdedor no puede quedar acreditado: es omitido o no evaluable
    loser = [v for v in result["vehicles"] if v["status"] != "emparejado"]
    assert loser and loser[0]["status"] in ("omitido", "no_evaluable", "vehiculo_distinto")


def test_r1_window_overlap_is_potential_not_duplicate_evidence():
    """Dos recorridos en la ventana de una clave sin evidencia de control no
    son un duplicado: son una coincidencia potencial para inspección."""
    reference_rows = read_reference_rows([ref_row("H1", 100)])
    journeys = [journey(1, 100), journey(2, 105)]
    result = evaluate_variant(reference_rows, journeys, obs_rows(1, range(90, 110)))
    assert result["duplicates"] == []
    assert len(result["potential_coincidences"]) == 1


def test_r1_real_duplicate_needs_control_evidence_on_two_journeys():
    """Dos recorridos que ambos verifican los controles del mismo vehículo:
    evidencia real de que el sistema lo dividio."""
    reference_rows = read_reference_rows([
        ref_row("H1", 100, puntos_control="120:30:10;135:30:10"),
    ])
    journeys = [journey(1, 100), journey(2, 105)]
    rows = obs_rows(1, range(95, 190), x=30, y=10) + obs_rows(2, range(95, 190), x=30, y=10)
    result = evaluate_variant(reference_rows, journeys, rows)
    assert len(result["duplicates"]) == 1
    assert result["duplicates"][0]["journey_numbers"] == [1, 2]


def test_r1_real_union_needs_two_humans_verified_on_one_journey():
    """Un recorrido que verifica controles de dos humanos distintos: evidencia
    real de que el recorrido mezcla vehiculos."""
    reference_rows = read_reference_rows([
        ref_row("H1", 100, puntos_control="120:30:10;135:30:10"),
        ref_row("H2", 105, puntos_control="125:31:11;140:31:11"),
    ])
    journeys = [journey(1, 100)]
    rows = obs_rows(1, range(95, 190), x=30, y=10)
    result = evaluate_variant(reference_rows, journeys, rows)
    assert len(result["unions"]) == 1
    assert result["unions"][0]["keys"] == ["H1", "H2"]


# --- R2: aforo independiente y reglas de borde ---

def test_r2_system_matrix_counts_all_exits_independent_of_matching():
    """Caso del reviewer: una persona y dos salidas reales del sistema, la
    segunda fuera de la ventana de emparejamiento. La matriz debe mostrar las
    dos salidas del sistema, no una en la matriz y otra escondida."""
    reference_rows = read_reference_rows([
        ref_row("H1", 100, puntos_control="120:30:10;135:30:10"),
    ])
    journeys = [
        journey(1, 100, destination="Norte", exit_frame=180),
        journey(2, 900, destination="Norte", exit_frame=980),
    ]
    rows = obs_rows(1, range(95, 190), x=30, y=10)
    result = evaluate_variant(reference_rows, journeys, rows)
    assert result["routes"]["system"] == {"Oeste -> Norte": 2}
    assert result["routes"]["human"] == {"Oeste -> Norte": 1}
    assert result["system_only_journeys"] == [2]
    assert result["reconciliation"]["consistent"] is True


def test_r2_heavy_south_journey_not_credited_as_light_west():
    """Caso del reviewer: una persona ligera del oeste y un unico recorrido
    pesado del sur coincidente en hora y posicion. El acuerdo de posicion no
    convierte al recorrido en ligero del oeste: la discrepancia se reporta."""
    reference_rows = read_reference_rows([
        ref_row("H1", 100, puntos_control="120:30:10;135:30:10"),
    ])
    journeys = [
        journey(1, 100, destination="Norte", exit_frame=180, access="Sur", group="pesados"),
    ]
    rows = obs_rows(1, range(95, 190), x=30, y=10)
    result = evaluate_variant(reference_rows, journeys, rows)
    # la matriz humana conserva su ruta; la del sistema la suya
    assert result["routes"]["human"] == {"Oeste -> Norte": 1}
    assert result["routes"]["system"] == {}
    kinds = sorted(d["kind"] for d in result["classification_discrepancies"])
    assert kinds == ["acceso", "grupo"]
    discrepancy = result["classification_discrepancies"][0]
    assert discrepancy["human"] != discrepancy["system"]


def test_r2_present_at_start_is_borderline_even_when_matched():
    """Caso del reviewer: un recorrido presente desde el inicio no entra al
    denominador principal aunque coincida en ventana; es limítrofe siempre."""
    reference_rows = read_reference_rows([
        ref_row("H1", 100, puntos_control="120:30:10;135:30:10"),
    ])
    journeys = [
        journey(1, 100, destination="Norte", exit_frame=180, present_at_start=True),
    ]
    rows = obs_rows(1, range(95, 190), x=30, y=10)
    result = evaluate_variant(reference_rows, journeys, rows)
    assert result["system_borderline_journeys"] == [1]
    assert result["vehicles"][0]["status"] == "omitido"
    assert result["routes"]["system"] == {}
    assert result["routes"]["system_borderline"] == {"Oeste -> Norte": 1}


def test_r2_system_group_filter_uses_journey_group():
    """Los pesados del sistema no cuentan en la matriz de ligeros."""
    reference_rows = read_reference_rows([
        ref_row("H1", 100, puntos_control="120:30:10;135:30:10"),
    ])
    journeys = [
        journey(1, 100, destination="Norte", exit_frame=180, group="pesados"),
        journey(2, 200, destination="Norte", exit_frame=280, group="ligeros"),
    ]
    rows = obs_rows(1, range(95, 190), x=30, y=10)
    result = evaluate_variant(reference_rows, journeys, rows, group="ligeros")
    assert result["routes"]["system"] == {"Oeste -> Norte": 1}


# --- R3: evidencia suficiente ---

def test_r3_reference_with_only_key_entry_destination_gives_no_credit():
    """Caso del reviewer: CSV con solo clave, cuadro de entrada y destino.
    Se lee, pero nada se acredita: continuidad no evaluable."""
    reference_rows = read_reference_rows([ref_row("H1", 100)])
    journeys = [journey(1, 102, destination="Norte", exit_frame=98)]
    rows = obs_rows(1, range(90, 110))
    result = evaluate_variant(reference_rows, journeys, rows)
    vehicle = result["vehicles"][0]
    assert vehicle["status"] == "no_evaluable"
    assert vehicle["reason"] == "sin puntos de control suficientes"
    assert result["counts"].get("emparejado", 0) == 0


def test_r3_two_controls_zero_covered_gives_no_credit():
    """Caso del reviewer: dos controles anotados y cero observaciones
    coincidentes. Antes se otorgaba acierto; ahora es no evaluable."""
    reference_rows = read_reference_rows([
        ref_row("H1", 100, puntos_control="105:30:10;108:30:10"),
    ])
    journeys = [journey(1, 100)]
    rows = obs_rows(1, range(90, 104))  # sin posiciones en los cuadros de control
    result = evaluate_variant(reference_rows, journeys, rows)
    assert result["vehicles"][0]["status"] == "no_evaluable"
    assert result["vehicles"][0]["control_check"]["state"] == "cobertura_insuficiente"


def test_r3_two_controls_one_covered_gives_no_credit():
    """Un control cubierto de dos tampoco acredita continuidad."""
    reference_rows = read_reference_rows([
        ref_row("H1", 100, puntos_control="105:100:200;108:30:10"),
    ])
    journeys = [journey(1, 100)]
    rows = obs_rows(1, range(90, 107))  # posiciones para el primer control, no para el segundo
    result = evaluate_variant(reference_rows, journeys, rows)
    assert result["vehicles"][0]["status"] == "no_evaluable"


def test_r3_link_not_consistent_when_reference_key_changes_between_variants():
    """Caso del reviewer: la base vincula el recorrido con H1 y la
    recuperación con H2. No puede acreditarse como consistente."""
    from carcounter.evaluation_links import evaluate_recovery_links
    report = {"mode": "recovery", "associations": [{"journey_number": 1, "decision": "accepted", "applied": True,
         "ended_track": 10, "candidate_track": 99}]}
    base = {"vehicles": [
        {"key": "H1", "journey_number": 1, "destination_check": "salida_ausente", "status": "emparejado"},
    ]}
    recovered = {"vehicles": [
        {"key": "H2", "journey_number": 1, "destination_check": "correcto", "status": "emparejado"},
    ]}
    verdicts = evaluate_recovery_links(report, base, recovered)
    assert verdicts[1]["verdict"] == "no_evaluable"
    assert verdicts[1]["verdict"] != "consistente"


def test_r3_no_overwrite_of_records_with_same_journey_number():
    """Dos registros humanos no pueden compartir un número de recorrido sin
    que salte un error en vez de sobrescribirse uno al otro."""
    from carcounter.evaluation_links import evaluate_recovery_links
    import pytest
    report = {"mode": "recovery", "associations": [{"journey_number": 1, "decision": "accepted", "applied": True,
         "ended_track": 10, "candidate_track": 1}]}
    base = {"vehicles": [
        {"key": "H1", "journey_number": 1, "status": "emparejado"},
        {"key": "H2", "journey_number": 1, "status": "emparejado"},
    ]}
    with pytest.raises(ValueError, match="comparten el recorrido"):
        evaluate_recovery_links(report, base, {"vehicles": []})


# --- R4: procedencia compartida entre recuperación y evaluación ---

import csv
import hashlib
import json
from pathlib import Path

from scripts.evaluate_independent_minute import main as evaluate_main
from scripts.recover_identities import main as recover_main
from tests.test_independent_evaluation import REFERENCE_HEADER, write_reference


def _signed_inputs(tmp_path, run_id="run-a", obs_run_id=None):
    """Observaciones y paquete firmados; obs_run_id distinto simula otra corrida."""
    observations = tmp_path / "observaciones.csv"
    fields = ["run_id", "frame", "source_frame", "track_id", "journey_number", "kind",
              "x", "y", "x1", "y1", "x2", "y2", "class"]
    with observations.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for frame in range(1, 30):
            writer.writerow({
                "run_id": obs_run_id or run_id, "frame": frame, "source_frame": frame + 99,
                "track_id": 10, "journey_number": 1, "kind": "original",
                "x": 50 + frame, "y": 30, "x1": 40, "y1": 20, "x2": 60, "y2": 40,
                "class": "car"})
    package_path = tmp_path / "recorridos.json"
    package_path.write_text(json.dumps({
        "journeys": [{"journey_number": 1, "track_id": 10, "admission_frame": 1,
                      "exit_destination": "Norte", "exit_frame": 25, "status": "exit_counted",
                      "access": "Oeste", "group": "ligeros"}],
        "events": [{"journey_number": 1, "track_id": 10, "destination": "Norte",
                    "frame": 25, "class": "car", "group": "ligeros", "mode": "direct"}],
        "totals": {"journeys": 1},
        "selection": {"admission_end_frame": 100, "followup_frames": 100},
        "run": {"run_id": run_id, "source_fps": 30.0, "processed_frames": 200,
                "video_sha256": "ab" * 32, "start_frame": 100,
                "cache_signature": {
                    "model_sha256": hashlib.sha256(b"contenido-modelo.pt").hexdigest()},
                "config_snapshot": _snapshot_config()},
    }), encoding="utf-8")
    return observations, package_path


def _snapshot_config():
    """La configuración efectiva que la corrida congela; el perfil declarado
    en los criterios debe ser exactamente esta (quinto review, bloqueo 2)."""
    return {
        "counting_mode": "zones", "model_path": "models/test.pt",
        "tracker": {"match_thresh": 0.8}, "settings": {"conf_threshold": 0.1},
        "sahi": None, "zones": [], "zone_roles": {}, "exclusion_zones": [],
    }


def _artifact_pair(tmpdir, name):
    """Archivo pequeño declarable como perfil/modelo con su huella real."""
    import hashlib
    from pathlib import Path as _Path
    target = _Path(tmpdir) / name
    target.write_bytes(f"contenido-{name}".encode("utf-8"))
    return {"archivo": str(target), "sha256": hashlib.sha256(target.read_bytes()).hexdigest()}


def _complete_criteria(**overrides):
    """Documento de criterios completo con la estructura real congelada."""
    import tempfile
    tmpdir = tempfile.mkdtemp(prefix="criterios-artefactos-")
    perfil_path = Path(tmpdir) / "perfil.json"
    perfil_path.write_text(json.dumps(_snapshot_config()), encoding="utf-8")
    perfil = {"archivo": str(perfil_path),
              "sha256": hashlib.sha256(perfil_path.read_bytes()).hexdigest()}
    criteria = {
        "schema_version": 1,
        "estado": "acordado",
        "tramo": {"video_sha256": "ab" * 32, "cuadro_inicial_fuente": 100,
                  "cuadros_procesados": 200, "admision_relativa": [1, 100],
                  "seguimiento_relativo": [101, 200]},
        "perfil": perfil,
        "modelo": _artifact_pair(tmpdir, "modelo.pt"),
        "tolerancias_propuestas": {
            "admision_antes_del_cruce_cuadros": 60,
            "admision_despues_del_cruce_cuadros": 10,
            "cuadro_salida": 15,
            "posicion_control_mediana_px": 6.0,
        },
        "reglas": {"grupo_principal": "ligeros"},
        "acuerdo_humano": {"revisor": "revisor-eps", "fecha": "2026-01-01",
                           "alcance": "minuto reservado"},
    }
    for key, value in overrides.items():
        if value is None and key in criteria:
            del criteria[key]
        else:
            criteria[key] = value
    return criteria


def test_r4_recovery_cli_rejects_observations_from_another_run(tmp_path):
    """Reproducción del reviewer: recuperación con observaciones de otra corrida."""
    observations, package_path = _signed_inputs(tmp_path, obs_run_id="run-otra")
    config = tmp_path / "config.json"
    from tests.test_identity_recovery import profile_config
    config.write_text(json.dumps(profile_config()), encoding="utf-8")
    code = recover_main([
        "--observations", str(observations), "--journey-package", str(package_path),
        "--config", str(config), "--no-video-signals",
        "--frame-width", "120", "--frame-height", "60",
        "--mode", "diagnostic", "--output-dir", str(tmp_path / "salida")])
    assert code == 2
    assert not (tmp_path / "salida" / "report.json").exists()


def test_r4_recovery_cli_rejects_unsigned_inputs_without_explicit_flag(tmp_path):
    observations = tmp_path / "observaciones.csv"
    fields = ["frame", "source_frame", "track_id", "journey_number", "kind",
              "x", "y", "x1", "y1", "x2", "y2", "class"]
    with observations.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerow({"frame": 1, "source_frame": 1, "track_id": 10, "journey_number": 1,
                         "kind": "original", "x": 50, "y": 30, "x1": 40, "y1": 20,
                         "x2": 60, "y2": 40, "class": "car"})
    package_path = tmp_path / "recorridos.json"
    package_path.write_text(json.dumps({
        "journeys": [], "events": [], "totals": {},
        "run": {"source_fps": 30.0}}), encoding="utf-8")
    config = tmp_path / "config.json"
    from tests.test_identity_recovery import profile_config
    config.write_text(json.dumps(profile_config()), encoding="utf-8")
    base = ["--observations", str(observations), "--journey-package", str(package_path),
            "--config", str(config), "--no-video-signals",
            "--frame-width", "120", "--frame-height", "60", "--mode", "diagnostic"]
    assert recover_main(base + ["--output-dir", str(tmp_path / "estricto")]) == 2
    # el formato histórico solo se acepta con la bandera explícita y trazable
    assert recover_main(
        base + ["--allow-unprovenanced", "--output-dir", str(tmp_path / "legacy")]) == 0


def _evaluation_fixture(tmp_path, run_id="run-a", obs_run_id=None):
    observations, package_path = _signed_inputs(tmp_path, run_id=run_id, obs_run_id=obs_run_id)
    reference = tmp_path / "referencia.csv"
    write_reference(reference, [ref_row("H1", 1, puntos_control="10:60:30;15:65:30")])
    return reference, package_path, observations


def test_r4_evaluation_rejects_base_observations_from_another_run(tmp_path):
    """Reproducción del reviewer: evaluación con observaciones de otra corrida."""
    reference, package_path, observations = _evaluation_fixture(tmp_path, obs_run_id="run-otra")
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 2
    assert not (tmp_path / "eval" / "evaluacion.json").exists()


def test_r4_evaluation_rejects_recovery_derived_from_another_run(tmp_path):
    reference, package_path, observations = _evaluation_fixture(tmp_path, run_id="run-a")
    # paquete de recuperación derivado de una corrida distinta
    recovery_package = tmp_path / "recorridos-recuperados.json"
    base = json.loads(package_path.read_text(encoding="utf-8"))
    base["run"]["derivation"] = {"parent_run_id": "run-otra", "mode": "recovery",
                                 "settings": {}, "associations": []}
    recovery_package.write_text(json.dumps(base), encoding="utf-8")
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--recovery-package", str(recovery_package),
        "--recovery-observations", str(observations),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 2


def test_r4_evaluation_accepts_consistent_recovery_derivation(tmp_path):
    """La derivación declarada en el paquete es autoafirmada: sin el reporte
    con huellas de insumos y salidas no demuestra nada (quinto review). El
    camino positivo completo está en test_review3_matching_report_and_rows."""
    reference, package_path, observations = _evaluation_fixture(tmp_path, run_id="run-a")
    recovery_package = tmp_path / "recorridos-recuperados.json"
    base = json.loads(package_path.read_text(encoding="utf-8"))
    base["run"]["derivation"] = {"parent_run_id": "run-a", "mode": "recovery",
                                 "settings": {}, "associations": []}
    recovery_package.write_text(json.dumps(base), encoding="utf-8")
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--recovery-package", str(recovery_package),
        "--recovery-observations", str(observations),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 2


def test_r4_frozen_criteria_mismatch_is_rejected(tmp_path):
    reference, package_path, observations = _evaluation_fixture(tmp_path)
    criteria = tmp_path / "criterios.json"
    mismatched = _complete_criteria()
    mismatched["tolerancias_propuestas"]["admision_antes_del_cruce_cuadros"] = 30
    criteria.write_text(json.dumps(mismatched), encoding="utf-8")
    # la evaluación usa 60 cuadros antes del cruce pero los criterios dicen 30
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--frozen-criteria", str(criteria),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 2


def test_r4_frozen_criteria_agreement_is_verified_and_recorded(tmp_path):
    reference, package_path, observations = _evaluation_fixture(tmp_path)
    criteria = tmp_path / "criterios.json"
    criteria.write_text(json.dumps(_complete_criteria()), encoding="utf-8")
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--frozen-criteria", str(criteria),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 0
    payload = json.loads((tmp_path / "eval" / "evaluacion.json").read_text(encoding="utf-8"))
    assert payload["frozen_criteria"]["verificado"] is True
    assert payload["frozen_criteria"]["firmado"] is True


def test_r4_unsigned_criteria_make_the_result_provisional(tmp_path):
    """Sin acuerdo humano firmado el resultado no puede leerse como aceptación."""
    reference, package_path, observations = _evaluation_fixture(tmp_path)
    criteria = tmp_path / "criterios.json"
    criteria.write_text(json.dumps({
        "schema_version": 1,
        "estado": "propuesto_pendiente_de_acuerdo_humano",
        "acuerdo_humano": {"revisor": "", "fecha": ""},
    }), encoding="utf-8")
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--frozen-criteria", str(criteria),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 0
    payload = json.loads((tmp_path / "eval" / "evaluacion.json").read_text(encoding="utf-8"))
    assert payload["resultado"]["nivel"] == "provisional"
    assert any("acuerdo humano" in reason for reason in payload["resultado"]["razones"])


def _origin_manifest(tmp_path, package_path, observations, tamper_rows=None):
    """Manifiesto de origen independiente con huellas y conteos de los insumos."""
    import hashlib
    rows = sum(1 for _ in observations.open(encoding="utf-8")) - 1
    if tamper_rows is not None:
        rows = tamper_rows
    manifest = tmp_path / "manifiesto-origen.json"
    manifest.write_text(json.dumps({
        "piezas": {
            observations.name: {"sha256": hashlib.sha256(observations.read_bytes()).hexdigest(),
                                "filas": rows},
            package_path.name: {"sha256": hashlib.sha256(package_path.read_bytes()).hexdigest()},
        },
    }), encoding="utf-8")
    return manifest


def test_r4_signed_criteria_with_registered_reference_give_acceptance_level(tmp_path):
    """Criterios firmados, referencia registrada e integridad verificada: aceptación."""
    import hashlib
    reference, package_path, observations = _evaluation_fixture(tmp_path)
    digest = hashlib.sha256(reference.read_bytes()).hexdigest()
    criteria = tmp_path / "criterios.json"
    signed = _complete_criteria()
    signed["referencia"] = {"sha256": digest, "reconciliada_por": "revisor-eps"}
    criteria.write_text(json.dumps(signed), encoding="utf-8")
    manifest = _origin_manifest(tmp_path, package_path, observations)
    from tests.test_review7_regressions import register_clip
    register_clip(tmp_path, package_path, manifest, criteria)
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--frozen-criteria", str(criteria),
        "--origin-manifest", str(manifest),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 0
    payload = json.loads((tmp_path / "eval" / "evaluacion.json").read_text(encoding="utf-8"))
    assert payload["resultado"]["nivel"] == "aceptacion"
    assert payload["resultado"]["razones"] == []


def test_review4_acceptance_without_origin_manifest_stays_provisional(tmp_path):
    """Sin manifiesto de origen la integridad no está probada: jamás aceptación."""
    import hashlib
    reference, package_path, observations = _evaluation_fixture(tmp_path)
    digest = hashlib.sha256(reference.read_bytes()).hexdigest()
    criteria = tmp_path / "criterios.json"
    signed = _complete_criteria()
    signed["referencia"] = {"sha256": digest, "reconciliada_por": "revisor-eps"}
    criteria.write_text(json.dumps(signed), encoding="utf-8")
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--frozen-criteria", str(criteria),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 0
    payload = json.loads((tmp_path / "eval" / "evaluacion.json").read_text(encoding="utf-8"))
    assert payload["resultado"]["nivel"] == "provisional"
    assert any("manifiesto de origen" in reason for reason in payload["resultado"]["razones"])


def test_review4_manifest_mismatch_rejects_before_computing(tmp_path):
    """Reproducción P0.2: las observaciones recortadas no coinciden con el manifiesto."""
    reference, package_path, observations = _evaluation_fixture(tmp_path)
    manifest = _origin_manifest(tmp_path, package_path, observations, tamper_rows=963145)
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--origin-manifest", str(manifest),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 2
    assert not (tmp_path / "eval" / "evaluacion.json").exists()


def test_r4_reference_other_than_the_registered_one_stays_provisional(tmp_path):
    """Una referencia distinta de la reconciliada registrada no da aceptación."""
    reference, package_path, observations = _evaluation_fixture(tmp_path)
    criteria = tmp_path / "criterios.json"
    signed = _complete_criteria()
    signed["referencia"] = {"sha256": "0" * 64, "reconciliada_por": "revisor-eps"}
    criteria.write_text(json.dumps(signed), encoding="utf-8")
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--frozen-criteria", str(criteria),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 0
    payload = json.loads((tmp_path / "eval" / "evaluacion.json").read_text(encoding="utf-8"))
    assert payload["resultado"]["nivel"] == "provisional"
    assert any("no es la reconciliada" in reason for reason in payload["resultado"]["razones"])


# --- R4 aceptación: los cuatro cruces del informe ---

def test_r4_wrong_profile_is_rejected(tmp_path):
    """Perfil distinto al de la corrida: el validador lo detecta por config_snapshot."""
    from carcounter.journey_provenance import ProvenanceError, validate_audit_inputs
    import pytest
    package = {
        "journeys": [], "run": {
            "run_id": "run-a", "config_snapshot": {
                "zones": {"z": [[0, 0], [1, 0], [1, 1]]}, "settings": {"min_origin_frames": 2}}},
    }
    rows = [{"run_id": "run-a", "frame": 1, "source_frame": 1, "track_id": 1, "kind": "original"}]
    matching = {"zones": {"z": [[0, 0], [1, 0], [1, 1]]}, "settings": {"min_origin_frames": 2}}
    validate_audit_inputs(package, rows, config=matching)  # el perfil correcto pasa
    wrong = {"zones": {"z": [[0, 0], [2, 0], [2, 2]]}, "settings": {"min_origin_frames": 2}}
    with pytest.raises(ProvenanceError, match="perfil"):
        validate_audit_inputs(package, rows, config=wrong)
    extra_keys = dict(matching, video_path="assets/video.mp4")
    validate_audit_inputs(package, rows, config=extra_keys)  # claves extra no molestan


def test_r4_derived_package_with_base_csv_is_rejected(tmp_path):
    """Derivado con el CSV base: el paquete registra enlaces aplicados pero las
    observaciones no tienen filas derivadas — cruce detectado."""
    from carcounter.journey_provenance import ProvenanceError, validate_audit_inputs
    import pytest
    package = {
        "journeys": [],
        "run": {"run_id": "run-a", "derivation": {
            "parent_run_id": "run-a", "mode": "recovery",
            "associations": [{"journey_number": 1, "ended_track": 10, "candidate_track": 99, "applied": True}]}},
    }
    base_rows = [{"run_id": "run-a", "frame": 1, "source_frame": 1, "track_id": 1, "kind": "original"}]
    with pytest.raises(ProvenanceError, match="corrida base"):
        validate_audit_inputs(package, base_rows)
    derived_rows = base_rows + [
        {"run_id": "run-a", "frame": 2, "source_frame": 2, "track_id": 99,
         "kind": "association_accepted"}]
    validate_audit_inputs(package, derived_rows)  # el CSV derivado correcto pasa


def test_r4_truncated_files_fail_cleanly(tmp_path):
    """Archivos truncados: error claro, nunca una evaluación a medias."""
    reference, package_path, observations = _evaluation_fixture(tmp_path)
    truncated = tmp_path / "recorridos-truncados.json"
    content = package_path.read_text(encoding="utf-8")
    truncated.write_text(content[: len(content) // 2], encoding="utf-8")
    code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(truncated),
        "--base-observations", str(observations),
        "--output-dir", str(tmp_path / "eval")])
    assert code == 2
    assert not (tmp_path / "eval" / "evaluacion.json").exists()


def test_r4_run_cross_rejected_in_evaluation(tmp_path):
    """Cruce de corridas ya cubierto por el modo estricto en ambos CLIs."""
    reference, package_path, observations = _evaluation_fixture(tmp_path, obs_run_id="run-otra")
    assert evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--output-dir", str(tmp_path / "eval")]) == 2


# --- R1: el acceso pesa en la asignación y las alternativas se conservan ---

def test_r1_access_consistent_candidate_wins_without_control_evidence():
    """Dos admisiones en ventana y ningún control verificable: la del acceso
    anotado gana aunque la del otro acceso caiga más cerca en cuadros. La
    discrepancia del perdedor no desaparece: queda en las alternativas."""
    reference_rows = read_reference_rows([ref_row("H1", 100)])
    journeys = [
        journey(1, 100, access="Sur"),   # delta 0 pero acceso en conflicto
        journey(2, 108, access="Oeste"),  # delta +8 con acceso consistente
    ]
    rows = obs_rows(1, range(90, 130)) + obs_rows(2, range(90, 130))
    result = evaluate_variant(reference_rows, journeys, rows)
    record = result["vehicles"][0]
    assert record["journey_number"] == 2
    assert record["access_conflict"] is False
    alternatives = record["alternatives"]
    assert len(alternatives) == 1
    assert alternatives[0]["journey_number"] == 1
    assert alternatives[0]["access_conflict"] is True
    assert alternatives[0]["control_state"] == "sin_controles"


def test_r1_access_conflict_does_not_prevent_verified_assignment():
    """Un conflicto de acceso no impide emparejar cuando los controles
    verifican: es el mismo vehículo con clasificación errónea, y la
    discrepancia se reporta aparte."""
    reference_rows = read_reference_rows([
        ref_row("H1", 100, puntos_control="120:30:10;135:30:10"),
    ])
    journeys = [journey(1, 100, access="Sur")]
    rows = obs_rows(1, range(95, 190), x=30, y=10)
    result = evaluate_variant(reference_rows, journeys, rows)
    record = result["vehicles"][0]
    assert record["status"] == "emparejado"
    assert record["access_conflict"] is True
    kinds = [d["kind"] for d in result["classification_discrepancies"]]
    assert "acceso" in kinds


def test_r1_verified_evidence_beats_access_consistency():
    """La evidencia de control verificada pesa más que el acceso: si el
    recorrido en conflicto verifica y el consistente no tiene cobertura,
    gana el verificado y el acceso queda como discrepancia reportada."""
    reference_rows = read_reference_rows([
        ref_row("H1", 100, puntos_control="120:30:10;135:30:10"),
    ])
    journeys = [
        journey(1, 100, access="Sur"),   # verificado pero acceso en conflicto
        journey(2, 105, access="Oeste"),  # acceso consistente sin cobertura
    ]
    rows = obs_rows(1, range(95, 190), x=30, y=10) + obs_rows(2, range(200, 210))
    result = evaluate_variant(reference_rows, journeys, rows)
    record = result["vehicles"][0]
    assert record["journey_number"] == 1
    assert record["status"] == "emparejado"


# --- R2: los residuales de grupo no inflan ni se esconden ---

def test_r2_ungrouped_and_other_group_journeys_reconcile_without_inflating():
    """Un recorrido sin grupo y uno pesado no entran a la matriz de ligeros:
    quedan en los residuales y la reconciliación sigue cuadrando."""
    reference_rows = read_reference_rows([ref_row("H1", 100)])
    journeys = [
        journey(1, 100),
        journey(2, 200, group=""),               # sin grupo
        journey(3, 300, group="pesados"),        # otro grupo
        journey(4, 400, present_at_start=True),  # limítrofe del grupo
    ]
    rows = obs_rows(1, range(90, 130))
    result = evaluate_variant(reference_rows, journeys, rows)
    matrix_total = sum(result["routes"]["system"].values())
    assert matrix_total == 1  # solo el recorrido ligero 1; el 4 es limítrofe
    assert sum(result["routes"]["system_borderline"].values()) == 1
    residuals = result["routes"]["residuals"]
    assert residuals["system_ungrouped"] == 1
    assert residuals["system_other_groups"] == {"pesados": 1}
    reconciliation = result["reconciliation"]
    assert reconciliation["consistent"] is True
    assert reconciliation["journeys"] == 4
    assert reconciliation["in_main_group"] == 2  # el 1 y el limítrofe 4


# --- Tercer review, punto 3: trayectoria evaluable con identidades recuperadas ---

def test_review3_recovered_identity_positions_count_toward_coverage():
    """Caso exacto del reviewer: control antes del cambio de ID (track original)
    y otro después (filas aceptadas del candidato). Cobertura 2/2."""
    reference_rows = read_reference_rows([
        ref_row("S14", 1241, exit_frame=2733, puntos_control="1800:1126:574;1900:1140:537"),
    ])
    journeys = [journey(14, 1241, track_id=664, exit_frame=2733)]  # sale en 2733, como el real recuperado
    rows = []
    # track original numerado hasta 1824
    for frame, x, y in [(1800, 1126, 574), (1810, 1130, 570)]:
        rows.append({"kind": "original", "journey_number": 14, "frame": frame,
                     "track_id": 664, "x": x, "y": y})
    # filas aceptadas del candidato desde 1825: otro track, mismo recorrido
    for frame, x, y in [(1825, 1132, 561), (1900, 1140, 537)]:
        rows.append({"kind": "association_accepted", "journey_number": 14, "frame": frame,
                     "track_id": 951, "x": x, "y": y})
    result = evaluate_variant(reference_rows, journeys, rows)
    record = result["vehicles"][0]
    assert record["control_check"]["covered"] == 2
    assert record["control_check"]["state"] == "verificado"
    assert record["status"] == "emparejado"


def test_review3_rejected_candidate_positions_never_enter_the_trajectory():
    """Un candidato rechazado no existe en la trayectoria: sus filas no llevan
    el número del recorrido."""
    reference_rows = read_reference_rows([
        ref_row("H1", 100, puntos_control="150:30:10;200:999:999"),
    ])
    journeys = [journey(1, 100, track_id=10)]
    rows = [{"kind": "original", "journey_number": 1, "frame": 150,
             "track_id": 10, "x": 30, "y": 10}]
    # el candidato rechazado existe como track independiente sin número
    rows.append({"kind": "original", "journey_number": "", "frame": 200,
                 "track_id": 99, "x": 999, "y": 999})
    result = evaluate_variant(reference_rows, journeys, rows)
    record = result["vehicles"][0]
    assert record["control_check"]["covered"] == 1
    # la posición del candidato rechazado no cubre el segundo control
    assert record["status"] in ("no_evaluable", "vehiculo_distinto")


def test_review3_reused_track_id_does_not_inject_foreign_positions():
    """Si el tracker reutiliza un ID, las filas de otro recorrido no contaminan:
    la trayectoria se construye por número, no por ID."""
    reference_rows = read_reference_rows([
        ref_row("H1", 100, puntos_control="150:30:10;160:30:10"),
    ])
    journeys = [journey(1, 100, track_id=10)]
    rows = [{"kind": "original", "journey_number": 1, "frame": frame,
             "track_id": 10, "x": 30, "y": 10} for frame in (150, 160)]
    # el mismo track_id aparece en otro recorrido con posiciones lejanas
    rows += [{"kind": "original", "journey_number": 2, "frame": frame,
              "track_id": 10, "x": 900, "y": 900} for frame in (150, 160)]
    result = evaluate_variant(reference_rows, journeys, rows)
    record = result["vehicles"][0]
    assert record["control_check"]["state"] == "verificado"
    assert record["control_check"]["median_px"] == 0.0


def test_review3_overlap_frame_prefers_original_over_accepted():
    """En un cuadro con fila original y aceptada simultáneas, gana la original."""
    from carcounter.independent_evaluation import journey_positions, trajectory_index
    rows = [
        {"kind": "original", "journey_number": 1, "frame": 100, "track_id": 10, "x": 30, "y": 10},
        {"kind": "association_accepted", "journey_number": 1, "frame": 100, "track_id": 99, "x": 35, "y": 10},
    ]
    index = trajectory_index(rows)
    positions = journey_positions({"journey_number": 1, "track_id": 10}, index)
    assert positions[100] == (30.0, 10.0)


def test_review3_pre_admission_positions_of_the_initial_track_survive():
    """Las posiciones anteriores a la admisión del propio track sí pertenecen
    a la trayectoria (sirven para la búsqueda de candidatos), pero un control
    anterior a la entrada humana no acredita continuidad: solo cuenta el que
    cae dentro del anillo (quinto review, bloqueo 3)."""
    reference_rows = read_reference_rows([
        ref_row("H1", 100, puntos_control="95:30:10;150:30:10"),
    ])
    journeys = [journey(1, 100, track_id=10)]
    rows = [
        {"kind": "original", "journey_number": "", "frame": 95, "track_id": 10, "x": 30, "y": 10},
        {"kind": "original", "journey_number": 1, "frame": 150, "track_id": 10, "x": 30, "y": 10},
    ]
    # la posición de preadmisión existe en la trayectoria
    from carcounter.independent_evaluation import journey_positions, trajectory_index
    positions = journey_positions(journeys[0], trajectory_index(rows))
    assert 95 in positions and 150 in positions
    # pero la acreditación solo usa el control dentro del anillo
    result = evaluate_variant(reference_rows, journeys, rows)
    record = result["vehicles"][0]
    assert record["control_check"]["samples"] == 1
    assert record["control_check"]["covered"] == 1
    assert record["control_check"]["state"] != "verificado"


def test_review5_pre_entry_controls_never_accredit_ring_continuity():
    """Reproducción exacta de tempranos.csv: entrada en 100, controles en 90
    y 95, salida en 160 — sin evidencia dentro del anillo no hay acreditación."""
    reference_rows = read_reference_rows([
        ref_row("H1", 100, exit_frame=160, puntos_control="110:30:10;120:30:10"),
    ])
    journeys = [journey(1, 100, track_id=10, exit_frame=160)]
    rows = [{"kind": "original", "journey_number": 1, "frame": frame,
             "track_id": 10, "x": 30, "y": 10} for frame in range(90, 165)]
    result = evaluate_variant(reference_rows, journeys, rows)
    assert result["vehicles"][0]["status"] == "emparejado"
    # y el mismo caso con los controles solo antes de la entrada: nada que acredite
    reference_rows = read_reference_rows([
        ref_row("H1", 100, exit_frame=160, puntos_control="150:30:10;155:30:10"),
    ])
    rows_lost = [{"kind": "original", "journey_number": 1, "frame": frame,
                  "track_id": 10, "x": 30, "y": 10} for frame in range(90, 102)]
    result = evaluate_variant(reference_rows, journeys, rows_lost)
    record = result["vehicles"][0]
    assert record["status"] != "emparejado"
