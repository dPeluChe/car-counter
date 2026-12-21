"""Pruebas de la evaluación del minuto reservado contra referencia humana.

Contrato del segundo review: acreditar exige evidencia; lo que falta es no
evaluable. Las coincidencias de ventana no son duplicados ni uniones.
"""

import csv
import json

import pytest

from carcounter.evaluation_links import evaluate_recovery_links
from carcounter.evaluation_variant import evaluate_variant
from carcounter.independent_evaluation import (
    match_entries, positions_index, read_reference)
from scripts.evaluate_independent_minute import main as evaluate_main

REFERENCE_HEADER = [
    "clave", "grupo_eps", "clase_visible", "acceso", "carril", "cuadro_entrada",
    "puntos_control", "destino", "cuadro_salida", "cuadro_fin",
    "entrada_limitrofe", "indeterminado", "notas",
]


def write_reference(path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=REFERENCE_HEADER)
        writer.writeheader()
        writer.writerows(rows)


def ref_row(key, entry, destination="Norte", exit_frame=None, **extra):
    if exit_frame is None:
        exit_frame = entry + 60 if str(entry).strip() else ""
    row = {
        "clave": key, "grupo_eps": "ligeros", "clase_visible": "auto",
        "acceso": "Oeste", "carril": "A", "cuadro_entrada": entry,
        "puntos_control": "", "destino": destination, "cuadro_salida": exit_frame,
        "cuadro_fin": exit_frame + 5 if str(exit_frame).strip() else "",
        "entrada_limitrofe": "", "indeterminado": "",
        "notas": "",
    }
    row.update(extra)
    return row


def journey(number, admission, destination="Norte", exit_frame=100, track_id=None, **extra):
    row = {
        "journey_number": number, "track_id": track_id or number * 10,
        "admission_frame": admission, "exit_destination": destination,
        "exit_frame": exit_frame, "status": "exit_counted",
        "access": "Oeste", "group": "ligeros",
    }
    row.update(extra)
    return row


def obs_rows(number, frames, x=100, y=200, track_id=None):
    return [{
        "kind": "original", "journey_number": number, "frame": frame,
        "track_id": track_id or number * 10, "x": x, "y": y,
    } for frame in frames]


def read_reference_rows(rows):
    """Construye filas de referencia sin archivo para las pruebas de evaluación."""
    parsed = []
    for row in rows:
        parsed.append({
            "key": row["clave"], "group": row["grupo_eps"], "visible_class": row["clase_visible"],
            "access": row["acceso"], "lane": row["carril"],
            "entry_frame": int(row["cuadro_entrada"]) if row["cuadro_entrada"] not in ("", None) else None,
            "control_points": [
                {"frame": int(chunk.split(":")[0]), "x": float(chunk.split(":")[1]),
                 "y": float(chunk.split(":")[2])}
                for chunk in (row.get("puntos_control") or "").split(";") if chunk.strip()],
            "destination": row["destino"],
            "exit_frame": int(row["cuadro_salida"]) if row["cuadro_salida"] not in ("", None) else None,
            "end_frame": int(row["cuadro_fin"]) if row.get("cuadro_fin") not in ("", None) else None,
            "borderline": row.get("entrada_limitrofe", "").lower() == "si",
            "indeterminate": row.get("indeterminado", "").lower() == "si",
            "notes": row.get("notas", ""),
        })
    return parsed


# --- lectura y validacion de la referencia ---

def test_reference_requires_key_and_entry(tmp_path):
    path = tmp_path / "ref.csv"
    write_reference(path, [ref_row("H1", "")])
    with pytest.raises(ValueError, match="cuadro_entrada"):
        read_reference(path)


def test_reference_rejects_duplicate_keys(tmp_path):
    path = tmp_path / "ref.csv"
    write_reference(path, [ref_row("H1", 10), ref_row("H1", 20)])
    with pytest.raises(ValueError, match="repite claves"):
        read_reference(path)


def test_reference_parses_control_points(tmp_path):
    path = tmp_path / "ref.csv"
    write_reference(path, [ref_row("H1", 10, puntos_control="50:120:200;60:130:205")])
    rows = read_reference(path)
    assert rows[0]["control_points"] == [
        {"frame": 50, "x": 120.0, "y": 200.0},
        {"frame": 60, "x": 130.0, "y": 205.0},
    ]


