#!/usr/bin/env python3
"""Marcador de calles: abre una página local para trazar orígenes (O) y destinos (D) de un vuelo."""
import argparse
import sys
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from carcounter import projects
from carcounter.flight_workspace import require_flight
from carcounter.street_server import make_server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", metavar="CLIENT/PROJECT/FLIGHT", help="Vuelo a abrir; sin él se elige en la página")
    parser.add_argument("--port", type=int, default=0, help="Puerto local; por defecto uno libre")
    parser.add_argument("--no-browser", action="store_true", help="No abrir el navegador")
    args = parser.parse_args()
    if args.project:
        try:
            projects.load(require_flight(args.project))
        except ValueError as error:
            raise SystemExit(f"error: {error}")
    server = make_server(args.port)
    url = f"http://127.0.0.1:{server.server_address[1]}/" + (f"#{args.project}" if args.project else "")
    print(f"Marcador de calles en {url}\nCtrl+C para cerrar", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
