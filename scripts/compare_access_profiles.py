#!/usr/bin/env python
"""Compara eventos de dos perfiles sobre las mismas observaciones.

No infiere ni ejecuta tracking. Las diferencias de inferencia/ROI/exclusiones
invalidan la comparación porque esas observaciones ya no representan la misma entrada.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from carcounter.access_calibration import compare_access_profiles
from carcounter.journey_replay import (
    frame_size_from_video, read_correspondences, read_observation_rows,
)
from carcounter.output_guard import ensure_outputs_spare_inputs


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observations", required=True, help="CSV de observaciones fijas")
    parser.add_argument("--before-config", required=True, help="Perfil base")
    parser.add_argument("--after-config", required=True, help="Perfil candidato")
    parser.add_argument("--correspondences", default=None,
                        help="correspondencias.csv cuando la muestra fija manda sobre journey_number")
    parser.add_argument("--output-json", default=None, help="Reporte detallado")
    parser.add_argument("--frame-width", type=int, default=None)
    parser.add_argument("--frame-height", type=int, default=None)
    parser.add_argument("--fail-on-regression", action="store_true",
                        help="Devuelve 1 si se pierde/cambia destino, hay empate o la comparación es inválida")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        before = json.loads(Path(args.before_config).read_text(encoding="utf-8"))
        after = json.loads(Path(args.after_config).read_text(encoding="utf-8"))
        ensure_outputs_spare_inputs([args.output_json], [
            args.observations, args.before_config, args.after_config, args.correspondences,
            before.get("video_path"), after.get("video_path")])
        rows = read_observation_rows(args.observations)
        correspondences = read_correspondences(args.correspondences) if args.correspondences else None
        width, height = frame_size_from_video(after, args.frame_width, args.frame_height)
        report = compare_access_profiles(
            before, after, rows, frame_size=(width, height), correspondences=correspondences)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    totals = report["totals"]
    invalid = ",".join(report["invalidated_by"]) if report["invalidated_by"] else "no"
    print(
        "comparación perfiles: exactos={matches} ganados={unexpected} perdidos={missing} "
        "destino={destination} cuadro={frame} empates={ties} eventos={before}->{after} invalido={invalid}".format(
            matches=totals["matches"], unexpected=totals["unexpected_actual"],
            missing=totals["missing_actual"], destination=totals["destination_mismatches"],
            frame=totals["frame_mismatches"], ties=totals["ties"],
            before=report["events_before"], after=report["events_after"], invalid=invalid,
        )
    )
    if args.output_json:
        output = Path(args.output_json)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    regression = any((
        report["invalidated_by"], totals["missing_actual"], totals["destination_mismatches"], totals["ties"],
    ))
    return 1 if args.fail_on_regression and regression else 0


if __name__ == "__main__":
    raise SystemExit(main())