def test_reference_rejects_inverted_frames(tmp_path):
    path = tmp_path / "ref.csv"
    write_reference(path, [ref_row("H1", 100, cuadro_salida=50)])
    with pytest.raises(ValueError, match="anterior a la entrada"):
        read_reference(path)


def test_reference_rejects_unknown_group_and_missing_access(tmp_path):
    path = tmp_path / "ref.csv"
    write_reference(path, [ref_row("H1", 100, grupo_eps="ligero")])
    with pytest.raises(ValueError, match="grupo_eps"):
        read_reference(path)
    write_reference(path, [ref_row("H1", 100, acceso="")])
    with pytest.raises(ValueError, match="acceso"):
        read_reference(path)


def test_reference_rejects_repeated_control_frames_and_bad_numbers(tmp_path):
    path = tmp_path / "ref.csv"
    write_reference(path, [ref_row("H1", 100, puntos_control="50:1:1;50:2:2")])
    with pytest.raises(ValueError, match="cuadros repetidos"):
        read_reference(path)
    write_reference(path, [ref_row("H1", 100, cuadro_salida="abc")])
    with pytest.raises(ValueError, match="no es un cuadro entero"):
        read_reference(path)


def test_reference_rejects_exit_frame_without_destination(tmp_path):
    path = tmp_path / "ref.csv"
    write_reference(path, [ref_row("H1", 100, destino="")])
    with pytest.raises(ValueError, match="cuadro_salida sin destino"):
        read_reference(path)


# --- emparejamiento y evidencia ---

def test_entry_matching_within_tolerance():
    reference = [dict(ref_row("H1", 100), entry_frame=100, key="H1",
                        borderline=False, control_points=[], lane="A", access="Oeste",
                        group="ligeros", visible_class="auto", destination="Norte",
                        exit_frame=150, end_frame=160, indeterminate=False, notes="")]
    matches = match_entries(reference, [journey(1, 105)])
    assert matches["H1"][0]["journey_number"] == 1
    matches = match_entries(reference, [journey(1, 120)])
    assert matches["H1"] == []


def test_present_at_start_is_never_an_entry_candidate():
    reference = [dict(ref_row("H1", 100), entry_frame=100, key="H1",
                        borderline=False, control_points=[], lane="A", access="Oeste",
                        group="ligeros", visible_class="auto", destination="Norte",
                        exit_frame=150, end_frame=160, indeterminate=False, notes="")]
    matches = match_entries(reference, [journey(1, 100, present_at_start=True)])
    assert matches["H1"] == []


def test_match_without_controls_is_not_evaluable_not_correct():
    reference_rows = read_reference_rows([ref_row("H1", 100)])
    journeys = [journey(1, 102, destination="Norte", exit_frame=98)]
    rows = obs_rows(1, range(90, 110))
    result = evaluate_variant(reference_rows, journeys, rows)
    vehicle = result["vehicles"][0]
    assert vehicle["status"] == "no_evaluable"
    assert "destination_check" not in vehicle


def test_verified_controls_credit_identity_and_destination():
    reference_rows = read_reference_rows([
        ref_row("H1", 100, puntos_control="105:100:200;108:100:200"),
    ])
    journeys = [journey(1, 102, destination="Norte", exit_frame=158)]
    rows = obs_rows(1, range(90, 165))
    result = evaluate_variant(reference_rows, journeys, rows)
    vehicle = result["vehicles"][0]
    assert vehicle["status"] == "emparejado"
    assert vehicle["destination_check"] == "correcto"
    assert vehicle["exit_frame_delta"] == -2


def test_insufficient_coverage_is_not_evaluable():
    reference_rows = read_reference_rows([
        ref_row("H1", 100, puntos_control="105:100:200;5000:100:200"),
    ])
    journeys = [journey(1, 100)]
    rows = obs_rows(1, range(90, 110))
    result = evaluate_variant(reference_rows, journeys, rows)
    vehicle = result["vehicles"][0]
    assert vehicle["status"] == "no_evaluable"
    assert vehicle["control_check"]["state"] == "cobertura_insuficiente"


