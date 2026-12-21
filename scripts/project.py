#!/usr/bin/env python3
"""Administra proyectos de estudio en proyectos/ (ver docs/GUIDES/PROJECTS.md).

  nuevo <id> --nombre N --tipo glorieta|calle
  agregar <id> video|perfil|cache|revision <ruta> [--nombre N]
  usar <id> video|perfil <nombre>
  lista
  info <id>
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from carcounter.projects import (
    KINDS, SITE_TYPES, add_item, create_project, list_projects, load_project, set_default,
)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    new = commands.add_parser("nuevo")
    new.add_argument("id")
    new.add_argument("--nombre", required=True)
    new.add_argument("--tipo", choices=SITE_TYPES, required=True)
    add = commands.add_parser("agregar")
    add.add_argument("id")
    add.add_argument("tipo", choices=sorted(KINDS))
    add.add_argument("ruta")
    add.add_argument("--nombre")
    use = commands.add_parser("usar")
    use.add_argument("id")
    use.add_argument("tipo", choices=["video", "perfil"])
    use.add_argument("nombre")
    commands.add_parser("lista")
    info = commands.add_parser("info")
    info.add_argument("id")
    return parser.parse_args(argv)


def _runs(base):
    folder = base / "corridas"
    return sorted(entry.name for entry in folder.iterdir() if entry.is_dir()) if folder.is_dir() else []


def main(argv=None):
    args = parse_args(argv)
    try:
        if args.command == "nuevo":
            create_project(args.id, name=args.nombre, site_type=args.tipo)
            print(f"proyecto {args.id} creado")
        elif args.command == "agregar":
            print(add_item(args.id, args.tipo, args.ruta, name=args.nombre))
        elif args.command == "usar":
            set_default(args.id, args.tipo, args.nombre)
        elif args.command == "lista":
            for project_id in list_projects():
                print(project_id)
        else:
            base, data = load_project(args.id)
            print(json.dumps({**data, "corridas": _runs(base)}, ensure_ascii=False, indent=2))
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
