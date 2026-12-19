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

from carcounter.evaluation_links import evaluate_recovery_links
from carcounter.evaluation_variant import evaluate_variant
from carcounter.independent_evaluation import read_reference
from carcounter.journey_provenance import ProvenanceError, validate_audit_inputs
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
    parser.add_argument("--clip",
                        help="clip del tramo: valida dimensiones de controles y longitud del tramo")
    parser.add_argument("--allow-empty-reference", action="store_true",
                        help="confirma un tramo sin vehículos; sin ella una referencia vacía es error")
    parser.add_argument("--frozen-criteria",
                        help="criterios-congelados.json acordados; las tolerancias y el tramo deben coincidir")
    parser.add_argument("--allow-unprovenanced", action="store_true",
                        help="Aceptar insumos sin firma de corrida (formato histórico, trazable)")
    return parser.parse_args(argv)


def _load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _evaluate(name, package_path, observations_path, reference, args):
    package = load_journey_package(package_path)
    rows = read_observation_rows(observations_path)
    validate_audit_inputs(
        package, rows, observations_path=str(observations_path),
        package_path=str(package_path), allow_unprovenanced=args.allow_unprovenanced)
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


def _verify_frozen_criteria(args, base_package):
    """La evaluación de aceptación debe usar las tolerancias y el tramo acordados.

    Compara los parámetros efectivos contra el documento de criterios y el
    tramo contra la corrida base: video, cuadro inicial y grupo principal.
    """
    criteria = _load_json(args.frozen_criteria)
    tolerances = criteria.get("tolerancias") or criteria.get("tolerancias_propuestas") or {}
    expected = {
        "--entry-before": (tolerances.get("admision_antes_del_cruce_cuadros"), args.entry_before),
        "--entry-after": (tolerances.get("admision_despues_del_cruce_cuadros"), args.entry_after),
        "--exit-tolerance": (tolerances.get("cuadro_salida"), args.exit_tolerance),
        "--position-tolerance": (tolerances.get("posicion_control_mediana_px"), args.position_tolerance),
    }
    mismatches = [
        f"{flag}: criterios {frozen} != evaluación {actual}"
        for flag, (frozen, actual) in expected.items()
        if frozen is not None and float(frozen) != float(actual)
    ]
    group_rule = (criteria.get("reglas") or {}).get("grupo_principal")
    if group_rule and group_rule != args.group:
        mismatches.append(f"--group: criterios {group_rule} != evaluación {args.group}")
    run = base_package.get("run") or {}
    tramo = criteria.get("tramo") or {}
    video_sha = tramo.get("video_sha256")
    if video_sha and run.get("video_sha256") and video_sha != run["video_sha256"]:
        mismatches.append("el video de los criterios no es el video de la corrida base")
    start = tramo.get("cuadro_inicial_fuente")
    if start is not None and run.get("start_frame") not in (None, "") and int(start) != int(run["start_frame"]):
        mismatches.append(
            f"el cuadro inicial de los criterios ({start}) no es el de la corrida ({run['start_frame']})")
    if mismatches:
        raise ProvenanceError("los criterios congelados no coinciden: " + "; ".join(mismatches))
    schema = criteria.get("schema_version")
    if schema != 1:
        raise ProvenanceError(
            f"los criterios declaran schema_version {schema!r}; esta evaluación solo apoya la 1")
    agreement = criteria.get("acuerdo_humano") or {}
    return {
        "path": str(args.frozen_criteria),
        "estado": criteria.get("estado") or "",
        "firmado": bool(agreement.get("revisor")),
        "revisor": agreement.get("revisor") or "",
        "referencia registrada": bool((criteria.get("referencia") or {}).get("sha256")),
        "verificado": True,
    }


def _result_level(criteria_status, reference_path, criteria_path):
    """Nivel del resultado: aceptación solo con criterios firmados y referencia registrada.

    El documento de criterios registra el sha256 de la referencia reconciliada
    cuando las dos pasadas se acuerdan; sin esa firma y ese hash, el resultado
    es provisional y no puede leerse como veredicto de aceptación (R4).
    """
    reasons = []
    if criteria_status is None:
        reasons.append("no se verificó ningún documento de criterios congelados")
    else:
        if not criteria_status.get("firmado"):
            reasons.append("los criterios no tienen acuerdo humano firmado")
        if not criteria_status.get("referencia registrada"):
            reasons.append("los criterios no registran el sha256 de la referencia reconciliada")
        else:
            criteria = _load_json(criteria_path)
            expected = (criteria.get("referencia") or {}).get("sha256") or ""
            import hashlib
            digest = hashlib.sha256(Path(reference_path).read_bytes()).hexdigest()
            if expected != digest:
                reasons.append(
                    "la referencia evaluada no es la reconciliada registrada en los criterios")
    if reasons:
        return {"nivel": "provisional", "razones": reasons}
    return {"nivel": "aceptacion", "razones": []}


def _verify_recovery_derivation(base_package, recovery_package):
    """La variante de recuperación debe derivar de la misma corrida base."""
    base_run = (base_package.get("run") or {}).get("run_id") or ""
    recovery_run = recovery_package.get("run") or {}
    derivation = recovery_run.get("derivation") or recovery_package.get("derivation") or {}
    parent = derivation.get("parent_run_id") or ""
    if base_run and parent and parent != base_run:
        raise ProvenanceError(
            f"el paquete de recuperación deriva de la corrida {parent}, no de {base_run}")
    if base_run and not parent and not recovery_run.get("run_id") == base_run:
        raise ProvenanceError(
            "el paquete de recuperación no registra derivación de la corrida base")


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
    try:
        reference = read_reference(
            args.reference, frame_size=frame_size,
            total_frames=metadata["total_frames"],
            admission_end=metadata["admission_end"])
    except (OSError, ValueError) as error:
        print(f"error en la referencia: {error}", file=sys.stderr)
        return 2
    if not reference and not args.allow_empty_reference:
        print("error: la referencia no tiene ningún vehículo; si el tramo está "
              "vacío de verdad, confírmalo con --allow-empty-reference", file=sys.stderr)
        return 2
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)

    if args.recovery_package and not args.recovery_observations:
        print("error: --recovery-package requiere --recovery-observations", file=sys.stderr)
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
        criteria_status = None
        if args.frozen_criteria:
            criteria_status = _verify_frozen_criteria(args, base_package)
        if args.recovery_package:
            _verify_recovery_derivation(base_package, load_journey_package(args.recovery_package))
        evaluations = {
            "base": _evaluate("base", args.base_package, args.base_observations, reference, args),
        }
        if args.recovery_package:
            evaluations["recuperacion"] = _evaluate(
                "recuperacion", args.recovery_package, args.recovery_observations, reference, args)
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
        "recovery_variant": identical_variant,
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
    elif zero_link_report is not None:
        rejected = [row for row in zero_link_report.get("associations", [])
                    if not row.get("applied") and row.get("decision") != "accepted"]
        payload["recovery_links"] = {
            "note": "sin enlaces aceptados; nada que confrontar contra la referencia",
            "rejected_count": len(rejected),
        }

    (output / "evaluacion.json").write_text(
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
