#!/usr/bin/env python3
"""Analiza un vuelo desde su barrido: recorridos, matriz origen-destino y resultados, sin repetir la detección."""
import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from carcounter import projects
from carcounter.config_io import load_config
from carcounter.detection_cache import cache_metadata, cache_notes
from carcounter.flight_workspace import flight_profile, require_flight
from carcounter.paths import PROJECT_ROOT


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, metavar="CLIENT/PROJECT/FLIGHT")
    parser.add_argument("--cache", help="barrido a usar; sin él, el único del vuelo")
    parser.add_argument("--fixed-lines", action="store_true",
                        help="no mover las calles con la cámara; por defecto la siguen")
    parser.add_argument("--label", help="etiqueta de la carpeta de corrida")
    return parser.parse_args(argv)


def command(args, root=None):
    folder, flight = projects.load(require_flight(args.project), root)
    names = sorted(flight["cache"])
    if not names:
        raise ValueError("el vuelo no tiene barrido: corre primero make sweep")
    if args.cache is None and len(names) > 1:
        raise ValueError(f"el vuelo tiene varios barridos; elige uno: {', '.join(names)}")
    name = args.cache or names[0]
    if name not in names:
        raise ValueError(f"no existe el barrido {name}; hay: {', '.join(names)}")
    profile = flight_profile(args.project, root=root)
    if not profile:
        raise ValueError("el vuelo no tiene calles marcadas: corre primero make mark")
    marks = load_config(profile).get("street_marks") or {}
    follow = bool(marks.get("frame")) and not args.fixed_lines
    cache = (folder / flight["cache"][name]).absolute()
    signature, frames = cache_metadata(cache)
    if not frames:
        raise ValueError(f"el barrido {name} está incompleto")
    if missing := cache_notes(cache).get("missing_at_end"):
        print(f"aviso: el video terminó {missing} cuadros antes de lo que declara", file=sys.stderr)
    return [sys.executable, "main.py", "--project", args.project, "--run-label", args.label or name,
            "--replay-detections", str(cache), "--start-frame", str(signature.get("start_frame", 1)),
            "--headless", "--no-save", "--output-json", "results.json",
            "--output-journeys-csv", "recorridos.csv", "--output-journey-events-json", "recorridos.json",
            "--output-od-csv", "od_matrix.csv", "--output-od-group-csv", "od_by_group.csv",
            "--output-journey-observations-csv", "observaciones.csv",
            *(["--follow-camera"] if follow else [])]


def main(argv=None):
    args = parse_args(argv)
    try:
        return subprocess.run(command(args), cwd=PROJECT_ROOT).returncode
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
