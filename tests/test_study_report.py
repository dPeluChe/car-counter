"""Totales y reporte HTML de un estudio."""
import json
import threading
from collections import Counter
from datetime import datetime
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pytest

from carcounter import projects, study_report, viewer_data, viewer_scene
from carcounter.study_tally import bin_seconds, tally
from carcounter.viewer_server import make_server

PICTURES = {"portada": b"uno", "recorridos": b"dos"}


def _journey(access, exit_name, start, end, group="ligeros", reason="exit_registered"):
    return {"access": access, "exit_destination": exit_name, "admission_frame": start, "exit_frame": end,
            "group": group, "end_reason": reason}


@pytest.fixture
def package():
    marks = {"streets": {"1": "Norte", "2": ""}, "marks": []}
    return {"run": {"source_fps": 10, "processed_frames": 600, "start_frame": 101,
                    "config_snapshot": {"street_marks": marks}},
            "journeys": [_journey("Norte", "Calle 2", 1, 101), _journey("Norte", "Calle 2", 160, 460),
                         _journey("Calle 2", "", 590, "", "pesados", "video_end"),
                         _journey("Norte", "", 200, "", "dos_ruedas", "track_lost")]}


def test_tally_separates_exits_lost_and_still_there(package):
    data = tally(package)
    assert (data["entered"], data["exited"], data["lost"], data["open"]) == (4, 2, 1, 1)
    assert data["matrix"] == Counter({("1", "2"): 2, ("1", "lost"): 1, ("2", "open"): 1})
    assert data["moves"] == [("1", "2", 2, 20.0)]
    assert data["rhythm"] == {"1": [1, 2, 0, 0], "2": [0, 0, 0, 1]}
    assert sum(data["matrix"].values()) == sum(data["entries"].values()) == data["entered"]


def test_last_partial_interval_does_not_lose_vehicles(package):
    package["run"]["processed_frames"] = 604
    package["journeys"].append(_journey("Norte", "", 604, "", reason="video_end"))
    assert sum(map(sum, tally(package)["rhythm"].values())) == 5
    assert [bin_seconds(s) for s in (150, 780, 7200)] == [15, 60, 300]


@pytest.fixture
def study(tmp_path, package):
    viewer_data.save_project({"client_name": "Acmé", "name": "Cruce <Sur>", "site_type": "street",
                              "location": {"address": "Centro", "lat": 20, "lon": -103}}, tmp_path)
    projects.create_flight("acme/cruce-sur/vuelo-1", root=tmp_path)
    folder = tmp_path / "acme/projects/cruce-sur/flights/vuelo-1/runs/prueba"
    folder.mkdir(parents=True)
    (folder / viewer_scene.POSITIONS).write_text("frame\n")
    (folder / viewer_scene.JOURNEYS).write_text(json.dumps(package), encoding="utf-8")
    return tmp_path


def test_report_is_one_file_with_names_escaped_and_no_loose_fields(study):
    page = study_report.build("acme/cruce-sur/vuelo-1", "prueba", PICTURES, study, today=datetime(2026, 1, 2, 3, 4, 5))
    html = page.read_text(encoding="utf-8")
    assert page.name == "reporte-20260102-030405.html"
    assert "Cruce &lt;Sur&gt;" in html and "<Sur>" not in html and "{{" not in html
    assert "2 de enero de 2026" in html and "del 0:10 al 1:10 del video" in html
    assert "de Norte (O1) a Calle 2 (D2)" in html and "Automático, sin corregir" in html


def test_report_needs_its_pictures(study):
    with pytest.raises(ValueError, match="imágenes"):
        study_report.build("acme/cruce-sur/vuelo-1", "prueba", {"portada": b"x"}, study)


def test_report_without_exits(study, package):
    package["journeys"] = package["journeys"][2:]
    folder = viewer_scene.run_folder("acme/cruce-sur/vuelo-1", "prueba", study)
    (folder / viewer_scene.JOURNEYS).write_text(json.dumps(package), encoding="utf-8")
    page = study_report.build("acme/cruce-sur/vuelo-1", "prueba", PICTURES, study)
    assert "sin movimientos completos" in page.read_text(encoding="utf-8")


def test_viewer_builds_and_serves_the_report(study):
    server = make_server(root=study)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    where = {"ref": "acme/cruce-sur/vuelo-1", "run": "prueba"}

    def post(path, body, kind="application/json"):
        with urlopen(Request(base + path, data=body, headers={"Content-Type": kind})) as reply:
            return json.load(reply)
    try:
        for name, image in PICTURES.items():
            post(f"/api/report-image?name={name}", image, "image/jpeg")
        name = post("/api/report", json.dumps(where).encode())["name"]
        with urlopen(f"{base}/api/report?{urlencode({**where, 'name': name})}") as page:
            assert page.headers["Content-Type"].startswith("text/html") and "Cruce &lt;Sur&gt;" in page.read().decode()
        with pytest.raises(HTTPError):
            urlopen(f"{base}/api/report?{urlencode({**where, 'name': '../run.json'})}")
    finally:
        server.shutdown()
        server.server_close()
