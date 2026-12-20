"""Regresiones del sexto review: lo que 46e33a5 aún aceptaba."""

import hashlib
import itertools
import json
import os
import random
import shutil

import cv2
import numpy as np
import pytest

from carcounter.counting import VehicleCounter
from carcounter.evaluation_associations import applied_links
from carcounter.evaluation_clip import record_annotation_clip
from carcounter.evaluation_links import evaluate_recovery_links
from carcounter.evaluation_variant import evaluate_variant
from carcounter.journey_provenance import ProvenanceError
from carcounter.journey_replay import read_observation_rows, replay_counter
from carcounter.journeys import AccessJourneyMonitor
from carcounter.output_guard import ensure_outputs_spare_inputs
from carcounter.track_lifetimes import LIFETIME_OFFSET, purged_between
from scripts.evaluate_independent_minute import main as evaluate_main
from scripts.review_access_journeys import main as audit_main
from tests.test_identity_recovery import profile_config
from tests.test_independent_evaluation import (
    journey, obs_rows, read_reference_rows, ref_row)
from tests.test_journey_audit import write_fixture
from tests.test_review6_regressions import LINK, _recovery_case, _verdicts


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_clip(path, frames, shade=0):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 30, (320, 240))
    assert writer.isOpened()
    for _ in range(frames):
        writer.write(np.full((240, 320, 3), shade, np.uint8))
    writer.release()
    return path


def register_clip(tmp_path, package_path, manifest, criteria=None):
    """Registra un clip sintético en el manifiesto y en la referencia reconciliada."""
    frames = json.loads(package_path.read_text(encoding="utf-8"))["run"]["processed_frames"]
    clip = make_clip(tmp_path / "minuto.avi", frames)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["piezas"][clip.name] = {"sha256": sha(clip)}
    manifest.write_text(json.dumps(data), encoding="utf-8")
    if criteria:
        signed = json.loads(criteria.read_text(encoding="utf-8"))
        signed["referencia"]["clip_sha256"] = sha(clip)
        criteria.write_text(json.dumps(signed), encoding="utf-8")
    return clip


# --- P0-1: modo, decisión y aplicación cuentan lo mismo ---

def _report(mode="recovery", **link):
    return {"mode": mode, "associations": [{**LINK, **link}]}


@pytest.mark.parametrize("report", [
    _report(applied=False), _report(applied=None), _report(decision="rejected"),
    _report(decision=None), _report(status="suggested"), _report(mode="suggestions"),
    _report(mode=None), _report(candidate_track=None),
    {"mode": "recovery", "associations": [LINK, LINK]},
    {"mode": "recovery", "associations": [LINK, {**LINK, "journey_number": 2, "ended_track": 20}]}])
def test_contradictory_associations_are_rejected(report):
    with pytest.raises(ProvenanceError):
        applied_links(report)


def test_authentic_suggestions_apply_nothing():
    assert applied_links(_report(mode="suggestions", applied=False, status="suggested")) == {}


def test_every_applied_link_gets_a_verdict_without_human_reference():
    verdicts = evaluate_recovery_links(_report(), {"vehicles": []}, {"vehicles": []})
    assert verdicts[1]["verdict"] == "sin_cobertura_humana"


# --- Alta 1: la derivación incrustada es la del reporte ---

def _derivation(**values):
    def alter(package):
        package["run"]["derivation"].update(values)
    return alter


def _recovery_section(package):
    package["recovery"]["settings"] = {"x": 1}


def _totals(package):
    package["totals"]["events"] = 9


@pytest.mark.parametrize("alter,reason", [
    (_derivation(associations=[{**LINK, "candidate_track": 368}]), "enlaces del reporte"),
    (_derivation(associations=[{**LINK, "ended_track": 11}]), "enlaces del reporte"),
    (_derivation(associations=[]), "enlaces del reporte"),
    (_derivation(associations=[LINK, LINK]), "duplicado"),
    (_derivation(associations=[{**LINK, "applied": False}]), "sin aplicar"),
    (_derivation(mode="suggestions"), "otro mode"),
    (_derivation(settings={"x": 1}), "otro settings"),
    (_recovery_section, "sección recovery"), (_totals, "totales")])
