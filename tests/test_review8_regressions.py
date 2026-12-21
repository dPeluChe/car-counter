"""Regresiones del séptimo review: lo que b28c1e1 aún aceptaba."""

import argparse
import json
import os
import random
import shutil

import pytest

from carcounter.annotation_seal import close as close_pass
from carcounter.evaluation_anomalies import MIXED
from carcounter.evaluation_clip import expected_clip_sha, record_annotation_clip
from carcounter.evaluation_manifests import COMPLEMENT_NAME, plan_manifests
from carcounter.evaluation_report_check import verify_report_consistency
from carcounter.evaluation_variant import evaluate_variant
from carcounter.identity_apply import build_derived_rows, replay_recovered
from carcounter.journey_provenance import ProvenanceError
from carcounter.journey_replay import read_observation_rows, replay_counter
from carcounter.journey_runtime import add_journey_arguments, validate_journey_args
from carcounter.journey_video import render_access_journey_video
from carcounter.output_guard import publish_texts
from carcounter.track_lifetimes import TrackLifetimes, lifetime_id, original_id
from scripts.annotate_minute import main as annotate_main
from scripts.evaluate_independent_minute import main as evaluate_main
from scripts.verify_annotation_passes import main as passes_main
from tests.report_fixtures import complete_report
from tests.test_evaluator_review_regressions import _complete_criteria, _evaluation_fixture
from tests.test_identity_recovery import moving_track, profile_config
from tests.test_independent_evaluation import (
    journey, obs_rows, read_reference_rows, ref_row)
from tests.test_review4_regressions import _provenance_report
from tests.test_review6_regressions import LINK, _recovery_case
from tests.test_review7_regressions import (
    ENTRY, EXIT, _directional, _live, make_clip, sha)


# --- paquete con complementario, como el real ---

class Package:
    """Principal con los insumos; el complementario registra clip y plano."""

    def __init__(self, root):
        self.root = root
        self.reference, self.package, self.observations = _evaluation_fixture(root)
        self.frames = json.loads(self.package.read_text(encoding="utf-8"))["run"]["processed_frames"]
        self.clip = make_clip(root / "minuto.avi", self.frames)
        self.plan = root / "plano.png"
        self.plan.write_bytes(b"plano")
        self.manifest = self.write("manifiesto.json", self.observations, self.package,
                                   **{"plantilla.csv": "sin huella"})
        self.complement = self.write(
            COMPLEMENT_NAME, self.clip, self.plan, complemento_de="manifiesto.json")
        self.criteria = root / "criterios.json"
        self.sign(self.clip)

    def write(self, name, *files, complemento_de=None, paquete="prueba", **notes):
        path = self.root / name
        path.parent.mkdir(exist_ok=True)
        data = {"schema_version": 1, "paquete": paquete,
                "piezas": {**{file.name: {"sha256": sha(file)} for file in files}, **notes}}
        if complemento_de:
            data["complemento_de"] = complemento_de
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def sign(self, clip):
        self.criteria.write_text(json.dumps({
            **_complete_criteria(),
            "referencia": {"sha256": sha(self.reference), "clip_sha256": sha(clip)}}),
            encoding="utf-8")

    def run(self, *extra, output="eval", manifests=None):
        target = self.root / output
        args = ["--reference", self.reference, "--base-package", self.package,
                "--base-observations", self.observations, "--frozen-criteria", self.criteria,
                "--output-dir", target, *extra]
        for manifest in manifests or [self.manifest]:
            args += ["--origin-manifest", manifest]
        code = evaluate_main([str(arg) for arg in args])
        result = target / "evaluacion.json"
        payload = json.loads(result.read_text(encoding="utf-8")) if code == 0 else None
        return code, payload


@pytest.fixture
def package(tmp_path):
    return Package(tmp_path)


def test_control_package_with_complement_reaches_acceptance(package):
    code, payload = package.run()
    assert code == 0
    assert payload["resultado"] == {"nivel": "aceptacion", "razones": []}
    origin = payload["origin_manifest"]
    assert origin["ausentes"] == []
    credited = {piece["pieza"]: piece["manifiestos"] for piece in origin["piezas"]}
    assert credited["plano.png"] == [str(package.complement)]
    assert payload["manifest"]["clip"]["manifiesto"] == str(package.complement)


