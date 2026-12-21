#!/usr/bin/env python3
"""Anotación humana ciega del minuto reservado, cuadro a cuadro.

Sobre el clip limpio, sin predicciones del sistema: navegar, seleccionar el
vehículo con un clic y marcar entrada, dos puntos de control, salida y fin.
Cada marca autoguarda el CSV en formato de referencia. Dos pasadas usan
archivos distintos (`referencia-pasada-1.csv`, `referencia-pasada-2.csv`)
y ninguna ve la otra ni resultados automáticos.
"""

import argparse
import json
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2

from carcounter.annotation_session import AnnotationSession
from carcounter.annotation_seal import close as close_pass
from carcounter.evaluation_clip import expected_clip_sha, record_annotation_clip
from carcounter.frame_source import FrameSource

DESTINATIONS = {"1": "Norte", "2": "Derecha superior", "3": "Derecha inferior"}
FIXED_KEYS = "1/2/3 salida"
# cv2.putText solo rinde ASCII: la ayuda en pantalla va sin acentos
HELP = ("a/d -1/+1 cuadro  A/D -10/+10  clic posicion  e entrada  c control  "
        f"{FIXED_KEYS}  0 sin salida  b fin")
HELP2 = ("n nuevo  [/] cambiar  u quita control  x borra x2  g grupo  v clase  "
         "k carril  m limitrofe  i indeterminado  t notas  q salir")


def _destinations(session):
    return getattr(session, "destinations", None) or DESTINATIONS


def exit_legend(session):
    """Teclas y salidas en ASCII, o vacío con las tres de siempre."""
    keys = _destinations(session)
    if keys == DESTINATIONS:
        return ""
    text = "  ".join(f"{key} {name}" for key, name in keys.items())
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def handle_key(session, key):
    """Una tecla, una acción de sesión. Devuelve False solo para salir."""
    if key in (ord("q"), 27):
        pending = session.pending_closure()
        if not pending:
            return False
        if getattr(session, "_quit_armed", False):
            return False
        session._quit_armed = True
        detail = "; ".join(
            f"{item['key']} ({', '.join(item['reasons'][:2])})" for item in pending[:3])
        rest = f" y {len(pending) - 3} mas" if len(pending) > 3 else ""
        session.message = (f"pendientes al cerrar: {detail}{rest} — "
                           "q otra vez para salir igual")
        return True
    session._quit_armed = False
    try:
        if key == ord("a"):
            session.jump(-1)
        elif key == ord("d"):
            session.jump(1)
        elif key == ord("A"):
            session.jump(-10)
        elif key == ord("D"):
            session.jump(10)
        elif key == ord("e"):
            session.mark_entry()
        elif key == ord("c"):
            session.add_control_point()
        elif chr(key) in _destinations(session):
            session.mark_exit(_destinations(session)[chr(key)])
        elif key == ord("0"):
            session.mark_no_exit()
        elif key == ord("b"):
            session.mark_end()
        elif key == ord("n"):
            session.new_vehicle()
        elif key == ord("["):
            session.select_next(-1)
        elif key == ord("]"):
            session.select_next(1)
        elif key == ord("u"):
            session.remove_last_control_point()
        elif key == ord("x"):
            session.request_delete()
        elif key == ord("g"):
            session.cycle_group()
        elif key == ord("k"):
            session.cycle_lane()
        elif key == ord("v"):
            session.cycle_visible_class()
        elif key == ord("m"):
            session.toggle_borderline()
        elif key == ord("i"):
            session.toggle_indeterminate()
    except ValueError as error:
        session.message = str(error)
    return True


def _vehicle_line(session):
    vehicle = session.current_vehicle()
    if vehicle is None:
        return "sin vehiculo — pulsa n para crear uno"
    parts = [vehicle["key"], vehicle["group"], vehicle["visible_class"]]
    parts.append(f"ent {vehicle['entry_frame']}" if vehicle["entry_frame"] is not None else "ent -")
    parts.append(f"ctrl {len(vehicle['control_points'])}")
    if vehicle["exit_frame"] is not None:
        parts.append(f"sal {vehicle['exit_frame']} {vehicle['destination']}")
    elif vehicle["end_frame"] is not None:
        parts.append(f"sin salida, fin {vehicle['end_frame']}")
    else:
        parts.append("sal -")
    flags = []
    if vehicle["borderline"]:
        flags.append("limitrofe")
    if vehicle["indeterminate"]:
        flags.append("indeterminado")
    if flags:
        parts.append("/".join(flags))
    warnings = session.warnings_for(vehicle)
    if warnings:
        parts.append(f"!! {warnings[0]}")
    index = f"[{session.selected + 1}/{len(session.vehicles)}]" if session.selected is not None else ""
    return f"{index} " + "  ".join(parts)


