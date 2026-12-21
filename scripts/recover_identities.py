#!/usr/bin/env python
"""Diagnóstico y recuperación opcional de fragmentos de identidad sobre una caché."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import sys

from carcounter.identity_apply import (
    build_derived_rows, recovery_variants, replay_recovered, updated_journeys,
)
from carcounter.identity_flow import VideoFrameProvider
from carcounter.identity_recovery import MODES, analyze_identities
from carcounter.identity_signals import recovery_settings
from carcounter.journey_provenance import ProvenanceError, sha256_file, validate_audit_inputs
from carcounter.journey_render import journeys_by_number, load_journey_package
from carcounter.journey_replay import (
    frame_size_from_video, infer_frame_offset, read_observation_rows,
    replay_counter, sample_events,
)

OVERRIDE_OPTIONS = (
    ("--before-frames", "before_end_frames", int, "Cuadros antes del fin donde puede iniciar el candidato"),
    ("--after-frames", "after_end_frames", int, "Cuadros después del fin donde puede iniciar el candidato"),
    ("--min-observations", "min_candidate_observations", int, "Observaciones mínimas del candidato"),
    ("--projection-frames", "projection_frames", int, "Observaciones usadas para proyectar"),
    ("--max-distance-px", "max_projection_error_px", float, "Error máximo de proyección en píxeles"),
    ("--max-direction-degrees", "max_direction_degrees", float, "Diferencia máxima de dirección en grados"),
    ("--max-speed-ratio", "max_speed_ratio", float, "Razón máxima de velocidades"),
    ("--max-size-ratio", "max_size_ratio", float, "Razón máxima de tamaño de caja"),
    ("--max-overlap-px", "max_overlap_error_px", float, "Error máximo en cuadros solapados"),
    ("--min-overlap-iou", "min_overlap_iou", float, "IoU mínimo en cuadros solapados"),
    ("--min-speed", "min_speed_px_per_frame", float, "Velocidad mínima para estimar dirección"),
    ("--flow-warning-px", "flow_warning_px", float, "Desacuerdo de flujo que genera aviso"),
    ("--min-texture-points", "min_texture_points", int, "Puntos mínimos de textura para flujo"),
    ("--max-flow-frames", "max_flow_frames", int, "Separación máxima para flujo local"),
    ("--min-gap-frames", "min_gap_frames", int, "Hueco mínimo del mismo ID a analizar"),
    ("--end-margin-frames", "end_margin_frames", int, "Margen para considerar fin del tramo"),
    ("--lane-margin-px", "lane_margin_px", float, "Margen para salida fuera del polígono"),
)
OBSERVATION_FIELDS = [
    "run_id", "frame", "source_frame", "time_seconds", "source_time_seconds",
    "track_id", "journey_number", "kind", "x", "y", "x1", "y1", "x2", "y2",
    "class", "group", "source_track_id", "base_track_id",
]


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observations", required=True, help="CSV de observaciones fijas")
    parser.add_argument("--journey-package", required=True, help="recorridos.json de la corrida")
    parser.add_argument("--config", required=True, help="Perfil de conteo")
    parser.add_argument("--output-dir", required=True, help="Directorio nuevo o vacío")
    parser.add_argument("--video", default=None, help="Video para flujo y apariencia")
    parser.add_argument("--track-log", default=None, help="track_events.csv opcional")
    parser.add_argument("--mode", choices=MODES, default="diagnostic",
                        help="diagnostic no toca el aforo; suggestions propone; recovery aplica")
    parser.add_argument("--fps", type=float, default=None, help="FPS para escalar ventanas temporales")
    parser.add_argument("--scale", type=float, default=1.0, help="Escala para umbrales en píxeles")
    parser.add_argument("--frame-width", type=int, default=None)
    parser.add_argument("--frame-height", type=int, default=None)
    parser.add_argument("--no-video-signals", action="store_true",
                        help="No leer video; solo geometría y cinemática")
    parser.add_argument("--allow-unprovenanced", action="store_true",
                        help="Aceptar insumos sin firma de corrida (formato histórico, trazable)")
    for flag, key, kind, help_text in OVERRIDE_OPTIONS:
        parser.add_argument(flag, dest=key, type=kind, default=None, help=help_text)
    return parser


def _write_observations(path, rows):
    with Path(path).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=OBSERVATION_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            box = row.get("bbox") or (row.get("x1"), row.get("y1"), row.get("x2"), row.get("y2"))
            writer.writerow({
                "run_id": row.get("run_id") or "", "frame": row["frame"],
                "source_frame": row.get("source_frame") or "",
                "time_seconds": row.get("time_seconds") if row.get("time_seconds") is not None else "",
                "source_time_seconds": (row.get("source_time_seconds")
                                        if row.get("source_time_seconds") is not None else ""),
                "track_id": row["track_id"],
                "journey_number": row.get("journey_number") if row.get("journey_number") is not None else "",
                "kind": row.get("kind") or "original",
                "x": row["x"], "y": row["y"],
                "x1": int(round(box[0])), "y1": int(round(box[1])), "x2": int(round(box[2])), "y2": int(round(box[3])),
                "class": row.get("class") or "", "group": row.get("group") or "",
                "source_track_id": row.get("source_track_id") or "",
                "base_track_id": row.get("base_track_id") or "",
            })


def _write_associations(path, associations):
    fields = [
        "journey_number", "ended_track", "candidate_track", "decision", "status", "applied",
        "cause", "reason", "warnings", "projection_error_px", "direction_degrees", "size_ratio",
        "flow_error_px", "appearance_score", "alternatives",
    ]
    with Path(path).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in associations:
            evidence = row.get("evidence") or {}
            flow = evidence.get("flow") or {}
            appearance = evidence.get("appearance") or {}
            writer.writerow({
                "journey_number": row["journey_number"], "ended_track": row["ended_track"],
                "candidate_track": "" if row.get("candidate_track") is None else row["candidate_track"],
                "decision": row["decision"], "status": row["status"],
                "applied": row.get("applied", False), "cause": row["cause"], "reason": row["reason"],
                "warnings": ";".join(row.get("warnings") or []),
                "projection_error_px": evidence.get("projection_error_px", ""),
                "direction_degrees": evidence.get("direction_degrees", ""),
                "size_ratio": evidence.get("size_ratio", ""),
                "flow_error_px": flow.get("error_px", ""),
                "appearance_score": appearance.get("score", ""),
                "alternatives": ";".join(str(item["track_id"]) for item in row.get("alternatives") or []),
            })


def _write_gaps(path, incidents):
    fields = [
        "journey_number", "track_id", "from_frame", "to_frame", "gap_frames", "cause", "warning",
        "projection_error_px", "size_ratio", "flow_status", "flow_error_px", "texture_points",
        "warnings", "reasons",
    ]
    with Path(path).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in incidents:
            flow = row.get("flow") or {}
            writer.writerow({
                "journey_number": row.get("journey_number") or "",
                "track_id": row["track_id"], "from_frame": row["from_frame"],
                "to_frame": row["to_frame"], "gap_frames": row["gap_frames"],
                "cause": row["cause"], "warning": row["warning"],
                "projection_error_px": row["projection_error_px"],
                "size_ratio": row["size_ratio"], "flow_status": flow.get("status", ""),
                "flow_error_px": flow.get("error_px", ""),
                "texture_points": flow.get("texture_points", ""),
                "warnings": ";".join(row.get("warnings") or []),
                "reasons": ";".join(row.get("reasons") or []),
            })


def _markdown(payload):
    variants = payload["variants"]
    lines = [
        "# Diagnóstico de identidad", "",
        f"Modo `{payload['mode']}`, {payload['summary']['journeys_analyzed']} recorridos, "
        f"{payload['summary']['incomplete_journeys']} sin salida. "
        f"Señales de video: {'sí' if payload['video_signals'] else 'no'}.", "",
        "## Variantes sobre la misma caché", "",
        "| Variante | Eventos | Recorridos con salida |", "|---|---:|---:|",
        f"| Sin recuperación | {variants['sin_recuperacion']['events']} | "
        f"{variants['sin_recuperacion']['journeys_with_event']} |",
        f"| Solo sugerencias | {variants['solo_sugerencias']['events']} | "
        f"{variants['solo_sugerencias']['journeys_with_event']} |",
        f"| Recuperación | {variants['recuperacion']['events']} | "
        f"{variants['recuperacion']['journeys_with_event']} |", "",
        f"Ganados: {variants['recuperacion']['gained_journeys']}; "
        f"perdidos: {variants['recuperacion']['lost_journeys']}; "
        f"empates: {variants['recuperacion']['ties']}.", "",
        "## Asociaciones", "",
        "| Recorrido | Termina | Candidato | Decisión | Causa | Motivo | Error px | Flujo px | Avisos |",
        "|---:|---:|---:|---|---|---|---:|---:|---|",
    ]
    for row in payload["associations"]:
        evidence = row.get("evidence") or {}
        flow = evidence.get("flow") or {}
        lines.append(
            f"| {row['journey_number']} | {row['ended_track']} | {row.get('candidate_track') or ''} | "
            f"{row['decision']} | {row['cause']} | {row['reason']} | "
            f"{evidence.get('projection_error_px', '')} | {flow.get('error_px', '')} | "
            f"{', '.join(row.get('warnings') or [])} |")
    warnings = [row for row in payload["gap_incidents"] if row["warning"]]
    lines += ["", "## Avisos de huecos del mismo ID", "",
              f"{len(warnings)} avisos de {len(payload['gap_incidents'])} huecos analizados.", ""]
    for row in warnings[:50]:
        details = "; ".join(row.get("reasons") or []) or "ninguno"
        lines.append(
            f"- ID {row['track_id']} recorrido {row.get('journey_number') or 'sin número'}: "
            f"cuadros {row['from_frame']} a {row['to_frame']} ({row['gap_frames']}), "
            f"causa {row['cause']}, proyección {row['projection_error_px']} px, "
            f"motivos {details}, avisos {', '.join(row['warnings']) or 'ninguno'}.")
    lines += ["", "## Límites", "",
              "Las sugerencias pendientes no suman rutas. La recuperación automática está apagada "
              "por defecto y su aceptación debe validarse con revisión humana."]
    return "\n".join(lines) + "\n"


def main(argv=None):
    args = build_parser().parse_args(argv)
    output = Path(args.output_dir)
    if output.exists() and any(output.iterdir()):
        raise SystemExit(f"{output} no está vacío; usa un directorio nuevo")
    output.mkdir(parents=True, exist_ok=True)
    try:
        rows = read_observation_rows(args.observations)
        package = load_journey_package(args.journey_package)
        config = json.loads(Path(args.config).read_text(encoding="utf-8"))
        journeys = journeys_by_number(package)
        run = package.get("run") or {}
        fps = args.fps or run.get("source_fps") or 30.0
        # --fps escala las ventanas de búsqueda; los tiempos siguen los del video
        exit_time_fps = run.get("source_fps") or fps
        overrides = {key: getattr(args, key) for _flag, key, _kind, _help in OVERRIDE_OPTIONS
                     if getattr(args, key) is not None}
        settings = recovery_settings(fps=fps, scale=args.scale, overrides=overrides)
        video_path = args.video or config.get("video_path")
        if args.frame_width and args.frame_height:
            frame_size = (args.frame_width, args.frame_height)
        else:
            frame_size = frame_size_from_video({"video_path": video_path}, None, None)
        offset = infer_frame_offset(rows)
        validate_audit_inputs(
            package, rows,
            video_path=video_path if video_path and not args.no_video_signals else None,
            observations_path=args.observations, package_path=args.journey_package,
            config=config, allow_unprovenanced=args.allow_unprovenanced)
    except ProvenanceError as error:
        print(f"error de procedencia: {error}", file=sys.stderr)
        return 2
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    mapping = {}
    for row in rows:
        if row.get("kind", "original") == "original" and row.get("journey_number") not in (None, ""):
            mapping.setdefault(int(row["track_id"]), int(row["journey_number"]))
    original_counter = replay_counter(config, rows, frame_size=frame_size, frame_offset=offset)
    original_events = sample_events(original_counter, mapping)
    # La corrida completa decide qué candidatos ya representan a otro vehículo:
    # con salida registrada o con entrada propia confirmada, dentro o fuera de la muestra.
    global_exits = {int(event["track_id"]) for event in original_counter.counting_events}
    global_entries = {
        int(row["track_id"]) for row in original_counter.get_track_data()
        if row.get("origin_confirmed")
    }

    provider = None
    if not args.no_video_signals and video_path:
        try:
            provider = VideoFrameProvider(video_path, start_frame=offset + 1)
        except (OSError, ValueError):
            provider = None
    try:
        report = analyze_identities(
            rows, journeys, config, mode=args.mode, settings=settings,
            frame_provider=provider, track_log=args.track_log,
            final_frame=run.get("processed_frames") or None,
            global_exits=global_exits, global_entries=global_entries, frame_size=frame_size)
    finally:
        if provider is not None:
            provider.close()
    if report["accepted_links"]:
        derived, _identity_map = build_derived_rows(rows, report["associations"])
        _counter, recovered_events = replay_recovered(
            config, derived, report["associations"], frame_size=frame_size, frame_offset=offset)
    else:
        derived, recovered_events = list(rows), original_events
    variants = recovery_variants(
        original_events, recovered_events, report["associations"], report["gap_incidents"])

    payload = {
        "schema_version": 1, "mode": report["mode"], "settings": report["settings"],
        "inputs": {
            "observations": args.observations, "journey_package": args.journey_package,
            "config": args.config, "video": video_path, "track_log": args.track_log,
            "run_id": (package.get("run") or {}).get("run_id") or "",
            "observations_sha256": sha256_file(args.observations),
            "journey_package_sha256": sha256_file(args.journey_package),
        },
        "video_signals": provider is not None, "exit_time_fps": exit_time_fps,
        "summary": report["summary"], "variants": variants,
        "associations": report["associations"], "gap_incidents": report["gap_incidents"],
        "original_event_count": len(original_events),
        "recovered_event_count": len(recovered_events),
        "recovered_events": recovered_events,
    }
    (output / "report.md").write_text(_markdown(payload), encoding="utf-8")
    _write_associations(output / "asociaciones.csv", report["associations"])
    _write_gaps(output / "huecos.csv", report["gap_incidents"])

    if args.mode == "recovery" and report["accepted_links"]:
        _write_observations(output / "observaciones-recuperadas.csv", derived)
        updated = updated_journeys(
            journeys, recovered_events, report["associations"], derived, fps=exit_time_fps)
        derived_package = dict(package)
        derived_package["journeys"] = updated
        derived_package["events"] = recovered_events
        derived_package["totals"] = {
            "journeys": len(updated), "events": len(recovered_events),
            "exit_counted": sum(row.get("status") == "exit_counted" for row in updated),
            "incomplete": sum(row.get("status") == "incomplete" for row in updated),
        }
        derived_package["recovery"] = {
            "mode": report["mode"], "settings": report["settings"],
            "summary": report["summary"], "variants": variants,
            "associations": report["associations"], "original_totals": package.get("totals"),
        }
        applied_links = [
            {
                "journey_number": row["journey_number"], "ended_track": row["ended_track"],
                "candidate_track": row.get("candidate_track"), "applied": bool(row.get("applied")),
            }
            for row in report["associations"] if row.get("applied")
        ]
        derived_package["run"] = dict(run)
        derived_package["run"]["derivation"] = {
            "schema_version": 1,
            "parent_run_id": run.get("run_id") or "",
            "mode": report["mode"],
            "settings": report["settings"],
            "associations": applied_links,
            "source_report": "report.json",
            "tool": "scripts/recover_identities.py",
        }
        (output / "recorridos-recuperados.json").write_text(
            json.dumps(derived_package, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    elif args.mode == "suggestions" and report["accepted_links"]:
        proposed, _identity_map = build_derived_rows(
            rows, report["associations"], kind="proposed", skip_overlap=False)
        _write_observations(output / "propuestas-observaciones.csv", proposed)

    # el reporte acredita lo que produjo: sin estas huellas la variante no puede
    # demostrar que es exactamente lo que escribió la herramienta (quinto review)
    observations_out = output / "observaciones-recuperadas.csv"
    package_out = output / "recorridos-recuperados.json"
    if observations_out.exists() and package_out.exists():
        payload["outputs"] = {
            "observations": str(observations_out),
            "journey_package": str(package_out),
            "observations_sha256": sha256_file(observations_out),
            "journey_package_sha256": sha256_file(package_out),
        }
    (output / "report.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(output / "report.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
