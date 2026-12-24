#!/usr/bin/env python3
"""Mide las filas de las calles más allá del área de conteo, con dos cuadros por segundo del video."""
import argparse
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from carcounter import approach_queues, projects
from carcounter.detection import detect_objects
from carcounter.device import detect_device
from carcounter.drawing import format_time
from carcounter.flight_workspace import flight_video, require_flight, video_segment
from carcounter.runtime import load_detector, resolve_runtime_config
from carcounter.signal_study import load_site
from carcounter.street_marks import base_config
from scripts.sweep_video import MODEL_ARGS


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, metavar="CLIENT/PROJECT/FLIGHT")
    parser.add_argument("--start-frame", type=int, default=1)
    parser.add_argument("--max-frames", type=int, help="por defecto, hasta el final del video")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda", "mps"), default="auto")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:
        folder, _ = projects.load(require_flight(args.project))
        site, video = load_site(args.project), flight_video(args.project)
        count, _, size = video_segment(video, args.start_frame, args.max_frames)
        target = approach_queues.target(folder, args.start_frame, count)
        if target.exists():
            raise ValueError(f"ya existe {target.name}: bórralo para repetir la medición")
        cfg = resolve_runtime_config(base_config(args.project), MODEL_ARGS)
        device, description = detect_device(args.device)
        model, *_ = load_detector(MODEL_ARGS, cfg, device)
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    roi, began, shown = cfg["settings"].get("inference_roi"), time.time(), [time.time()]

    def detect(image, box):
        return detect_objects(image, model=model, effective_conf=cfg["effective_conf"], device=device, inference_roi=box,
                              imgsz=approach_queues.scale_for(box, cfg["imgsz"], roi, size))

    def report(done, whole):
        if time.time() - shown[0] > 10:
            shown[0] = time.time()
            print(f"{100 * done / whole:.0f}%  faltan {format_time((shown[0] - began) * (whole - done) / done)}", flush=True)

    print(f"{count} cuadros en {description}", flush=True)
    try:
        rows = approach_queues.scan(video, site, detect, args.start_frame, count, report)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    approach_queues.save(target, rows, args.start_frame, count, Path(video).name, site, size)
    print(target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
