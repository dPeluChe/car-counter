import json
from datetime import datetime

import pytest

from carcounter import projects
from main import build_parser
from scripts import project as project_cli

FLIGHT = "cliente-a/glorieta-x/vuelo-01"


@pytest.fixture
def root(tmp_path, monkeypatch):
    folder = tmp_path / "clients"
    monkeypatch.setenv("CARCOUNTER_CLIENTS_DIR", str(folder))
    return folder


def _study(tmp_path):
    projects.create_client("cliente-a", name="Cliente A")
    projects.create_project("cliente-a/glorieta-x", name="Glorieta X", site_type="roundabout")
    projects.create_flight(FLIGHT, date="2026-11-04")
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"v")
    profile = tmp_path / "perfil.json"
    profile.write_text('{"zones": {}}')
    projects.add_item(FLIGHT, "video", video)
    projects.add_item("cliente-a/glorieta-x", "profile", profile, name="v1")
    return projects.ref_dir("cliente-a/glorieta-x")


def test_tree_layout(root, tmp_path):
    base = _study(tmp_path)
    assert all((base / sub).is_dir() for sub in projects.PROJECT_DIRS)
    flight = base / "flights" / "vuelo-01"
    assert all((flight / sub).is_dir() for sub in projects.FLIGHT_DIRS)
    assert (flight / "videos" / "clip.mp4").is_symlink()
    assert not (base / "profiles" / "v1.json").is_symlink()
    assert projects.list_tree() == ["cliente-a", "cliente-a/glorieta-x", FLIGHT]


def test_parents_must_exist_and_nothing_is_replaced(root, tmp_path):
    with pytest.raises(ValueError):
        projects.create_project("nadie/p1", name="p", site_type="street")
    _study(tmp_path)
    with pytest.raises(FileExistsError):
        projects.create_flight(FLIGHT)
    with pytest.raises(FileExistsError):
        projects.add_item("cliente-a/glorieta-x", "profile", tmp_path / "perfil.json", name="v1")
    with pytest.raises(ValueError):
        projects.add_item("cliente-a/glorieta-x", "video", tmp_path / "clip.mp4")


@pytest.mark.parametrize("bad", ["", "cliente-a", "a/b/c/d", "MAYUS/x", "eps/../x", "eps/con espacio"])
def test_invalid_refs(root, bad):
    with pytest.raises(ValueError):
        projects.split_ref(bad)


def test_move_relocates_local_file_instead_of_linking(root, tmp_path):
    _study(tmp_path)
    local = tmp_path / "local.mp4"
    local.write_bytes(b"x")
    target = projects.add_item(FLIGHT, "video", local, name="recorte", move=True)
    assert not local.exists() and target.is_file() and not target.is_symlink()


def test_unknown_site_type(root):
    projects.create_client("cliente-a", name="Cliente A")
    with pytest.raises(ValueError):
        projects.create_project("cliente-a/plaza", name="n", site_type="plaza")


def test_apply_project_fills_defaults_and_keeps_explicit_paths(root, tmp_path):
    base = _study(tmp_path)
    flight = base / "flights" / "vuelo-01"
    (flight / "cache" / "det.sqlite").write_bytes(b"")
    parser = build_parser()
    args = parser.parse_args(["--project", FLIGHT, "--run-label", "oeste",
                              "--output-journeys-csv", "recorridos.csv",
                              "--output-csv", str(tmp_path / "fuera.csv"),
                              "--replay-detections", "det.sqlite"])
    run = projects.apply_project(args, parser)
    assert run.parent == flight / "runs" and run.name.endswith("-oeste")
    assert args.config == str(base / "profiles" / "v1.json")
    assert args.video == str(flight / "videos" / "clip.mp4")
    assert args.output_json == str(run / "results.json")
    assert args.output == str(run / "render.mp4")
    assert args.output_journeys_csv == str(run / "recorridos.csv")
    assert args.output_csv == str(tmp_path / "fuera.csv")
    assert args.replay_detections == str(flight / "cache" / "det.sqlite")
    assert json.loads((run / projects.RUN_FILE).read_text())["flight"] == FLIGHT


def test_flight_profile_overrides_project_default_and_names_resolve(root, tmp_path):
    base = _study(tmp_path)
    other = tmp_path / "otro.json"
    other.write_text("{}")
    projects.add_item("cliente-a/glorieta-x", "profile", other, name="v2")
    projects.set_default(FLIGHT, "profile", "v2")
    parser = build_parser()
    args = parser.parse_args(["--project", FLIGHT])
    projects.apply_project(args, parser)
    assert args.config == str(base / "profiles" / "v2.json")
    args = parser.parse_args(["--project", FLIGHT, "--config", "v1", "--video", "clip"])
    projects.apply_project(args, parser)
    assert args.config == str(base / "profiles" / "v1.json")
    with pytest.raises(ValueError):
        projects.set_default(FLIGHT, "profile", "no-existe")


def test_project_without_flight_is_rejected(root, tmp_path):
    _study(tmp_path)
    parser = build_parser()
    with pytest.raises(SystemExit):
        projects.apply_project(parser.parse_args(["--project", "cliente-a/glorieta-x"]), parser)


def test_apply_project_without_flag_changes_nothing(root):
    parser = build_parser()
    args = parser.parse_args([])
    before = vars(args).copy()
    assert projects.apply_project(args, parser) is None
    assert vars(args) == before


def test_run_dirs_never_collide(root, tmp_path):
    _study(tmp_path)
    moment = datetime(2026, 12, 21, 10, 0, 0)
    first = projects.new_run_dir(FLIGHT, now=moment)
    second = projects.new_run_dir(FLIGHT, now=moment)
    assert first != second and second.name == first.name + "-2"


def test_cli_round_trip(root, tmp_path, capsys):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"v")
    assert project_cli.main(["client", "demos", "--name", "Demos"]) == 0
    assert project_cli.main(["project", "demos/autopista", "--name", "A", "--site-type", "street"]) == 0
    assert project_cli.main(["flight", "demos/autopista/camara-fija"]) == 0
    assert project_cli.main(["add", "demos/autopista/camara-fija", "video", str(video)]) == 0
    assert project_cli.main(["use", "demos/autopista/camara-fija", "video", "nada"]) == 2
    capsys.readouterr()
    assert project_cli.main(["info", "demos/autopista/camara-fija"]) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["main_video"] == "v" and info["runs"] == []
    assert project_cli.main(["info", "demos/no-existe"]) == 2
