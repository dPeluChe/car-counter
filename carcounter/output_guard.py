"""Ninguna salida puede caer sobre un insumo, ni por enlace simbólico o duro."""

from __future__ import annotations

import os
import tempfile
from itertools import combinations
from pathlib import Path

from carcounter.calibrated_copy import same_file


def existing_files(directory):
    """Archivos bajo el directorio, también a través de carpetas enlazadas."""
    files, visited = [], set()
    for root, folders, names in os.walk(directory, followlinks=True):
        real = os.path.realpath(root)
        if real in visited:
            folders.clear()
            continue
        visited.add(real)
        files += [Path(root) / name for name in names]
    return files


def ensure_outputs_spare_inputs(outputs, inputs):
    sources = []
    for path in inputs:
        if path in (None, ""):
            continue
        sources += existing_files(path) if Path(path).is_dir() else [Path(path)]
    for output in outputs:
        if output in (None, ""):
            continue
        for source in sources:
            if same_file(output, source):
                raise ValueError(
                    f"la salida {output} sobrescribiría el insumo {source}; usa otro destino")


def ensure_distinct_outputs(outputs):
    for first, second in combinations([path for path in outputs if path], 2):
        if same_file(first, second):
            raise ValueError(f"las salidas {first} y {second} son el mismo archivo")


def publish_texts(texts):
    """Escribe todo en temporales y al final reemplaza los destinos.

    Reemplazar el nombre no toca el contenido de otro archivo que estuviera
    enlazado a él, y un fallo de escritura no deja salidas a medias.
    """
    pending = []
    try:
        for target, text in texts.items():
            target = Path(target)
            with tempfile.NamedTemporaryFile(
                    "w", encoding="utf-8", dir=target.parent, prefix=f".{target.name}-",
                    suffix=".tmp", delete=False) as stream:
                pending.append((Path(stream.name), target))
                stream.write(text)
        umask = os.umask(0)
        os.umask(umask)
        for temporary, target in pending:
            temporary.chmod(0o666 & ~umask)
            temporary.replace(target)
    finally:
        for temporary, _target in pending:
            temporary.unlink(missing_ok=True)
