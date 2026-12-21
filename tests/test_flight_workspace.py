import argparse
import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

import setup as configurator
from carcounter import autosave, flight_workspace as flights, projects
from carcounter.annotation_seal import CLOSED, read_record
from scripts import annotate_minute
from setup_panels import access_calibration_ui, step3_sahi
from tests.test_projects import FLIGHT, _study, root  # noqa: F401
from tests.test_review10_regressions import _keys
from tests.test_review8_regressions import Package
from tests.test_wizard import FakeProcess, weights, wizard  # noqa: F401

ZONAS = {"A": [[0, 0], [9, 0], [9, 9]], "B": [[20, 0], [29, 0], [29, 9]]}


def _profile_of_flight():
    return projects.load(FLIGHT)[1]["profile"]


def test_each_save_is_a_new_version_and_the_flight_uses_it(root, tmp_path):  # noqa: F811
    base = _study(tmp_path)
    original = (base / "profiles" / "v1.json").read_bytes()
    assert flights.flight_profile(FLIGHT) is None
    first = flights.save_flight_profile(FLIGHT, {"zones": ZONAS})
    second = flights.save_flight_profile(FLIGHT, {"zones": {}})
    assert [first.name, second.name] == ["vuelo-01-v1.json", "vuelo-01-v2.json"]
    assert json.loads(first.read_text()) == {"zones": ZONAS}
    assert _profile_of_flight() == "vuelo-01-v2"
    assert (base / "profiles" / "v1.json").read_bytes() == original
    assert flights.save_flight_profile(FLIGHT, {"zones": {}}) == second
    assert flights.next_profile_path(FLIGHT).name == "vuelo-01-v3.json"


def _parse(*argv):
    parser = argparse.ArgumentParser()
    for name in ("--video", "--config", "--project"):
        parser.add_argument(name)
    return configurator.resolve_session(parser, parser.parse_args(argv))


def test_configurator_session_resolves_the_flight(root, tmp_path):  # noqa: F811
    base = _study(tmp_path)
    source, video, target = _parse("--project", FLIGHT)
    assert source is None and Path(video).resolve() == tmp_path / "clip.mp4"
    assert Path(target) == base / "profiles" / "vuelo-01-v1.json"
    assert _parse("--project", FLIGHT, "--config", "v1")[0] == str(base / "profiles" / "v1.json")
    assert _parse("--config", "x.json", "--video", "y.mp4") == ("x.json", "y.mp4", "x.json")
    assert _parse() == (configurator.OUTPUT_CONFIG, configurator.DEFAULT_VIDEO, configurator.OUTPUT_CONFIG)
    for bad in (("--project", "cliente-a/glorieta-x"), ("--project", FLIGHT, "--config", "nada")):
        with pytest.raises(SystemExit):
            _parse(*bad)


