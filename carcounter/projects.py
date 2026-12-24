"""Estudios por cliente: clients/<client>/projects/<project>/flights/<flight>.

Un proyecto es un sitio (glorieta o calle) con sus perfiles e informes; un
vuelo es una captura de video de ese sitio con sus cachés, corridas y
revisiones. Estructura y uso en docs/GUIDES/PROJECTS.md.
"""
import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

from carcounter.logging_config import get_logger
from carcounter.paths import paths

log = get_logger("projects")

CLIENT_FILE, PROJECT_FILE, FLIGHT_FILE, RUN_FILE = (
    "client.json", "project.json", "flight.json", "run.json")
SITE_TYPES = ("roundabout", "street")
PROJECT_DIRS = ("profiles", "flights", "reports")
FLIGHT_DIRS = ("videos", "cache", "runs", "reviews")
# Los perfiles se copian y versionan en el proyecto; lo pesado o congelado se enlaza
FLIGHT_ITEMS = {"video": "videos", "cache": "cache", "review": "reviews"}
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")
_NAME = re.compile(r"^(?!\.+$)[A-Za-z0-9._-]{1,60}$")
DEFAULT_OUTPUTS = {"output": "render.mp4", "output_json": "results.json"}


def _now():
    return datetime.now().astimezone()


def _slug(value, what):
    if not _SLUG.match(value or ""):
        raise ValueError(f"{what} inválido: {value!r} (minúsculas, números y guiones)")
    return value


def split_ref(ref):
    """'client/project[/flight]' → tupla validada."""
    parts = (ref or "").strip("/").split("/")
    if len(parts) not in (2, 3):
        raise ValueError(f"referencia {ref!r}: usa cliente/proyecto o cliente/proyecto/vuelo")
    return tuple(_slug(part, what) for part, what in zip(parts, ("cliente", "proyecto", "vuelo")))


def client_dir(client, root=None):
    return Path(root or paths.clients_dir) / _slug(client, "cliente")


def ref_dir(ref, root=None):
    client, project, *flight = split_ref(ref)
    folder = client_dir(client, root) / "projects" / project
    return folder / "flights" / flight[0] if flight else folder


def _read(folder, filename):
    try:
        return json.loads((folder / filename).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError(f"no existe {folder / filename}") from None


def write_json(folder, filename, data, **options):
    target = folder / filename
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, **{"indent": 2, **options}) + "\n", encoding="utf-8")
    temporary.replace(target)


def _create(folder, filename, data, subdirs=()):
    if (folder / filename).exists():
        raise FileExistsError(f"ya existe {folder}")
    folder.mkdir(parents=True, exist_ok=True)
    for sub in subdirs:
        (folder / sub).mkdir(exist_ok=True)
    write_json(folder, filename, {**data, "created": _now().isoformat(timespec="seconds")})
    return data


def create_client(client, *, name, root=None):
    return _create(client_dir(client, root), CLIENT_FILE, {"id": client, "name": name},
                   ("projects",))


def create_project(ref, *, name, site_type, root=None):
    client, project = split_ref(ref)[:2]
    if site_type not in SITE_TYPES:
        raise ValueError(f"tipo de sitio {site_type!r}: usa {' o '.join(SITE_TYPES)}")
    _read(client_dir(client, root), CLIENT_FILE)
    return _create(ref_dir(f"{client}/{project}", root), PROJECT_FILE, {
        "id": project, "client": client, "name": name, "site_type": site_type,
        "location": {"address": None, "lat": None, "lon": None},
        "profiles": {}, "active_profile": None}, PROJECT_DIRS)


def create_flight(ref, *, date=None, notes=None, root=None):
    client, project, flight = split_ref(ref)
    _read(ref_dir(f"{client}/{project}", root), PROJECT_FILE)
    return _create(ref_dir(ref, root), FLIGHT_FILE, {
        "id": flight, "project": project, "client": client, "date": date, "notes": notes,
        "videos": {}, "main_video": None, "profile": None, "cache": {}, "reviews": {}},
        FLIGHT_DIRS)


