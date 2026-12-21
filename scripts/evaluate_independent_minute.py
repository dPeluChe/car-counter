#!/usr/bin/env python3
"""Evalúa el minuto reservado contra la referencia humana reconciliada.

Compara las variantes base y recuperación contra las mismas etiquetas
humanas; las propuestas sin aplicar no alteran el conteo y su juicio va por
enlace en ``recovery_links``. Nada aquí crea ni modifica decisiones ni marca
reviewed: la referencia ya debe venir reconciliada en dos pasadas.
"""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from carcounter.evaluation_associations import (
    applied_links, verify_applied_segments, verify_embedded_derivation)
from carcounter.evaluation_clip import clip_acceptance_issues, resolve_clip
from carcounter.evaluation_links import evaluate_recovery_links, recovery_post_link_frames
from carcounter.evaluation_derivation import (
    reconcile_package_events, verify_report_outputs, verify_report_provenance,
    verify_variant_diff, _verify_recovery_derivation)
from carcounter.evaluation_manifests import piece_paths, plan_manifests, verify_manifests
from carcounter.evaluation_provenance import (
    _evaluation_manifest, _result_level, _verify_frozen_criteria)
from carcounter.evaluation_rederivation import verify_rederivation
from carcounter.evaluation_report import markdown_lines, summary_rows
from carcounter.evaluation_report_check import verify_report_consistency
from carcounter.evaluation_variant import evaluate_variant
from carcounter.independent_evaluation import read_reference
from carcounter.journey_provenance import ProvenanceError, validate_audit_inputs
from carcounter.journey_replay import read_observation_rows
from carcounter.journey_render import load_journey_package
from carcounter.output_guard import (
    ensure_distinct_outputs, ensure_outputs_spare_inputs, publish_texts)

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
                        help="manifiesto de origen con huellas y conteos; su complementario se "
                             "incluye solo. Se puede repetir con auxiliares del mismo paquete")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--entry-before", type=int, default=LIMITS_DEFAULT["entry_before"],
                        help="admisión aceptada hasta N cuadros antes del cruce físico humano")
    parser.add_argument("--entry-after", type=int, default=LIMITS_DEFAULT["entry_after"],
                        help="admisión aceptada hasta N cuadros después del cruce físico humano")
    parser.add_argument("--exit-tolerance", type=int, default=LIMITS_DEFAULT["exit_tolerance"])
    parser.add_argument("--position-tolerance", type=float, default=LIMITS_DEFAULT["position_tolerance"])
    parser.add_argument("--group", default="ligeros")
    parser.add_argument("--clip",
                        help="clip anotado; su huella debe ser la del manifiesto. Sin esta opción se usa "
                             "la pieza de video del manifiesto")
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


def _segment_metadata(package):
    """Metadatos del tramo desde el paquete: ventana de admisión y cuadros."""
    selection = package.get("selection") or {}
    run = package.get("run") or {}
    total = run.get("processed_frames") or run.get("requested_max_frames")
    return {
        "admission_end": selection.get("admission_end_frame"),
        "total_frames": int(total) if total else None,
    }


def _declared_inputs(args, manifests, clip, criteria):
    """Todo lo que la evaluación lee o verifica, también lo que nadie nombró en el comando."""
    declared = [(criteria.get(section) or {}).get("archivo") for section in ("perfil", "modelo")]
    return [args.reference, args.base_package, args.base_observations, args.recovery_package,
            args.recovery_observations, args.recovery_report, args.clip, args.frozen_criteria,
            clip and clip["path"], *declared, *manifests.paths, *piece_paths(manifests)]


