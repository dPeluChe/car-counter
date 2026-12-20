#!/usr/bin/env python3
"""Comprueba que las dos pasadas se anotaron sobre el clip oficial.

Solo lee. Compara el registro que dejó cada pasada con la huella del paquete e
imprime el valor para ``referencia.clip_sha256`` de los criterios firmados.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from carcounter.calibrated_copy import same_file
from carcounter.evaluation_clip import RECORD_SUFFIX, expected_clip_sha


def check_passes(passes, origin_manifest):
    """(huella oficial, avisos); un registro ausente o de otro video es error."""
    if same_file(*passes):
        raise ValueError("las dos pasadas son el mismo archivo")
    expected, warnings = expected_clip_sha(origin_manifest=origin_manifest), []
    for annotation in passes:
        if not Path(annotation).is_file():
            raise ValueError(f"falta la pasada {annotation}")
        record = Path(str(annotation) + RECORD_SUFFIX)
        if not record.is_file():
            raise ValueError(f"{annotation} no tiene registro de clip ({record.name})")
        data = json.loads(record.read_text(encoding="utf-8"))
        if data.get("sha256") != expected:
            raise ValueError(f"{annotation} se anotó sobre otro clip")
        if data.get("procedencia") == "declarada":
            reason = (data.get("migracion") or {}).get("motivo") or "sin motivo"
            warnings.append(f"{annotation}: huella declarada después de anotar ({reason})")
    return expected, warnings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("passes", nargs=2, metavar="PASADA", help="referencia-pasada-N.csv")
    parser.add_argument("--origin-manifest", required=True, help="manifiesto.json del paquete")
    args = parser.parse_args(argv)
    try:
        digest, warnings = check_passes(args.passes, args.origin_manifest)
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    for warning in warnings:
        print(f"aviso: {warning}", file=sys.stderr)
    print(f"referencia.clip_sha256: {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
