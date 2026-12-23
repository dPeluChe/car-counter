"""Marcas de origen (O) y destino (D) por calle y su conversión al perfil de conteo.

Formato y reglas en docs/GUIDES/PROJECTS.md, sección Marcador de calles.
"""
import copy
import json
import math

from shapely.geometry import LineString, Polygon, box

from carcounter import projects
from carcounter.app_config import AppConfig
from carcounter.config_io import load_config
from carcounter.geometry import inference_roi
from carcounter.geometry_validation import finite_point
from carcounter.flight_workspace import flight_profile, flight_video, save_flight_profile
from carcounter.paths import paths

DRAFT_FILE = "marcas-borrador.json"
ROLES = {"O": "entry", "D": "exit"}
DEPTH_SHARE = 45 / 1920
MIN_LENGTH = 8


def marks_errors(data):
    """Errores de forma; las reglas de conteo las valida AppConfig al guardar."""
    if not isinstance(data, dict) or not isinstance(data.get("marks"), list) \
            or not isinstance(data.get("streets"), dict):
        return ["marcas inválidas: faltan streets o marks"]
    errors, seen = [], set()
    frame = data.get("frame")
    if not isinstance(frame, int) or isinstance(frame, bool) or frame < 1:
        errors.append("el cuadro de referencia debe ser un entero desde 1")
    for key, name in data["streets"].items():
        if not str(key).isdigit() or int(key) < 1 or not isinstance(name, str):
            errors.append(f"calle inválida: {key!r}")
    names = [name.strip().casefold() for name in data["streets"].values()
             if isinstance(name, str) and name.strip()]
    if len(names) != len(set(names)):
        errors.append("dos calles tienen el mismo nombre")
    for mark in data["marks"]:
        if not isinstance(mark, dict) or mark.get("kind") not in ROLES \
                or str(mark.get("street")) not in data["streets"]:
            errors.append("marca sin tipo O/D o sin calle")
            continue
        code = mark_code(mark)
        if code in seen:
            errors.append(f"{code} está repetida")
        seen.add(code)
        line = mark.get("line")
        if not (isinstance(line, list) and len(line) == 2 and all(map(finite_point, line))):
            errors.append(f"{code}: la línea necesita dos puntos")
        elif math.dist(*line) < MIN_LENGTH:
            errors.append(f"{code}: la línea es demasiado corta")
        if mark.get("side") not in (1, -1):
            errors.append(f"{code}: falta el sentido")
    return errors + _area_errors(data.get("exclusions", [])) + _route_errors(data.get("routes", {}), seen)


def _area_errors(areas):
    if not isinstance(areas, list):
        return ["las áreas que no se cuentan deben ser una lista"]
    return [f"Área {number}: necesita al menos tres puntos que no estén en línea"
            for number, points in enumerate(areas, 1)
            if not (isinstance(points, list) and len(points) >= 3 and all(map(finite_point, points))
                    and Polygon(points).convex_hull.area >= MIN_LENGTH ** 2)]


def _route_errors(routes, codes):
    if not isinstance(routes, dict):
        return ["las salidas permitidas deben ser un objeto"]
    errors = []
    for origin, exits in routes.items():
        if origin not in codes or not origin.startswith("O"):
            errors.append(f"{origin}: tiene salidas permitidas, pero no está marcada")
        elif not isinstance(exits, list) or not exits:
            errors.append(f"{origin}: elige al menos una salida")
        else:
            errors += [f"{origin}: la salida {code} no está marcada" for code in exits
                       if code not in codes or not str(code).startswith("D")]
    return errors


def mark_code(mark):
    return f"{mark['kind']}{mark['street']}"


def travel_direction(mark):
    """Vector unitario de marcha: perpendicular a la línea, del lado marcado."""
    (ax, ay), (bx, by) = mark["line"]
    length = math.dist((ax, ay), (bx, by))
    return -(by - ay) / length * mark["side"], (bx - ax) / length * mark["side"]


def mark_zone(mark, depth):
    """Zona pegada a la línea: antes de ella en la entrada, después en la salida."""
    dx, dy = travel_direction(mark)
    reach = -depth if mark["kind"] == "O" else depth
    a, b = mark["line"]
    corners = (a, b, [b[0] + dx * reach, b[1] + dy * reach], [a[0] + dx * reach, a[1] + dy * reach])
    return [[round(x), round(y)] for x, y in corners]


def _inside_roi(zone, roi):
    """Recorta la zona al área con detecciones: lo de fuera no cuenta y solo generaba avisos falsos."""
    if not roi:
        return zone
    clipped = Polygon(zone).intersection(box(*roi))
    if clipped.geom_type != "Polygon" or clipped.is_empty:
        return zone
    return [[round(x), round(y)] for x, y in clipped.exterior.coords[:-1]]


