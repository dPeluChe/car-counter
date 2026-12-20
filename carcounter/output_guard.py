"""Ninguna salida puede caer sobre un insumo, ni por enlace simbólico o duro."""

from __future__ import annotations

import os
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