def main(argv=None):
    args = parse_args(argv)
    output = Path(args.output_dir)
    target, markdown = output / "evaluacion.json", output / "evaluacion.md"
    try:
        base_meta_package = load_journey_package(args.base_package)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    metadata = _segment_metadata(base_meta_package)
    try:
        manifests = plan_manifests(args.origin_manifest)
        criteria = _load_json(args.frozen_criteria) if args.frozen_criteria else {}
        clip = resolve_clip(args.clip, manifests, total_frames=metadata["total_frames"])
        ensure_distinct_outputs([target, markdown])
        ensure_outputs_spare_inputs(
            [target, markdown], _declared_inputs(args, manifests, clip, criteria))
        declared = (criteria.get("tramo") or {}).get("cuadros_procesados")
        if clip and declared is not None and int(declared) != clip["frames"]:
            raise ProvenanceError(
                f"los criterios declaran {declared} cuadros y el clip anotado tiene "
                f"{clip['frames']}: no es el tramo que se acordó medir")
    except ProvenanceError as error:
        print(f"error de procedencia: {error}", file=sys.stderr)
        return 2
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    frame_size = (clip["width"], clip["height"]) if clip else None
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
    previous = [path for path in (target, markdown) if os.path.lexists(path)]
    if previous and not args.overwrite:
        print(f"error: {previous[0]} ya existe; una evaluación anterior es evidencia y no se pisa. "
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
        try:
            zero_link_report = _load_json(args.recovery_report)
            accepted = applied_links(zero_link_report)
        except (OSError, ValueError) as error:
            print(f"error en el reporte de recuperación: {error}", file=sys.stderr)
            return 2
        if accepted:
            print("error: --recovery-report sin --recovery-package solo se admite con cero "
                  "enlaces aplicados; este reporte tiene enlaces aplicados y la variante "
                  "derivada es real", file=sys.stderr)
            return 2

    try:
        base_package = base_meta_package
        criteria_status = rederivation = hypothesis = None
        recovery_rows = []
        manifest_status = verify_manifests(
            manifests, args.base_package, args.base_observations)
        if args.frozen_criteria:
            criteria_status = _verify_frozen_criteria(args, base_package)
        if zero_link_report is not None:
            verify_report_provenance(
                zero_link_report, base_package, args.base_package, args.base_observations)
        reconcile_package_events(base_package, "base")
        base_rows = read_observation_rows(args.base_observations)
        if zero_link_report is not None:
            hypothesis = verify_report_consistency(zero_link_report, base_package, base_rows)
        if args.recovery_package:
            recovery_package = load_journey_package(args.recovery_package)
            _verify_recovery_derivation(base_package, recovery_package)
            reconcile_package_events(recovery_package, "recuperacion")
            report = _load_json(args.recovery_report)
            verify_report_provenance(
                report, base_package, args.base_package, args.base_observations)
            verify_report_outputs(report, args.recovery_package, args.recovery_observations)
            verify_embedded_derivation(report, recovery_package)
            verify_report_consistency(report, base_package, base_rows, recovery_package)
            verify_variant_diff(base_package, recovery_package, report)
            recovery_rows = read_observation_rows(args.recovery_observations)
            verify_applied_segments(report, recovery_rows)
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
            "reason": "el reporte de recuperación no aplicó enlaces; "
                      "la variante recuperada es la corrida base, sin salidas inventadas",
            "mode": zero_link_report["mode"],
            "accepted_not_applied": sum(
                row["decision"] == "accepted" for row in zero_link_report["associations"]),
            "eventos_del_reporte": hypothesis,
            "report": str(args.recovery_report),
        }

    level = _result_level(criteria_status, args.reference, args.frozen_criteria or None)
    blockers = clip_acceptance_issues(clip, criteria)
    if hypothesis == "sin_recalculo":
        blockers.append("la corrida base no guarda zonas: la hipótesis del reporte no se recalculó")
    if manifest_status and clip and clip["verificado"]:
        manifest_status["ausentes"] = [
            name for name in manifest_status["ausentes"] if name != clip["pieza"]]
    if manifest_status and manifest_status["ausentes"]:
        blockers.append("faltan piezas del manifiesto de origen: "
                        + ", ".join(manifest_status["ausentes"]))
    if blockers:
        level["nivel"] = "provisional"
        level["razones"] += blockers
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
        "summary": summary_rows(evaluations),
        "variants": evaluations,
        "manifest": _evaluation_manifest(
            args, len(reference), len(base_rows), len(recovery_rows), clip=clip),
    }
    if args.recovery_report and "recuperacion" in evaluations:
        payload["recovery_links"] = evaluate_recovery_links(
            report, evaluations["base"], evaluations["recuperacion"],
            post_link_frames=recovery_post_link_frames(recovery_rows))
    elif zero_link_report is not None:
        rejected = [row for row in zero_link_report["associations"]
                    if row["decision"] != "accepted"]
        payload["recovery_links"] = {
            "note": "sin enlaces aplicados; nada que confrontar contra la referencia",
            "rejected_count": len(rejected),
        }

    lines = markdown_lines(level, payload["summary"], evaluations, identical_variant)
    try:
        output.mkdir(parents=True, exist_ok=True)
        publish_texts({markdown: "\n".join(lines) + "\n",
                       target: json.dumps(payload, ensure_ascii=False, indent=2)})
    except OSError as error:
        print(f"error: no se pudo publicar la evaluación: {error}", file=sys.stderr)
        return 2
    print(target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