def test_embedded_derivation_must_match_the_report(tmp_path, alter, reason, capsys):
    code, payload = _recovery_case(tmp_path, alter_package=alter)
    assert (code, payload) == (2, None)
    assert reason in capsys.readouterr().err


# --- P0-2: el clip usado es el congelado ---

def _clip_case(tmp_path):
    from tests.test_evaluator_review_regressions import (
        _complete_criteria, _evaluation_fixture, _origin_manifest)
    reference, package, observations = _evaluation_fixture(tmp_path)
    criteria = tmp_path / "criterios.json"
    criteria.write_text(json.dumps(
        {**_complete_criteria(), "referencia": {"sha256": sha(reference)}}), encoding="utf-8")
    manifest = _origin_manifest(tmp_path, package, observations)
    clip = register_clip(tmp_path, package, manifest, criteria)

    def run(*extra):
        output = tmp_path / f"eval-{len(list(tmp_path.glob('eval-*')))}"
        code = evaluate_main([
            "--reference", str(reference), "--base-package", str(package),
            "--base-observations", str(observations), "--frozen-criteria", str(criteria),
            "--origin-manifest", str(manifest), "--output-dir", str(output), *extra])
        target = output / "evaluacion.json"
        return code, json.loads(target.read_text(encoding="utf-8")) if target.exists() else None
    return clip, criteria, run


def test_substitute_clip_with_same_size_and_length_is_rejected(tmp_path, capsys):
    clip, _criteria, run = _clip_case(tmp_path)
    frames = int(cv2.VideoCapture(str(clip)).get(cv2.CAP_PROP_FRAME_COUNT))
    other = make_clip(tmp_path / "otro.avi", frames, shade=90)
    assert run("--clip", str(other)) == (2, None)
    assert "huella no coincide" in capsys.readouterr().err


def test_registered_clip_is_resolved_and_an_identical_copy_is_the_same_clip(tmp_path):
    clip, _criteria, run = _clip_case(tmp_path)
    code, payload = run()
    assert code == 0
    assert payload["resultado"]["nivel"] == "aceptacion"
    assert payload["manifest"]["clip"]["sha256"] == sha(clip)
    moved = tmp_path / "copia" / "x.avi"
    moved.parent.mkdir()
    shutil.move(clip, moved)
    code, payload = run("--clip", str(moved))
    assert code == 0
    assert payload["resultado"]["nivel"] == "aceptacion"


def test_missing_clip_blocks_acceptance(tmp_path):
    clip, _criteria, run = _clip_case(tmp_path)
    clip.unlink()
    code, payload = run()
    assert code == 0
    assert payload["resultado"]["nivel"] == "provisional"
    assert any("falta el clip" in reason for reason in payload["resultado"]["razones"])


def test_reference_reconciled_on_another_clip_is_not_acceptance(tmp_path):
    _clip, criteria, run = _clip_case(tmp_path)
    data = json.loads(criteria.read_text(encoding="utf-8"))
    data["referencia"]["clip_sha256"] = "0" * 64
    criteria.write_text(json.dumps(data), encoding="utf-8")
    _code, payload = run()
    assert payload["resultado"]["nivel"] == "provisional"


def test_annotation_pass_is_bound_to_its_clip(tmp_path):
    clip = make_clip(tmp_path / "a.avi", 5)
    target = tmp_path / "pasada.csv"
    assert record_annotation_clip(target, clip)["sha256"] == sha(clip)
    copy = tmp_path / "b.avi"
    shutil.copy(clip, copy)
    record_annotation_clip(target, copy)
    with pytest.raises(ValueError, match="otro clip"):
        record_annotation_clip(target, make_clip(tmp_path / "c.avi", 5, shade=90))


