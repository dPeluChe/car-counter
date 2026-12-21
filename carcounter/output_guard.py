"""Ninguna salida puede caer sobre un insumo, ni por enlace simbólico o duro."""

from __future__ import annotations

import os
import secrets
import shutil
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


def _check_targets(targets):
    for target in targets:
        if target.is_dir() or (target.exists() and not target.is_file()):
            raise IsADirectoryError(f"el destino {target} no es un archivo")
        if not target.parent.is_dir():
            raise FileNotFoundError(f"no existe la carpeta de {target}")


def _backup(target):
    """Copia por enlace del destino previo; sin él, reemplazar no tiene vuelta atrás."""
    if not target.exists():
        return None
    backup = target.with_name(f".{target.name}-{secrets.token_hex(8)}.prev")
    try:
        os.link(target, backup)
    except OSError:
        shutil.copy2(target, backup)
    return backup


def publish_texts(texts):
    """Escribe todo en temporales y al final reemplaza los destinos.

    Reemplazar el nombre no toca el contenido de otro archivo que estuviera
    enlazado a él. Si un reemplazo falla, los anteriores se revierten: o se
    publican todos o queda lo que había (octavo review).
    """
    targets = [Path(target) for target in texts]
    _check_targets(targets)
    pending, backups, done = [], {}, []
    try:
        for target, text in zip(targets, texts.values()):
            with tempfile.NamedTemporaryFile(
                    "w", encoding="utf-8", dir=target.parent, prefix=f".{target.name}-",
                    suffix=".tmp", delete=False) as stream:
                pending.append((Path(stream.name), target))
                stream.write(text)
        umask = os.umask(0)
        os.umask(umask)
        for temporary, target in pending:
            backups[target] = _backup(target)
            temporary.chmod(0o666 & ~umask)
            temporary.replace(target)
            done.append(target)
    except BaseException:
        for target in reversed(done):
            if backups.get(target) is not None:
                backups.pop(target).replace(target)
            else:
                target.unlink(missing_ok=True)
        raise
    finally:
        for temporary, _target in pending:
            temporary.unlink(missing_ok=True)
        for backup in backups.values():
            if backup is not None:
                backup.unlink(missing_ok=True)
