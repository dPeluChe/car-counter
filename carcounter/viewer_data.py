"""Datos del visor de estudios: catálogo, ubicación del sitio y relación entre el video y el mapa.

Solo lee los análisis. Lo que escribe queda aparte: la ubicación en el proyecto y
``ubicacion.json`` (puntos y nombres de calles) en el vuelo. Uso en docs/GUIDES/PROJECTS.md.
"""
import json
import math
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

import cv2
import numpy as np

from carcounter import projects
from carcounter.flight_workspace import require_flight

PLACE_FILE, MAP_FILE = "ubicacion.json", "mapa-osm.json"
POSITIONS, JOURNEYS = "observaciones.csv", "recorridos.json"
EARTH = 6371008.8
MIN_POINTS, PERSPECTIVE_POINTS = 3, 6
MAP_RADIUS, STREET_REACH = 350, 30
OVERPASS = "https://overpass-api.de/api/interpreter"
KEPT_TAGS = ("name", "highway", "tunnel", "oneway", "lanes", "building", "building:levels", "height", "leisure", "landuse",
             "natural")


def slugify(name):
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:63]


def analyses(ref, root=None):
    """Corridas del vuelo que guardaron posiciones, la más reciente primero."""
    folder, _ = projects.load(require_flight(ref), root)
    found = []
    for run in sorted((folder / "runs").glob("*"), reverse=True):
        if all((run / name).is_file() for name in (POSITIONS, JOURNEYS)):
            stamp, _, label = run.name.partition("-")[2].partition("-")
            day = run.name[:8]
            found.append({"id": run.name, "label": label or "análisis",
                          "when": f"{day[6:]}/{day[4:6]}/{day[:4]} {stamp[:2]}:{stamp[2:4]}"})
    return found


def catalog(root=None):
    """Clientes con sus proyectos y vuelos, y qué le falta a cada vuelo para verse."""
    clients = {}
    for ref in projects.list_tree(root):
        parts = ref.split("/")
        if len(parts) == 1:
            folder = projects.client_dir(ref, root)
            data = json.loads((folder / projects.CLIENT_FILE).read_text(encoding="utf-8"))
            clients[ref] = {"id": ref, "name": data.get("name") or ref, "projects": []}
        elif len(parts) == 2:
            _, data = projects.load(ref, root)
            clients[parts[0]]["projects"].append({
                "ref": ref, "name": data["name"], "site_type": data["site_type"],
                "location": data.get("location") or {}, "flights": []})
        else:
            _, data = projects.load(ref, root)
            clients[parts[0]]["projects"][-1]["flights"].append({
                "ref": ref, "id": parts[2], "date": data.get("date"), "cache": bool(data["cache"]),
                "marked": bool(data.get("profile")), "analyses": analyses(ref, root),
                "points": len(load_place(ref, root)["points"])})
    return list(clients.values())


def _coordinates(location):
    lat, lon = location.get("lat"), location.get("lon")
    if lat is None and lon is None:
        return None, None
    lat, lon = float(lat), float(lon)
    if not (math.isfinite(lat) and math.isfinite(lon) and abs(lat) <= 85 and abs(lon) <= 180):
        raise ValueError("coordenada inválida")
    return round(lat, 7), round(lon, 7)


def save_project(body, root=None):
    """Alta o edición; en la edición no cambia la carpeta ni lo ya analizado."""
    name = str(body.get("name") or "").strip()
    if not name:
        raise ValueError("escribe el nombre del proyecto")
    if body.get("site_type") not in projects.SITE_TYPES:
        raise ValueError("elige si es glorieta o calle")
    location = body.get("location") or {}
    lat, lon = _coordinates(location)
    ref = body.get("ref")
    if not ref:
        client_name = str(body.get("client_name") or "").strip()
        client = body.get("client") or slugify(client_name)
        if not body.get("client"):
            if not client_name:
                raise ValueError("elige o escribe el cliente")
            projects.create_client(client, name=client_name, root=root)
        ref = f"{client}/{slugify(name)}"
        projects.create_project(ref, name=name, site_type=body["site_type"], root=root)
    folder, data = projects.project_of(ref, root)
    before = data.get("location") or {}
    data.update(name=name, site_type=body["site_type"],
                location={"address": str(location.get("address") or "").strip() or None, "lat": lat, "lon": lon})
    projects.write_json(folder, projects.PROJECT_FILE, data)
    if (before.get("lat"), before.get("lon")) != (lat, lon):
        (folder / MAP_FILE).unlink(missing_ok=True)
    return ref