def load(ref, root=None):
    """(carpeta, datos) del proyecto o del vuelo según la referencia."""
    folder = ref_dir(ref, root)
    return folder, _read(folder, FLIGHT_FILE if len(split_ref(ref)) == 3 else PROJECT_FILE)


def project_of(ref, root=None):
    client, project = split_ref(ref)[:2]
    return load(f"{client}/{project}", root)


def add_item(ref, kind, source, *, name=None, move=False, root=None):
    """Agrega un perfil (al proyecto) o video, caché o revisión (al vuelo); nunca reemplaza.

    move=True traslada el archivo al vuelo en vez de enlazarlo: evita copias locales.
    """
    source = Path(source).resolve()
    if not source.exists():
        raise ValueError(f"no existe {source}")
    if kind == "profile":
        (folder, data), section, filename = project_of(ref, root), "profiles", PROJECT_FILE
        json.loads(source.read_text(encoding="utf-8"))
    elif kind in FLIGHT_ITEMS:
        if len(split_ref(ref)) != 3:
            raise ValueError(f"{kind} pertenece a un vuelo: usa cliente/proyecto/vuelo")
        (folder, data), section, filename = load(ref, root), FLIGHT_ITEMS[kind], FLIGHT_FILE
    else:
        raise ValueError(f"tipo {kind!r}: usa profile, {', '.join(FLIGHT_ITEMS)}")
    name = name or source.stem
    if not _NAME.match(name):
        raise ValueError(f"nombre inválido: {name!r}")
    target = folder / section / (name + (source.suffix if source.is_file() else ""))
    if name in data[section] or target.exists() or target.is_symlink():
        raise FileExistsError(f"{kind} {name} ya existe en {ref}: usa otro nombre")
    if kind == "profile":
        shutil.copy2(source, target)
    elif move:
        shutil.move(str(source), str(target))
    else:
        target.symlink_to(source)
    data[section][name] = str(target.relative_to(folder))
    if kind == "profile" and not data.get("active_profile"):
        data["active_profile"] = name
    if kind == "video" and not data.get("main_video"):
        data["main_video"] = name
    write_json(folder, filename, data)
    return target


def register_profile(ref, path, *, root=None):
    """Registra un perfil ya escrito en profiles/ del proyecto."""
    folder, data = project_of(ref, root)
    path = Path(path)
    if path.parent.resolve() != (folder / "profiles").resolve():
        raise ValueError(f"{path} no está en los perfiles de {ref}")
    if path.stem in data["profiles"]:
        raise FileExistsError(f"profile {path.stem} ya existe en {ref}")
    data["profiles"][path.stem] = f"profiles/{path.name}"
    data["active_profile"] = data.get("active_profile") or path.stem
    write_json(folder, PROJECT_FILE, data)


def valid_name(name):
    return bool(_NAME.match(name))


def register_review(ref, name, *, root=None):
    """Registra un paquete ya creado dentro de reviews/ del vuelo."""
    folder, data = load(ref, root)
    if not _NAME.match(name) or not (folder / "reviews" / name).is_dir():
        raise ValueError(f"no existe la revisión {name!r} en {ref}")
    if name in data["reviews"]:
        raise FileExistsError(f"review {name} ya existe en {ref}")
    data["reviews"][name] = f"reviews/{name}"
    write_json(folder, FLIGHT_FILE, data)


def set_default(ref, kind, name, *, root=None):
    folder, data = load(ref, root)
    if kind == "profile" and len(split_ref(ref)) == 2:
        catalog, key, filename = data["profiles"], "active_profile", PROJECT_FILE
    elif kind == "profile":
        catalog, key, filename = project_of(ref, root)[1]["profiles"], "profile", FLIGHT_FILE
    else:
        catalog, key, filename = data["videos"], "main_video", FLIGHT_FILE
    if name not in catalog:
        raise ValueError(f"{kind} {name} no está registrado en {ref}")
    data[key] = name
    write_json(folder, filename, data)