# --- P0: ninguna salida cae sobre algo que la evaluación lee ---

@pytest.mark.parametrize("output", ["evaluacion.json", "evaluacion.md"])
@pytest.mark.parametrize("link", [os.link, os.symlink])
@pytest.mark.parametrize("overwrite", [(), ("--overwrite",)])
@pytest.mark.parametrize("piece", ["clip", "plan", "complement", "reference"])
def test_linked_output_never_destroys_an_input(package, output, link, overwrite, piece, capsys):
    source = getattr(package, piece)
    before = sha(source)
    folder = package.root / "eval"
    folder.mkdir()
    link(source, folder / output)
    assert package.run(*overwrite) == (2, None)
    assert "sobrescribiría" in capsys.readouterr().err
    assert sha(source) == before
    assert [path.name for path in folder.iterdir()] == [output]


def test_explicit_clip_and_unsigned_pieces_are_protected(package):
    folder = package.root / "eval"
    folder.mkdir()
    template = package.root / "plantilla.csv"
    template.write_text("clave\n", encoding="utf-8")
    os.link(template, folder / "evaluacion.md")
    assert package.run("--overwrite") == (2, None)
    (folder / "evaluacion.md").unlink()
    copy = package.root / "copia.avi"
    shutil.copy(package.clip, copy)
    os.link(copy, folder / "evaluacion.json")
    assert package.run("--clip", copy, "--overwrite") == (2, None)
    assert sha(copy) == sha(package.clip)


def test_outputs_cannot_be_the_same_file_and_previous_markdown_is_evidence(package, capsys):
    folder = package.root / "eval"
    folder.mkdir()
    (folder / "evaluacion.json").write_text("{}", encoding="utf-8")
    os.link(folder / "evaluacion.json", folder / "evaluacion.md")
    assert package.run("--overwrite") == (2, None)
    assert "mismo archivo" in capsys.readouterr().err
    (folder / "evaluacion.json").unlink()
    assert package.run() == (2, None)
    assert "ya existe" in capsys.readouterr().err
    assert package.run("--overwrite")[0] == 0


def test_publishing_replaces_names_without_touching_linked_contents(tmp_path):
    foreign = tmp_path / "ajeno"
    foreign.write_text("intacto", encoding="utf-8")
    os.link(foreign, tmp_path / "a")
    (tmp_path / "b").symlink_to(foreign)
    publish_texts({tmp_path / "a": "1", tmp_path / "b": "2"})
    assert foreign.read_text(encoding="utf-8") == "intacto"
    assert [(tmp_path / name).read_text(encoding="utf-8") for name in "ab"] == ["1", "2"]
    with pytest.raises(OSError):
        publish_texts({tmp_path / "c": "1", tmp_path / "no" / "d": "2"})
    assert sorted(path.name for path in tmp_path.iterdir()) == ["a", "ajeno", "b"]


def test_other_tools_do_not_write_over_their_video(tmp_path):
    video = make_clip(tmp_path / "video.avi", 3)
    before = sha(video)
    os.link(video, tmp_path / "salida.json")
    with pytest.raises(ValueError, match="sobrescribiría"):
        render_access_journey_video(
            video_path=video, observations_path="o.csv", journey_package_path="p.json",
            output_path=video)
    parser = argparse.ArgumentParser()
    add_journey_arguments(parser)
    parser.add_argument("--output-json")
    args = parser.parse_args(
        ["--overwrite-outputs", "--output-json", str(tmp_path / "salida.json")])
    errors = validate_journey_args(args, {"raw_config": {}, "video_path": str(video)})
    assert any("sobrescribiría" in error for error in errors)
    assert sha(video) == before


# --- Alta: los manifiestos auxiliares no relevan al paquete ---

def test_auxiliary_manifest_does_not_hide_the_complement(package, capsys):
    package.plan.write_bytes(b"prueba")
    assert package.run() == (2, None)
    extra = package.write("otros/aux.json", package.clip)
    assert package.run(manifests=[package.manifest, extra]) == (2, None)
    assert "plano.png" in capsys.readouterr().err


