#!/usr/bin/env python3
"""Barrido de un video: detecta los vehículos de cada cuadro una sola vez y guarda la caché en el vuelo.

No necesita calles marcadas. Si se interrumpe, el mismo comando continúa donde iba.
"""
import argparse
import sqlite3
import sys
import time
import zlib
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2

from carcounter import projects
from carcounter.detection import detect_objects
from carcounter.detection_cache import DetectionCacheWriter, cache_signature
from carcounter.device import detect_device
from carcounter.drawing import format_time
from carcounter.flight_workspace import flight_video, require_flight
from carcounter.geometry import inference_roi
from carcounter.runtime import load_detector, load_sahi, resolve_runtime_config
from carcounter.street_marks import base_config

END_SLACK = 30
# El barrido no cambia modelo ni resolución: manda el perfil del vuelo
MODEL_ARGS = SimpleNamespace(detector="yolo", video=None, model=None, imgsz=None, no_sahi=False)


def _open_at(path, position):
    """Video listo para leer el cuadro siguiente a position; con position > 0 también devuelve ese cuadro."""
    capture = cv2.VideoCapture(path)
    if position < 1:
        return capture, None
    capture.set(cv2.CAP_PROP_POS_FRAMES, position - 1)
    ok, image = capture.read()
    return capture, image if ok else None


def _mark(image):
    return zlib.crc32(image)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, metavar="CLIENT/PROJECT/FLIGHT")
    parser.add_argument("--name", help="nombre de la caché; por defecto, el tramo")
    parser.add_argument("--start-frame", type=int, default=1)
    parser.add_argument("--max-frames", type=int, help="por defecto, hasta el final del video")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda", "mps"), default="auto")
    return parser.parse_args(argv)


def plan(args, root=None):
    """Tramo, configuración y destino, comprobados antes de cargar el modelo."""
    folder, flight = projects.load(require_flight(args.project), root)
    cfg = resolve_runtime_config(base_config(args.project, root), MODEL_ARGS)
    cfg["video_path"] = flight_video(args.project, root=root)
    capture = cv2.VideoCapture(cfg["video_path"])
    total = int(capture.get(cv2.CAP_PROP_FRAME_COUNT)) if capture.isOpened() else 0
    capture.release()
    if total < 1:
        raise ValueError("no se puede abrir el video: revisa que el disco esté conectado")
    if not 1 <= args.start_frame <= total or (args.max_frames is not None and args.max_frames < 1):
        raise ValueError(f"el tramo debe quedar dentro de los {total} cuadros del video")
    rest = total - args.start_frame + 1
    frames = min(rest, args.max_frames or rest)
    name = args.name or ("completo" if frames == total else f"tramo-{args.start_frame}-{args.start_frame + frames - 1}")
    if not projects.valid_name(name):
        raise ValueError(f"nombre de caché inválido: {name!r}")
    if name in flight["cache"]:
        raise ValueError(f"la caché {name} ya existe: usa otro --name")
    return cfg, frames, name, folder / "cache" / f".{name}.en-proceso.sqlite"


def sweep(cfg, frames, start, writer, detect, report=print):
    """Graba desde el primer cuadro pendiente; devuelve cuántos cuadros tiene la caché."""
    done, began, shown = writer.frames, time.time(), time.time()
    first = done
    capture, last = _open_at(cfg["video_path"], start + done - 1)
    try:
        if done and (last is None or _mark(last) != writer.last_mark):
            raise ValueError("el video no se pudo retomar en el mismo cuadro; repite el barrido con otro --name")
        while done < frames:
            ok, image = capture.read()
            if not ok or image is None:
                again, previous = _open_at(cfg["video_path"], start + done - 1)
                ended = previous is not None and not again.read()[0]
                again.release()
                if ended and frames - done <= END_SLACK:
                    writer.notes["missing_at_end"] = frames - done
                    report(f"el video termina {frames - done} cuadros antes de lo que declara")
                    break
                raise ValueError(f"el video se interrumpió en el cuadro {start + done}")
            done += 1
            writer.write(done, detect(image), _mark(image))
            if time.time() - shown > 10:
                shown = time.time()
                speed = (done - first) / (shown - began)
                report(f"{100 * done / frames:.1f}%  cuadro {done} de {frames}  {speed:.1f}/s  "
                       f"faltan {format_time((frames - done) / speed)}")
        return done
    finally:
        capture.release()


def main(argv=None):
    args = parse_args(argv)
    try:
        cfg, frames, name, partial = plan(args)
        device, description = detect_device(args.device)
        model, _, backend = load_detector(MODEL_ARGS, cfg, device)
        sahi_model, sahi_predict, use_sahi = load_sahi(MODEL_ARGS, cfg, backend, device)
        signature = cache_signature(cfg, backend, use_sahi, start_frame=args.start_frame)
        writer = DetectionCacheWriter(partial, signature, resume=partial.is_file(),
                                      notes={"frames": frames, "device": description, "started": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    area = inference_roi(cfg["raw_config"])
    print(f"{name}: {frames} cuadros en {description}; área {area or 'completa'}, resolución {cfg['imgsz']}"
          + (f"; continúa en el cuadro {writer.frames + 1}" if writer.frames else ""), flush=True)

    def detect(image):
        return detect_objects(
            image, model=model, effective_conf=cfg["effective_conf"], imgsz=cfg["imgsz"], use_sahi=use_sahi,
            sahi_model=sahi_model, sahi_predict_fn=sahi_predict, sahi_slice_w=cfg["sahi_slice_w"],
            sahi_slice_h=cfg["sahi_slice_h"], sahi_overlap=cfg["sahi_overlap"],
            sahi_nms_threshold=cfg["sahi_nms"], device=device, inference_roi=area)

    complete = False
    try:
        sweep(cfg, frames, args.start_frame, writer, detect, lambda text: print(text, flush=True))
        complete = True
    except KeyboardInterrupt:
        print("\nPausado: el mismo comando continúa donde iba")
        return 130
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f"error: {error}; el avance se conserva", file=sys.stderr)
        return 1
    finally:
        writer.close(complete=complete)
    print(projects.add_item(args.project, "cache", partial, name=name, move=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