def test_wrong_vehicle_detected_with_failed_controls():
    reference_rows = read_reference_rows([
        ref_row("H1", 100, puntos_control="105:100:200;108:100:200"),
    ])
    journeys = [journey(1, 100)]
    rows = obs_rows(1, range(90, 110), x=500, y=500)
    result = evaluate_variant(reference_rows, journeys, rows)
    assert result["vehicles"][0]["status"] == "vehiculo_distinto"


def test_missing_exit_and_wrong_destination_are_distinct():
    reference_rows = read_reference_rows([
        ref_row("H1", 100, puntos_control="105:100:200;108:100:200"),
        ref_row("H2", 200, puntos_control="205:100:200;208:100:200"),
    ])
    journeys = [
        journey(1, 100, destination="", exit_frame=""),
        journey(2, 200, destination="Sur", exit_frame=250),
    ]
    rows = obs_rows(1, range(90, 110)) + obs_rows(2, range(190, 260))
    result = evaluate_variant(reference_rows, journeys, rows)
    by_key = {v["key"]: v for v in result["vehicles"]}
    assert by_key["H1"]["destination_check"] == "salida_ausente"
    assert by_key["H2"]["destination_check"] == "destino_incorrecto"


def test_omitted_vehicle_status():
    reference_rows = read_reference_rows([
        ref_row("H1", 100, puntos_control="105:100:200;108:100:200"),
        ref_row("H2", 300),
    ])
    journeys = [journey(1, 100)]
    result = evaluate_variant(reference_rows, journeys, obs_rows(1, range(90, 110)))
    statuses = {v["key"]: v["status"] for v in result["vehicles"]}
    assert statuses["H2"] == "omitido"


def test_timing_not_evaluable_without_human_exit_frame():
    reference_rows = read_reference_rows([
        ref_row("H1", 100, puntos_control="105:100:200;108:100:200", cuadro_salida=""),
    ])
    journeys = [journey(1, 100, destination="Norte", exit_frame=150)]
    rows = obs_rows(1, range(90, 160))
    result = evaluate_variant(reference_rows, journeys, rows)
    vehicle = result["vehicles"][0]
    assert vehicle["destination_check"] == "correcto"
    assert vehicle["timing_check"] == "no_evaluable"
    assert vehicle["exit_frame_delta"] is None


def test_borderline_and_indeterminate_stay_apart():
    reference_rows = read_reference_rows([
        ref_row("H1", "", entrada_limitrofe="si"),
        ref_row("H2", 50, indeterminado="si", notas="oclusion total"),
    ])
    result = evaluate_variant(reference_rows, [], [])
    assert all(v["status"] == "aparte" for v in result["vehicles"])
    assert result["coverage"]["in_main_evaluation"] == 0


def test_recovery_link_verdicts():
    """Contrato del tercer review: el enlace exige identidad verificada a
    ambos lados y un control posterior al enlace; el destino se publica
    aparte y no refuta la continuidad por sí solo."""
    report = {"mode": "recovery", "associations": [
        {"journey_number": 1, "decision": "accepted", "applied": True,
         "ended_track": 10, "candidate_track": 99},
        {"journey_number": 2, "decision": "accepted", "applied": True,
         "ended_track": 11, "candidate_track": 98},
    ]}
    base = {"vehicles": [
        {"key": "H1", "journey_number": 1, "destination_check": "salida_ausente",
         "status": "emparejado", "control_check": {"state": "verificado", "covered_frames": [150, 160],
                          "points": [{"frame": 150, "covered": True, "within": True, "segment": "original"},
                                       {"frame": 160, "covered": True, "within": True,
                                        "segment": "original"}]}},
        {"key": "H2", "journey_number": 2, "destination_check": "salida_ausente",
         "status": "emparejado", "control_check": {"state": "verificado", "covered_frames": [150, 160],
                          "points": [{"frame": 150, "covered": True, "within": True, "segment": "original"},
                                       {"frame": 160, "covered": True, "within": True,
                                        "segment": "original"}]}},
    ]}
    recovered = {"vehicles": [
        {"key": "H1", "journey_number": 1, "destination_check": "correcto",
         "status": "emparejado", "control_check": {"state": "verificado", "covered_frames": [150, 200],
                          "points": [{"frame": 150, "covered": True, "within": True, "segment": "original"},
                                       {"frame": 200, "covered": True, "within": True,
                                        "segment": "association_accepted"}]}},
        {"key": "H2", "journey_number": 2, "destination_check": "destino_incorrecto",
         "status": "emparejado", "control_check": {"state": "verificado", "covered_frames": [150, 200],
                          "points": [{"frame": 150, "covered": True, "within": True, "segment": "original"},
                                       {"frame": 200, "covered": True, "within": True,
                                        "segment": "association_accepted"}]}},
    ]}
    verdicts = evaluate_recovery_links(report, base, recovered,
                                       post_link_frames={1: 180, 2: 180})
    assert verdicts[1]["verdict"] == "consistente"
    # el destino incorrecto no refuta el enlace: se publica aparte
    assert verdicts[2]["verdict"] == "consistente"
    assert verdicts[2]["destination"]["outcome"] == "destino_incorrecto"
    assert verdicts[1]["destination"]["improved"] is True
    assert verdicts[2]["destination"]["improved"] is False


