import json
import shutil
import sqlite3

import numpy as np
import pytest

from carcounter import flight_workspace, projects, street_marks
from carcounter.journey_provenance import sha256_file
from scripts import annotate_minute, build_validation_package as builder
from scripts.render_annotator_map import zone_geometry
from scripts.verify_validation_package import verify_package
from tests.test_street_marks import REF, mark, marks, root  # noqa: F401

FRAMES = 5


@pytest.fixture
def ready(root, tmp_path):  # noqa: F811
    cache = tmp_path / "tramo.sqlite"
    with sqlite3.connect(cache) as db:
        db.execute("CREATE TABLE metadata (key TEXT, value TEXT)")
        db.execute("CREATE TABLE frames (number INTEGER, detections TEXT)")
        signature = {"start_frame": 7, "video_sha256": "a" * 64, "model_sha256": "b" * 64}
        db.executemany("INSERT INTO metadata VALUES (?, ?)",
                       [("signature", json.dumps(signature)), ("complete", str(FRAMES))])
    projects.add_item(REF, "cache", cache, root=root)
    old = tmp_path / "anterior"
    old.mkdir()
    shutil.copy2(flight_workspace.flight_video(REF, root=root), old / "clip.avi")
    projects.write_json(old, "manifiesto.json", {"piezas": {"clip.avi": {"sha256": sha256_file(old / "clip.avi")}}})
    projects.write_json(old, "recorridos.json", {"run": {"start_frame": 7, "processed_frames": FRAMES}})
    projects.add_item(REF, "review", old, root=root)
    data = marks()
    data["streets"]["4"] = "Oriente"
    data["marks"] += [mark("O", "2", ((400, 200), (400, 300)), 1), mark("D", "4", ((500, 50), (500, 150)))]
    assert street_marks.save_marks(REF, data, 640, root)[0]
    config = json.loads(open(flight_workspace.flight_profile(REF, root=root)).read())
    config["model_path"] = "models/x.pt"
    street_marks.save_flight_profile(REF, config, root)
    return root


def _args(*extra, **changes):
    values = {"project": REF, "name": "nuevo", "access": "Poniente", "cache": "tramo",
              "clip-review": "anterior", "admission-frames": "3", **changes}
    return builder.parse_args([part for key, value in values.items() for part in (f"--{key}", value)] + list(extra))


def _fake_run(command, cwd, check):
    options = dict(zip(command, command[1:]))
    config = json.loads(open(options["--config"]).read())
    package = {"selection": {"access": options["--journey-access"], "admission_end_frame": 3},
               "run": {"run_id": "run-1", "config_snapshot": config, "start_frame": 7, "processed_frames": FRAMES}}
    for flag in ("--output-journey-observations-csv", "--output-journeys-csv", "--output-json"):
        open(options[flag], "w").write(flag)
    json.dump(package, open(options["--output-journey-events-json"], "w"))


def test_package_is_sealed_registered_and_ready_to_annotate(ready, monkeypatch):
    monkeypatch.setattr(builder, "PROJECT_ROOT", ready)
    monkeypatch.setattr("scripts.render_annotator_map.cv2.VideoCapture", _Frames)
    folder = builder.build(_args(), ready, _fake_run)
    ok, pieces = verify_package(folder)
    assert ok and {"clip.mp4", "perfil.json", "criterios-congelados.json", "plano-lineas.png",
                   "observaciones.csv", "recorridos.json"} <= {piece["piece"] for piece in pieces}
    frozen = json.loads((folder / "criterios-congelados.json").read_text())
    assert frozen["tramo"]["admision_relativa"] == [1, 3] and frozen["tramo"]["seguimiento_relativo"] == [4, 5]
    assert frozen["perfil"]["sha256"] == sha256_file(folder / "perfil.json")
    assert (ready / frozen["perfil"]["archivo"]).samefile(folder / "perfil.json")
    clip, package, target = flight_workspace.annotation_inputs(REF, "nuevo", 1, ready)
    assert clip == folder / "clip.mp4" and target.parent.name == "pasadas-nuevo"
    data = json.loads(package.read_text())
    assert flight_workspace.exit_destinations(data) == {"2": "Calle 2", "4": "Oriente"}
    geometry = zone_geometry(data)
    assert [item["zone"] for item in geometry["entries"]] == ["O1"]
    assert [item["zone"] for item in geometry["exits"]] == ["D2", "D4"]
    with pytest.raises(ValueError, match="ya existe"):
        builder.build(_args(), ready, _fake_run)


class _Frames:
    def __init__(self, _path):
        pass

    def set(self, *_):
        pass

    def read(self):
        return True, np.zeros((360, 640, 3), np.uint8)

    def release(self):
        pass


def test_failed_run_leaves_nothing_behind(ready):
    def broken(*_args, **_kwargs):
        raise OSError("sin disco")
    with pytest.raises(OSError):
        builder.build(_args(), ready, broken)
    folder, flight = projects.load(REF, ready)
    assert "nuevo" not in flight["reviews"]
    assert not [path for path in (folder / "reviews").iterdir() if "nuevo" in path.name]


@pytest.mark.parametrize("change, message", [
    ({"access": "Norte"}, "no tiene la entrada"),
    ({"cache": "otra"}, "no tiene otra"),
    ({"admission-frames": "9"}, "admisión"),
    ({"name": "con espacio"}, "inválido"),
])
def test_wrong_inputs_stop_before_running(ready, change, message):
    with pytest.raises(ValueError, match=message):
        builder.build(_args(**change), ready, None)


def test_street_number_is_the_exit_key():
    config = street_marks.marks_to_config(marks(), {}, 640)
    session = type("S", (), {"destinations": flight_workspace.exit_destinations(
        {"run": {"config_snapshot": config}})})()
    assert annotate_minute.exit_legend(session) == "2 Calle 2"


def test_unsupported_street_number_is_reported_not_replaced(tmp_path):
    data = marks()
    data["streets"]["12"] = "Lejana"
    data["marks"].append(mark("D", "12", ((500, 50), (500, 150))))
    config = street_marks.marks_to_config(data, {}, 640)
    package = tmp_path / "recorridos.json"
    package.write_text(json.dumps({"run": {"config_snapshot": config}}))
    with pytest.raises(SystemExit):
        annotate_minute.parse_args(["--video", "x.mp4", "--output", "p.csv", "--journey-package", str(package)])


def test_package_counts_every_type_unless_one_is_asked(ready):
    for extra, group, flagged in (((), "all", False), (("--group", "pesados"), "pesados", True)):
        args = _args(*extra)
        inputs = builder.resolve(args, ready)
        assert ("--journey-group" in builder.base_command(args, inputs, ready)) is flagged
        assert builder.criteria(args, inputs, ready)["reglas"]["grupo_principal"] == group


def test_without_a_previous_clip_the_segment_is_cut_from_the_video(ready):
    args = builder.parse_args(["--project", REF, "--name", "nuevo", "--access", "Poniente",
                               "--cache", "tramo", "--admission-frames", "3"])
    assert builder.resolve(args, ready)["clip"] is None
