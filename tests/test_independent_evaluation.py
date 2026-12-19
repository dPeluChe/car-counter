"""Pruebas de la evaluación del minuto reservado contra referencia humana."""

import csv
import json

import pytest

from carcounter.independent_evaluation import (
    evaluate_recovery_links, evaluate_variant, match_entries, positions_index,
    read_reference)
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


def ref_row(key, entry, destination="Norte", exit_frame=100, **extra):
    row = {
        "clave": key, "grupo_eps": "ligeros", "clase_visible": "auto",
        "acceso": "Oeste", "carril": "A", "cuadro_entrada": entry,
        "puntos_control": "", "destino": destination, "cuadro_salida": exit_frame,
        "cuadro_fin": exit_frame + 5, "entrada_limitrofe": "", "indeterminado": "",
        "notas": "",
    }
    row.update(extra)
    return row


def journey(number, admission, destination="Norte", exit_frame=100, track_id=None):
    return {
        "journey_number": number, "track_id": track_id or number * 10,
        "admission_frame": admission, "exit_destination": destination,
        "exit_frame": exit_frame, "status": "exit_counted",
    }


def obs_rows(number, frames, x=100, y=200):
    return [{
        "kind": "original", "journey_number": number, "frame": frame,
        "track_id": number * 10, "x": x, "y": y,
    } for frame in frames]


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


def test_entry_matching_within_tolerance():
    reference = [dict(ref_row("H1", 100), entry_frame=100, key="H1",
                        borderline=False, control_points=[], lane="A", access="Oeste",
                        group="ligeros", visible_class="auto", destination="Norte",
                        exit_frame=150, end_frame=160, indeterminate=False, notes="")]
    matches = match_entries(reference, [journey(1, 105)])
    assert matches["H1"][0]["journey_number"] == 1
    matches = match_entries(reference, [journey(1, 120)])
    assert matches["H1"] == []


def test_matched_vehicle_with_correct_destination():
    reference_rows = read_reference_rows([ref_row("H1", 100)])
    journeys = [journey(1, 102, destination="Norte", exit_frame=98)]
    rows = obs_rows(1, range(90, 110))
    result = evaluate_variant(reference_rows, journeys, rows)
    vehicle = result["vehicles"][0]
    assert vehicle["status"] == "emparejado"
    assert vehicle["destination_check"] == "correcto"
    assert vehicle["exit_frame_delta"] == -2


def test_missing_exit_and_wrong_destination_are_distinct():
    reference_rows = read_reference_rows([ref_row("H1", 100), ref_row("H2", 200)])
    journeys = [
        journey(1, 100, destination="", exit_frame=""),
        journey(2, 200, destination="Sur", exit_frame=250),
    ]
    rows = obs_rows(1, range(90, 110)) + obs_rows(2, range(190, 260))
    result = evaluate_variant(reference_rows, journeys, rows)
    by_key = {v["key"]: v for v in result["vehicles"]}
    assert by_key["H1"]["destination_check"] == "salida_ausente"
    assert by_key["H2"]["destination_check"] == "destino_incorrecto"


def test_omitted_vehicle_and_spurious_exit():
    reference_rows = read_reference_rows([
        ref_row("H1", 100, destination="", cuadro_salida=""),
    ])
    journeys = [journey(1, 101, destination="Norte", exit_frame=150)]
    result = evaluate_variant(reference_rows, journeys, obs_rows(1, range(90, 160)))
    vehicle = result["vehicles"][0]
    assert vehicle["destination_check"] == "salida_espuria"
    reference_rows = read_reference_rows([ref_row("H1", 100), ref_row("H2", 300)])
    result = evaluate_variant(reference_rows, journeys, obs_rows(1, range(90, 160)))
    statuses = {v["key"]: v["status"] for v in result["vehicles"]}
    assert statuses["H2"] == "omitido"


