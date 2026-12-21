#!/usr/bin/env python3
"""Comprueba que las dos pasadas se anotaron sobre el clip oficial.

Solo lee. Cada pasada debe estar cerrada, con el contenido que selló el
anotador y sobre el clip del paquete. Imprime el valor para
``referencia.clip_sha256`` de los criterios firmados. No prueba que las
anotaran dos personas distintas: eso lo firma el revisor.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from carcounter.annotation_seal import check_closed
from carcounter.annotation_store import load_annotations
from carcounter.calibrated_copy import same_file
from carcounter.evaluation_clip import expected_clip_sha, segment_bounds
from carcounter.independent_evaluation import read_reference
from carcounter.journey_render import load_journey_package


def _package_bounds(origin_manifest):
    """Límites del paquete junto al manifiesto, calculados como en la evaluación."""
    package = Path(origin_manifest).with_name("recorridos.json")
    if not package.is_file():
        return {}
    try:
        return segment_bounds(load_journey_package(package))
    except (OSError, ValueError) as error:
        raise ValueError(f"no se pudo leer el paquete {package}: {error}") from error


def check_passes(passes, origin_manifest):
    """(huella oficial, avisos); cualquier duda sobre una pasada es error."""
    if same_file(*passes):
        raise ValueError("las dos pasadas son el mismo archivo")
    expected, warnings, contents = expected_clip_sha(origin_manifest=origin_manifest), [], set()
    bounds = _package_bounds(origin_manifest)
    for annotation in passes:
        if not Path(annotation).is_file():
            raise ValueError(f"falta la pasada {annotation}")
        try:
            vehicles = load_annotations(annotation)
        except (KeyError, UnicodeDecodeError, ValueError) as error:
            raise ValueError(f"{annotation} no se puede leer como pasada: {error}") from error
        if not vehicles:
            raise ValueError(f"{annotation} no tiene vehículos anotados")
        data = check_closed(annotation)
        try:
            read_reference(annotation, **bounds)
        except ValueError as error:
            raise ValueError(f"{annotation} no la acepta el evaluador: {error}") from error
        if data.get("sha256") != expected:
            raise ValueError(f"{annotation} se anotó sobre otro clip")
        contents.add(data["csv_sha256"])
        if data.get("procedencia") == "declarada":
            reasons = [(data.get("migracion") or {}).get("motivo")] + [
                change.get("motivo") for change in data.get("cambios_declarados") or []]
            detail = "; ".join(reason for reason in reasons if reason) or "sin motivo"
            warnings.append(f"{annotation}: contenido o huella declarados ({detail})")
        if data.get("migracion_contenido"):
            warnings.append(f"{annotation}: sello de contenido declarado "
                            f"({data['migracion_contenido']['motivo']})")
    if len(contents) == 1:
        raise ValueError("las dos pasadas tienen exactamente el mismo contenido: no son independientes")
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
