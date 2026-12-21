"""Regeneración de video de recorridos sin repetir inferencia ni tracking."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import cv2

from carcounter.drawing import draw_zones
from carcounter.journey_render import (
    JourneyOverlay, RenderTransform, journey_status_at, journeys_by_number,
    load_journey_package, status_counts,
)
from carcounter.journey_replay import infer_frame_offset, read_observation_rows
from carcounter.output_guard import ensure_distinct_outputs, ensure_outputs_spare_inputs

RENDER_STYLES = ("full", "boxes", "zones", "clean")


def side_panel_width(video_width):
    return min(400, max(280, int(round(video_width * 0.33))))


def prepare_render_rows(rows, journeys):
    """Limita cada trazo al tramo admitido/analizado de la comparativa."""
    prepared = []
    for row in rows:
        number = row.get("journey_number")
        if number in (None, "") or int(number) not in journeys:
            continue
        number = int(number)
        journey = journeys[number]
        frame = int(row["frame"])
        admission = int(journey.get("admission_frame") or 1)
        analysis_end = journey.get("analysis_end_frame")
        analysis_end = int(analysis_end) if analysis_end not in (None, "") else None
        kind = row.get("kind") or "original"
        bounded = kind in ("original", "association_accepted")
        past_end = bounded and analysis_end is not None and frame > analysis_end
        if frame < int(admission) or past_end:
            continue
        copied = dict(row)
        copied["journey_number"] = number
        prepared.append(copied)
    return prepared


def outcome_counts(journeys):
    counts = {"exit_counted": 0, "interruption": 0, "video_end": 0, "other_incomplete": 0}
    for row in journeys.values():
        if row.get("status") == "exit_counted":
            counts["exit_counted"] += 1
        elif row.get("end_reason") == "track_lost":
            counts["interruption"] += 1
        elif row.get("end_reason") == "video_end":
            counts["video_end"] += 1
        else:
            counts["other_incomplete"] += 1
    return counts


def load_render_zones(package, config_path, transform):
    config = None
    if config_path:
        config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    else:
        config = (package.get("run") or {}).get("config_snapshot")
    if not isinstance(config, dict) or not isinstance(config.get("zones"), dict):
        raise ValueError("El estilo con zonas requiere config_snapshot en el paquete o --config")
    return {name: transform.polygon(points) for name, points in config["zones"].items()}


def validate_render_inputs(package, rows):
    run_ids = {row.get("run_id") for row in rows if row.get("run_id")}
    if len(run_ids) > 1:
        raise ValueError(f"Las observaciones mezclan varias corridas: {sorted(run_ids)}")
    package_run_id = (package.get("run") or {}).get("run_id")
    if run_ids and package_run_id and run_ids != {package_run_id}:
        raise ValueError(
            f"Las observaciones ({sorted(run_ids)[0]}) no corresponden al paquete ({package_run_id})"
        )


def _probe_video(path):
    capture = cv2.VideoCapture(str(path))
    try:
        if not capture.isOpened():
            return {"readable": False, "fps": None, "frames": None}
        ok, frame = capture.read()
        return {
            "readable": bool(ok and frame is not None),
            "fps": float(capture.get(cv2.CAP_PROP_FPS) or 0.0),
            "frames": int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0),
        }
    finally:
        capture.release()


def _write_report(path, result):
    if not path:
        return
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


def render_access_journey_video(*, video_path, observations_path, journey_package_path,
                                output_path, output_json=None, config_path=None,
                                start_frame=None, max_frames=None, frame_step=1,
                                scale=1.0, crop=None, style="full", show_panel=True,
                                trail_length=45, progress_callback=None, side_panel=False):
    """Renderiza observaciones sobre el video original y devuelve un manifiesto."""
    if style not in RENDER_STYLES:
        raise ValueError(f"Estilo de render desconocido: {style}")
    if frame_step < 1:
        raise ValueError("--frame-step debe ser positivo")
    if max_frames is not None and max_frames < 1:
        raise ValueError("--max-frames debe ser positivo")

    ensure_distinct_outputs([output_path, output_json])
    ensure_outputs_spare_inputs(
        [output_path, output_json],
        [video_path, observations_path, journey_package_path, config_path])
    rows = read_observation_rows(observations_path)
    package = load_journey_package(journey_package_path)
    validate_render_inputs(package, rows)
    journeys = journeys_by_number(package)
    rows = prepare_render_rows(rows, journeys)
    if not rows:
        raise ValueError("Las observaciones no contienen posiciones de los recorridos del paquete")
    frame_offset = infer_frame_offset(rows)
    run = package.get("run") or {}
    processing_start = int(run.get("start_frame") or frame_offset + 1)
    render_start = int(start_frame or processing_start)
    if render_start < processing_start:
        raise ValueError(
            f"El render no puede iniciar en {render_start}: la corrida procesada inicia en {processing_start}"
        )
    if run.get("processed_frames"):
        default_end = processing_start + int(run["processed_frames"]) - 1
    else:
        default_end = max(row["source_frame"] or row["frame"] + frame_offset for row in rows)
    requested_end = render_start + max_frames - 1 if max_frames else default_end
    if requested_end < render_start:
        raise ValueError("El tramo del render quedó vacío")

    transform = RenderTransform(crop=crop, scale=scale)
    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        raise ValueError(f"No se pudo abrir el video original: {video_path}")
    source_width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
    source_height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
    source_fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
    if source_fps <= 0:
        capture.release()
        raise ValueError(f"FPS inválido en el video original: {video_path}")
    if crop is not None:
        x1, y1, x2, y2 = transform.crop
        if x1 >= source_width or y1 >= source_height:
            capture.release()
            raise ValueError("El recorte del render queda fuera del video")
    video_width, output_height = transform.output_size(source_width, source_height)
    panel_width = side_panel_width(video_width) if side_panel and show_panel else 0
    output_width = video_width + panel_width
    output_fps = source_fps / frame_step

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(str(output), cv2.VideoWriter_fourcc(*"mp4v"),
                             output_fps, (output_width, output_height))
    if not writer.isOpened():
        capture.release()
        writer.release()
        raise RuntimeError(
            "No se pudo crear el video de recorridos: "
            f"salida={output} codec=mp4v tamaño={output_width}x{output_height} fps={output_fps:.3f}"
        )

    zones_np = None
    if style in ("full", "zones"):
        zones_np = load_render_zones(package, config_path, transform)
    access = (package.get("selection") or {}).get("access") or "todos"
    overlay = JourneyOverlay(
        access=access, fps=source_fps, start_frame=processing_start,
        trail_length=trail_length, transform=transform,
        show_boxes=style in ("full", "boxes"), show_panel=show_panel,
        journeys=journeys,
    )
    by_frame = defaultdict(list)
    for row in rows:
        by_frame[int(row["frame"])].append(row)

    capture.set(cv2.CAP_PROP_POS_FRAMES, render_start - 1)
    positioned = int(capture.get(cv2.CAP_PROP_POS_FRAMES))
    if positioned != render_start - 1:
        writer.release()
        capture.release()
        raise ValueError(
            f"No se pudo ubicar el frame original {render_start}; el video quedó en {positioned + 1}"
        )
    frames_read = 0
    frames_written = 0
    cancel_reason = None
    early_end = False
    last_statuses = {}
    try:
        for source_frame in range(render_start, requested_end + 1):
            ok, frame = capture.read()
            if not ok or frame is None:
                early_end = True
                break
            frames_read += 1
            relative = source_frame - frame_offset
            frame_rows = by_frame.get(relative, [])
            active_numbers = {int(row["journey_number"]) for row in frame_rows}
            last_statuses = {
                number: journey_status_at(row, relative, active=number in active_numbers)
                for number, row in sorted(journeys.items())
            }
            overlay.update(relative, frame_rows, last_statuses, source_frame=source_frame)
            if (source_frame - render_start) % frame_step != 0:
                continue
            canvas = transform.apply(frame)
            if zones_np:
                draw_zones(canvas, zones_np)
            if panel_width:
                overlay.draw_annotations(canvas)
                canvas = cv2.copyMakeBorder(
                    canvas, 0, 0, 0, panel_width, cv2.BORDER_CONSTANT, value=(18, 18, 18))
                overlay.draw_panel(canvas, x0=video_width, width=panel_width)
            else:
                overlay.draw(canvas)
            writer.write(canvas)
            frames_written += 1
            if progress_callback and progress_callback(frames_written, source_frame) is False:
                cancel_reason = "progress_callback"
                break
    except KeyboardInterrupt:
        cancel_reason = "keyboard_interrupt"
    finally:
        writer.release()
        capture.release()

    if cancel_reason:
        status = "cancelled"
    elif early_end and render_start + frames_read - 1 < requested_end:
        status = "incomplete"
    else:
        status = "completed"
    last_source = render_start + frames_read - 1 if frames_read else None
    result = {
        "schema_version": 1,
        "status": status,
        "video": str(video_path),
        "output": str(output),
        "run_id": run.get("run_id"),
        "render_start_frame": render_start,
        "requested_end_frame": requested_end,
        "last_source_frame": last_source,
        "frame_offset": frame_offset,
        "frame_equivalence": "relative_frame = source_frame - frame_offset",
        "source_fps": source_fps,
        "frame_step": frame_step,
        "output_fps": output_fps,
        "frames_read": frames_read,
        "frames_written": frames_written,
        "style": style,
        "scale": scale,
        "crop": list(crop) if crop else None,
        "video_width": video_width,
        "output_width": output_width,
        "output_height": output_height,
        "side_panel_width": panel_width,
        "journeys": len(journeys),
        "package_outcomes": outcome_counts(journeys),
        "panel_status_counts": status_counts(last_statuses),
        "cancel_reason": cancel_reason,
    }
    if early_end:
        result["error"] = "El video original terminó antes del tramo solicitado"

    probe = _probe_video(output) if output.is_file() and output.stat().st_size > 0 else {
        "readable": False, "fps": None, "frames": None,
    }
    result["output_probe"] = probe
    result["output_frame_count_matches"] = probe["frames"] in (0, frames_written)
    if frames_written < 1 or not probe["readable"]:
        result["status"] = "write_error"
        result["error"] = (
            "El archivo de salida no es reproducible; "
            f"frames_written={frames_written} codec=mp4v tamaño={output_width}x{output_height}"
        )
        _write_report(output_json, result)
        raise RuntimeError(f"No se pudo verificar el video renderizado: {output}; {result['error']}")
    _write_report(output_json, result)
    return result