# --- Alta 2 y Media 3: vidas de un ID y duplicados por cuadro ---

def _live(config, positions, tmp_path=None, **monitor_options):
    """Contador y monitor en el orden de main.py."""
    path = tmp_path / "observaciones.csv" if tmp_path else None
    size = (120, 60)
    counter = VehicleCounter(
        {name: np.array(points, np.int32) for name, points in config["zones"].items()},
        [], min_origin_frames=config["settings"]["min_origin_frames"],
        min_dest_frames=config["settings"]["min_dest_frames"], frame_size=size,
        zone_roles=config["zone_roles"], directions=config.get("directions"))
    monitor = AccessJourneyMonitor(
        zone_roles=config["zone_roles"], access="Oeste", run_id="run-a", observation_path=path,
        **monitor_options)
    final = max(positions)
    for frame in range(1, final + 1):
        counter.set_frame(frame)
        raw = [(x - 2, y - 2, x + 2, y + 2, track, "car") for track, x, y in positions.get(frame, [])]
        boxes = counter.lifetimes.resolve_boxes(raw)
        for x1, y1, x2, y2, track, name in boxes:
            counter.update(track, (x1 + x2) // 2, (y1 + y2) // 2, name, "zones",
                           bbox=(x1, y1, x2, y2))
        if frame % 120 == 0:
            counter.purge_stale()
        monitor.update(frame, boxes, counter)
    monitor.close()
    return counter, monitor.finish(final, counter.counting_events), path


ENTRY = {2: 5, 3: 7, 4: 9, 5: 50}
EXIT = {6: 81, 7: 86, 8: 91}


def _crossing(*offsets_and_paths):
    return {frame + offset: [(7, x, 20)]
            for offset, path in offsets_and_paths for frame, x in path.items()}


def test_reused_id_after_purge_is_another_journey(tmp_path):
    positions = _crossing((0, ENTRY), (250, {**ENTRY, **EXIT}))
    counter, result, path = _live(profile_config(), positions, tmp_path)
    assert [(row["track_id"], row["status"]) for row in result["journeys"]] == [
        (7, "incomplete"), (7 + LIFETIME_OFFSET, "exit_counted")]
    assert [event["track_id"] for event in counter.counting_events] == [7 + LIFETIME_OFFSET]
    rows = read_observation_rows(path)
    replayed = replay_counter(profile_config(), rows, frame_size=(120, 60))
    assert replayed.counting_events == counter.counting_events


def test_two_exits_of_a_reused_id_do_not_share_a_journey():
    path = {**ENTRY, **EXIT}
    _counter, result, _path = _live(profile_config(), _crossing((0, path), (250, path)))
    assert [row["event_count"] for row in result["journeys"]] == [1, 1]
    assert result["totals"]["multiple_event_journeys"] == 0


def test_reuse_after_admission_closes_is_excluded():
    path = {**ENTRY, **EXIT}
    _counter, result, _path = _live(
        profile_config(), _crossing((0, ENTRY), (250, path)), admission_end_frame=100)
    assert [(row["track_id"], row["status"]) for row in result["journeys"]] == [(7, "incomplete")]
    assert result["totals"]["excluded_after_admission"] == 1


def test_old_csv_mixing_two_lives_is_rejected(tmp_path):
    path = tmp_path / "viejo.csv"
    lines = ["frame,track_id,x,y,x1,y1,x2,y2,class"]
    lines += [f"{frame},7,5,20,3,18,7,22,car" for frame in (5, 252)]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="otro vehículo"):
        read_observation_rows(path)


def test_purged_between_matches_the_counter():
    for last, back in itertools.product(range(30, 50), range(230, 490, 7)):
        counter = VehicleCounter({}, [])
        for frame in range(last, back + 1):
            counter.set_frame(frame)
            if frame in (last, back):
                counter.update(counter.lifetimes.resolve(7), 5, 5, "car", "zones")
            if frame % 120 == 0:
                counter.purge_stale()
        assert (7 + LIFETIME_OFFSET in counter.tracks_info) == purged_between(last, back)