@pytest.fixture
def quiet(monkeypatch, tmp_path):
    monkeypatch.setattr(autosave, "AUTOSAVE_DIR", tmp_path)
    shown = []
    for name in ("showinfo", "showwarning", "showerror"):
        monkeypatch.setattr(step3_sahi.messagebox, name, lambda *a, _n=name, **k: shown.append((_n, a)))
    monkeypatch.setattr(step3_sahi.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr("carcounter.profile_reference.validate_profile_video", lambda *a: None)
    return shown


def test_configurator_saves_versions_and_moves_the_checkpoint(root, tmp_path, quiet):  # noqa: F811
    _study(tmp_path)
    config = {"counting_mode": "zones", "zones": dict(ZONAS)}
    label = SimpleNamespace(config=lambda **k: None)
    app = SimpleNamespace(
        _flight_ref=FLIGHT, _output_config=str(flights.next_profile_path(FLIGHT)), video_path="v",
        geometry_reference={"frame_index": 1}, _validate_zones=lambda: (True, ""),
        _build_current_config=lambda: json.loads(json.dumps(config)), exclusion_zones={}, zones=ZONAS,
        lbl_save_status=label, status_var=SimpleNamespace(set=lambda _text: None),
        slice_w=SimpleNamespace(get=lambda: 1), slice_h=SimpleNamespace(get=lambda: 1),
        _run_hint=lambda: "")
    mixin = next(value for value in vars(step3_sahi).values() if hasattr(value, "_save_config"))
    autosave.save_checkpoint(app._output_config, {"video_path": "v"})
    old = autosave.checkpoint_path(app._output_config)
    mixin._save_config(app)
    assert quiet[-1][0] == "showinfo" and "vuelo-01-v1.json" in quiet[-1][1][1]
    assert not old.exists() and Path(app._output_config).name == "vuelo-01-v2.json"
    config["zones"]["C"] = [[40, 0], [49, 0], [49, 9]]
    mixin._save_config(app)
    assert _profile_of_flight() == "vuelo-01-v2"


def test_calibrated_copy_registers_and_never_replaces(root, tmp_path, quiet, monkeypatch):  # noqa: F811
    base = _study(tmp_path)
    app = SimpleNamespace(_flight_ref=FLIGHT, _output_config=str(flights.next_profile_path(FLIGHT)),
                          status_var=SimpleNamespace(set=lambda _t: None))
    chosen = {"path": str(base / "profiles" / "v1.json")}
    monkeypatch.setattr(access_calibration_ui.filedialog, "asksaveasfilename", lambda **k: chosen["path"])

    def fake_copy(config, path, **_kwargs):
        Path(path).write_text(json.dumps(config))
        return {"path": str(path), "certified": True}
    monkeypatch.setattr(access_calibration_ui, "save_calibrated_copy", fake_copy)
    save = access_calibration_ui._save_calibrated_copy
    save(app, {"a": 1}, [], (1, 1), None, {"valid": True})
    assert quiet[-1][0] == "showerror" and (base / "profiles" / "v1.json").read_text() == '{"zones": {}}'
    chosen["path"] = str(base / "profiles" / "calibrado.json")
    save(app, {"a": 1}, [], (1, 1), None, {"valid": True})
    assert "calibrado" in projects.project_of(FLIGHT)[1]["profiles"]


# ── Asistente ─────────────────────────────────

def test_wizard_works_inside_the_flight(root, wizard, tmp_path):  # noqa: F811
    base = _study(tmp_path)
    assert (f"{FLIGHT} · clip", str(base / "flights/vuelo-01/videos/clip.mp4"), FLIGHT) in wizard._flight_rows()
    wizard._select_video(wizard._flight_rows()[0][1], FLIGHT)
    assert wizard._selected_config.get() == ""
    from carcounter.wizard_actions import PROFILE_MODEL
    model = weights(tmp_path / "visdrone.pt")
    wizard._selected_model.set(PROFILE_MODEL)
    wizard._model_choice = lambda: SimpleNamespace(error="", setup_model=str(model), args=[], label="m")
    wizard._open_setup()
    command = FakeProcess.instances[-1].command
    assert command[command.index("--project") + 1] == FLIGHT and "--config" not in command
    FakeProcess.instances[-1].codes[0] = 0
    wizard._poll_process()
    assert "sin guardar" in wizard._status.get()

    wizard._open_setup()
    saved = flights.save_flight_profile(FLIGHT, {
        "counting_mode": "zones", "zones": ZONAS, "model_path": str(model),
        "video_path": str(tmp_path / "clip.mp4")})
    FakeProcess.instances[-1].codes[0] = 0
    wizard._poll_process()
    assert wizard._selected_config.get() == str(saved) and "Perfil guardado" in wizard._status.get()

    wizard._run_processing()
    run = wizard._run_dir
    assert run.parent == base / "flights/vuelo-01/runs"
    assert json.loads((run / projects.RUN_FILE).read_text())["profile"] == str(saved)
    FakeProcess.instances[-1].codes[0] = 0
    wizard._select_video(str(tmp_path / "clip.mp4"))
    assert wizard._selected_flight == "" and wizard._selected_config.get() == ""


def test_wizard_lists_videos_of_a_disconnected_disk(root, wizard, tmp_path):  # noqa: F811
    _study(tmp_path)
    (tmp_path / "clip.mp4").unlink()
    wizard._show_step(1)
    assert not Path(wizard._flight_rows()[0][1]).exists()


# ── Anotador ──────────────────────────────────

ROLES = {"o": ("entry", "Oeste"), "s": ("exit", "Sur"), "n": ("exit", "Norte"),
         "d": ("exit", "Derecha superior"), "g": ("exit", "Diagonal")}


@pytest.fixture
def review(root, tmp_path):  # noqa: F811
    _study(tmp_path)
    source = tmp_path / "paquete"
    source.mkdir()
    package = Package(source)
    data = json.loads(package.package.read_text(encoding="utf-8"))
    data["run"].setdefault("config_snapshot", {})["zone_roles"] = {
        zone: {"role": role, "access": access} for zone, (role, access) in ROLES.items()}
    journeys = source / "recorridos.json"
    journeys.write_text(json.dumps(data), encoding="utf-8")
    package.write("manifiesto.json", package.observations, journeys, package.clip)
    (source / "manifiesto-complementario.json").unlink(missing_ok=True)
    projects.add_item(FLIGHT, "review", source, name="reservado")
    return source


def test_annotator_writes_the_pass_in_the_flight(review, monkeypatch, capsys):
    before = {path.name: path.read_bytes() for path in review.iterdir()}
    argv = ["--project", FLIGHT, "--review", "reservado", "--pass", "1"]
    assert _keys(monkeypatch, "q")(argv) == 0
    target = projects.ref_dir(FLIGHT) / "reviews/pasadas-reservado/referencia-pasada-1.csv"
    assert read_record(target)["estado"] == CLOSED
    assert {path.name: path.read_bytes() for path in review.iterdir()} == before
    assert "1 Norte  2 Derecha superior  3 Sur  4 Diagonal" in capsys.readouterr().out


def test_annotator_marks_the_fourth_exit(review):
    args = annotate_minute.parse_args(["--project", FLIGHT, "--review", "reservado", "--pass", "2"])
    marked = []
    session = SimpleNamespace(destinations=args.destinations, mark_exit=marked.append)
    for key in "149":
        annotate_minute.handle_key(session, ord(key))
    assert marked == ["Norte", "Diagonal"]
    plain = SimpleNamespace(mark_exit=marked.append)
    annotate_minute.handle_key(plain, ord("4"))
    assert marked == ["Norte", "Diagonal"] and annotate_minute.exit_legend(plain) == ""


@pytest.mark.parametrize("argv", [
    [], ["--video", "v"], ["--project", FLIGHT], ["--review", "x", "--video", "v", "--output", "o"],
    ["--project", FLIGHT, "--review", "reservado", "--pass", "0"],
    ["--project", FLIGHT, "--review", "otra", "--pass", "1"],
    ["--project", FLIGHT, "--review", "reservado", "--pass", "1", "--output", "o"]])
def test_annotator_rejects_incomplete_or_mixed_arguments(review, argv):
    with pytest.raises(SystemExit):
        annotate_minute.parse_args(argv)


def test_annotator_needs_the_registered_clip(review):
    shutil.copy(review / "manifiesto.json", review / "copia.json")
    (review / "manifiesto.json").unlink()
    with pytest.raises(SystemExit):
        annotate_minute.parse_args(["--project", FLIGHT, "--review", "reservado", "--pass", "1"])


def test_package_path_also_offers_every_exit(review):
    base = ["--video", "v", "--output", "o", "--journey-package"]
    args = annotate_minute.parse_args(base + [str(review / "recorridos.json")])
    assert list(args.destinations.values()) == ["Norte", "Derecha superior", "Sur", "Diagonal"]
    assert annotate_minute.parse_args(base + [str(review / "manifiesto.json")]).destinations is None


def test_plan_uses_the_annotator_keys_and_stays_out_of_the_package(review, monkeypatch):
    from scripts import render_annotator_map
    journeys = review / "recorridos.json"
    data = json.loads(journeys.read_text(encoding="utf-8"))
    data["run"]["config_snapshot"]["zones"] = {
        zone: [[x, y], [x + 20, y], [x + 20, y + 20], [x, y + 20]]
        for zone, x, y in (("o", 0, 60), ("s", 60, 120), ("n", 60, 0), ("d", 120, 40), ("g", 0, 0))}
    journeys.write_text(json.dumps(data), encoding="utf-8")
    before = {path.name: path.read_bytes() for path in review.iterdir()}
    legend = []
    monkeypatch.setattr(render_annotator_map, "_draw_legend", lambda _canvas, rows: legend.extend(rows))
    argv = ["--project", FLIGHT, "--review", "reservado", "--frame", "1"]
    assert render_annotator_map.main(argv) == 0
    assert [(mark, text) for mark, text, _color in legend] == [
        ("E", "ENTRADA Oeste"), ("1", "SALIDA Norte"), ("2", "SALIDA Derecha superior"),
        ("3", "SALIDA Sur"), ("4", "SALIDA Diagonal")]
    assert (projects.ref_dir(FLIGHT) / "reviews/pasadas-reservado/plano-lineas.png").stat().st_size
    assert {path.name: path.read_bytes() for path in review.iterdir()} == before