def draw_overlay(display, session, scale):
    """Capa informativa sobre el cuadro: estado, marcas y ayuda.

    Dibuja solo la propia anotación humana de esta pasada. Nunca predicciones
    del sistema: la pasada es ciega por diseño.
    """
    height, width = display.shape[:2]
    bar = display.copy()
    legend = exit_legend(session)
    cv2.rectangle(bar, (0, 0), (width, 88 if legend else 66), (20, 20, 20), -1)
    cv2.addWeighted(bar, 0.75, display, 0.25, 0, display)

    phase = session.phase() if hasattr(session, "phase") else ""
    show_phase = phase and session.admission_end is not None
    phase_text = f"  [{phase}]" if show_phase else ""
    cv2.putText(display, f"cuadro {session.frame}/{session.total_frames}{phase_text}",
                (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2)
    cv2.putText(display, _vehicle_line(session), (10, 50),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (180, 230, 255), 1)

    if legend:
        cv2.putText(display, f"salidas: {legend}", (10, 76),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.42, (255, 220, 160), 1)

    vehicle = session.current_vehicle()
    if vehicle is not None:
        for point in vehicle["control_points"]:
            if point["frame"] == session.frame:
                x, y = int(point["x"] * scale), int(point["y"] * scale)
                cv2.circle(display, (x, y), 7, (0, 200, 255), 2)
                cv2.putText(display, f"c{point['frame']}", (x + 9, y - 8),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 200, 255), 1)
    if session.pending_position is not None:
        x = int(session.pending_position["x"] * scale)
        y = int(session.pending_position["y"] * scale)
        cv2.drawMarker(display, (x, y), (60, 255, 60), cv2.MARKER_CROSS, 16, 1)

    bar = display.copy()
    cv2.rectangle(bar, (0, height - 52), (width, height), (20, 20, 20), -1)
    cv2.addWeighted(bar, 0.75, display, 0.25, 0, display)
    if session.message:
        cv2.putText(display, session.message, (10, height - 32),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (120, 255, 160), 1)
    help_line = HELP.replace(FIXED_KEYS, "1-9 salida") if legend else HELP
    cv2.putText(display, help_line, (10, height - 14),
                cv2.FONT_HERSHEY_SIMPLEX, 0.34, (190, 190, 190), 1)
    cv2.putText(display, HELP2, (10, height - 2),
                cv2.FONT_HERSHEY_SIMPLEX, 0.34, (150, 150, 150), 1)
    return display


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", metavar="CLIENT/PROJECT/FLIGHT",
                        help="vuelo: con --review y --pass resuelve clip, paquete, salidas y archivo")
    parser.add_argument("--review", help="paquete de anotación enlazado en reviews/ del vuelo")
    parser.add_argument("--pass", dest="pass_number", type=int, help="número de pasada")
    parser.add_argument("--video", help="clip limpio del minuto reservado")
    parser.add_argument("--output", help="referencia-pasada-N.csv de esta pasada")
    parser.add_argument("--access", default=None,
                        help="acceso de entrada (con --project, el del paquete; si no, Oeste)")
    parser.add_argument("--admission-end", type=int, default=None,
                        help="último cuadro de admisión; después la interfaz marca seguimiento")
    parser.add_argument("--journey-package", default=None,
                        help="recorridos.json del tramo: la ventana de admisión se lee de la "
                             "misma fuente que usa la evaluación al importar")
    parser.add_argument("--origin-manifest", default=None,
                        help="manifiesto.json del paquete; sin él se usa el que esté junto a "
                             "--journey-package. El clip debe ser el que registra")
    parser.add_argument("--migrate-clip-record", metavar="MOTIVO", default=None,
                        help="solo para una pasada con vehículos y sin huella: quién confirma "
                             "que se anotó con este clip y por qué; queda como declarada")
    parser.add_argument("--display-scale", type=float, default=0.5,
                        help="escala de la ventana; las coordenadas se guardan a resolución completa")
    args = parser.parse_args(argv)
    args.destinations = None
    if args.project:
        clash = [name for name in ("video", "output", "journey_package", "origin_manifest")
                 if getattr(args, name)]
        if clash or not args.review or args.pass_number is None:
            parser.error("--project requiere --review y --pass, y no admite --video, --output, "
                         "--journey-package ni --origin-manifest")
        try:
            _resolve_flight(args)
        except (OSError, ValueError) as error:
            parser.error(str(error))
    elif args.review or args.pass_number is not None:
        parser.error("--review y --pass requieren --project")
    elif not args.video or not args.output:
        parser.error("se requieren --video y --output, o --project con --review y --pass")
    elif args.journey_package:
        try:
            args.destinations = _package_destinations(args.journey_package)
        except ValueError as error:
            parser.error(str(error))
    args.access = args.access or "Oeste"
    return args


