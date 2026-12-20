#!/usr/bin/env python3
"""Evalúa el minuto reservado contra la referencia humana reconciliada.

Compara las variantes base y recuperación contra las mismas etiquetas
humanas; las propuestas sin aplicar no alteran el conteo y su juicio va por
enlace en ``recovery_links``. Nada aquí crea ni modifica decisiones ni marca
reviewed: la referencia ya debe venir reconciliada en dos pasadas.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from carcounter.independent_evaluation import (
    evaluate_recovery_links, evaluate_variant, read_reference)
from carcounter.journey_replay import read_observation_rows
from carcounter.journey_render import load_journey_package

LIMITS_DEFAULT = {"entry_before": 60, "entry_after": 10, "exit_tolerance": 15, "position_tolerance": 6.0}


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Evaluación del minuto reservado contra referencia humana")
    parser.add_argument("--reference", required=True, help="referencia-humana.csv reconciliada")
    parser.add_argument("--base-package", required=True, help="recorridos.json de la corrida base")
    parser.add_argument("--base-observations", required=True, help="observaciones.csv de la corrida base")
    parser.add_argument("--recovery-package", help="recorridos-recuperados.json (opcional)")
    parser.add_argument("--recovery-observations", help="observaciones recuperadas (opcional)")
    parser.add_argument("--recovery-report", help="report.json de la recuperación (opcional)")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--entry-before", type=int, default=LIMITS_DEFAULT["entry_before"],
                        help="admisión aceptada hasta N cuadros antes del cruce físico humano")
    parser.add_argument("--entry-after", type=int, default=LIMITS_DEFAULT["entry_after"],
                        help="admisión aceptada hasta N cuadros después del cruce físico humano")
    parser.add_argument("--exit-tolerance", type=int, default=LIMITS_DEFAULT["exit_tolerance"])
    parser.add_argument("--position-tolerance", type=float, default=LIMITS_DEFAULT["position_tolerance"])
    parser.add_argument("--group", default="ligeros")
    return parser.parse_args(argv)


def _load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _evaluate(name, package_path, observations_path, reference, args):
    package = load_journey_package(package_path)
    rows = read_observation_rows(observations_path)
    evaluation = evaluate_variant(
        reference, package["journeys"], rows,
        entry_before=args.entry_before, entry_after=args.entry_after,
        exit_tolerance=args.exit_tolerance, position_tolerance=args.position_tolerance,
        group=args.group)
    evaluation["variant"] = name
    evaluation["package"] = str(package_path)
    return evaluation


def _summary_rows(evaluations):
    rows = []
    for name, evaluation in evaluations.items():
        counts = evaluation["counts"]
        coverage = evaluation["coverage"]
        rows.append({
            "variant": name,
            "matched": counts.get("emparejado", 0),
            "omitted": counts.get("omitido", 0),
            "ambiguous": counts.get("entrada_ambigua", 0),
            "wrong_vehicle": counts.get("vehiculo_distinto", 0),
            "destination_correct": counts.get("destino_correcto", 0),
            "destination_offset": counts.get("destino_correcto_desfasado", 0),
            "destination_wrong": counts.get("destino_destino_incorrecto", 0),
            "exit_missing": counts.get("destino_salida_ausente", 0),
            "exit_spurious": counts.get("destino_salida_espuria", 0),
            "duplicates": len(evaluation["duplicates"]),
            "unions": len(evaluation["unions"]),
            "system_only": len(evaluation["system_only_journeys"]),
            "system_borderline": len(evaluation.get("system_borderline_journeys", [])),
            "human_vehicles": coverage["human_vehicles"],
            "in_main": coverage["in_main_evaluation"],
        })
    return rows


def main(argv=None):
    args = parse_args(argv)
    reference = read_reference(args.reference)
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)

    if args.recovery_package and not args.recovery_observations:
        raise SystemExit("--recovery-package requiere --recovery-observations")
    if args.recovery_report and not args.recovery_package:
        raise SystemExit("--recovery-report requiere --recovery-package")

    evaluations = {
        "base": _evaluate("base", args.base_package, args.base_observations, reference, args),
    }
    if args.recovery_package:
        evaluations["recuperacion"] = _evaluate(
            "recuperacion", args.recovery_package, args.recovery_observations, reference, args)

    payload = {
        "schema_version": 1,
        "reference": str(args.reference),
        "limits": {
            "entry_before": args.entry_before,
            "entry_after": args.entry_after,
            "exit_tolerance": args.exit_tolerance,
            "position_tolerance": args.position_tolerance,
            "group": args.group,
        },
        "reviewed": False,
        "note": ("Comparación automática contra la referencia; no modifica decisiones ni marca reviewed. "
                 "No hay variante de solo sugerencias: las propuestas no alteran el conteo, "
                 "su juicio esta en recovery_links por enlace."),
        "summary": _summary_rows(evaluations),
        "variants": evaluations,
    }
    if args.recovery_report and "recuperacion" in evaluations:
        report = _load_json(args.recovery_report)
        payload["recovery_links"] = evaluate_recovery_links(
            report, evaluations["base"], evaluations["recuperacion"])

    (output / "evaluacion.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = ["# Evaluación del minuto reservado", ""]
    lines.append("| variante | emparejados | omitidos | destino correcto | destino incorrecto | sin salida | espurias | duplicados | uniones |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for row in payload["summary"]:
        lines.append(
            f"| {row['variant']} | {row['matched']} | {row['omitted']} | {row['destination_correct']} "
            f"| {row['destination_wrong']} | {row['exit_missing']} | {row['exit_spurious']} "
            f"| {row['duplicates']} | {row['unions']} |")
    lag = evaluations["base"].get("entry_lag_frames") or []
    if lag:
        median = lag[len(lag) // 2] if len(lag) % 2 else (lag[len(lag) // 2 - 1] + lag[len(lag) // 2]) / 2
        lines.append("")
        lines.append(f"Desfase de admisión contra cruce físico humano (base): mediana {median} cuadros, "
                     f"mínimo {lag[0]}, máximo {lag[-1]}, {len(lag)} vehículos. "
                     "Negativo: la admisión precede al cruce, como se esperaba.")
    lines.append("")
    lines.append("## Aforo por ruta (humano contra sistema, variante base)")
    lines.append("")
    base_routes = evaluations["base"]["routes"]
    all_routes = sorted(set(base_routes["human"]) | set(base_routes["system"]))
    lines.append("| ruta | humano | sistema |")
    lines.append("|---|---:|---:|")
    for route in all_routes:
        lines.append(f"| {route} | {base_routes['human'].get(route, 0)} | {base_routes['system'].get(route, 0)} |")
    borderline = evaluations["base"].get("system_borderline_journeys") or []
    spurious = evaluations["base"]["system_only_journeys"]
    lines.append("")
    lines.append(f"Recorridos del sistema sin referencia en la variante base: {len(spurious)} espurios "
                 f"({spurious}) y {len(borderline)} limítrofes de inicio ({borderline}), reportados aparte.")
    lines.append("")
    lines.append("Los limítrofes e indeterminados se reportan aparte en `evaluacion.json`; "
                 "los vehículos sin puntos de control no permiten descartar uniones.")
    (output / "evaluacion.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(output / "evaluacion.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
