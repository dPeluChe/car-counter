"""Manifiestos de origen: el paquete oficial, los auxiliares y quién acredita cada pieza.

El paquete es el primer manifiesto y su complementario. Un auxiliar puede sumar
piezas de la misma procedencia, nunca relevar una verificación ni aportar el clip.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import NamedTuple

from carcounter.calibrated_copy import same_file
from carcounter.evaluation_provenance import verify_origin_manifest
from carcounter.journey_provenance import ProvenanceError, sha256_file

COMPLEMENT_NAME = "manifiesto-complementario.json"


class OriginManifests(NamedTuple):
    package: tuple = ()
    auxiliary: tuple = ()

    @property
    def paths(self):
        return (*self.package, *self.auxiliary)


def load_manifest(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("piezas") or {}, dict):
        raise ProvenanceError(f"{path} no es un manifiesto de piezas")
    return data


def plan_manifests(origin_manifests):
    """Separa paquete y auxiliares; el complementario entra siempre que exista."""
    given = [str(path) for path in origin_manifests or []]
    if not given:
        return OriginManifests()
    package = [given[0]]
    complement = Path(given[0]).with_name(COMPLEMENT_NAME)
    if complement.exists() and not same_file(complement, given[0]):
        package.append(str(complement))
    auxiliary = []
    for path in given[1:]:
        if not any(same_file(path, known) for known in package + auxiliary):
            auxiliary.append(path)
    return OriginManifests(tuple(package), tuple(auxiliary))


def hashed_pieces(manifest):
    return {name: entry["sha256"] for name, entry in (manifest.get("piezas") or {}).items()
            if isinstance(entry, dict) and entry.get("sha256")}


def piece_paths(manifests):
    """Toda pieza nombrada por un manifiesto, con huella o sin ella."""
    return [Path(path).parent / name for path in manifests.paths
            for name in load_manifest(path).get("piezas") or {}]


def _check_origin(manifests, path, status, inputs):
    """El complementario y los auxiliares deben ser del mismo paquete que el principal."""
    main, manifest = load_manifest(manifests.package[0]), load_manifest(path)
    parent = manifest.get("complemento_de")
    if path in manifests.package:
        same = (parent in (None, Path(manifests.package[0]).name)
                and manifest.get("paquete") in (None, main.get("paquete")))
    else:
        same = inputs <= set(status["verificados"]) or (
            bool(main.get("paquete")) and manifest.get("paquete") == main["paquete"])
    if not same:
        raise ProvenanceError(
            f"el manifiesto {path} no acredita la misma procedencia que {manifests.package[0]}")


def verify_manifests(manifests, base_package, base_observations):
    """Verifica todos los manifiestos y registra cuál acredita cada pieza."""
    if not manifests.package:
        return None
    inputs = {Path(base_package).name, Path(base_observations).name}
    verified, absent, sources = {}, {}, []
    for index, path in enumerate(manifests.paths):
        status = verify_origin_manifest(
            path, base_package, base_observations, require_inputs=index == 0)
        if index:
            _check_origin(manifests, path, status, inputs)
        digests = hashed_pieces(load_manifest(path))
        sources.append({"path": path, "sha256": sha256_file(path),
                        "rol": "paquete" if path in manifests.package else "auxiliar"})
        for names, target in ((status["verificados"], verified), (status["ausentes"], absent)):
            for name in names:
                target.setdefault((name, digests[name]), []).append(path)
    return {
        "path": manifests.package[0],
        "schema_version": load_manifest(manifests.package[0]).get("schema_version"),
        "manifiestos": sources,
        "verificados": sorted({name for name, _digest in verified}),
        "ausentes": sorted({name for name, digest in absent if (name, digest) not in verified}),
        "piezas": [{"pieza": name, "sha256": digest, "manifiestos": paths}
                   for (name, digest), paths in sorted(verified.items())],
    }
