#!/usr/bin/env python3
"""Visor de estudios: ubica un proyecto en el mapa y muestra sus recorridos ya analizados."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from carcounter.local_server import add_server_args, serve
from carcounter.viewer_server import make_server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_server_args(parser)
    args = parser.parse_args()
    serve(make_server(args.port), "Visor de estudios", browser=not args.no_browser)


if __name__ == "__main__":
    main()
