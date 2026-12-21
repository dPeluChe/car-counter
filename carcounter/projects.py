"""Proyectos de estudio: un sitio con sus videos, perfiles, cachés, corridas y revisiones.

Estructura y uso en docs/GUIDES/PROJECTS.md.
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

PROJECT_FILE = "proyecto.json"
RUN_FILE = "corrida.json"
SITE_TYPES = ("glorieta", "calle")
SUBDIRS = ("videos", "perfiles", "cache", "corridas", "revisiones", "informes")
KINDS = {"video": "videos", "perfil": "perfiles", "cache": "cache", "revision": "revisiones"}
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")
_LABEL = re.compile(r"^[A-Za-z0-9._-]{1,60}$")
DEFAULT_OUTPUTS = {"output": "render.mp4", "output_json": "results.json"}


def _now():
    return datetime.now().astimezone()


def project_dir(project_id, root=None):
    if not _ID.match(project_id or ""):
        raise ValueError(f"id de proyecto inválido: {project_id!r} "
                         "(minúsculas, números y guiones; 2 a 63 caracteres)")
    return Path(root or paths.projects_dir) / project_id


def _write(base, data):
    target = base / PROJECT_FILE
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(target)


def create_project(project_id, *, name, site_type, root=None):
    if site_type not in SITE_TYPES:
        raise ValueError(f"tipo de sitio {site_type!r}: usa {' o '.join(SITE_TYPES)}")
    base = project_dir(project_id, root)
    if (base / PROJECT_FILE).exists():
        raise FileExistsError(f"el proyecto {project_id} ya existe")
    for sub in SUBDIRS:
        (base / sub).mkdir(parents=True, exist_ok=True)
    data = {"id": project_id, "nombre": name, "tipo": site_type,
            "creado": _now().isoformat(timespec="seconds"),
            "ubicacion": {"direccion": None, "lat": None, "lon": None},
            "videos": {}, "video_principal": None, "perfiles": {}, "perfil_activo": None,
            "cache": {}, "revisiones": {}}
    _write(base, data)
    return data


def load_project(project_id, root=None):
    base = project_dir(project_id, root)
    try:
        data = json.loads((base / PROJECT_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError(f"no existe el proyecto {project_id} en {base.parent}") from None
    if data.get("id") != project_id:
        raise ValueError(f"{base / PROJECT_FILE} declara el id {data.get('id')!r}")
    return base, data


def list_projects(root=None):
    folder = Path(root or paths.projects_dir)
    if not folder.is_dir():
        return []
    return sorted(entry.name for entry in folder.iterdir() if (entry / PROJECT_FILE).is_file())


def add_item(project_id, kind, source, *, name=None, root=None):
    """Agrega un video, perfil, caché o revisión; nunca reemplaza uno existente."""
    base, data = load_project(project_id, root)
    source = Path(source).resolve()
    if not source.exists():
        raise ValueError(f"no existe {source}")
    if kind not in KINDS:
        raise ValueError(f"tipo {kind!r}: usa {', '.join(KINDS)}")
    section = KINDS[kind]
    if kind == "perfil":
        json.loads(source.read_text(encoding="utf-8"))
    name = name or source.stem
    if not _LABEL.match(name):
        raise ValueError(f"nombre inválido: {name!r}")
    target = base / section / (name + (source.suffix if source.is_file() else ""))
    if name in data[section] or target.exists() or target.is_symlink():
        raise FileExistsError(f"{kind} {name} ya existe en {project_id}: usa otro nombre")
    if kind == "perfil":
        shutil.copy2(source, target)
    else:  # videos, cachés y revisiones pesan o están congeladas: se enlazan
        target.symlink_to(source)
    data[section][name] = str(target.relative_to(base))
    if kind == "video" and not data.get("video_principal"):
        data["video_principal"] = name
    if kind == "perfil" and not data.get("perfil_activo"):
        data["perfil_activo"] = name
    _write(base, data)
    return target


def set_default(project_id, kind, name, *, root=None):
    base, data = load_project(project_id, root)
    section, key = {"video": ("videos", "video_principal"),
                    "perfil": ("perfiles", "perfil_activo")}[kind]
    if name not in data[section]:
        raise ValueError(f"{kind} {name} no está en el proyecto {project_id}")
    data[key] = name
    _write(base, data)


def new_run_dir(project_id, label=None, *, root=None, now=None):
    base, _ = load_project(project_id, root)
    if label is not None and not _LABEL.match(label):
        raise ValueError(f"etiqueta inválida: {label!r}")
    stamp = (now or _now()).strftime("%Y%m%d-%H%M%S")
    run = base / "corridas" / (f"{stamp}-{label}" if label else stamp)
    run.mkdir(parents=True, exist_ok=False)
    return run


def _project_path(base, data, section, key):
    name = data.get(key)
    if not name:
        return None
    return str(base / data[section][name])


def add_project_arguments(parser):
    parser.add_argument("--project", help="Proyecto en proyectos/: perfil, video y corrida nueva")
    parser.add_argument("--run-label", help="Etiqueta de la carpeta de corrida del proyecto")


def apply_project(args, parser, *, root=None):
    """Con --project, perfil, video y salidas sin indicar salen del proyecto.

    Las rutas de salida relativas van dentro de la corrida nueva; una caché
    relativa se busca primero en cache/ del proyecto.
    """
    if not getattr(args, "project", None):
        return None
    base, data = load_project(args.project, root)
    if args.config in data["perfiles"]:
        args.config = str(base / data["perfiles"][args.config])
    if args.video in data["videos"]:
        args.video = str(base / data["videos"][args.video])
    if args.config == parser.get_default("config"):
        args.config = _project_path(base, data, "perfiles", "perfil_activo")
        if args.config is None:
            raise SystemExit(f"el proyecto {args.project} no tiene perfil activo")
    if args.video is None:
        args.video = _project_path(base, data, "videos", "video_principal")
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
        if value and not Path(value).is_absolute() and (base / "cache" / value).exists():
            setattr(args, name, str(base / "cache" / value))
    record = {"proyecto": args.project, "inicio": _now().isoformat(timespec="seconds"),
              "comando": sys.argv, "perfil": args.config, "video": args.video,
              "cache": getattr(args, "replay_detections", None)}
    (run / RUN_FILE).write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n",
                                encoding="utf-8")
    log.info("Proyecto %s · corrida %s", args.project, run)
    return run