def _package_destinations(path):
    """Salidas del paquete, o None (las tres de siempre) si no define roles."""
    from carcounter.flight_workspace import exit_destinations
    from carcounter.street_marks import marked_exits
    try:
        package = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    try:
        return exit_destinations(package)
    except ValueError:
        if marked_exits((package.get("run") or {}).get("config_snapshot") or {}):
            raise
        return None


def _resolve_flight(args):
    from carcounter.flight_workspace import annotation_inputs, exit_destinations
    clip, journeys, target = annotation_inputs(args.project, args.review, args.pass_number)
    package = json.loads(journeys.read_text(encoding="utf-8"))
    args.destinations = exit_destinations(package)
    args.access = args.access or (package.get("selection") or {}).get("access")
    args.video, args.journey_package, args.output = str(clip), str(journeys), str(target)


def resolve_admission_end(args):
    """La ventana de admisión de una sola fuente: el paquete del tramo.

    La evaluación al importar lee ``selection.admission_end_frame`` del
    paquete; la captura debe mostrar la fase con exactamente el mismo corte
    o el anotador vería una frontera distinta de la que se evalúa.
    """
    if not args.journey_package:
        return args.admission_end
    try:
        package = json.loads(Path(args.journey_package).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"no se pudo leer el paquete de recorridos: {error}") from error
    package_end = (package.get("selection") or {}).get("admission_end_frame")
    if package_end is None:
        raise ValueError("el paquete no registra selection.admission_end_frame")
    if args.admission_end is not None and int(args.admission_end) != int(package_end):
        raise ValueError(f"--admission-end {args.admission_end} contradice al paquete "
                         f"({package_end}): la fase debe venir de una sola fuente")
    return int(package_end)


def main(argv=None):
    args = parse_args(argv)
    try:
        source = FrameSource(args.video)
        admission_end = resolve_admission_end(args)
        record_annotation_clip(
            args.output, args.video, migration=args.migrate_clip_record,
            expected_sha=expected_clip_sha(args.journey_package, args.origin_manifest))
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    session = AnnotationSession(args.output, source.total_frames, access=args.access,
                                admission_end=admission_end)
    session.destinations = args.destinations
    scale = float(args.display_scale)
    width = int(source.width * scale)
    height = int(source.height * scale)
    window = "anotacion del minuto"
    cv2.namedWindow(window, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(window, width, height)

    state = {"session": session, "scale": scale, "text_mode": None}

    def on_mouse(event, x, y, _flags, _param):
        if event == cv2.EVENT_LBUTTONDOWN:
            state["session"].set_pending_position(x / state["scale"], y / state["scale"])

    cv2.setMouseCallback(window, on_mouse)
    print(f"cuadros: {source.total_frames}; salida: {args.output}")
    print(HELP)
    print(HELP2)
    if exit_legend(session):
        print(f"salidas: {exit_legend(session)}")
    try:
        while True:
            frame = source.frame(session.frame)
            display = cv2.resize(frame, (width, height))
            draw_overlay(display, session, scale)
            cv2.imshow(window, display)
            key = cv2.waitKey(0) & 0xFF
            if state["text_mode"] is not None:
                buffer = state["text_mode"]
                if key in (13, 10):
                    session.set_notes(buffer["text"])
                    state["text_mode"] = None
                elif key == 27:
                    state["text_mode"] = None
                    session.message = "notas sin cambios"
                elif key in (8, 127):
                    buffer["text"] = buffer["text"][:-1]
                elif 32 <= key < 127:
                    buffer["text"] += chr(key)
                continue
            if key == ord("t"):
                vehicle = session.current_vehicle()
                if vehicle is not None:
                    state["text_mode"] = {"text": vehicle.get("notes") or ""}
                    session.message = "escribe la nota y pulsa enter (esc cancela)"
                continue
            if not handle_key(session, key):
                break
    finally:
        source.close()
        cv2.destroyAllWindows()
    pending = session.pending_closure()
    try:
        close_pass(args.output, pending)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    if pending:
        print(f"aviso: borrador con {len(pending)} vehículos pendientes; la pasada no está "
              "lista para reconciliar hasta resolverlos", file=sys.stderr)
    print(f"pasada guardada en {args.output}: {len(session.vehicles)} vehículos")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
