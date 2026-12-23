#!/usr/bin/env python3
"""Revisa una toma antes de procesarla: cámara, inclinación y tamaño de los vehículos, en cerca de un minuto."""
import argparse
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2
import numpy as np

from carcounter import projects, take_review
from carcounter.detection import detect_objects
from carcounter.device import detect_device
from carcounter.drawing import format_time
from carcounter.flight_workspace import flight_video, require_flight
from carcounter.paths import paths


def review(ref, device="auto", root=None):
    folder, _ = projects.load(require_flight(ref), root)
    video = flight_video(ref, root=root)
    facts = take_review.file_facts(video)
    capture = cv2.VideoCapture(video)
    try:
        def read(second):
            return take_review.frame_at(capture, second)
        camera = take_review.camera_facts(read, facts["seconds"])
        shots = [read(second) for second in np.linspace(0, max(0, facts["seconds"] - 1), take_review.PHOTOS)]
    finally:
        capture.release()
    shots = [shot for shot in shots if shot is not None]
    from ultralytics import YOLO
    model, (where, _) = YOLO(str(paths.root / take_review.AERIAL_MODEL)), detect_device(device)
    found, spent = [], []
    for shot in [shots[0], *shots]:
        began = time.perf_counter()
        found.append(detect_objects(shot, model=model, effective_conf=take_review.CONFIDENCE,
                                    imgsz=take_review.IMGSZ, device=where))
        spent.append(time.perf_counter() - began)
    found = found[1:]
    vehicles = take_review.vehicle_facts(found)
    notes = take_review.verdict(facts, camera, vehicles)
    result = {"file": facts, "camera": camera, "vehicles": vehicles,
              "sweep_seconds": round(statistics.median(spent[1:]) * facts["frames"]),
              "notes": [dict(zip(("topic", "level", "text"), note)) for note in notes],
              "overall": take_review.overall(notes)}
    projects.write_json(folder, "revision-toma.json", result)
    take_review.contact_sheet(shots, found, folder / "revision-toma.jpg")
    return result, folder


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, metavar="CLIENT/PROJECT/FLIGHT")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda", "mps"), default="auto")
    args = parser.parse_args(argv)
    try:
        result, folder = review(args.project, args.device)
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    facts = result["file"]
    print(f"{args.project}: {result['overall'].upper()}\n  {format_time(facts['seconds'])} a {facts['fps']:g} cuadros/s"
          f"; grabado: {facts['recorded'] or 'sin fecha'}; GPS: {'sí' if facts['location'] else 'no'}")
    for note in result["notes"]:
        print(f"  [{note['level']}] {note['topic']}: {note['text']}")
    print(f"  Vehículos por cuadro: {result['vehicles']['per_frame']}; barrido de todo el cuadro en este equipo: "
          f"cerca de {format_time(result['sweep_seconds'])}\n"
          f"  Revisa a ojo árboles, sombras y puentes en {folder / 'revision-toma.jpg'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
