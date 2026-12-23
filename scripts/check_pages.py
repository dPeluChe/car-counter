#!/usr/bin/env python3
"""Abre las páginas de conteo, comparación y visor en Chrome con datos inventados y reporta errores de JavaScript."""
import argparse
import csv
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2
import numpy as np

from carcounter import comparison_server, count_server, projects, viewer_scene, viewer_server
from carcounter.annotation_store import empty_vehicle, save_annotations
from carcounter.count_comparison import Comparison
from carcounter.count_pass import CountPass
from carcounter.evaluation_clip import record_annotation_clip
from carcounter.street_marks import marks_to_config

CHROMES = ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "google-chrome", "chromium")
SIZE, FRAMES, SPEED = (640, 360), 90, 4
TIMEOUT = 90
JS_ERROR = re.compile(r"CONSOLE.*(Uncaught|Error)", re.I)


def _package():
    marks = {"frame": 1, "streets": {"1": "Entrada", "2": "Salida"}, "marks": [
        {"kind": "O", "street": "1", "line": [[100, 60], [100, 160]], "side": 1},
        {"kind": "D", "street": "2", "line": [[300, 60], [300, 160]], "side": 1}]}
    journey = {"journey_number": 1, "track_id": 7, "access": "Entrada", "group": "ligeros", "class": "car",
               "admission_frame": 11, "present_at_start": False, "exit_destination": "Salida", "exit_frame": 61,
               "analysis_end_frame": 61, "end_reason": "exit_registered"}
    return {"selection": {"access": "Entrada", "group": "all", "admission_end_frame": 60}, "journeys": [journey],
            "run": {"processed_frames": FRAMES, "config_snapshot": marks_to_config(marks, {}, SIZE[0])}}


def _clip(path):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 30, SIZE)
    for step in range(FRAMES):
        image = np.full((SIZE[1], SIZE[0], 3), 90, np.uint8)
        x = 60 + SPEED * step
        cv2.rectangle(image, (x - 14, 102), (x + 14, 118), (240, 240, 240), -1)
        writer.write(image)
    writer.release()


def _servers(folder):
    clip, target, package = folder / "clip.mp4", folder / "pasada.csv", _package()
    _clip(clip)
    record_annotation_clip(target, clip)
    video = count_server.playback_copy(clip, folder, "demostracion")
    done = folder / "cerrada.csv"
    save_annotations(done, [{**empty_vehicle("H1"), "access": "Entrada", "group": "ligeros", "entry_frame": 11,
                             "destination": "Salida", "exit_frame": 61, "end_frame": 61,
                             "control_points": [{"frame": 11, "x": 100, "y": 110}, {"frame": 61, "x": 300, "y": 110}]}])
    seen = [{"frame": 11 + step, "track_id": 7, "x": 100 + SPEED * step, "y": 110} for step in range(51)]
    yield "conteo", count_server.make_server(CountPass(target, package, FRAMES, SIZE), video), ("Entraron por Entrada", "</b>Salida</button>")
    yield "comparación", comparison_server.make_server(Comparison(done, package, seen), video), ("1 coinciden", "Auto 1")
    _study(folder / "clients", clip, package, seen)
    yield "visor", viewer_server.make_server(root=folder / "clients"), ("Cruce de prueba", "Abrir prueba", "Tiempos de traslado")


def _study(root, clip, package, seen):
    ref = "demo/cruce/vuelo"
    projects.create_client("demo", name="Demostración", root=root)
    projects.create_project("demo/cruce", name="Cruce de prueba", site_type="street", root=root)
    projects.create_flight(ref, root=root)
    run = projects.new_run_dir(ref, "prueba", root=root)
    rows = [{"frame": p["frame"], "track_id": p["track_id"], "group": "ligeros", "x1": p["x"] - 14, "y1": p["y"] - 8,
             "x2": p["x"] + 14, "y2": p["y"] + 8} for p in seen]
    with open(run / viewer_scene.POSITIONS, "w", newline="", encoding="utf-8") as stream:
        table = csv.DictWriter(stream, rows[0])
        table.writeheader()
        table.writerows(rows)
    run_info = {**package["run"], "start_frame": 1, "source_fps": 30.0}
    (run / viewer_scene.JOURNEYS).write_text(json.dumps({**package, "run": run_info}), encoding="utf-8")
    projects.write_run_record(run, ref, [], profile=None, video=str(clip))
    viewer_scene.prepare(ref, run.name, root)


def visit(chrome, url, profile):
    process = subprocess.Popen([chrome, "--headless=new", "--disable-gpu", "--no-first-run", "--enable-logging=stderr",
                                f"--user-data-dir={profile}", "--virtual-time-budget=6000", "--dump-dom", url],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        page, log = process.communicate(timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        # Chrome abre procesos auxiliares: se cierra solo el grupo que lanzó esta prueba
        os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        return "", [f"Chrome no respondió en {TIMEOUT} s: repite con la máquina menos cargada"]
    return page, [line for line in log.splitlines() if JS_ERROR.search(line)]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", help="ruta de Chrome o Chromium")
    args = parser.parse_args(argv)
    chrome = args.chrome or next((found for name in CHROMES if (found := shutil.which(name))), None)
    if not chrome:
        print("error: no se encontró Chrome; indícalo con --chrome", file=sys.stderr)
        return 2
    failed = False
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        for name, server, expected in _servers(Path(folder)):
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                page, errors = visit(chrome, f"http://127.0.0.1:{server.server_address[1]}/", Path(folder) / "perfil")
            finally:
                server.shutdown()
                server.server_close()
            missing = [text for text in expected if text not in page]
            failed |= bool(errors or missing)
            print(f"{name}: " + ("ok" if not errors and not missing else f"falta {missing}; errores {errors}"))
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
