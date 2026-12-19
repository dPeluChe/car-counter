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

from carcounter.evaluation_links import evaluate_recovery_links, recovery_post_link_frames
from carcounter.evaluation_derivation import (
    reconcile_package_events, verify_report_outputs, verify_report_provenance,
    verify_variant_diff, _verify_recovery_derivation, _verify_report_correspondence)
from carcounter.evaluation_provenance import (
    _evaluation_manifest, _result_level, _verify_frozen_criteria,
    verify_origin_manifest)
from carcounter.evaluation_rederivation import verify_rederivation
from carcounter.evaluation_variant import evaluate_variant
from carcounter.independent_evaluation import read_reference
from carcounter.journey_provenance import ProvenanceError, sha256_file, validate_audit_inputs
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
    parser.add_argument("--origin-manifest", action="append",
                        help="manifiesto de origen independiente con huellas y conteos; "
                             "puede repetirse para cubrir el manifiesto complementario")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--entry-before", type=int, default=LIMITS_DEFAULT["entry_before"],
                        help="admisión aceptada hasta N cuadros antes del cruce físico humano")
    parser.add_argument("--entry-after", type=int, default=LIMITS_DEFAULT["entry_after"],
                        help="admisión aceptada hasta N cuadros después del cruce físico humano")
    parser.add_argument("--exit-tolerance", type=int, default=LIMITS_DEFAULT["exit_tolerance"])
    parser.add_argument("--position-tolerance", type=float, default=LIMITS_DEFAULT["position_tolerance"])
    parser.add_argument("--group", default="ligeros")
    parser.add_argument("--clip",
                        help="clip del tramo: valida dimensiones de controles y longitud del tramo")
    parser.add_argument("--allow-empty-reference", action="store_true",
                        help="confirma un tramo sin vehículos; sin ella una referencia vacía es error")
    parser.add_argument("--frozen-criteria",
                        help="criterios-congelados.json acordados; las tolerancias y el tramo deben coincidir")
    parser.add_argument("--allow-unprovenanced", action="store_true",
                        help="Aceptar insumos sin firma de corrida (formato histórico, trazable)")
    parser.add_argument("--overwrite", action="store_true",
                        help="permite reemplazar una evaluación anterior en el mismo directorio")
    return parser.parse_args(argv)


def _load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _evaluate(name, package, rows, package_path, observations_path, reference, args):
    validate_audit_inputs(
        package, rows, observations_path=str(observations_path),
        package_path=str(package_path), allow_unprovenanced=args.allow_unprovenanced,
        require_coverage=True)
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
            "not_evaluable": counts.get("no_evaluable", 0),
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


def _segment_metadata(package):
    """Metadatos del tramo desde el paquete: ventana de admisión y cuadros."""
    selection = package.get("selection") or {}
    run = package.get("run") or {}
    total = run.get("processed_frames") or run.get("requested_max_frames")
    return {
        "admission_end": selection.get("admission_end_frame"),
        "total_frames": int(total) if total else None,
    }