def test_recovery_link_not_credit_across_different_human_keys():
    report = {"mode": "recovery", "associations": [
        {"journey_number": 1, "decision": "accepted", "applied": True,
         "ended_track": 10, "candidate_track": 99},
    ]}
    base = {"vehicles": [
        {"key": "H1", "journey_number": 1, "destination_check": "salida_ausente", "status": "emparejado"},
    ]}
    recovered = {"vehicles": [
        {"key": "H2", "journey_number": 1, "destination_check": "correcto", "status": "emparejado"},
    ]}
    verdicts = evaluate_recovery_links(report, base, recovered)
    assert verdicts[1]["verdict"] == "no_evaluable"
    assert "no es estable" in verdicts[1]["reason"]


def test_recovery_link_rejects_overwrite_of_same_journey():
    report = {"mode": "recovery", "associations": [{"journey_number": 1, "decision": "accepted", "applied": True,
         "ended_track": 10, "candidate_track": 99}]}
    base = {"vehicles": [
        {"key": "H1", "journey_number": 1, "status": "emparejado"},
        {"key": "H2", "journey_number": 1, "status": "emparejado"},
    ]}
    with pytest.raises(ValueError, match="comparten el recorrido"):
        evaluate_recovery_links(report, base, {"vehicles": []})


def test_control_points_select_among_simultaneous_candidates():
    reference_rows = read_reference_rows([
        ref_row("H1", 100, destination="Norte", puntos_control="150:100:100;155:100:100"),
    ])
    # el recorrido 1 es el mas cercano por cuadro pero su trayectoria no pasa
    # por los puntos de control; la asignacion debe quedarse con el 2
    journeys = [
        journey(1, 100, destination="Norte", exit_frame=150),
        journey(2, 102, destination="Norte", exit_frame=150),
    ]
    rows = (
        obs_rows(1, range(90, 160), x=500, y=500)
        + obs_rows(2, range(90, 160), x=100, y=100)
    )
    result = evaluate_variant(reference_rows, journeys, rows)
    record = result["vehicles"][0]
    assert record["journey_number"] == 2
    assert record["status"] == "emparejado"


def test_admission_window_asymmetric():
    reference_rows = read_reference_rows([
        ref_row("H1", 200, destination="Norte", puntos_control="210:100:200;215:100:200"),
    ])
    journeys = [journey(1, 160, destination="Norte", exit_frame=250)]
    rows = obs_rows(1, range(150, 260))
    result = evaluate_variant(reference_rows, journeys, rows)
    record = result["vehicles"][0]
    assert record["status"] == "emparejado"
    assert record["frame_delta"] == -40
    assert result["entry_lag_frames"] == [-40]
    journeys = [journey(1, 215, destination="Norte", exit_frame=250)]
    result = evaluate_variant(reference_rows, journeys, rows)
    assert result["vehicles"][0]["status"] == "omitido"


