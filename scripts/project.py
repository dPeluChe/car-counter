#!/usr/bin/env python3
"""Administra estudios en clients/<client>/projects/<project>/flights/<flight>.

  client <client> --name N
  project <client>/<project> --name N --site-type roundabout|street
  flight <client>/<project>/<flight> [--date AAAA-MM-DD] [--notes T]
  add <ref> profile|video|cache|review <ruta> [--name N] [--move]
  use <ref> profile|video <nombre>
  list
  info <ref>

Guía: docs/GUIDES/PROJECTS.md
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from carcounter.projects import (
    FLIGHT_ITEMS, SITE_TYPES, add_item, create_client, create_flight, create_project,
    list_tree, load, set_default, split_ref,
)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    client = commands.add_parser("client")
    client.add_argument("id")
    client.add_argument("--name", required=True)
    project = commands.add_parser("project")
    project.add_argument("ref")
    project.add_argument("--name", required=True)
    project.add_argument("--site-type", choices=SITE_TYPES, required=True)
    flight = commands.add_parser("flight")
    flight.add_argument("ref")
    flight.add_argument("--date")
    flight.add_argument("--notes")
    add = commands.add_parser("add")
    add.add_argument("ref")
    add.add_argument("kind", choices=["profile", *FLIGHT_ITEMS])
    add.add_argument("path")
    add.add_argument("--name")
    add.add_argument("--move", action="store_true", help="trasladar el archivo en vez de enlazarlo")
    use = commands.add_parser("use")
    use.add_argument("ref")
    use.add_argument("kind", choices=["profile", "video"])
    use.add_argument("name")
    commands.add_parser("list")
    info = commands.add_parser("info")
    info.add_argument("ref")
    return parser.parse_args(argv)


def _info(ref):
    folder, data = load(ref)
    if len(split_ref(ref)) == 3:
        data = {**data, "runs": sorted(p.name for p in (folder / "runs").iterdir() if p.is_dir())}
    return data


def main(argv=None):
    args = parse_args(argv)
    try:
        if args.command == "client":
            create_client(args.id, name=args.name)
        elif args.command == "project":
            create_project(args.ref, name=args.name, site_type=args.site_type)
        elif args.command == "flight":
            create_flight(args.ref, date=args.date, notes=args.notes)
        elif args.command == "add":
            print(add_item(args.ref, args.kind, args.path, name=args.name, move=args.move))
        elif args.command == "use":
            set_default(args.ref, args.kind, args.name)
        elif args.command == "list":
            for ref in list_tree():
                print(ref)
        else:
            print(json.dumps(_info(args.ref), ensure_ascii=False, indent=2))
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
