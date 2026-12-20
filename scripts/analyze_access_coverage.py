#!/usr/bin/env python
"""Clasifica últimos puntos sin destino para calibrar cobertura por carril."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from carcounter.access_calibration import coverage_incidents
from carcounter.journey_render import journeys_by_number, load_journey_package
from carcounter.journey_replay import read_observation_rows
from carcounter.output_guard import ensure_outputs_spare_inputs


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observations", required=True, help="CSV exportado de observaciones")
    parser.add_argument("--journey-package", required=True, help="recorridos.json de la misma corrida")
    parser.add_argument("--config", required=True, help="Perfil cuya cobertura se evalúa")
    parser.add_argument("--output-json", default=None, help="Reporte detallado")
    parser.add_argument("--lane-margin-px", type=float, default=30.0,
                        help="Distancia al polígono de salida para sospechar carril omitido")
    parser.add_argument("--direction-window", type=int, default=20,
                        help="Observaciones recientes usadas para estimar el sentido")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        ensure_outputs_spare_inputs(
            [args.output_json], [args.observations, args.journey_package, args.config])
        rows = read_observation_rows(args.observations)
        package = load_journey_package(args.journey_package)
        config = json.loads(Path(args.config).read_text(encoding="utf-8"))
        incidents = coverage_incidents(
            rows, journeys_by_number(package), config,
            lane_margin_px=args.lane_margin_px, direction_window=args.direction_window)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    counts = Counter(incident["reason"] for incident in incidents)
    detail = " ".join(f"{key}={counts[key]}" for key in sorted(counts)) or "sin incidencias"
    print(f"cobertura: incidencias={len(incidents)} {detail}")
    report = {
        "schema_version": 1,
        "incident_count": len(incidents), "counts": dict(counts),
        "lane_margin_px": args.lane_margin_px, "direction_window": args.direction_window,
        "incidents": incidents,
    }
    if args.output_json:
        output = Path(args.output_json)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
