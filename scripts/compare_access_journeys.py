#!/usr/bin/env python
"""Compara la selección automática del tracker contra la muestra fija de acceso."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from carcounter.journey_compare import compare_journey_run
from carcounter.journey_replay import (
    load_json_events, read_correspondences, read_observation_rows,
)
from carcounter.output_guard import ensure_outputs_spare_inputs


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference-observations", required=True,
                        help="CSV fijo de referencia (observaciones.csv del prototipo o export actual)")
    parser.add_argument("--correspondences", required=True,
                        help="CSV numero/id_actual/cuadro_acceso de la muestra fija")
    parser.add_argument("--candidate-observations", required=True,
                        help="CSV exportado con --output-journey-observations-csv")
    parser.add_argument("--reference-events", required=True,
                        help="JSON de salidas esperadas de la muestra fija")
    parser.add_argument("--candidate-events", required=True,
                        help="Paquete --output-journey-events-json o results.json de la corrida candidata")
    parser.add_argument("--frame-tolerance", type=int, default=10,
                        help="Ventana de cuadros para emparejar el acceso (default: 10)")
    parser.add_argument("--position-tolerance", type=float, default=6.0,
                        help="Distancia máxima en px para emparejar el acceso (default: 6)")
    parser.add_argument("--output-json", default=None, help="Reporte detallado")
    parser.add_argument("--no-fail", action="store_true",
                        help="Devolver 0 aunque haya diferencias de entrada o salida")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        ensure_outputs_spare_inputs([args.output_json], [
            args.reference_observations, args.correspondences, args.candidate_observations,
            args.reference_events, args.candidate_events])
        reference_rows = read_observation_rows(args.reference_observations)
        candidate_rows = read_observation_rows(args.candidate_observations)
        correspondences = read_correspondences(args.correspondences)
        reference_events = load_json_events(args.reference_events)
        candidate_events = load_json_events(args.candidate_events)
        report = compare_journey_run(
            reference_rows, candidate_rows, correspondences,
            reference_events, candidate_events,
            frame_tolerance=args.frame_tolerance,
            position_tolerance=args.position_tolerance,
        )
        report["inputs"] = {
            "reference_observations": str(args.reference_observations),
            "candidate_observations": str(args.candidate_observations),
            "reference_events": str(args.reference_events),
            "candidate_events": str(args.candidate_events),
        }
        if args.output_json:
            output = Path(args.output_json)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        totals = report["totals"]
        print(
            "comparación tracker: entradas={matched_entries}/{reference_entries} "
            "sin_entrada={missing_entries} empates={entry_ties} "
            "adicionales={additional_journeys} exactos={exact_events} "
            "cuadro={frame_mismatches} destino={destination_mismatches} "
            "sin_salida_candidata={missing_candidate_exits}".format(**totals)
        )
        return 1 if report["different"] and not args.no_fail else 0
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
