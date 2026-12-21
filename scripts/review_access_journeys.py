#!/usr/bin/env python
"""Auditoría por recorrido con filtros, video, reconciliación y decisiones humanas."""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

from carcounter.journey_audit import (
    build_cases, filter_cases, load_candidate_package, load_identity_report, run_version,
)
from carcounter.journey_audit_compare import (
    candidate_differences, reconcile_panel, reconcile_reference,
)
from carcounter.journey_audit_report import REPORT_FILES, write_outputs
from carcounter.journey_audit_video import export_all_cases
from carcounter.journey_provenance import validate_audit_inputs
from carcounter.journey_render import journeys_by_number, load_journey_package
from carcounter.journey_replay import read_observation_rows
from carcounter.output_guard import ensure_outputs_spare_inputs, existing_files
from carcounter.journey_review_store import (
    ALLOWED_DECISIONS, apply_decisions, current_decisions, load_store, record_decision,
    undo_decision,
)


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--journey-package", required=True, help="recorridos.json de la corrida")
    parser.add_argument("--observations", required=True, help="observaciones.csv de la corrida")
    parser.add_argument("--config", required=True, help="Perfil de conteo")
    parser.add_argument("--output-dir", required=True, help="Directorio de salida; puede reabrirse")
    parser.add_argument("--video", default=None, help="Video para recortes y clips")
    parser.add_argument("--identity-report", default=None, help="report.json de TODO-044")
    parser.add_argument("--candidate-package", default=None, help="recorridos-recuperados.json")
    parser.add_argument("--reference-dir", default=None,
                        help="Directorio con comparativa-42.csv, cortes.csv y huecos-42.csv")
    parser.add_argument("--results-json", default=None, help="results.json de main.py")
    parser.add_argument("--decisions", default=None, help="Archivo separado de decisiones humanas")
    parser.add_argument("--allow-unprovenanced", action="store_true",
                        help="Acepta insumos sin firma de corrida; queda rotulado en el reporte")
    parser.add_argument("--no-media", action="store_true", help="No exportar recortes ni clips")
    parser.add_argument("--export-clips", action="store_true", help="Exportar clips limpio/marcado")
    parser.add_argument("--clip-window", type=int, default=30)
    parser.add_argument("--window-frames", type=int, default=15)
    parser.add_argument("--gap-threshold", type=int, default=10)
    parser.add_argument("--jump-threshold", type=float, default=15.0)
    parser.add_argument("--crop-px", type=int, default=120)
    parser.add_argument("--access", default=None)
    parser.add_argument("--lane", default=None)
    parser.add_argument("--destination", default=None)
    parser.add_argument("--cause", default=None)
    parser.add_argument("--journey-number", action="append", type=int, default=None)
    parser.add_argument("--track-id", action="append", type=int, default=None)
    parser.add_argument("--record-journey", type=int, default=None)
    parser.add_argument("--record-decision", choices=sorted(ALLOWED_DECISIONS), default="confirmed")
    parser.add_argument("--candidate-track", type=int, default=None)
    parser.add_argument("--propose-new-candidate", action="store_true",
                        help="Registra el candidato como propuesta humana nueva, fuera de los "
                             "candidatos del incidente; el motivo debe declarar la evidencia")
    parser.add_argument("--reviewer", default=None)
    parser.add_argument("--motive", default=None)
    parser.add_argument("--reviewed", action="store_true",
                        help="Marca reviewed=true solo cuando el revisor humano lo confirma")
    parser.add_argument("--undo-decision", default=None, help="ID de decisión humana a deshacer")
    parser.add_argument("--decisions-only", action="store_true",
                        help="Registra o deshace la decisión y termina sin regenerar el reporte")
    return parser


def _run_id(package_path, version):
    if version.get("run_id"):
        return version
    copied = dict(version)
    digest = hashlib.sha256(Path(package_path).read_bytes()).hexdigest()[:12]
    copied["run_id"] = f"package-{digest}"
    return copied


def incident_candidates(association):
    """Candidatos de continuación relacionados con el caso.

    El track terminado no es candidato de sí mismo: las correcciones de
    identidad apuntan a las continuaciones analizadas, el elegido y las
    alternativas que el reporte examinó para el incidente.
    """
    if not association:
        return set()
    related = set()
    if association.get("candidate_track") not in (None, ""):
        related.add(int(association["candidate_track"]))
    for alternative in association.get("alternatives") or []:
        if alternative.get("track_id") not in (None, ""):
            related.add(int(alternative["track_id"]))
    return related