def main(argv=None):
    args = parse_args(argv)
    try:
        base_meta_package = load_journey_package(args.base_package)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    metadata = _segment_metadata(base_meta_package)
    frame_size = None
    if args.clip:
        import cv2
        capture = cv2.VideoCapture(str(args.clip))
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        capture.release()
        if width < 1 or height < 1:
            print(f"error: no se pudo leer el clip {args.clip}", file=sys.stderr)
            return 2
        frame_size = (width, height)
        if metadata["total_frames"] and frames != metadata["total_frames"]:
            print(f"error: el clip tiene {frames} cuadros y el paquete registra "
                  f"{metadata['total_frames']}: no son el mismo tramo", file=sys.stderr)
            return 2
        # coherencia con el clip realmente anotado: el tramo de los criterios
        # es el clip que vio el anotador, cuadro a cuadro (quinto review)
        if args.frozen_criteria:
            try:
                criteria_tramo = (_load_json(args.frozen_criteria).get("tramo") or {})
                declared = criteria_tramo.get("cuadros_procesados")
                if declared is not None and int(declared) != frames:
                    print(f"error: los criterios declaran {declared} cuadros y el clip "
                          f"anotado tiene {frames}: no es el tramo que se acordó medir",
                          file=sys.stderr)
                    return 2
            except (OSError, ValueError, json.JSONDecodeError):
                pass
    try:
        reference = read_reference(
            args.reference, frame_size=frame_size,
            total_frames=metadata["total_frames"],
            admission_end=metadata["admission_end"],
            allow_empty=args.allow_empty_reference)
    except (OSError, ValueError) as error:
        print(f"error en la referencia: {error}", file=sys.stderr)
        return 2
    if not reference and not args.allow_empty_reference:
        print("error: la referencia no tiene ningún vehículo; si el tramo está "
              "vacío de verdad, confírmalo con --allow-empty-reference", file=sys.stderr)
        return 2
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    target = output / "evaluacion.json"
    if target.exists() and not args.overwrite:
        print(f"error: {target} ya existe; una evaluación anterior es evidencia y no se pisa. "
              "Usa otro directorio o --overwrite", file=sys.stderr)
        return 2

    if args.recovery_package and not args.recovery_observations:
        print("error: --recovery-package requiere --recovery-observations", file=sys.stderr)
        return 2
    if args.recovery_package and not args.recovery_report:
        print("error: --recovery-package requiere --recovery-report: la derivación "
              "declarada en el paquete es autoafirmada; solo el reporte con las huellas "
              "de insumos y salidas demuestra cómo se produjo la variante", file=sys.stderr)
        return 2

    zero_link_report = None
    if args.recovery_report and not args.recovery_package:
        zero_link_report = _load_json(args.recovery_report)
        accepted = [row for row in zero_link_report.get("associations", [])
                    if row.get("applied") or row.get("decision") == "accepted"]
        if accepted:
            print("error: --recovery-report sin --recovery-package solo se admite con cero "
                  "enlaces aceptados; este reporte tiene enlaces aplicados y la variante "
                  "derivada es real", file=sys.stderr)
            return 2

    try:
        base_package = base_meta_package
        criteria_status = manifest_status = rederivation = None
        recovery_rows = []
        if args.origin_manifest:
            manifests = args.origin_manifest
            if len(manifests) == 1:
                complementary = Path(manifests[0]).with_name("manifiesto-complementario.json")
                if complementary.exists():
                    manifests = manifests + [str(complementary)]
            manifest_status = verify_origin_manifest(
                manifests[0], args.base_package, args.base_observations)
            for extra in manifests[1:]:
                extra_status = verify_origin_manifest(
                    extra, args.base_package, args.base_observations, require_inputs=False)
                manifest_status["verificados"] = sorted(
                    set(manifest_status["verificados"]) | set(extra_status["verificados"]))
                manifest_status["ausentes"] = sorted(
                    set(manifest_status["ausentes"]) | set(extra_status.get("ausentes") or []))
        if args.frozen_criteria:
            criteria_status = _verify_frozen_criteria(args, base_package)
        if zero_link_report is not None:
            verify_report_provenance(
                zero_link_report, base_package, args.base_package, args.base_observations)
        reconcile_package_events(base_package, "base")
        base_rows = read_observation_rows(args.base_observations)
        if args.recovery_package:
            recovery_package = load_journey_package(args.recovery_package)
            _verify_recovery_derivation(base_package, recovery_package)
            reconcile_package_events(recovery_package, "recuperacion")
            report = _load_json(args.recovery_report)
            verify_report_provenance(
                report, base_package, args.base_package, args.base_observations)
            verify_report_outputs(report, args.recovery_package, args.recovery_observations)
            verify_variant_diff(base_package, recovery_package, report)
            recovery_rows = read_observation_rows(args.recovery_observations)
            _verify_report_correspondence(report, recovery_rows)
            rederivation = verify_rederivation(
                base_package, base_rows, recovery_package, recovery_rows, report)
        evaluations = {
            "base": _evaluate("base", base_package, base_rows, args.base_package,
                              args.base_observations, reference, args),
        }
        if args.recovery_package:
            evaluations["recuperacion"] = _evaluate(
                "recuperacion", recovery_package, recovery_rows, args.recovery_package,
                args.recovery_observations, reference, args)
    except ProvenanceError as error:
        print(f"error de procedencia: {error}", file=sys.stderr)
        return 2
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    identical_variant = None
    if zero_link_report is not None:
        identical_variant = {
            "status": "identica_a_base",
            "reason": "el reporte de recuperación no tiene enlaces aceptados; "
                      "la variante recuperada es la corrida base, sin salidas inventadas",
            "report": str(args.recovery_report),
        }

    level = _result_level(criteria_status, args.reference,
                          args.frozen_criteria if args.frozen_criteria else None)
    if manifest_status is None:
        level["nivel"] = "provisional"
        level["razones"].append(
            "no se verificó integridad contra un manifiesto de origen independiente")
    if rederivation is not None and not rederivation["recalculada"]:
        level["nivel"] = "provisional"
        level["razones"].append(rederivation["razon"])
    payload = {
        "schema_version": 1,
        "resultado": level,
        "reference": str(args.reference),
        "limits": {
            "entry_before": args.entry_before,
            "entry_after": args.entry_after,
            "exit_tolerance": args.exit_tolerance,
            "position_tolerance": args.position_tolerance,
            "group": args.group,
        },
        "reviewed": False,
        "frozen_criteria": criteria_status,
        "origin_manifest": manifest_status,
        "recovery_variant": identical_variant,
        "recovery_rederivation": rederivation,
        "note": ("Comparación automática contra la referencia; no modifica decisiones ni marca reviewed. "
                 "No hay variante de solo sugerencias: las propuestas no alteran el conteo, "
                 "su juicio esta en recovery_links por enlace."),
        "summary": _summary_rows(evaluations),
        "variants": evaluations,
        "manifest": _evaluation_manifest(
            args, len(reference), len(base_rows), len(recovery_rows)),
    }
    if args.recovery_report and "recuperacion" in evaluations:
        payload["recovery_links"] = evaluate_recovery_links(
            report, evaluations["base"], evaluations["recuperacion"],
            post_link_frames=recovery_post_link_frames(recovery_rows))
    elif zero_link_report is not None:
        rejected = [row for row in zero_link_report.get("associations", [])
                    if not row.get("applied") and row.get("decision") != "accepted"]
        payload["recovery_links"] = {
            "note": "sin enlaces aceptados; nada que confrontar contra la referencia",
            "rejected_count": len(rejected),
        }

    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = ["# Evaluación del minuto reservado", ""]
    lines.append(f"**Resultado {level['nivel']}**" + (
        " — " + "; ".join(level["razones"]) if level["razones"] else
        ": criterios firmados y referencia reconciliada verificada."))
    lines.append("")
    lines.append("| variante | emparejados | omitidos | no evaluable | destino correcto | destino incorrecto | espurias | duplicados | uniones |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for row in payload["summary"]:
        lines.append(
            f"| {row['variant']} | {row['matched']} | {row['omitted']} | {row['not_evaluable']} "
            f"| {row['destination_correct']} | {row['destination_wrong']} | {row['exit_spurious']} "
            f"| {row['duplicates']} | {row['unions']} |")
    if identical_variant:
        lines.append("")
        lines.append(f"Variante recuperación: {identical_variant['status']} — {identical_variant['reason']}.")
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
    residuals = base_routes.get("residuals") or {}
    residual_bits = []
    if residuals.get("system_other_groups"):
        residual_bits.append(f"otros grupos del sistema {residuals['system_other_groups']}")
    if residuals.get("system_ungrouped"):
        residual_bits.append(f"{residuals['system_ungrouped']} recorridos del sistema sin grupo")
    if residuals.get("human_other_groups"):
        residual_bits.append(f"otros grupos humanos {residuals['human_other_groups']}")
    if residuals.get("human_ungrouped"):
        residual_bits.append(f"{residuals['human_ungrouped']} vehículos humanos sin grupo")
    reconciliation = evaluations["base"].get("reconciliation") or {}
    if residual_bits:
        lines.append("Fuera del grupo principal: " + "; ".join(residual_bits) + ".")
    lines.append(f"Reconciliación de la matriz dentro del grupo principal: "
                 f"{'consistente' if reconciliation.get('consistent') else 'INCONSISTENTE'} "
                 f"(recorridos {reconciliation.get('journeys')}, en grupo {reconciliation.get('in_main_group')}, "
                 f"filas de matriz {reconciliation.get('matrix_rows_total')}).")
    lines.append("")
    lines.append("Los limítrofes e indeterminados se reportan aparte en `evaluacion.json`; "
                 "los vehículos sin puntos de control no permiten descartar uniones.")
    (output / "evaluacion.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(output / "evaluacion.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