def test_system_matrices_are_independent_of_matching():
    reference_rows = read_reference_rows([
        ref_row("H1", 100, puntos_control="105:100:200;108:100:200"),
    ])
    journeys = [
        journey(1, 100, destination="Norte", exit_frame=150),
        journey(2, 900, destination="Sur", exit_frame=950),
        journey(3, 5, destination="Norte", exit_frame=80, present_at_start=True),
    ]
    rows = obs_rows(1, range(90, 160))
    result = evaluate_variant(reference_rows, journeys, rows)
    # la matriz del sistema incluye TODAS sus salidas, emparejadas o no
    assert result["routes"]["system"] == {"Oeste -> Norte": 1, "Oeste -> Sur": 1}
    assert result["routes"]["system_borderline"] == {"Oeste -> Norte": 1}
    assert result["system_only_journeys"] == [2]
    assert result["system_borderline_journeys"] == [3]
    assert result["reconciliation"]["consistent"] is True


def test_cli_end_to_end(tmp_path):
    reference = tmp_path / "referencia.csv"
    write_reference(reference, [ref_row("H1", 100, puntos_control="105:100:200;106:100:200")])
    package = {"schema_version": 1, "journeys": [journey(1, 102, exit_frame=125)],
               "events": [{"journey_number": 1, "track_id": 10, "destination": "Norte",
                           "frame": 125, "class": "car", "group": "ligeros", "mode": "direct"}],
               "totals": {}, "run": {"run_id": "r"}}
    package_path = tmp_path / "recorridos.json"
    package_path.write_text(json.dumps(package), encoding="utf-8")
    observations = tmp_path / "observaciones.csv"
    with observations.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=[
            "run_id", "frame", "source_frame", "track_id", "journey_number", "kind",
            "x", "y", "x1", "y1", "x2", "y2", "class", "group"])
        writer.writeheader()
        # como en las corridas reales, las observaciones cubren todo el recorrido
        for frame in range(90, 130):
            writer.writerow({
                "run_id": "r", "frame": frame, "source_frame": frame, "track_id": 10,
                "journey_number": 1, "kind": "original", "x": 100, "y": 200,
                "x1": 90, "y1": 190, "x2": 110, "y2": 210, "class": "car", "group": "ligeros"})
    output = tmp_path / "evaluacion"
    exit_code = evaluate_main([
        "--reference", str(reference),
        "--base-package", str(package_path),
        "--base-observations", str(observations),
        "--output-dir", str(output),
    ])
    assert exit_code == 0
    result = json.loads((output / "evaluacion.json").read_text(encoding="utf-8"))
    assert result["reviewed"] is False
    assert result["summary"][0]["matched"] == 1


# --- Regresiones del tercer review: reglas de borde y cierre al importar ---

def test_review3_entry_after_admission_close_becomes_borderline_automatically(tmp_path):
    """La entrada del cuadro 2040 con admisión hasta 1799 no puede quedar
    como omitida del denominador: se vuelve limítrofe al importar."""
    reference = tmp_path / "ref.csv"
    write_reference(reference, [ref_row("H1", 2040, cuadro_salida=2100, cuadro_fin=2105)])
    rows = read_reference(reference, admission_end=1799, total_frames=4500)
    assert rows[0]["borderline"] is True
    assert rows[0]["auto_borderline"] is True
    result = evaluate_variant(rows, [], [])
    assert result["vehicles"][0]["status"] == "aparte"


def test_review3_admission_boundary_frames_1_and_1799_count(tmp_path):
    """Los cuadros 1 y 1799 entran en la ventana; el cierre no los excluye."""
    reference = tmp_path / "ref.csv"
    write_reference(reference, [ref_row("H1", 1), ref_row("H2", 1799, cuadro_salida=1850, cuadro_fin=1855)])
    rows = read_reference(reference, admission_end=1799, total_frames=4500)
    assert all(not row["borderline"] for row in rows)


def test_review3_frame_1800_is_the_first_late_entry(tmp_path):
    reference = tmp_path / "ref.csv"
    write_reference(reference, [ref_row("H1", 1800, cuadro_salida=1900, cuadro_fin=1905)])
    rows = read_reference(reference, admission_end=1799, total_frames=4500)
    assert rows[0]["auto_borderline"] is True