def _validate_decision_target(package, rows, journey_number, candidate_track,
                              identity=None, propose_new=False):
    numbers = {int(row["journey_number"]) for row in package.get("journeys", [])}
    if int(journey_number) not in numbers:
        raise ValueError(
            f"el recorrido {journey_number} no existe en la variante auditada "
            f"(hay {len(numbers)} recorridos)")
    if candidate_track in (None, ""):
        return None
    known_tracks = {int(row["track_id"]) for row in rows}
    if int(candidate_track) not in known_tracks:
        raise ValueError(
            f"el candidato {candidate_track} no aparece en las observaciones de la corrida")
    association = (identity or {}).get("associations", {}).get(int(journey_number))
    if int(candidate_track) in incident_candidates(association):
        return "incidente"
    if not propose_new:
        raise ValueError(
            f"el candidato {candidate_track} no figura entre los candidatos del incidente "
            f"del recorrido {journey_number}; existir en las observaciones no lo relaciona "
            "con el caso. Para una propuesta humana nueva usa --propose-new-candidate "
            "y declara la evidencia en el motivo")
    return "propuesta_humana"


def _embedded_identity(package):
    """Asociaciones incrustadas en un paquete derivado, para auditarlo sin reporte aparte."""
    recovery = (package or {}).get("recovery") or {}
    rows = recovery.get("associations") or []
    if not rows:
        derivation = ((package or {}).get("run") or {}).get("derivation") or {}
        rows = derivation.get("associations") or []
    associations = {int(row["journey_number"]): row for row in rows
                    if row.get("journey_number") not in (None, "")}
    return associations


