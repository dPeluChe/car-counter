#!/usr/bin/env python3
"""Marcador de calles: abre una página local para trazar orígenes (O) y destinos (D) de un vuelo."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from carcounter import projects
from carcounter.flight_workspace import require_flight
from carcounter.local_server import add_server_args, serve
from carcounter.street_server import make_server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", metavar="CLIENT/PROJECT/FLIGHT", help="Vuelo a abrir; sin él se elige en la página")
    add_server_args(parser)
    args = parser.parse_args()
    if args.project:
        try:
            projects.load(require_flight(args.project))
        except ValueError as error:
            raise SystemExit(f"error: {error}")
    server = make_server(args.port)
    serve(server, "Marcador de calles", browser=not args.no_browser, fragment=f"#{args.project}" if args.project else "")


if __name__ == "__main__":
    main()