def test_review3_frame_beyond_clip_end_is_an_error(tmp_path):
    """El cuadro 4501 no existe en un clip de 4500: error, no silencio."""
    reference = tmp_path / "ref.csv"
    write_reference(reference, [ref_row("H1", 100, cuadro_salida=4501, cuadro_fin=4501)])
    with pytest.raises(ValueError, match="fuera del tramo"):
        read_reference(reference, admission_end=1799, total_frames=4500)
    # y el cuadro 4500 sí es válido
    reference2 = tmp_path / "ref2.csv"
    write_reference(reference2, [ref_row("H1", 100, cuadro_salida=4500, cuadro_fin=4500)])
    rows = read_reference(reference2, admission_end=1799, total_frames=4500)
    assert rows[0]["exit_frame"] == 4500


def test_review3_draft_without_closure_is_rejected(tmp_path):
    """Entrada y dos controles sin salida ni fin: el borrador no es referencia."""
    reference = tmp_path / "ref.csv"
    write_reference(reference, [
        ref_row("H1", 100, puntos_control="120:30:10;135:30:10",
                destino="", cuadro_salida="", cuadro_fin=""),
    ])
    with pytest.raises(ValueError, match="borrador sin cierre"):
        read_reference(reference)


def test_review3_no_exit_with_end_frame_is_a_valid_closure(tmp_path):
    """Sin salida observada con fin de visibilidad: cierre legítimo."""
    reference = tmp_path / "ref.csv"
    write_reference(reference, [
        ref_row("H1", 100, destino="", cuadro_salida="", cuadro_fin=4400),
    ])
    rows = read_reference(reference)
    assert rows[0]["exit_frame"] is None
    assert rows[0]["end_frame"] == 4400


def test_review3_indeterminate_requires_motive(tmp_path):
    reference = tmp_path / "ref.csv"
    write_reference(reference, [ref_row("H1", 100, indeterminado="si", notas="")])
    with pytest.raises(ValueError, match="indeterminado sin motivo"):
        read_reference(reference)
    reference2 = tmp_path / "ref2.csv"
    write_reference(reference2, [ref_row("H1", 100, indeterminado="si",
                                         notas="oculto en peloton")])
    rows = read_reference(reference2)
    assert rows[0]["indeterminate"] is True


def test_review3_system_exit_after_human_observation_end_is_not_spurious(tmp_path):
    """Sin salida observada hasta el 4000 y salida del sistema en 4200: la
    referencia no cubre ese tramo, no puede declararse espuria."""
    reference_rows = read_reference_rows([
        ref_row("H1", 100, destino="", cuadro_salida="", cuadro_fin=4000,
                puntos_control="120:30:10;135:30:10"),
    ])
    journeys = [journey(1, 100, destination="Norte", exit_frame=4200)]
    rows = obs_rows(1, range(95, 4250), x=30, y=10)
    result = evaluate_variant(reference_rows, journeys, rows)
    record = result["vehicles"][0]
    assert record.get("destination_check") == "fuera_de_observacion"
    # pero una salida del sistema dentro de la observación sí es evidencia espuria
    journeys2 = [journey(1, 100, destination="Norte", exit_frame=3000)]
    result2 = evaluate_variant(reference_rows, journeys2, rows)
    assert result2["vehicles"][0].get("destination_check") == "salida_espuria"


def test_review3_empty_reference_requires_explicit_confirmation(tmp_path):
    """La plantilla vacía no puede evaluarse sin confirmación explícita."""
    from scripts.evaluate_independent_minute import main as evaluate_main
    reference = tmp_path / "ref.csv"
    write_reference(reference, [])
    package_path = tmp_path / "recorridos.json"
    package_path.write_text(json.dumps({
        "journeys": [], "events": [], "totals": {},
        "run": {"run_id": "run-a", "processed_frames": 100},
    }), encoding="utf-8")
    observations = tmp_path / "obs.csv"
    observations.write_text("run_id,frame,source_frame,track_id,kind,x,y\n", encoding="utf-8")
    code = evaluate_main([
        "--reference", str(reference), "--base-package", str(package_path),
        "--base-observations", str(observations), "--output-dir", str(tmp_path / "eval")])
    assert code == 2
    assert not (tmp_path / "eval" / "evaluacion.json").exists()