def test_duplicate_boxes_in_one_frame_count_as_one():
    duplicated = {2: [(7, 5, 20)] * 3, 3: [(7, 50, 20)],
                  4: [(7, 91, 20)] * 3}
    counter, result, _path = _live(profile_config(), duplicated)
    assert counter.counting_events == []
    assert result["journeys"] == []
    direct = VehicleCounter({}, [])
    direct.set_frame(2)
    for _ in range(3):
        direct.update(7, 5, 20, "car", "zones")
    assert direct._track_observations[7]["observed_frames"] == 1


# --- Alta 3: la dirección exige continuidad ---

def _directional():
    config = profile_config()
    exit_zone = next(name for name, role in config["zone_roles"].items()
                     if role.get("access") == "Este")
    config["zone_roles"][exit_zone] = {**config["zone_roles"][exit_zone], "direction": "este"}
    config["directions"] = {"este": [[0, 0], [10, 0]]}
    return config


def test_direction_evidence_does_not_survive_a_gap():
    reverse = {**ENTRY, 6: 81, 26: 96, 27: 92, 28: 89}
    counter, _result, _path = _live(_directional(), _crossing((0, reverse)))
    assert counter.counting_events == []
    assert len(counter.trails[7]) == len(reverse)


def test_advance_after_the_gap_and_observed_stop_still_count():
    after_gap = {**ENTRY, 6: 81, 26: 85, 27: 89, 28: 94}
    stopped = {**ENTRY, 6: 81, 7: 86, **{frame: 88 for frame in range(8, 30)}, 30: 92}
    for path in (after_gap, stopped):
        counter, _result, _path = _live(_directional(), _crossing((0, path)))
        assert [event["destination"] for event in counter.counting_events] == ["Este"]


# --- Alta 4: ninguna salida pisa un insumo ---

@pytest.mark.parametrize("placement", ["directo", "simbolico", "duro", "caso"])
def test_audit_never_overwrites_its_inputs(tmp_path, placement, capsys):
    fixture = write_fixture(tmp_path, with_video=False)
    output = tmp_path / "salida"
    (output / "casos" / "3").mkdir(parents=True)
    target = output / ("casos/3/reporte.json" if placement == "caso" else "report.json")
    identity = target
    if placement in ("simbolico", "duro"):
        identity = fixture["identity_path"]
        getattr(os, "symlink" if placement == "simbolico" else "link")(identity, target)
    else:
        shutil.copy(fixture["identity_path"], target)
    before = sha(identity)
    args = ["--journey-package", str(fixture["package_path"]), "--no-media",
            "--observations", str(fixture["observations"]), "--config", str(fixture["config"]),
            "--output-dir", str(output)]
    assert audit_main(args + ["--identity-report", str(identity)]) == 2
    assert "sobrescribiría" in capsys.readouterr().err
    assert sha(identity) == before
    assert audit_main(args + ["--decisions", str(output / "report.json")]) == 2
    assert sha(identity) == before


def test_audit_folder_can_be_reopened(tmp_path):
    fixture = write_fixture(tmp_path, with_video=False)
    args = ["--journey-package", str(fixture["package_path"]), "--no-media",
            "--observations", str(fixture["observations"]), "--config", str(fixture["config"]),
            "--identity-report", str(fixture["identity_path"]),
            "--output-dir", str(tmp_path / "salida")]
    assert audit_main(args) == 0
    assert audit_main(args) == 0


