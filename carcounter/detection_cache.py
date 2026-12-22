from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3


def file_digest(path):
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def cache_signature(cfg, detector_backend, use_sahi, variant="base", start_frame=1):
    if detector_backend == "rfdetr" and cfg["model_path"].endswith(".pt"):
        raise ValueError("La caché RF-DETR requiere pesos explícitos .pth del detector utilizado")
    signature = {
        "version": 1,
        "video_sha256": file_digest(cfg["video_path"]),
        "model_sha256": file_digest(cfg["model_path"]),
        "detector": detector_backend, "variant": variant,
        "imgsz": cfg["imgsz"], "inference_roi": cfg["settings"].get("inference_roi"),
        "effective_conf": cfg["effective_conf"], "use_sahi": use_sahi,
        "sahi": {key: cfg[key] for key in ("sahi_slice_w", "sahi_slice_h", "sahi_overlap", "sahi_nms")}
                if use_sahi else None,
    }
    # Solo se agrega al empezar después del frame 1 para no invalidar cachés existentes
    if use_sahi:
        signature["sahi_input_color"] = "RGB"
    if start_frame != 1:
        signature["start_frame"] = start_frame
    return signature


def _open_readonly(path):
    return closing(sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True))


def cache_metadata(path):
    """(firma, cuadros) de una caché; 0 cuadros si quedó incompleta."""
    with _open_readonly(path) as db:
        metadata = dict(db.execute("SELECT key, value FROM metadata"))
    return json.loads(metadata.get("signature", "{}")), int(metadata.get("complete", 0))


def cache_notes(path):
    """Equipo, fecha y avisos del barrido; vacío en cachés anteriores."""
    with _open_readonly(path) as db:
        row = db.execute("SELECT value FROM metadata WHERE key = 'notes'").fetchone()
    return json.loads(row[0]) if row else {}


def cache_start_frame(path):
    return cache_metadata(path)[0].get("start_frame", 1)


def iter_raw_detections(path):
    """(cuadro, detecciones) sin filtrar ni exigir firma; para contar usa DetectionCacheReader."""
    with _open_readonly(path) as db:
        for number, raw in db.execute("SELECT number, detections FROM frames"):
            yield number, json.loads(raw)


class DetectionCacheWriter:
    def __init__(self, path, signature, *, resume=False, notes=None):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if not resume:
            with path.open("xb"):
                pass
        self.connection = sqlite3.connect(path)
        self.notes, self.last_mark = dict(notes or {}), None
        try:
            self.frames = self._resume(signature) if resume else self._create(signature)
        except Exception:
            self.connection.close()
            raise

    def _create(self, signature):
        self.connection.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        self.connection.execute("CREATE TABLE frames (number INTEGER PRIMARY KEY, detections TEXT NOT NULL)")
        self.connection.execute("INSERT INTO metadata VALUES ('signature', ?)", (json.dumps(signature),))
        self._put("notes", self.notes)
        self.connection.commit()
        return 0

    def _put(self, key, value):
        self.connection.execute("INSERT OR REPLACE INTO metadata VALUES (?, ?)", (key, json.dumps(value)))

    def _resume(self, signature):
        metadata = dict(self.connection.execute("SELECT key, value FROM metadata"))
        if "complete" in metadata or json.loads(metadata["signature"]) != json.loads(json.dumps(signature)):
            raise ValueError("El avance guardado es de otro tramo, video, modelo o perfil")
        count, last = self.connection.execute("SELECT count(*), coalesce(max(number), 0) FROM frames").fetchone()
        if count != last:
            raise ValueError("El avance guardado tiene cuadros faltantes")
        stored = json.loads(metadata.get("notes", "{}"))
        if stored.get("frames") != self.notes.get("frames"):
            if "frames" not in stored:
                raise ValueError("El avance guardado es de una versión anterior y no se puede continuar: usa otro nombre")
            raise ValueError(f"El avance guardado es de un tramo de {stored['frames']} cuadros: usa otro nombre")
        self.notes, self.last_mark = stored, json.loads(metadata.get("last_mark", "null"))
        return last

    def write(self, number, detections, mark=None):
        """mark identifica la imagen del cuadro, para comprobar al reanudar que se retoma en el mismo."""
        if number != self.frames + 1:
            raise ValueError("La caché requiere frames consecutivos desde 1")
        self.connection.execute("INSERT INTO frames VALUES (?, ?)",
                                (number, json.dumps(detections, allow_nan=False)))
        if mark is not None:
            self.last_mark = mark
            self._put("last_mark", mark)
        self.frames = number
        if number % 60 == 0:
            self.connection.commit()

    def close(self, complete=False):
        if complete:
            self._put("notes", self.notes)
            self.connection.execute("INSERT INTO metadata VALUES ('complete', ?)", (str(self.frames),))
        self.connection.commit()
        self.connection.close()


class DetectionCacheReader:
    def __init__(self, path, signature):
        self.connection = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
        try:
            metadata = dict(self.connection.execute("SELECT key, value FROM metadata"))
            if "complete" not in metadata:
                raise ValueError("Caché incompleta: repite la grabación")
            cached = json.loads(metadata["signature"])
            expected = dict(signature)
            minimum = expected.pop("effective_conf")
            cached_minimum = cached.pop("effective_conf")
            if cached != expected or minimum < cached_minimum:
                raise ValueError("Caché incompatible: video, modelo, ROI, resolución, SAHI o confianza distintos")
            self.frames = int(metadata["complete"])
            if self.frames < 1:
                raise ValueError("Caché sin frames")
            count, first, last = self.connection.execute("SELECT count(*), min(number), max(number) FROM frames").fetchone()
            if count != self.frames or (count and (first != 1 or last != count)):
                raise ValueError("Caché con frames faltantes")
            self.minimum = minimum
        except Exception:
            self.connection.close()
            raise

    def read(self, number):
        row = self.connection.execute("SELECT detections FROM frames WHERE number = ?", (number,)).fetchone()
        if row is None:
            raise ValueError(f"Frame {number} ausente de la caché")
        return [det for det in json.loads(row[0]) if det["conf"] >= self.minimum]

    def close(self):
        self.connection.close()