def load_place(ref, root=None):
    folder, _ = projects.load(require_flight(ref), root)
    try:
        saved = json.loads((folder / PLACE_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        saved = {}
    return {"points": saved.get("points", []), "streets": saved.get("streets", {}), "align": saved.get("align"),
            "zones": saved.get("zones", [])}


def _checked_align(align):
    """Empate a mano: píxel donde cae la ubicación del proyecto, giro en grados y metros por píxel."""
    if not align:
        return None
    clean = {key: float(align[key]) for key in ("x", "y", "turn", "scale")}
    if not all(map(math.isfinite, clean.values())) or not 0.001 < clean["scale"] < 10:
        raise ValueError("empate inválido")
    return clean


def save_place(ref, body, root=None):
    points = [{"x": round(float(p["x"]), 1), "y": round(float(p["y"]), 1),
               **dict(zip(("lat", "lon"), _coordinates(p)))} for p in body.get("points", [])]
    if any(p["lat"] is None for p in points):
        raise ValueError("a un punto le falta su lugar en el mapa")
    streets = {str(int(key)): str(name).strip()[:80] for key, name in (body.get("streets") or {}).items()
               if str(name).strip()}
    zones = [[[round(float(x), 1), round(float(y), 1)] for x, y in zone] for zone in body.get("zones") or []]
    if any(len(zone) < 3 for zone in zones):
        raise ValueError("una zona necesita al menos tres esquinas")
    folder, _ = projects.load(require_flight(ref), root)
    projects.write_json(folder, PLACE_FILE, {"points": points, "streets": streets, "zones": zones,
                                             "align": _checked_align(body.get("align"))})


def to_meters(lat, lon, origin):
    """Metros al este y al norte del origen; suficiente para el tamaño de un cruce."""
    return (math.radians(lon - origin[1]) * EARTH * math.cos(math.radians(origin[0])),
            math.radians(lat - origin[0]) * EARTH)


def _fit(pixels, meters):
    if len(pixels) >= PERSPECTIVE_POINTS:
        matrix, _ = cv2.findHomography(pixels, meters, 0)
        return matrix
    solved, _, rank, _ = np.linalg.lstsq(np.c_[pixels, np.ones(len(pixels))], meters, rcond=None)
    return np.vstack([solved.T, [0, 0, 1]]) if rank == 3 else None


def _project(matrix, points):
    moved = np.c_[points, np.ones(len(points))] @ matrix.T
    return moved[:, :2] / moved[:, 2:]


def georeference(points, origin):
    """Matriz de píxeles a metros y error de cada punto, medido sin usarlo en el ajuste si hay cuatro o más."""
    if len(points) < MIN_POINTS or origin[0] is None:
        return None
    pixels = np.array([[p["x"], p["y"]] for p in points], float)
    meters = np.array([to_meters(p["lat"], p["lon"], origin) for p in points], float)
    matrix = _fit(pixels, meters)
    if matrix is None or abs(np.linalg.det(matrix[:2, :2])) < 1e-9:
        raise ValueError("los puntos están casi en línea: agrega uno en otro lado de la calle")
    errors = []
    for index in range(len(points)):
        rest = np.arange(len(points)) != index
        other = _fit(pixels[rest], meters[rest]) if len(points) > MIN_POINTS else None
        errors.append(None if other is None else
                      round(float(np.linalg.norm(_project(other, pixels[index:index + 1])[0] - meters[index])), 1))
    return {"matrix": matrix.tolist(), "errors": errors,
            "meters_per_pixel": round(float(math.sqrt(abs(np.linalg.det(matrix[:2, :2])))), 4)}


def aligned(align):
    """La misma relación que georeference, desde el empate a mano; sin error medido."""
    cos, sin, scale = math.cos(math.radians(align["turn"])), math.sin(math.radians(align["turn"])), align["scale"]
    linear = scale * np.array([[cos, sin], [sin, -cos]])
    moved = -linear @ [align["x"], align["y"]]
    return {"matrix": np.vstack([np.c_[linear, moved], [0, 0, 1]]).tolist(), "errors": [], "meters_per_pixel": scale}


def _trim(payload):
    """Solo geometría y etiquetas que se dibujan."""
    ways = []
    for item in payload.get("elements", []):
        if item.get("type") == "way" and len(item.get("geometry") or []) > 1:
            ways.append({"tags": {key: item["tags"][key] for key in KEPT_TAGS if key in item.get("tags", {})},
                         "line": [[round(p["lat"], 7), round(p["lon"], 7)] for p in item["geometry"]]})
    return ways


def _monuments(payload):
    return [{"lat": item["lat"], "lon": item["lon"]} for item in payload.get("elements", []) if item.get("type") == "node"]


def _download(lat, lon):
    around = f"(around:{MAP_RADIUS},{lat},{lon})"
    wanted = "".join(f"way{kind}{around};" for kind in (
        '["highway"]', '["building"]', '["leisure"~"park|garden"]', '["landuse"="grass"]', '["natural"="water"]'))
    wanted += f'node["historic"="monument"](around:100,{lat},{lon});'
    query = f"[out:json][timeout:25];({wanted});out tags geom;"
    request = urllib.request.Request(OVERPASS, urllib.parse.urlencode({"data": query}).encode(),
                                     {"User-Agent": "car-counter-viewer"})
    for wait in (2, 5, None):
        try:
            with urllib.request.urlopen(request, timeout=40) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            # Overpass responde 429 o 5xx cuando está ocupado y suele atender al reintentar
            if wait is None or (error.code != 429 and error.code < 500):
                raise
            time.sleep(wait)


def site_map(ref, root=None, download=None):
    """Calles y edificios alrededor del sitio; se descargan una vez y quedan en el proyecto."""
    folder, data = projects.project_of(ref, root)
    location = data.get("location") or {}
    if location.get("lat") is None:
        raise ValueError("primero ubica el proyecto en el mapa")
    if (folder / MAP_FILE).is_file():
        return json.loads((folder / MAP_FILE).read_text(encoding="utf-8"))
    try:
        payload = (download or _download)(location["lat"], location["lon"])
    except OSError as error:
        raise ValueError(f"OpenStreetMap no respondió; intenta de nuevo en un momento ({error})") from None
    ways = _trim(payload)
    if not ways:
        raise ValueError("OpenStreetMap no tiene calles en ese lugar: revisa la ubicación")
    saved = {"attribution": "© OpenStreetMap contributors", "ways": ways, "monuments": _monuments(payload)}
    projects.write_json(folder, MAP_FILE, saved)
    return saved


def _distance(point, a, b):
    side = b - a
    t = np.clip(np.dot(point - a, side) / max(np.dot(side, side), 1e-9), 0, 1)
    return float(np.linalg.norm(a + t * side - point))


def suggest_streets(marks, georef, ways, origin):
    """{calle: nombre OSM más cercano a sus líneas}; vacío donde no hay una vía con nombre cerca."""
    named = [(way["tags"]["name"], np.array([to_meters(*p, origin) for p in way["line"]]))
             for way in ways if way["tags"].get("name") and way["tags"].get("highway")]
    found = {}
    for mark in marks:
        middle = _project(np.array(georef["matrix"]), np.mean(mark["line"], axis=0)[None])[0]
        near = min(((_distance(middle, a, b), name) for name, line in named for a, b in zip(line, line[1:])),
                   default=(math.inf, None))
        if near[0] <= STREET_REACH and near < found.get(str(mark["street"]), (math.inf, "")):
            found[str(mark["street"])] = near
    return {street: name for street, (_, name) in found.items()}