def list_tree(root=None):
    base = Path(root or paths.clients_dir)
    found = []
    for client_file in sorted(base.glob(f"*/{CLIENT_FILE}")):
        client = client_file.parent.name
        found.append(client)
        for project_file in sorted(client_file.parent.glob(f"projects/*/{PROJECT_FILE}")):
            project = f"{client}/{project_file.parent.name}"
            found.append(project)
            found += [f"{project}/{entry.parent.name}" for entry in
                      sorted(project_file.parent.glob(f"flights/*/{FLIGHT_FILE}"))]
    return found


def new_run_dir(ref, label=None, *, root=None, now=None):
    if len(split_ref(ref)) != 3:
        raise ValueError("una corrida pertenece a un vuelo: usa cliente/proyecto/vuelo")
    folder, _ = load(ref, root)
    if label is not None and not _NAME.match(label):
        raise ValueError(f"etiqueta inválida: {label!r}")
    base = (now or _now()).strftime("%Y%m%d-%H%M%S") + (f"-{label}" if label else "")
    for attempt in range(1, 100):
        run = folder / "runs" / (base if attempt == 1 else f"{base}-{attempt}")
        try:
            run.mkdir(parents=True, exist_ok=False)
            return run
        except FileExistsError:
            continue
    raise FileExistsError(f"demasiadas corridas {base} en {folder}")


def write_run_record(run, ref, command, *, profile, video, cache=None):
    write_json(run, RUN_FILE, {"flight": ref, "started": _now().isoformat(timespec="seconds"),
                           "command": list(command), "profile": profile, "video": video,
                           "cache": cache})


def add_project_arguments(parser):
    parser.add_argument("--project", metavar="CLIENT/PROJECT/FLIGHT",
                        help="Vuelo de un estudio: perfil, video y corrida nueva")
    parser.add_argument("--run-label", help="Etiqueta de la carpeta de corrida")


def apply_project(args, parser, *, root=None):
    """Con --project, perfil, video y salidas sin indicar salen del vuelo.

    --config y --video aceptan nombres del catálogo; las salidas relativas van
    a la corrida nueva y una caché relativa se busca en cache/ del vuelo.
    """
    if not getattr(args, "project", None):
        return None
    if len(split_ref(args.project)) != 3:
        raise SystemExit("--project necesita cliente/proyecto/vuelo")
    flight_dir, flight = load(args.project, root)
    project_dir, project = project_of(args.project, root)
    profiles = project["profiles"]
    if args.config in profiles:
        args.config = str(project_dir / profiles[args.config])
    elif args.config == parser.get_default("config"):
        chosen = flight.get("profile") or project.get("active_profile")
        if not chosen:
            raise SystemExit(f"{args.project} no tiene perfil: agrega uno al proyecto")
        args.config = str(project_dir / profiles[chosen])
    if args.video in flight["videos"]:
        args.video = str(flight_dir / flight["videos"][args.video])
    elif args.video is None and flight.get("main_video"):
        args.video = str(flight_dir / flight["videos"][flight["main_video"]])
    run = new_run_dir(args.project, getattr(args, "run_label", None), root=root)
    for name, value in vars(args).items():
        if not name.startswith("output") or not isinstance(value, str):
            continue
        if name in DEFAULT_OUTPUTS and value == parser.get_default(name):
            setattr(args, name, str(run / DEFAULT_OUTPUTS[name]))
        elif not Path(value).is_absolute() and value != parser.get_default(name):
            setattr(args, name, str(run / value))
    for name in ("replay_detections", "record_detections"):
        value = getattr(args, name, None)
        if value and not Path(value).is_absolute():
            cached = flight_dir / "cache" / value
            if name == "record_detections" or cached.exists():
                setattr(args, name, str(cached))
    write_run_record(run, args.project, sys.argv, profile=args.config, video=args.video,
                     cache=getattr(args, "replay_detections", None))
    log.info("Vuelo %s · corrida %s", args.project, run)
    return run