def test_control_points_detect_wrong_vehicle():
    reference_rows = read_reference_rows([
        ref_row("H1", 100, puntos_control="95:100:200"),
    ])
    journeys = [journey(1, 100)]
    rows = [{
        "kind": "original", "journey_number": 1, "frame": 95, "track_id": 10,
        "x": 500, "y": 500,
    }]
    result = evaluate_variant(reference_rows, journeys, rows)
    assert result["vehicles"][0]["status"] == "vehiculo_distinto"
    rows = [{
        "kind": "original", "journey_number": 1, "frame": 95, "track_id": 10,
        "x": 102, "y": 201,
    }]
    result = evaluate_variant(reference_rows, journeys, rows)
    assert result["vehicles"][0]["status"] == "emparejado"


def test_borderline_and_indeterminate_stay_apart():
    reference_rows = read_reference_rows([
        ref_row("H1", "", entrada_limitrofe="si"),
        ref_row("H2", 50, indeterminado="si", notas="oclusion total"),
    ])
    result = evaluate_variant(reference_rows, [], [])
    assert all(v["status"] == "aparte" for v in result["vehicles"])
    assert result["coverage"]["in_main_evaluation"] == 0


def test_union_detected_when_two_keys_share_a_journey():
    reference_rows = read_reference_rows([ref_row("H1", 100), ref_row("H2", 102)])
    journeys = [journey(1, 101)]
    rows = obs_rows(1, range(90, 110))
    result = evaluate_variant(reference_rows, journeys, rows)
    assert result["unions"] == [{"journey_number": 1, "keys": ["H1", "H2"]}]


def test_system_only_journeys_are_listed():
    reference_rows = read_reference_rows([ref_row("H1", 100)])
    journeys = [journey(1, 100), journey(2, 500)]
    result = evaluate_variant(reference_rows, journeys, obs_rows(1, range(90, 110)))
    assert result["system_only_journeys"] == [2]


def test_recovery_link_verdicts():
    report = {"associations": [
        {"journey_number": 1, "decision": "accepted", "candidate_track": 99},
        {"journey_number": 2, "decision": "accepted", "candidate_track": 98},
    ]}
    base = {"vehicles": [
        {"key": "H1", "journey_number": 1, "destination_check": "salida_ausente", "status": "emparejado"},
        {"key": "H2", "journey_number": 2, "destination_check": "salida_ausente", "status": "emparejado"},
    ]}
    recovered = {"vehicles": [
        {"key": "H1", "journey_number": 1, "destination_check": "correcto", "status": "emparejado"},
        {"key": "H2", "journey_number": 2, "destination_check": "destino_incorrecto", "status": "emparejado"},
    ]}
    verdicts = evaluate_recovery_links(report, base, recovered)
    assert verdicts[1]["verdict"] == "consistente"
    assert verdicts[2]["verdict"] == "refutado"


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
            "end_frame": None,
            "borderline": row.get("entrada_limitrofe", "").lower() == "si",
            "indeterminate": row.get("indeterminado", "").lower() == "si",
            "notes": row.get("notas", ""),
        })
    return parsed