def _guard_evidence(args, output):
    """Antes de escribir: ni el reporte ni las decisiones pisan un insumo."""
    decisions = Path(args.decisions) if args.decisions else output / "decisiones.json"
    stores = [decisions, decisions.with_name(decisions.name + ".tmp")]
    products = [output / name for name in REPORT_FILES]
    products += existing_files(output / "casos")
    inputs = [args.journey_package, args.observations, args.config, args.identity_report,
              args.candidate_package, args.reference_dir, args.results_json, args.video]
    config = Path(args.config)
    if not args.video and config.is_file():
        inputs.append(json.loads(config.read_text(encoding="utf-8")).get("video_path"))
    ensure_outputs_spare_inputs(products + stores, inputs)
    ensure_outputs_spare_inputs(products, stores)


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.record_journey is not None and args.undo_decision:
        print("error: no combines --record-journey y --undo-decision", file=sys.stderr)
        return 2
    if args.window_frames < 1 or args.clip_window < 1 or args.crop_px < 1:
        print("error: ventanas y recorte deben ser positivos", file=sys.stderr)
        return 2
    output = Path(args.output_dir)
    try:
        _guard_evidence(args, output)
        output.mkdir(parents=True, exist_ok=True)
        package = load_journey_package(args.journey_package)
        rows = read_observation_rows(args.observations)
        config = json.loads(Path(args.config).read_text(encoding="utf-8"))
        identity = load_identity_report(args.identity_report)
        candidate_package = load_candidate_package(args.candidate_package)
        if not identity.get("associations"):
            embedded = _embedded_identity(candidate_package) or _embedded_identity(package)
            if embedded:
                identity = dict(identity or {})
                identity.update({"associations": embedded, "gaps": {}, "largest_gaps": {}})
                identity.setdefault("raw", {})
        candidate_map = journeys_by_number(candidate_package) if candidate_package else {}
        version = _run_id(args.journey_package, run_version(package, args.config, config))
        video_path = args.video or config.get("video_path")
        provenance = validate_audit_inputs(
            package, rows, video_path=video_path, identity_report=identity,
            candidate_package=candidate_package, observations_path=args.observations,
            package_path=args.journey_package, config=config,
            allow_unprovenanced=args.allow_unprovenanced)
        decisions_path = Path(args.decisions) if args.decisions else output / "decisiones.json"
        if args.undo_decision:
            undo_decision(decisions_path, args.undo_decision, reviewer=args.reviewer or "",
                          run_id=version["run_id"], run_version=version)
        elif args.record_journey is not None:
            relation = _validate_decision_target(
                package, rows, args.record_journey, args.candidate_track,
                identity=identity, propose_new=bool(args.propose_new_candidate))
            record_decision(
                decisions_path, run_id=version["run_id"], run_version=version,
                journey_number=args.record_journey, reviewer=args.reviewer, motive=args.motive,
                decision=args.record_decision, reviewed=bool(args.reviewed),
                candidate_track=args.candidate_track,
                candidate_relation=relation)
        store = load_store(decisions_path, run_id=version["run_id"], run_version=version)
        if args.decisions_only:
            print(json.dumps({
                "decisions_path": str(decisions_path),
                "active": list(current_decisions(store).values()),
                "history_count": len(store.get("history", [])),
            }, ensure_ascii=False, indent=2))
            return 0
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    cases = build_cases(
        package, rows, config, identity_report=identity, candidate_package=candidate_map,
        window_frames=args.window_frames, gap_threshold=args.gap_threshold,
        jump_threshold=args.jump_threshold)
    cases = apply_decisions(cases, store)
    filtered = filter_cases(
        cases, access=args.access, lane=args.lane, destination=args.destination,
        numbers=args.journey_number, track_ids=args.track_id, cause=args.cause)
    run = package.get("run") or {}
    final_frame = int(run.get("processed_frames") or max(row["frame"] for row in rows))
    media = {"available": False, "reason": "no_solicitado"}
    if not args.no_media and video_path:
        try:
            media = export_all_cases(
                filtered, video_path, rows, output, start_frame=int(run.get("start_frame") or 1),
                final_frame=final_frame, crop_px=args.crop_px, clips=args.export_clips,
                clip_window=args.clip_window, fps=float(run.get("source_fps") or 30.0))
        except (OSError, ValueError) as error:
            media = {"available": False, "reason": str(error), "degraded": True}
    media_degraded = list(media.get("degraded_cases") or [])
    if media.get("degraded") and not media_degraded:
        media_degraded = ["*"]
    for case in filtered:
        case["media"] = (media.get("cases") or {}).get(
            str(case["journey_number"]), {"available": False, "reason": media.get("reason", "")})
    if media_degraded:
        print(f"AVISO: evidencia incompleta en {len(media_degraded)} caso(s): "
              f"{', '.join(media_degraded[:6])}; el reporte lo declara en summary.media_degraded_cases")

    reference = reconcile_reference(cases, args.reference_dir, rows=rows)
    candidate_diff = candidate_differences(package, candidate_package) if candidate_package else {"available": False}
    panel = reconcile_panel(package, args.results_json)
    reviewed_true = sum(bool(case.get("reviewed")) for case in filtered)
    summary = {
        "cases_total": len(cases), "cases_filtered": len(filtered),
        "media_degraded_cases": media_degraded,
        "media_write_errors": media.get("write_errors") or {},
        "risk": {
            "alto": sum(case["risk_score"] >= 80 for case in filtered),
            "medio": sum(0 < case["risk_score"] < 80 for case in filtered),
            "sin_alertas": sum(case["risk_score"] == 0 for case in filtered),
        },
        "identity_decisions": dict(Counter(case["identity_decision"] or "sin_asociacion" for case in filtered)),
        "reviewed_true": reviewed_true,
        "pending_review": len(filtered) - reviewed_true,
    }
    payload = {
        "schema_version": 1,
        "inputs": {
            "journey_package": args.journey_package, "observations": args.observations,
            "config": args.config, "video": video_path, "identity_report": args.identity_report,
            "candidate_package": args.candidate_package, "reference_dir": args.reference_dir,
            "results_json": args.results_json, "decisions": str(decisions_path),
        },
        "run_version": version,
        "provenance": provenance,
        "filters": {
            "access": args.access, "lane": args.lane, "destination": args.destination,
            "journey_number": args.journey_number, "track_id": args.track_id, "cause": args.cause,
        },
        "summary": summary, "panel": panel, "reference": reference,
        "candidate_differences": candidate_diff,
        "decisions": {
            "path": str(decisions_path),
            "active": list(current_decisions(store).values()),
            "history_count": len(store.get("history", [])),
        },
        "blind_reference_untouched": True,
        "cases": filtered,
    }
    report_path = write_outputs(output, payload, filtered)
    print(report_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
