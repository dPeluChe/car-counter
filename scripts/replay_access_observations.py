#!/usr/bin/env python
"""Reproduce el contador desde observaciones grabadas y compara eventos.

Ejemplo:
  env/bin/python -m scripts.replay_access_observations \
    --observations observaciones.csv --correspondences correspondencias.csv \
    --config perfil.json --expected-events salidas.json --output-json reporte.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from carcounter.journey_replay import (
    compare_sample_events, frame_size_from_video, infer_frame_offset,
    load_json_events, read_correspondences, read_observation_rows,
    replay_counter, sample_events, sample_track_mapping,
)
from carcounter.output_guard import ensure_distinct_outputs, ensure_outputs_spare_inputs


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observations", required=True, help="CSV de observaciones por cuadro")
    parser.add_argument("--config", required=True, help="Perfil JSON de zonas/roles usado en el conteo")
    parser.add_argument("--correspondences", default=None,
                        help="CSV numero/id_actual/cuadro_acceso para fijar la muestra de regresión")
    parser.add_argument("--expected-events", default=None,
                        help="JSON de eventos esperados (lista, paquete journey o results.json)")
    parser.add_argument("--output-json", default=None, help="Reporte de comparación")
    parser.add_argument("--output-events-json", default=None,
                        help="Eventos reproducidos y filtrados a la muestra")
    parser.add_argument("--frame-width", type=int, default=None)
    parser.add_argument("--frame-height", type=int, default=None)
    parser.add_argument("--start-frame", type=int, default=None,
                        help="Primer cuadro original si el CSV no trae source_frame consistente")
    parser.add_argument("--max-frame", type=int, default=None,
                        help="Último cuadro relativo a reproducir; por defecto el máximo observado")
    parser.add_argument("--no-fail", action="store_true",
                        help="Devolver 0 aunque la comparación encuentre diferencias")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        config = json.loads(Path(args.config).read_text(encoding="utf-8"))
        ensure_distinct_outputs([args.output_json, args.output_events_json])
        ensure_outputs_spare_inputs(
            [args.output_json, args.output_events_json],
            [args.config, args.observations, args.correspondences, args.expected_events,
             config.get("video_path")])
        rows = read_observation_rows(args.observations)
        correspondences = read_correspondences(args.correspondences) if args.correspondences else None
        mapping = sample_track_mapping(rows, correspondences)
        frame_size = frame_size_from_video(config, args.frame_width, args.frame_height)
        frame_offset = infer_frame_offset(rows, args.start_frame)
        counter = replay_counter(
            config, rows, frame_size=frame_size, frame_offset=frame_offset,
            max_frame=args.max_frame,
        )
        actual_events = sample_events(counter, mapping)
        result = {
            "schema_version": 1,
            "mode": "fixed_observations_replay",
            "observations": str(args.observations),
            "config": str(args.config),
            "frame_size": list(frame_size),
            "frame_offset": frame_offset,
            "sample_size": len(set(mapping.values())),
            "all_counting_events": len(counter.counting_events),
            "sample_events": len(actual_events),
            "comparison": None,
        }
        different = False
        if args.expected_events:
            expected_events = load_json_events(args.expected_events)
            comparison = compare_sample_events(
                actual_events, expected_events, mapping,
                reference_numbers=set(mapping.values()),
            )
            result["comparison"] = comparison
            different = comparison["different"]
        if args.output_events_json:
            output = Path(args.output_events_json)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(actual_events, ensure_ascii=False, indent=2), encoding="utf-8")
        if args.output_json:
            output = Path(args.output_json)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(
            "replays: muestra={sample_size} eventos_muestra={sample_events} "
            "eventos_totales={all_counting_events}".format(**result)
        )
        if result["comparison"]:
            totals = result["comparison"]["totals"]
            print(
                "comparación: exactos={matches} destino={destination_mismatches} "
                "cuadro={frame_mismatches} faltantes={missing_actual} "
                "adicionales={unexpected_actual} empates={ties}".format(**totals)
            )
        return 1 if different and not args.no_fail else 0
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
