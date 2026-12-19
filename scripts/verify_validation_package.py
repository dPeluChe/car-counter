#!/usr/bin/env python3
"""Verifica la integridad del paquete congelado de validación independiente.

Compara el sha256 de cada pieza declarada en el manifiesto contra el archivo
real. Se usa antes y después de cualquier replay: si algo cambió, la corrida
de verificación ya no es comparable y hay que restaurar o declarar el cambio.
Solo lee; nunca escribe ni restaura archivos.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from carcounter.journey_provenance import sha256_file


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package-dir", required=True,
                        help="Directorio del paquete congelado (contiene manifiesto.json)")
    return parser.parse_args(argv)


def _verify_manifest(package_dir, manifest_path, label):
    """Estado de cada pieza firmada en un manifiesto contra el archivo real."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    pieces = []
    for name, spec in sorted((manifest.get("piezas") or {}).items()):
        if not isinstance(spec, dict) or not spec.get("sha256"):
            continue
        target = package_dir / name
        entry = {"piece": name, "expected": spec["sha256"], "manifiesto": label}
        if not target.is_file():
            entry["status"] = "ausente"
        else:
            actual = sha256_file(target)
            entry["actual"] = actual
            entry["status"] = "verificado" if actual == spec["sha256"] else "modificado"
        pieces.append(entry)
    return pieces


def verify_package(package_dir):
    """Devuelve (ok, piezas) con el estado de cada archivo firmado.

    Verifica el manifiesto original y, si existe, el complementario del
    cuarto review (clip, criterios y material de anotación). Un archivo
    modificado o ausente en cualquiera de los dos invalida la comparación.
    """
    package_dir = Path(package_dir)
    manifest_path = package_dir / "manifiesto.json"
    if not manifest_path.is_file():
        raise ValueError(f"{manifest_path} no existe; no hay manifiesto que verificar")
    pieces = _verify_manifest(package_dir, manifest_path, "manifiesto.json")
    complement_path = package_dir / "manifiesto-complementario.json"
    if complement_path.is_file():
        pieces += _verify_manifest(package_dir, complement_path, "manifiesto-complementario.json")
    if not pieces:
        raise ValueError(f"{manifest_path} no declara ninguna pieza con sha256")
    ok = all(piece["status"] == "verificado" for piece in pieces)
    return ok, pieces


def main(argv=None):
    args = parse_args(argv)
    try:
        ok, pieces = verify_package(args.package_dir)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    for piece in pieces:
        print(f"{piece['status']:12} {piece['piece']}")
    if ok:
        print(f"paquete íntegro: {len(pieces)} piezas verificadas")
        return 0
    bad = [piece["piece"] for piece in pieces if piece["status"] != "verificado"]
    print(f"PAQUETE COMPROMETIDO: {len(bad)} piezas difieren del manifiesto: {', '.join(bad)}",
          file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
