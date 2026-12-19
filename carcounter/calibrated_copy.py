"""Guardado protegido de copias calibradas del perfil de conteo."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile

from carcounter.access_calibration import compare_access_profiles
from carcounter.app_config import AppConfig
from carcounter.config_io import load_config


class CalibrationSaveError(ValueError):
    """Destino prohibido o verificación fallida; el original queda intacto."""


def same_file(path_a, path_b):
    """Mismo archivo incluidas rutas equivalentes y enlaces duros o simbólicos."""
    a, b = Path(path_a), Path(path_b)
    try:
        if a.resolve() == b.resolve():
            return True
    except OSError:
        pass
    try:
        return a.exists() and b.exists() and os.path.samefile(a, b)
    except OSError:
        return False


def save_calibrated_copy(config_after, destination, *, original_path, rows, frame_size,
                         comparison_valid):
    """Valida en un temporal y reemplaza el destino solo tras la verificación.

    ``comparison_valid`` distingue certificar una comparación válida de guardar
    una copia pendiente de comprobar. Nunca escribe en el perfil original.
    """
    destination = Path(destination)
    if original_path and same_file(destination, original_path):
        raise CalibrationSaveError(
            "El destino es el perfil original; elige otro archivo para la copia calibrada")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", suffix=".json",
                prefix=destination.stem + "-", dir=str(destination.parent), delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(config_after, stream, indent=2)
        reopened = load_config(temporary)
        errors = AppConfig.from_dict(reopened).validate()
        roundtrip = compare_access_profiles(config_after, reopened, rows, frame_size=frame_size)
        roundtrip_different = bool(roundtrip["different"])
    except (OSError, ValueError, KeyError) as error:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        raise CalibrationSaveError(f"No se pudo verificar la copia: {error}") from error
    if errors or roundtrip_different:
        temporary.unlink(missing_ok=True)
        details = []
        if errors:
            details.append("errores de validación: " + "; ".join(errors))
        if roundtrip_different:
            details.append("la comparación tras reabrir difiere")
        raise CalibrationSaveError(
            "La copia no superó la verificación y no se guardó: " + "; ".join(details))
    os.replace(temporary, destination)
    return {
        "path": str(destination),
        "certified": bool(comparison_valid),
        "roundtrip_invalidated_by": list(roundtrip.get("invalidated_by") or []),
    }
