#!/usr/bin/env python3
"""Mide cuántas veces el marcador del conteo llega a la misma salida que el sistema, con un solo clic.

Úsalo con un paquete de calibración: ajustar el marcador con un tramo reservado invalida su conteo ciego.
"""
import argparse
import csv
import sys
import time
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np

from carcounter.count_pass import pass_lines
from carcounter.count_server import FPS, playback_copy, road_cache
from carcounter.evaluation_clip import expected_clip_sha
from carcounter.flight_workspace import annotation_inputs
from carcounter.frame_source import PlaybackSource
from carcounter.journey_render import load_journey_package
from carcounter.road_view import RoadView
from carcounter.visual_follower import Follower, starting_angle

CLICK_ERROR_PX = 4
_state = {}


def _open(clip, entry, exits, cache):
    _state.update(view=RoadView(PlaybackSource(clip, FPS), [entry, *exits], cache), entry=entry, exits=exits)


def _follow(case):
    number, frame, point = case
    click = np.array(point) + np.random.default_rng(number).normal(0, CLICK_ERROR_PX / 2, 2)
    exits = _state["exits"]
    follower = Follower(_state["view"], frame, click, starting_angle(click, _state["entry"], exits), exits)
    while follower.outcome is None:
        follower.advance(600)
    street = follower.outcome.get("street")
    return next((item["name"] for item in exits if item["street"] == street), follower.outcome["kind"])


def cases(package, observations):
    """(número, cuadro, punto) de cada recorrido con salida, y su destino según el sistema."""
    wanted = {(int(row["track_id"]), int(row["admission_frame"])): row for row in package["journeys"]
              if row.get("exit_destination")}
    found = []
    for item in observations:
        row = wanted.pop((int(item["track_id"]), int(item["frame"])), None)
        if row:
            found.append(((int(row["journey_number"]), int(item["frame"]), (float(item["x"]), float(item["y"]))),
                          row["exit_destination"]))
    return sorted(found)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, metavar="CLIENT/PROJECT/FLIGHT")
    parser.add_argument("--review", required=True, help="paquete de calibración")
    parser.add_argument("--jobs", type=int, default=6)
    args = parser.parse_args(argv)
    try:
        clip, journeys, target = annotation_inputs(args.project, args.review, 1)
        package = load_journey_package(journeys)
        entry, exits = pass_lines(package, package["selection"]["access"])
        with open(journeys.with_name("observaciones.csv"), newline="", encoding="utf-8") as stream:
            work = cases(package, csv.DictReader(stream))
        target.parent.mkdir(parents=True, exist_ok=True)
        clip = playback_copy(clip, target.parent, expected_clip_sha(str(journeys)))
        cache = road_cache(clip)
        _open(clip, entry, exits, cache)
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    began = time.time()
    with Pool(args.jobs, _open, (clip, entry, exits, cache)) as pool:
        reached = pool.map(_follow, [case for case, _ in work], chunksize=1)
    for (case, expected), got in zip(work, reached):
        if got != expected:
            print(f"recorrido {case[0]}: sistema {expected}; marcador {got}")
    same = sum(got == expected for (_, expected), got in zip(work, reached))
    print(f"misma salida en {same} de {len(work)} ({time.time() - began:.0f} s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