def test_output_guard_sees_links_and_folders(tmp_path):
    source = tmp_path / "report.json"
    source.write_text("{}", encoding="utf-8")
    out = tmp_path / "out"
    out.mkdir()
    (out / "simbolico.json").symlink_to(source)
    os.link(source, out / "duro.json")
    for target in (source, tmp_path / "out" / ".." / "report.json",
                   out / "simbolico.json", out / "duro.json"):
        with pytest.raises(ValueError, match="sobrescribiría"):
            ensure_outputs_spare_inputs([target], [source])
    with pytest.raises(ValueError, match="sobrescribiría"):
        ensure_outputs_spare_inputs([source], [tmp_path])
    ensure_outputs_spare_inputs([out / "nuevo.json", None], [source, None])


# --- Media 1: un empate nunca publica una identidad arbitraria ---

def _tie_case(numbers):
    """A y B con dos recorridos idénticos sobre A; el sobrante no es de B."""
    reference = read_reference_rows([
        ref_row("A", 100, exit_frame=200, puntos_control="140:30:90;150:30:90"),
        ref_row("B", 100, exit_frame=200, puntos_control="140:60:90;150:60:90")])
    journeys = [
        journey(numbers[0], 100, exit_frame=200, track_id=10, exit_destination="Norte"),
        journey(numbers[1], 100, exit_frame=200, track_id=20, exit_destination="Sur")]
    rows = (obs_rows(numbers[0], range(95, 210), x=30, y=90, track_id=10)
            + obs_rows(numbers[1], range(95, 210), x=30, y=90, track_id=20))
    return evaluate_variant(reference, journeys, rows)


def test_tie_publishes_candidates_instead_of_a_journey():
    first, second = _tie_case((1, 2)), _tie_case((2, 1))
    assert first["vehicles"] == second["vehicles"]
    assert first["duplicates"] == second["duplicates"]
    statuses = {record["key"]: record for record in first["vehicles"]}
    assert statuses["A"]["status"] == "no_evaluable"
    assert statuses["B"]["status"] == "vehiculo_distinto"
    for record in statuses.values():
        assert record["journey_number"] is None
        assert record["journey_candidates"] == [1, 2]
        assert "system_destination" not in record


def test_random_ties_publish_the_same_identity_under_any_naming():
    rng = random.Random(46033)
    for _ in range(600):
        humans, journeys = rng.randint(1, 4), rng.randint(1, 5)
        costs = [{j: (rng.choice(("verificado", "no_verificable", "fallido")), rng.randint(0, 2))
                  for j in range(journeys) if rng.random() < 0.8} for _ in range(humans)]
        outcomes = []
        for _ in range(5):
            keys = rng.sample("ABCD", humans)
            numbers = rng.sample(range(1, journeys + 1), journeys)
            outcomes.append(_verdicts(costs, keys, numbers))
        assert all(outcome == outcomes[0] for outcome in outcomes), costs


# --- Media 2: cada grupo con su déficit ---

def _group_tie(first, second, group="dos_ruedas"):
    reference = read_reference_rows([
        ref_row(key, 100, exit_frame=200, grupo_eps=name, puntos_control="140:30:10;150:30:10")
        for key, name in zip("AB", (first, second))])
    return evaluate_variant(
        reference, [journey(1, 100, exit_frame=200, group=group)],
        obs_rows(1, range(95, 210), x=30, y=10))


def test_deficit_of_another_group_stays_out_of_the_main_indicators():
    result = _group_tie("dos_ruedas", "dos_ruedas")
    assert result["coverage"]["in_main_evaluation"] == 0
    assert "deficit_empates" not in result["counts"]
    assert set(result["indicators"]["main"].values()) == {0}
    assert result["indicators"]["total"]["tie_deficit"] == 1
    assert result["indicators"]["total"]["unions"] == 1
    assert result["tie_deficit_by_group"] == {"dos_ruedas": 1}


def test_deficit_between_groups_is_mixed_whoever_loses():
    for groups in (("ligeros", "dos_ruedas"), ("dos_ruedas", "ligeros")):
        assert _group_tie(*groups)["tie_deficit_by_group"] == {"mixto": 1}