def test_cli_end_to_end(tmp_path):
    reference = tmp_path / "referencia.csv"
    write_reference(reference, [ref_row("H1", 100)])
    package = {"schema_version": 1, "journeys": [journey(1, 102)], "events": [], "totals": {}}
    package_path = tmp_path / "recorridos.json"
    package_path.write_text(json.dumps(package), encoding="utf-8")
    observations = tmp_path / "observaciones.csv"
    with observations.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=[
            "run_id", "frame", "source_frame", "track_id", "journey_number", "kind",
            "x", "y", "x1", "y1", "x2", "y2", "class", "group"])
        writer.writeheader()
        writer.writerow({
            "run_id": "r", "frame": 95, "source_frame": 95, "track_id": 10,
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


def test_duplicate_detected_when_two_journeys_match_one_key():
    reference_rows = read_reference_rows([ref_row("H1", 100)])
    journeys = [journey(1, 100), journey(2, 105)]
    result = evaluate_variant(reference_rows, journeys, obs_rows(1, range(90, 110)))
    assert len(result["duplicates"]) == 1
    assert result["duplicates"][0]["journey_numbers"] == [1, 2]
    assert result["system_only_journeys"] == []


def test_route_counts_compare_human_and_system():
    reference_rows = read_reference_rows([
        ref_row("H1", 100, destination="Norte"),
        ref_row("H2", 200, destination="Norte"),
        ref_row("H3", 300, destination="Sur"),
    ])
    journeys = [
        journey(1, 100, destination="Norte", exit_frame=150),
        journey(2, 200, destination="Norte", exit_frame=250),
        journey(3, 300, destination="", exit_frame=""),
    ]
    rows = obs_rows(1, range(90, 160)) + obs_rows(2, range(190, 260)) + obs_rows(3, range(290, 310))
    result = evaluate_variant(reference_rows, journeys, rows)
    assert result["routes"]["human"] == {"Oeste -> Norte": 2, "Oeste -> Sur": 1}
    assert result["routes"]["system"] == {"Oeste -> Norte": 2, "Oeste -> sin salida": 1}


def test_control_points_select_among_simultaneous_candidates():
    reference_rows = read_reference_rows([
        ref_row("H1", 100, destination="Norte", puntos_control="150:100:100;160:110:105"),
    ])
    # el recorrido 1 es el mas cercano por cuadro pero su trayectoria no pasa
    # por los puntos de control; la seleccion debe quedarse con el 2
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
    assert result["duplicates"] == [] or all(
        1 not in item["journey_numbers"] or len(item["journey_numbers"]) > 1 for item in result["duplicates"])


def test_control_points_reject_all_candidates_marks_distinct_vehicle():
    reference_rows = read_reference_rows([
        ref_row("H1", 100, destination="Norte", puntos_control="150:900:900"),
    ])
    journeys = [journey(1, 100, destination="Norte", exit_frame=150)]
    rows = obs_rows(1, range(90, 160), x=100, y=100)
    result = evaluate_variant(reference_rows, journeys, rows)
    assert result["vehicles"][0]["status"] == "vehiculo_distinto"


def test_admission_before_physical_crossing_matches_within_asymmetric_window():
    # la admision precede al cruce fisico humano hasta 57 cuadros en el primer minuto
    reference_rows = read_reference_rows([ref_row("H1", 200, destination="Norte")])
    journeys = [journey(1, 160, destination="Norte", exit_frame=250)]
    rows = obs_rows(1, range(150, 260))
    result = evaluate_variant(reference_rows, journeys, rows)
    record = result["vehicles"][0]
    assert record["status"] == "emparejado"
    assert record["frame_delta"] == -40
    assert result["entry_lag_frames"] == [-40]


def test_admission_too_far_after_crossing_does_not_match():
    reference_rows = read_reference_rows([ref_row("H1", 200, destination="Norte")])
    journeys = [journey(1, 215, destination="Norte", exit_frame=250)]
    rows = obs_rows(1, range(150, 260))
    result = evaluate_variant(reference_rows, journeys, rows)
    assert result["vehicles"][0]["status"] == "omitido"


def test_present_at_start_journeys_reported_as_borderline_not_spurious():
    reference_rows = read_reference_rows([ref_row("H1", 200, destination="Norte")])
    journeys = [
        journey(1, 200, destination="Norte", exit_frame=250),
        {**journey(2, 5, destination="Sur", exit_frame=100), "present_at_start": True},
        journey(3, 400, destination="Norte", exit_frame=450),
    ]
    rows = obs_rows(1, range(190, 260))
    result = evaluate_variant(reference_rows, journeys, rows)
    assert result["system_borderline_journeys"] == [2]
    assert result["system_only_journeys"] == [3]