@pytest.mark.parametrize("order", [(0, 1, 2), (0, 2, 1)])
@pytest.mark.parametrize("explicit", [True, False])
def test_auxiliary_manifest_cannot_authorize_another_clip(package, order, explicit, capsys):
    other = make_clip(package.root / "otro.avi", package.frames, shade=90)
    package.sign(other)
    manifests = [package.manifest, package.complement, package.write("extra.json", other)]
    extra = ("--clip", other) if explicit else ()
    assert package.run(*extra, manifests=[manifests[i] for i in order]) == (2, None)
    assert "más de un video" in capsys.readouterr().err


def test_clip_registered_only_by_an_auxiliary_is_not_verified(package):
    package.complement.unlink()
    auxiliary = package.write("extra.json", package.clip)
    code, payload = package.run("--clip", package.clip, manifests=[package.manifest, auxiliary])
    assert code == 0
    assert payload["resultado"]["nivel"] == "provisional"
    assert payload["manifest"]["clip"]["verificado"] is False


def test_auxiliary_manifest_must_share_the_origin(package, capsys):
    auxiliary = package.write("extra.json", package.plan, paquete="otro")
    assert package.run(manifests=[package.manifest, auxiliary]) == (2, None)
    assert "misma procedencia" in capsys.readouterr().err
    auxiliary = package.write("extra.json", package.plan)
    code, payload = package.run(manifests=[package.manifest, auxiliary])
    assert code == 0
    assert payload["resultado"]["nivel"] == "aceptacion"
    credited = {piece["pieza"]: piece["manifiestos"]
                for piece in payload["origin_manifest"]["piezas"]}
    assert credited["plano.png"] == [str(package.complement), str(auxiliary)]


def test_foreign_complement_is_rejected(package, capsys):
    package.write(COMPLEMENT_NAME, package.clip, package.plan, complemento_de="otro.json")
    assert package.run() == (2, None)
    assert "misma procedencia" in capsys.readouterr().err


def test_complement_is_always_included_once(package):
    alias = package.root / "." / COMPLEMENT_NAME
    plan = plan_manifests([package.manifest, alias, package.manifest])
    assert plan.package == (str(package.manifest), str(package.complement))
    assert plan.auxiliary == ()


def test_altered_copy_inside_the_package_is_rejected_even_if_the_input_is_elsewhere(
        package, capsys):
    folder = package.root / "copia"
    folder.mkdir()
    for path in (package.manifest, package.complement, package.clip, package.plan,
                 package.package, package.observations):
        shutil.copy(path, folder)
    manifest = folder / package.manifest.name
    assert package.run(manifests=[manifest])[0] == 0
    (folder / package.package.name).write_text("{}", encoding="utf-8")
    assert package.run(manifests=[manifest], output="otra") == (2, None)
    assert package.package.name in capsys.readouterr().err


# --- Alta: el reporte no puede contradecirse ---

def _zero_case(tmp_path, alter=None):
    reference, package, observations = _evaluation_fixture(tmp_path)
    report = _provenance_report(tmp_path, package, observations, [])
    data = json.loads(report.read_text(encoding="utf-8"))
    if alter:
        alter(data)
    report.write_text(json.dumps(data), encoding="utf-8")
    return evaluate_main([
        "--reference", str(reference), "--base-package", str(package),
        "--base-observations", str(observations), "--recovery-report", str(report),
        "--output-dir", str(tmp_path / "eval")])


def _set(path, value):
    def alter(report):
        *parents, last = path.split(".")
        for name in parents:
            report = report[name]
        report[last] = value
    return alter


def _drop(name):
    return lambda report: report.pop(name)


def _invented_recovery(report):
    report["summary"]["accepted"] = 4
    report["recovered_event_count"] = 5
    report["variants"]["recuperacion"]["events"] = 5


def _extra_event(report):
    report["recovered_events"].append(dict(report["recovered_events"][0], journey_number=9))
    report["recovered_event_count"] = 2


def _other_destination(report):
    report["recovered_events"][0]["destination"] = "Sur"


def test_consistent_zero_link_report_is_accepted(tmp_path):
    assert _zero_case(tmp_path) == 0


