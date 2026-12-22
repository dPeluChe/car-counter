import subprocess
from pathlib import Path

import pytest

from carcounter import projects
from carcounter.detection_cache import DetectionCacheWriter, cache_metadata
from scripts import analyze_flight, benchmark_follower, run_tests, sweep_video
from tests.test_street_marks import REF, cache, marks, root  # noqa: F401
from carcounter.street_marks import save_marks


def _sweep_args(*extra):
    return sweep_video.parse_args(["--project", REF, *extra])


def test_sweep_needs_no_marked_streets_and_names_the_segment(root):  # noqa: F811
    cfg, frames, name, partial = sweep_video.plan(_sweep_args(), root)
    assert (frames, name) == (5, "completo") and cfg["settings"].get("inference_roi") is None
    assert partial.name == ".completo.en-proceso.sqlite"
    assert sweep_video.plan(_sweep_args("--start-frame", "2", "--max-frames", "3"), root)[1:3] == (3, "tramo-2-4")
    for wrong in (("--start-frame", "6"), ("--max-frames", "0"), ("--name", "con espacio")):
        with pytest.raises(ValueError):
            sweep_video.plan(_sweep_args(*wrong), root)


def test_paused_sweep_continues_with_the_next_frame(root):  # noqa: F811
    cfg, frames, name, partial = sweep_video.plan(_sweep_args(), root)
    seen, signature = [], {"video": "x"}

    def detect(image):
        seen.append(round(float(image.mean()) / 40))
        return [{"bbox": [len(seen), 0, 1, 1]}]

    for upto in (2, frames):
        writer = DetectionCacheWriter(partial, signature, resume=partial.is_file())
        sweep_video.sweep(cfg, upto, 1, writer, detect)
        writer.close(complete=upto == frames)
    assert seen == [0, 1, 2, 3, 4] and cache_metadata(partial) == (signature, 5)
    projects.add_item(REF, "cache", partial, name=name, move=True, root=root)
    with pytest.raises(ValueError, match="ya existe"):
        sweep_video.plan(_sweep_args(), root)


def test_progress_of_another_sweep_is_not_continued(tmp_path):
    path = tmp_path / "avance.sqlite"
    DetectionCacheWriter(path, {"video": "a"}).close()
    with pytest.raises(ValueError, match="otro tramo"):
        DetectionCacheWriter(path, {"video": "b"}, resume=True)


def test_a_disconnected_disk_is_not_the_end_of_the_video(root, tmp_path, monkeypatch):  # noqa: F811
    cfg = sweep_video.plan(_sweep_args(), root)[0]
    monkeypatch.setattr(sweep_video, "END_SLACK", 1)
    for declared, fails in ((6, False), (9, True)):
        writer = DetectionCacheWriter(tmp_path / f"{declared}.sqlite", {})
        if fails:
            with pytest.raises(ValueError, match="interrumpió"):
                sweep_video.sweep(cfg, declared, 1, writer, lambda _: [], lambda _: None)
        else:
            assert sweep_video.sweep(cfg, declared, 1, writer, lambda _: [], lambda _: None) == 5
        writer.close()


def test_analysis_explains_what_is_missing_and_uses_the_segment_start(root, tmp_path):  # noqa: F811
    def command(*extra):
        return analyze_flight.command(analyze_flight.parse_args(["--project", REF, *extra]), root)
    with pytest.raises(ValueError, match="make sweep"):
        command()
    path = cache(tmp_path / "uno.sqlite", [], start=7)
    projects.add_item(REF, "cache", path, root=root)
    with pytest.raises(ValueError, match="make mark"):
        command()
    assert save_marks(REF, marks(), 640, root)[0]
    with pytest.raises(ValueError, match="incompleto"):
        command()
    import sqlite3
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO metadata VALUES ('complete', '60')")
    options = command()
    assert options[options.index("--start-frame") + 1] == "7"
    projects.add_item(REF, "cache", cache(tmp_path / "dos.sqlite", []), root=root)
    with pytest.raises(ValueError, match="elige uno: dos, uno"):
        command()


def test_benchmark_takes_only_journeys_with_exit():
    package = {"journeys": [
        {"journey_number": 1, "track_id": 5, "admission_frame": 9, "exit_destination": "Sur"},
        {"journey_number": 2, "track_id": 6, "admission_frame": 9, "exit_destination": ""}]}
    seen = [{"track_id": track, "frame": frame, "x": "1.5", "y": "2"} for track in (5, 6) for frame in (8, 9, 10)]
    assert benchmark_follower.cases(package, seen) == [((1, 9, (1.5, 2.0)), "Sur")]


def test_every_test_file_runs_once(tmp_path):
    files = []
    for size in (5, 1, 9, 3, 3):
        files.append(tmp_path / f"test_{len(files)}.py")
        files[-1].write_text("x" * size)
    parts = run_tests.groups(files, 3)
    assert len(parts) == 3 and sorted(sum(parts, [])) == sorted(map(str, files))


def test_make_says_which_value_is_missing():
    folder = Path(__file__).resolve().parents[1]
    result = subprocess.run(["make", "-n", "count", "FLIGHT=a/b/c"], cwd=folder, capture_output=True, text=True)
    assert result.returncode and "falta REVIEW" in result.stderr