def marked_exits(config):
    """{número de calle: nombre} de las salidas marcadas."""
    marks = config.get("street_marks") or {}
    roles = config.get("zone_roles") or {}
    return {str(mark["street"]): roles[mark_code(mark)]["access"]
            for mark in sorted(marks.get("marks", []), key=lambda item: int(item["street"]))
            if mark["kind"] == "D"}


def outside_warnings(marks, roi):
    if not roi:
        return []
    warnings = []
    for mark in marks:
        line = LineString(mark["line"])
        lost = 1 - line.intersection(box(*roi)).length / line.length
        if lost > 0.01:
            warnings.append(f"{mark_code(mark)}: {max(1, round(lost * 100))} % de la línea queda fuera "
                            "del área que se analiza y ahí no se detectan autos.")
    return warnings


def marks_to_config(data, base, frame_width):
    """Perfil nuevo: conserva detección, seguimiento y exclusiones; reemplaza la geometría de conteo."""
    config = copy.deepcopy(base)
    config.pop("geometry_reference", None)
    config.update(counting_mode="zones", zones={}, lines=[], directions={}, zone_roles={})
    if "exclusions" in data:
        config["exclusion_zones"] = {f"Área {number}": points for number, points in enumerate(data["exclusions"], 1)}
    config.setdefault("exclusion_zones", {})
    routes = data.get("routes") or {}
    roi = inference_roi(config)
    depth = max(12, round(frame_width * DEPTH_SHARE))
    for mark in sorted(data["marks"], key=lambda item: (int(item["street"]), item["kind"] != "O")):
        code, number = mark_code(mark), str(mark["street"])
        config["zones"][code] = _inside_roi(mark_zone(mark, depth), roi)
        role = {"role": ROLES[mark["kind"]],
                "access": data["streets"][number].strip() or f"Calle {number}", "direction": code}
        (ax, ay), (bx, by) = mark["line"]
        dx, dy = travel_direction(mark)
        middle = ((ax + bx) / 2, (ay + by) / 2)
        config["directions"][code] = [[round(middle[0]), round(middle[1])],
                                      [round(middle[0] + dx * depth), round(middle[1] + dy * depth)]]
        if mark["kind"] == "O":
            role["line"] = [list(point) for point in mark["line"]]
            if code in routes:
                role["exits"] = sorted(routes[code])
        config["zone_roles"][code] = role
    config["street_marks"] = {"frame": data["frame"], "streets": data["streets"],
                              "marks": data["marks"],
                              **{key: data[key] for key in ("exclusions", "routes") if key in data}}
    return config


def base_config(ref, root=None):
    """Perfil del vuelo o, sin él, los parámetros del activo del proyecto sin su encuadre."""
    current = flight_profile(ref, root=root)
    if current:
        return load_config(current)
    folder, project = projects.project_of(ref, root)
    active = project.get("active_profile")
    source = folder / project["profiles"][active] if active else paths.root / "carcounter" / "aerial.json"
    loaded = load_config(source) if source.is_file() else {}
    base = {key: copy.deepcopy(loaded[key]) for key in ("settings", "sahi", "tracker", "model_path")
            if key in loaded}
    for key in ("inference_roi", "min_area", "max_area", "sample_constraints", "vehicle_samples"):
        base.get("settings", {}).pop(key, None)
    base["video_path"] = flight_video(ref, root=root)
    return base


def _draft_path(ref, root=None):
    return projects.load(ref, root)[0] / DRAFT_FILE


def load_marks(ref, root=None):
    """(marcas, es_borrador): el borrador sin guardar gana al perfil del vuelo."""
    draft = _draft_path(ref, root)
    if draft.is_file():
        return json.loads(draft.read_text(encoding="utf-8")), True
    current = flight_profile(ref, root=root)
    saved = load_config(current).get("street_marks") if current else None
    return saved or {"frame": None, "streets": {}, "marks": []}, False


def save_draft(ref, data, root=None):
    projects.write_json(projects.load(ref, root)[0], DRAFT_FILE, data)


def save_marks(ref, data, frame_width, root=None):
    """(ruta, errores, avisos); con errores no escribe nada y el borrador sigue."""
    errors = marks_errors(data)
    if errors:
        return None, errors, []
    config = marks_to_config(data, base_config(ref, root), frame_width)
    parsed = AppConfig.from_dict(config)
    errors, warnings = parsed.validate(), parsed.geometry_findings()[1]
    warnings = outside_warnings(data["marks"], inference_roi(config)) + warnings
    if errors:
        return None, errors, warnings
    target = save_flight_profile(ref, config, root)
    _draft_path(ref, root).unlink(missing_ok=True)
    return target, [], warnings