@pytest.mark.parametrize("alter", [
    _invented_recovery, _extra_event, _other_destination, _drop("associations"),
    _drop("summary"), _drop("variants"), _drop("recovered_events"), _drop("gap_incidents"),
    _drop("original_event_count"), _drop("recovered_event_count"),
    _set("associations", None), _set("associations", {}), _set("summary.accepted", 4),
    _set("summary.rejected", 1), _set("summary.incomplete_journeys", 3),
    _set("summary.journeys_analyzed", 2), _set("summary.gap_warnings", 1),
    _set("recovered_event_count", 36), _set("variants.recuperacion.events", 36),
    _set("variants.links", {}), _set("outputs", {"observations_sha256": "0" * 64}),
    _set("associations", [{"journey_number": 1, "decision": "rejected", "applied": False}])])
def test_contradictory_zero_link_report_is_rejected(tmp_path, alter, capsys):
    assert _zero_case(tmp_path, alter) == 2
    assert "report" in capsys.readouterr().err
    assert not (tmp_path / "eval").exists()


def _hypothesis(mode, *, snapshot=True):
    """Corrida con un recorrido interrumpido y un enlace propuesto, sin aplicar."""
    config = profile_config()
    rows = (moving_track(10, range(1, 31), 5, 50, journey=1)
            + moving_track(951, range(31, 61), 52, 95))
    for row in rows:
        row["bbox"] = tuple(int(value) for value in row["bbox"])
        row["group"] = "ligeros"
    link = {**LINK, "applied": False, "status": "suggested"}
    derived, _map = build_derived_rows(rows, [link])
    _counter, recovered = replay_recovered(
        config, derived, [link], frame_size=(120, 60), frame_offset=100)
    base = {"journeys": [{"journey_number": 1, "track_id": 10, "exit_frame": ""}], "events": [],
            "run": {"config_snapshot": config} if snapshot else {}}
    assert len(recovered) == 1
    return complete_report({"mode": mode, "associations": [link]}, base, recovered), base, rows


@pytest.mark.parametrize("mode", ["diagnostic", "suggestions"])
def test_legitimate_hypothesis_is_recomputed(mode):
    report, base, rows = _hypothesis(mode)
    assert verify_report_consistency(report, base, rows) == "recalculados"
    report["recovered_events"][0]["destination"] = "Norte"
    with pytest.raises(ProvenanceError, match="eventos recuperados"):
        verify_report_consistency(report, base, rows)


def test_hypothesis_without_frozen_zones_is_declared():
    report, base, rows = _hypothesis("suggestions", snapshot=False)
    assert verify_report_consistency(report, base, rows) == "sin_recalculo"


def test_report_must_decide_exactly_on_the_open_journeys():
    base = {"journeys": [{"journey_number": 1, "track_id": 10, "exit_frame": 25}], "events": []}
    link = {"journey_number": 1, "decision": "rejected", "applied": False}
    report = complete_report({"mode": "recovery", "associations": [link]}, base)
    with pytest.raises(ProvenanceError, match="decide sobre"):
        verify_report_consistency(report, base, [])


# --- Alta: ningún indicador depende de la numeración ---

def _group_case(numbers, groups=("ligeros", "dos_ruedas")):
    reference = read_reference_rows([
        ref_row("A", 100, exit_frame=200, puntos_control="140:30:90;150:30:90")])
    journeys, rows = [], []
    for number, track, group in zip(numbers, (10, 11), groups):
        journeys.append(journey(number, 100, exit_frame=200, track_id=track, group=group))
        rows += obs_rows(number, range(95, 210), x=30, y=90, track_id=track)
    return evaluate_variant(reference, journeys, rows)


def test_surplus_between_groups_is_mixed_whatever_the_numbers():
    first, second = _group_case((1, 2)), _group_case((2, 1))
    assert first["indicators"] == second["indicators"]
    assert first["indicators"]["main"]["system_only"] == 0
    assert first["indicators"]["mixed"]["system_only"] == 1
    assert first["indicators"]["total"]["system_only"] == 1
    assert first["system_only_by_group"] == {MIXED: 1}
    same = _group_case((1, 2), groups=("ligeros", "ligeros"))
    assert same["indicators"]["main"]["system_only"] == 1
    assert same["indicators"]["mixed"]["system_only"] == 0


