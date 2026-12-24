"""El vuelo como espacio de trabajo del configurador, el asistente y el anotador.

Reglas de versiones y rutas en docs/GUIDES/PROJECTS.md.
"""
import json
from pathlib import Path

import cv2

from carcounter import projects
from carcounter.config_io import load_config


def require_flight(ref):
    if len(projects.split_ref(ref)) != 3:
        raise ValueError(f"{ref!r} no es un vuelo: usa cliente/proyecto/vuelo")
    return ref


def flight_refs(root=None):
    return [ref for ref in projects.list_tree(root) if ref.count("/") == 2]


def flight_videos(ref, root=None):
    """{nombre: ruta} con el video principal primero."""
    folder, flight = projects.load(require_flight(ref), root)
    names = sorted(flight["videos"], key=lambda name: (name != flight.get("main_video"), name))
    return {name: str(folder / flight["videos"][name]) for name in names}


def flight_video(ref, video=None, root=None):
    """Nombre del catálogo, ruta suelta o, sin indicar, el video principal."""
    videos = flight_videos(ref, root)
    if video:
        return videos.get(video, video)
    if not videos:
        raise ValueError(f"{ref} no tiene videos registrados")
    return next(iter(videos.values()))


def video_segment(path, start, most=None):
    """(cuadros del tramo, cuadros del video, (ancho, alto)); sin most, hasta el final."""
    capture = cv2.VideoCapture(str(path))
    total = int(capture.get(cv2.CAP_PROP_FRAME_COUNT)) if capture.isOpened() else 0
    size = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)), int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
    capture.release()
    if total < 1:
        raise ValueError("no se puede abrir el video: revisa que el disco esté conectado")
    if not 1 <= start <= total or (most is not None and most < 1):
        raise ValueError(f"el tramo debe quedar dentro de los {total} cuadros del video")
    return min(total - start + 1, most or total), total, size


def flight_profile(ref, profile=None, root=None):
    """Perfil pedido o el propio del vuelo; None si aún no se calibró.

    El perfil activo del proyecto no se hereda aquí: suele ser de otro encuadre.
    """
    _, flight = projects.load(require_flight(ref), root)
    folder, project = projects.project_of(ref, root)
    name = profile or flight.get("profile")
    if not name:
        return None
    if name in project["profiles"]:
        return str(folder / project["profiles"][name])
    if profile and Path(profile).is_file():
        return profile
    raise ValueError(f"no existe el perfil {name} en {ref}")


def next_profile_path(ref, root=None):
    """Ruta libre <vuelo>-vN.json en los perfiles del proyecto."""
    folder, project = projects.project_of(require_flight(ref), root)
    flight = projects.split_ref(ref)[2]
    version = 1
    while (f"{flight}-v{version}" in project["profiles"]
           or (folder / "profiles" / f"{flight}-v{version}.json").exists()):
        version += 1
    return folder / "profiles" / f"{flight}-v{version}.json"


def save_flight_profile(ref, config, root=None):
    """Guarda una versión nueva y la deja como perfil del vuelo; sin cambios no crea otra."""
    current = flight_profile(ref, root=root)
    if current and Path(current).is_file() and load_config(current) == json.loads(json.dumps(config)):
        return Path(current)
    target = next_profile_path(ref, root)
    with target.open("x", encoding="utf-8") as stream:
        json.dump(config, stream, ensure_ascii=False, indent=2)
    projects.register_profile(ref, target, root=root)
    projects.set_default(ref, "profile", target.stem, root=root)
    return target


def register_if_project_profile(ref, path, root=None):
    """Una copia guardada fuera de profiles/ del proyecto queda como archivo suelto."""
    folder, _ = projects.project_of(ref, root)
    if Path(path).parent.resolve() == (folder / "profiles").resolve():
        projects.register_profile(ref, path, root=root)


def exit_destinations(package):
    """{tecla: salida}: el número de calle si el perfil tiene marcas; si no, 1, 2 y 3 son las de siempre."""
    from carcounter.street_marks import marked_exits
    snapshot = (package.get("run") or {}).get("config_snapshot") or {}
    marked = marked_exits(snapshot)
    if marked:
        if max(map(int, marked)) > 9:
            raise ValueError("el anotador admite calles numeradas del 1 al 9")
        return marked
    names = [role.get("access") for role in (snapshot.get("zone_roles") or {}).values()
             if role.get("role") == "exit" and role.get("access")]
    names = list(dict.fromkeys(names))
    fixed = [name for name in ("Norte", "Derecha superior", "Derecha inferior") if name in names]
    ordered = fixed + [name for name in names if name not in fixed]
    if not ordered:
        raise ValueError("el paquete no define salidas en zone_roles")
    if len(ordered) > 9:
        raise ValueError(f"el paquete define {len(ordered)} salidas y el anotador admite 9")
    return {str(index): name for index, name in enumerate(ordered, 1)}


def annotation_inputs(ref, review, number, root=None):
    """(clip, paquete, CSV) de una pasada sobre un paquete congelado enlazado al vuelo.

    La pasada se guarda en el vuelo, nunca dentro del paquete.
    """
    from carcounter.evaluation_clip import package_clip
    from carcounter.evaluation_manifests import plan_manifests

    if number < 1:
        raise ValueError("--pass debe ser 1 o mayor")
    folder, flight = projects.load(require_flight(ref), root)
    if review not in flight["reviews"]:
        raise ValueError(f"{ref} no tiene la revisión {review}; registradas: "
                         f"{', '.join(sorted(flight['reviews'])) or 'ninguna'}")
    package = folder / flight["reviews"][review]
    manifest, journeys = package / "manifiesto.json", package / "recorridos.json"
    missing = [path.name for path in (manifest, journeys) if not path.is_file()]
    if missing:
        raise ValueError(f"la revisión {review} no es un paquete de anotación: falta {', '.join(missing)}")
    clip = package_clip(plan_manifests([manifest]))
    if clip is None:
        raise ValueError(f"{manifest} no registra el clip")
    target = folder / "reviews" / f"pasadas-{review}" / f"referencia-pasada-{number}.csv"
    return clip[0], journeys, target
