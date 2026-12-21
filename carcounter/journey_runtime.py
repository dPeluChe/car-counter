"""Integración CLI del seguimiento de recorridos por acceso."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import platform
from uuid import uuid4

from carcounter.constants import CLASS_GROUPS
from carcounter.journeys import AccessJourneyMonitor
from carcounter.logging_config import get_logger
from carcounter.output_guard import ensure_distinct_outputs, ensure_outputs_spare_inputs

log = get_logger("journey_runtime")


def add_journey_arguments(parser):
    group = parser.add_argument_group("seguimiento por acceso")
    group.add_argument("--journey-access", default=None,
                       help="Acceso de entrada a numerar; sin esta opción se admiten todas las entradas")
    group.add_argument("--journey-entry-zone", action="append", default=None,
                       help="Limitar la admisión a una zona entry; repetible. Define el sentido/carril medido")
    group.add_argument("--journey-group", choices=sorted(CLASS_GROUPS), default=None,
                       help="Grupo EPS admitido en la muestra")
    group.add_argument("--journey-admission-frames", type=int, default=None,
                       help="Último cuadro relativo en que se admiten entradas")
    group.add_argument("--journey-followup-frames", type=int, default=None,
                       help="Cuadros posteriores exigidos para seguir salidas; sin --max-frames se suman a la admisión")
    group.add_argument("--output-journey-observations-csv", default=None,
                       help="Observaciones por cuadro de todos los IDs, en coordenadas originales")
    group.add_argument("--output-journeys-csv", default=None,
                       help="Resumen por recorrido: huecos, destino y motivo de término")
    group.add_argument("--output-journey-events-json", default=None,
                       help="Paquete JSON con selección, eventos y recorridos de la muestra")
    group.add_argument("--journey-render", action="store_true",
                       help="Dibujar puntos numerados, estelas y panel de recorridos durante la corrida")
    group.add_argument("--journey-render-style", choices=["full", "boxes", "zones", "clean"], default="full",
                       help="Capas base del render: completo, solo cajas, solo zonas o imagen limpia")
    group.add_argument("--journey-trail-length", type=int, default=45,
                       help="Observaciones recientes dibujadas por recorrido")
    group.add_argument("--overwrite-outputs", action="store_true",
                       help="Permitir sobrescribir salidas de evidencia existentes; "
                            "sin esta bandera se rechazan para proteger corridas congeladas")


def _outputs_over_inputs(args, cfg, evidence):
    """--overwrite-outputs permite pisar resultados anteriores, nunca un insumo ni otra salida."""
    outputs = [*evidence.values(), getattr(args, "record_detections", None),
               None if getattr(args, "no_save", False) else getattr(args, "output", None)]
    inputs = [getattr(args, "config", None), cfg.get("video_path"), cfg.get("model_path"),
              cfg["raw_config"].get("video_path"), getattr(args, "replay_detections", None)]
    try:
        ensure_distinct_outputs(outputs)
        ensure_outputs_spare_inputs(
            outputs, [path for path in inputs if isinstance(path, (str, Path))])
    except ValueError as error:
        return [str(error)]
    return []


def validate_journey_args(args, cfg):
    errors = []
    for name in ("journey_admission_frames", "journey_followup_frames"):
        value = getattr(args, name)
        if value is not None and value < 1:
            errors.append(f"--{name.replace('_', '-')} debe ser positivo")
    outputs = (args.output_journeys_csv or args.output_journey_events_json)
    if outputs and not cfg["raw_config"].get("zone_roles"):
        errors.append("Los reportes de recorridos requieren zone_roles en el perfil")
    evidence = {
        "--output-journey-observations-csv": args.output_journey_observations_csv,
        "--output-journeys-csv": args.output_journeys_csv,
        "--output-journey-events-json": args.output_journey_events_json,
        "--output-json": getattr(args, "output_json", None)
        if not getattr(args, "no_output_json", False) else None,
        "--output-csv": getattr(args, "output_csv", None),
        "--output-tracks-csv": getattr(args, "output_tracks_csv", None),
        "--output-od-csv": getattr(args, "output_od_csv", None),
        "--output-od-group-csv": getattr(args, "output_od_group_csv", None),
        "--output-track-events-csv": getattr(args, "output_track_events_csv", None),
    }
    errors += _outputs_over_inputs(args, cfg, evidence)
    if not getattr(args, "overwrite_outputs", False):
        for flag, target in evidence.items():
            if target and Path(target).exists():
                errors.append(
                    f"{flag}: {target} ya existe; usa una carpeta nueva o "
                    "--overwrite-outputs explícito (las salidas de evidencia no se pisan)")
    if args.journey_access and not cfg["raw_config"].get("zone_roles"):
        errors.append("--journey-access requiere zone_roles en el perfil")
    if args.journey_render and not cfg["raw_config"].get("zone_roles"):
        errors.append("--journey-render requiere zone_roles en el perfil")
    if args.journey_trail_length < 2:
        errors.append("--journey-trail-length debe ser al menos 2")
    return errors


def prepare_journey_frame_plan(args):
    """Aplica o exige los cuadros de seguimiento posterior a la admisión."""
    admission = args.journey_admission_frames
    followup = args.journey_followup_frames
    if followup is not None and admission is None:
        raise SystemExit("--journey-followup-frames requiere --journey-admission-frames")
    if admission is None or followup is None:
        return
    required = admission + followup
    if args.max_frames is None:
        args.max_frames = required
    elif args.max_frames < required:
        raise SystemExit(
            "--max-frames debe cubrir admisión + seguimiento "
            f"({admission} + {followup} = {required})"
        )


def new_journey_run_id(seed=None):
    """ID de corrida; con seed es determinista para repetir byte por byte."""
    if seed is not None:
        canonical = json.dumps(seed, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
        return f"run-{hashlib.sha256(canonical.encode('utf-8')).hexdigest()[:12]}"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"run-{stamp}-{uuid4().hex[:8]}"


def runtime_versions():
    versions = {"python_version": platform.python_version()}
    for package, key in (("opencv-python", "opencv_version"), ("numpy", "numpy_version"),
                         ("scipy", "scipy_version"), ("ultralytics", "ultralytics_version")):
        try:
            versions[key] = version(package)
        except PackageNotFoundError:
            pass
    return versions


def journey_run_seed(args, cfg, *, sahi_enabled=None):
    """Entradas que definen una corrida reproducible de recorridos.

    ``sahi_enabled`` es el valor efectivo tras combinar el perfil y los
    argumentos; sin él la semilla solo puede registrar el flag crudo y dos
    corridas distintas parecerían iguales."""
    from carcounter.detection_cache import file_digest
    metadata = cfg["run_metadata"]
    signature = metadata.get("cache_signature") or {}
    model_sha256 = signature.get("model_sha256")
    model_path = Path(cfg["model_path"]) if cfg.get("model_path") else None
    if model_sha256 is None and model_path is not None and model_path.is_file():
        model_sha256 = file_digest(model_path)
    return {
        "config_snapshot": cfg["raw_config"],
        "video_sha256": metadata.get("video_sha256"),
        "model_sha256": model_sha256 or cfg.get("model_path"),
        "detector": metadata.get("detector"), "rfdetr_variant": args.rfdetr_variant,
        "device": metadata.get("device"), "no_sahi": args.no_sahi,
        "sahi_enabled": (not args.no_sahi) if sahi_enabled is None else bool(sahi_enabled),
        "tracker": metadata.get("tracker"), "tracker_parameters": metadata.get("tracker_parameters"),
        "effective_conf": metadata.get("effective_conf"), "imgsz": metadata.get("imgsz"),
        "detection_source": metadata.get("detection_source"), "software": runtime_versions(),
        "source_fps": metadata.get("source_fps"), "start_frame": args.start_frame,
        "max_frames": args.max_frames,
        "journey": {
            "access": args.journey_access, "entry_zones": args.journey_entry_zone,
            "group": args.journey_group, "admission_frames": args.journey_admission_frames,
            "followup_frames": args.journey_followup_frames,
        },
    }


def journey_requested(args):
    return any((
        args.journey_access, args.journey_entry_zone, args.journey_group,
        args.journey_admission_frames, args.output_journey_observations_csv,
        args.output_journeys_csv, args.output_journey_events_json, args.journey_render,
    ))


def build_journey_monitor(args, cfg, *, start_frame, fps, run_id=None):
    if not journey_requested(args):
        return None
    try:
        return AccessJourneyMonitor(
            zone_roles=cfg["raw_config"].get("zone_roles", {}),
            access=args.journey_access,
            entry_zones=args.journey_entry_zone,
            group=args.journey_group,
            admission_end_frame=args.journey_admission_frames,
            followup_frames=args.journey_followup_frames,
            start_frame=start_frame,
            fps=fps,
            run_id=run_id or new_journey_run_id(),
            observation_path=args.output_journey_observations_csv,
        )
    except ValueError as error:
        raise SystemExit(f"Seguimiento por acceso inválido: {error}") from error


def build_journey_overlay(args, *, fps, start_frame):
    if not args.journey_render:
        return None
    from carcounter.journey_render import JourneyOverlay
    return JourneyOverlay(
        access=args.journey_access or "todos", fps=fps, start_frame=start_frame,
        trail_length=args.journey_trail_length,
        show_boxes=args.journey_render_style == "boxes",
        provisional=True,
    )


def update_journey_overlay(frame, overlay, monitor, counter, frame_number, tracked_boxes):
    if overlay is None or monitor is None:
        return
    try:
        from carcounter.journey_render import runtime_observations, runtime_statuses
        observations = runtime_observations(tracked_boxes, monitor)
        active = {row["journey_number"] for row in observations}
        statuses = runtime_statuses(monitor, counter.counting_events, frame_number, active)
        overlay.update(frame_number, observations, statuses,
                       source_frame=frame_number + monitor.frame_offset)
        overlay.draw(frame)
    except Exception as error:
        overlay.degraded = getattr(overlay, "degraded", 0) + 1
        overlay.degraded_error = str(error)
        if not getattr(overlay, "runtime_error_reported", False):
            log.warning("Error en render de recorridos frame %d: %s", frame_number, error)
            overlay.runtime_error_reported = True


def register_runtime_versions(run_metadata):
    run_metadata.update(runtime_versions())


def finish_journey_outputs(args, monitor, *, final_frame, counting_events, run_metadata):
    if monitor is None:
        return None
    result = monitor.finish(final_frame, counting_events)
    register_runtime_versions(run_metadata)
    run_metadata["journey_sample"] = {
        **result["selection"],
        "totals": result["totals"],
    }
    if args.output_journeys_csv:
        monitor.write_summary_csv(args.output_journeys_csv)
    if args.output_journey_events_json:
        monitor.write_package_json(args.output_journey_events_json, run_metadata)
    return result