def test_two_vehicles_and_two_journeys_in_dispute_confirm_no_anomaly():
    """Cada recorrido puede ser de un vehículo distinto: no sobra ninguno."""
    reference = read_reference_rows([
        ref_row(key, 100, exit_frame=200, puntos_control="140:30:90;150:30:90") for key in "AB"])
    result = evaluate_variant(
        reference, [journey(number, 100, exit_frame=200) for number in (1, 2)],
        obs_rows(1, range(95, 210), x=30, y=90) + obs_rows(2, range(95, 210), x=30, y=90))
    assert result["duplicates"] == result["unions"] == []
    assert len(result["spatial_compatibilities"]) == 4


NUMBER_FIELDS = {
    "journey_number", "journey_numbers", "assigned_journey", "unexplained_journeys",
    "journey_candidates", "assigned_candidates", "system_only_journeys",
    "system_contested_journeys", "system_borderline_journeys"}
KEY_FIELDS = {"key", "keys", "unsupported_keys"}


def _canonical(value, keys, numbers, field=None):
    """Resultado con cada clave y recorrido en su identidad física, sin orden."""
    if isinstance(value, dict):
        return {name: _canonical(item, keys, numbers, name) for name, item in value.items()}
    if isinstance(value, (list, tuple)):
        return sorted((_canonical(item, keys, numbers, field) for item in value),
                      key=lambda item: json.dumps(item, sort_keys=True))
    if value is not None and field in NUMBER_FIELDS:
        return numbers[value]
    if value is not None and field in KEY_FIELDS:
        return keys[value]
    return value


def test_everything_published_is_invariant_to_names_and_order():
    rng = random.Random(1)
    groups, places = ("ligeros", "ligeros", "dos_ruedas", ""), (30, 34, 38, 60)
    for _ in range(120):
        humans = [(rng.choice(groups), rng.choice((100, 100, 101)), rng.choice(places),
                   rng.random() < 0.8, rng.choice(("Norte", "Sur"))) for _ in range(rng.randint(1, 4))]
        system = [(rng.choice(groups), rng.choice((100, 100, 101)), rng.choice(places),
                   rng.random() < 0.1, rng.choice(("Norte", "Sur"))) for _ in range(rng.randint(1, 5))]
        outcomes = []
        for _ in range(4):
            keys = rng.sample("ABCDEF", len(humans))
            numbers = rng.sample(range(1, 9), len(system))
            reference = [ref_row(
                key, entry, exit_frame=200, destination=destination, grupo_eps=group,
                puntos_control=f"140:{x}:90;150:{x}:90" if controls else "")
                for key, (group, entry, x, controls, destination) in zip(keys, humans)]
            pairs = list(zip(numbers, system))
            rng.shuffle(reference)
            rng.shuffle(pairs)
            result = evaluate_variant(
                read_reference_rows(reference),
                [journey(number, entry, exit_frame=200, destination=destination, group=group,
                         present_at_start=start)
                 for number, (group, entry, _x, start, destination) in pairs],
                [row for number, (_g, _e, x, _s, _d) in pairs
                 for row in obs_rows(number, range(138, 153), x=x, y=90)])
            outcomes.append(_canonical(
                result, {key: i for i, key in enumerate(keys)},
                {number: i for i, number in enumerate(numbers)}))
        assert all(outcome == outcomes[0] for outcome in outcomes), (humans, system)


# --- Media: la huella no se inventa para anotaciones previas ---

HEADER = "clave,grupo_eps,acceso,cuadro_entrada,cuadro_fin"


def test_existing_annotations_do_not_get_a_clip_silently(tmp_path):
    clip = make_clip(tmp_path / "a.avi", 5)
    target = tmp_path / "pasada.csv"
    target.write_text(f"{HEADER}\nH1,ligeros,Oeste,3,6\n", encoding="utf-8")
    with pytest.raises(ValueError, match="migrate-clip-record"):
        record_annotation_clip(target, clip)
    assert annotate_main(["--video", str(clip), "--output", str(target)]) == 2
    assert not (tmp_path / "pasada.csv.clip.json").exists()
    record = record_annotation_clip(target, clip, migration="revisor: mismo clip")
    assert record["procedencia"] == "declarada"
    assert record["migracion"]["vehiculos_previos"] == 1
    assert record["migracion"]["csv_sha256"] == sha(target)
    reopened = record_annotation_clip(target, clip)
    assert {key: reopened[key] for key in record} == record


