import json
from datetime import datetime
from types import SimpleNamespace

import pytest

from carcounter import projects
from main import build_parser
from scripts import project as project_cli


@pytest.fixture
def root(tmp_path, monkeypatch):
    folder = tmp_path / "proyectos"
    monkeypatch.setenv("CARCOUNTER_PROJECTS_DIR", str(folder))
    return folder


def _project(root, tmp_path):
    projects.create_project("glorieta-x", name="Glorieta X", site_type="glorieta")
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"v")
    profile = tmp_path / "perfil.json"
    profile.write_text('{"zones": {}}')
    projects.add_item("glorieta-x", "video", video)
    projects.add_item("glorieta-x", "perfil", profile, name="v1")
    return root / "glorieta-x"


def test_create_project_builds_layout_and_rejects_duplicates(root):
    data = projects.create_project("calle-1", name="Calle 1", site_type="calle")
    assert data["tipo"] == "calle"
    assert all((root / "calle-1" / sub).is_dir() for sub in projects.SUBDIRS)
    with pytest.raises(FileExistsError):
        projects.create_project("calle-1", name="otra", site_type="calle")


@pytest.mark.parametrize("bad", ["", "A", "../x", "con espacio", "x" * 70])
def test_invalid_ids_are_rejected(root, bad):
    with pytest.raises(ValueError):
        projects.create_project(bad, name="n", site_type="calle")


def test_unknown_site_type_is_rejected(root):
    with pytest.raises(ValueError):
        projects.create_project("plaza", name="n", site_type="plaza")


def test_videos_are_linked_profiles_copied_and_never_replaced(root, tmp_path):
    base = _project(root, tmp_path)
    assert (base / "videos" / "clip.mp4").is_symlink()
    assert not (base / "perfiles" / "v1.json").is_symlink()
    _, data = projects.load_project("glorieta-x")
    assert data["video_principal"] == "clip" and data["perfil_activo"] == "v1"
    with pytest.raises(FileExistsError):
        projects.add_item("glorieta-x", "perfil", tmp_path / "perfil.json", name="v1")


def test_apply_project_fills_defaults_and_keeps_explicit_paths(root, tmp_path):
    base = _project(root, tmp_path)
    (base / "cache" / "det.sqlite").write_bytes(b"")
    parser = build_parser()
    args = parser.parse_args(["--project", "glorieta-x", "--run-label", "oeste",
                              "--output-journeys-csv", "recorridos.csv",
                              "--output-csv", str(tmp_path / "fuera.csv"),
                              "--replay-detections", "det.sqlite"])
    run = projects.apply_project(args, parser)
    assert run.parent == base / "corridas" and run.name.endswith("-oeste")
    assert args.config == str(base / "perfiles" / "v1.json")
    assert args.video == str(base / "videos" / "clip.mp4")
    assert args.output_json == str(run / "results.json")
    assert args.output == str(run / "render.mp4")
    assert args.output_journeys_csv == str(run / "recorridos.csv")
    assert args.output_csv == str(tmp_path / "fuera.csv")
    assert args.replay_detections == str(base / "cache" / "det.sqlite")
    assert json.loads((run / projects.RUN_FILE).read_text())["proyecto"] == "glorieta-x"


def test_profile_and_video_can_be_named_from_the_project(root, tmp_path):
    base = _project(root, tmp_path)
    other = tmp_path / "otro.json"
    other.write_text("{}")
    projects.add_item("glorieta-x", "perfil", other, name="v2")
    parser = build_parser()
    args = parser.parse_args(["--project", "glorieta-x", "--config", "v2", "--video", "clip"])
    projects.apply_project(args, parser)
    assert args.config == str(base / "perfiles" / "v2.json")
    assert args.video == str(base / "videos" / "clip.mp4")


def test_apply_project_without_flag_changes_nothing(root):
    parser = build_parser()
    args = parser.parse_args([])
    before = vars(args).copy()
    assert projects.apply_project(args, parser) is None
    assert vars(args) == before


def test_run_dirs_never_collide(root, tmp_path):
    _project(root, tmp_path)
    moment = datetime(2026, 12, 21, 10, 0, 0)
    projects.new_run_dir("glorieta-x", now=moment)
    with pytest.raises(FileExistsError):
        projects.new_run_dir("glorieta-x", now=moment)


def test_cli_round_trip(root, tmp_path, capsys):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"v")
    assert project_cli.main(["nuevo", "calle-2", "--nombre", "Calle 2", "--tipo", "calle"]) == 0
    assert project_cli.main(["agregar", "calle-2", "video", str(video)]) == 0
    assert project_cli.main(["usar", "calle-2", "perfil", "nada"]) == 2
    capsys.readouterr()
    assert project_cli.main(["info", "calle-2"]) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["video_principal"] == "v" and info["corridas"] == []
    assert project_cli.main(["info", "no-existe"]) == 2