def test_empty_template_starts_a_verified_pass(package):
    target = package.root / "pasada.csv"
    target.write_text(HEADER + "\n", encoding="utf-8")
    expected = expected_clip_sha(journey_package=package.package)
    assert expected == sha(package.clip)
    other = make_clip(package.root / "otro.avi", package.frames, shade=90)
    with pytest.raises(ValueError, match="no es el clip"):
        record_annotation_clip(target, other, expected_sha=expected)
    assert annotate_main(["--video", str(other), "--output", str(target),
                          "--journey-package", str(package.package)]) == 2
    assert not (package.root / "pasada.csv.clip.json").exists()
    record = record_annotation_clip(target, package.clip, expected_sha=expected)
    assert record["procedencia"] == "registrada_al_iniciar"
    assert record["pieza_verificada"] is True


def test_both_passes_are_checked_against_the_package(package, capsys):
    passes = [package.root / f"pasada-{number}.csv" for number in (1, 2)]
    args = [*map(str, passes), "--origin-manifest", str(package.manifest)]
    for number, path in enumerate(passes, 3):
        path.write_text(HEADER + f"\nH1,ligeros,Oeste,{number},6\n", encoding="utf-8")
    assert passes_main(args) == 2
    for path in passes:
        record_annotation_clip(path, package.clip, migration="revisor")
        close_pass(path)
    assert passes_main(args) == 0
    output = capsys.readouterr()
    assert sha(package.clip) in output.out
    assert output.err.count("aviso") == 2
    record = package.root / "pasada-2.csv.clip.json"
    record.write_text(json.dumps({"sha256": "0" * 64}), encoding="utf-8")
    assert passes_main(args) == 2
    assert passes_main([args[0], args[0], *args[2:]]) == 2


# --- Media: un ID reutilizado nunca coincide con otro original ---

@pytest.mark.parametrize("other", [9, 1_000_007, 70_001, 10_000_000_007])
def test_reused_id_never_merges_with_another_vehicle(tmp_path, other):
    path = {**ENTRY, **EXIT}
    positions = {frame: [(7, x, 20)] for frame, x in ENTRY.items()}
    for frame, x in path.items():
        positions[frame + 250] = [(7, x, 20), (other, x, 30)]
    counter, result, observations = _live(_directional(), positions, tmp_path)
    assert result["totals"]["journeys"] == 3
    assert result["totals"]["exit_counted"] == 2
    assert {event["track_id"] for event in counter.counting_events} == {lifetime_id(7, 1), other}
    replayed = replay_counter(
        _directional(), read_observation_rows(observations), frame_size=(120, 60))
    assert replayed.counting_events == counter.counting_events


def test_lifetime_ids_are_unique_and_reversible():
    pairs = [(original, period) for original in (0, 1, 7, 70, 1_000_007) for period in (0, 1, 2, 9_999)]
    published = [lifetime_id(*pair) for pair in pairs]
    assert [original_id(value) for value in published] == pairs
    assert len(set(published)) == len(pairs)
    lifetimes = TrackLifetimes()
    lifetimes.retire(7)
    lifetimes.retire(lifetimes.resolve(7))
    assert lifetimes.resolve(7) == lifetime_id(7, 2)
    assert lifetimes.resolve(lifetime_id(7, 2)) == lifetime_id(7, 2)
    with pytest.raises(ValueError):
        lifetime_id(7, 10_000)


# --- Baja: el tiempo de salida también se recalcula ---

def test_altered_exit_time_is_rejected(tmp_path, capsys):
    def alter(package):
        package["journeys"][0]["exit_time_seconds"] = 777
    assert _recovery_case(tmp_path, alter_package=alter) == (2, None)
    assert "exit_time_seconds" in capsys.readouterr().err
