"""Servidor local del visor de estudios."""
import json
import threading
from functools import lru_cache
from http.server import ThreadingHTTPServer

from carcounter import projects, study_report, vehicle_tags, viewer_data, viewer_fit, viewer_scene, viewer_times
from carcounter.viewer_export import Exporter
from carcounter.local_server import LocalHandler


@lru_cache(maxsize=2)
def _read_scene(path, _changed):
    """Pesa varios MB y se consulta en cada ajuste del mapa; quien la usa no la modifica."""
    return json.loads(path.read_text(encoding="utf-8"))


class Studies:
    def __init__(self, root=None):
        self.root = root
        self._lock, self.progress = threading.Lock(), {}

    def _report(self, step, percent=None):
        self.progress = {"step": step, "percent": percent}

    def prepare(self, ref, run):
        with self._lock:
            try:
                viewer_scene.prepare(ref, run, self.root, self._report)
            finally:
                self.progress = {}
        return {"ok": True}

    def file(self, ref, run, name):
        return (viewer_scene.run_folder(ref, run, self.root) / "visor" / name).read_bytes()

    def scene(self, ref, run):
        path = viewer_scene.run_folder(ref, run, self.root) / "visor" / viewer_scene.SCENE
        return _read_scene(path, path.stat().st_mtime_ns)

    def place(self, ref, run):
        """Puntos, nombres, relación con el mapa y calles descargadas del vuelo."""
        place = viewer_data.load_place(ref, self.root)
        folder, project = projects.project_of(ref, self.root)
        location = project.get("location") or {}
        origin = (location.get("lat"), location.get("lon"))
        found = {**place, "location": location, "georef": None, "on_map": {}, "problem": "", "ways": []}
        if (folder / viewer_data.MAP_FILE).is_file():
            saved = viewer_data.site_map(ref, self.root)
            found.update(ways=saved["ways"], monuments=saved.get("monuments", []))
        try:
            found["georef"] = viewer_data.georeference(place["points"], origin)
        except ValueError as error:
            found["problem"] = str(error)
        if not found["georef"] and place["align"] and origin[0] is not None:
            found["georef"] = viewer_data.aligned(place["align"])
        if found["georef"] and found["ways"]:
            marks = self.scene(ref, run)["marks"]
            found["on_map"] = viewer_fit.streets_on_map(marks, found["georef"], found["ways"], origin)
        return found

    def times(self, ref, run):
        return viewer_times.measure(self.scene(ref, run), self.place(ref, run)["georef"])

    def look(self, ref, run, track):
        """Tres recortes del vehículo tal como se ven en el video."""
        folder = viewer_scene.run_folder(ref, run, self.root)
        record = json.loads((folder / projects.RUN_FILE).read_text(encoding="utf-8"))
        return vehicle_tags.crops(folder, viewer_scene.POSITIONS, record["video"], int(track))

    def tag(self, ref, run, track, tag):
        """La etiqueta se guarda aunque el video no esté a la mano; entonces queda sin recortes."""
        folder, views, note = viewer_scene.run_folder(ref, run, self.root), (), ""
        if int(track) not in {vehicle["id"] for vehicle in self.scene(ref, run)["vehicles"]}:
            raise ValueError("ese vehículo no está en el análisis")
        if tag:
            try:
                views = self.look(ref, run, track)
            except ValueError as error:
                note = f"Etiqueta guardada sin recortes: {error}."
        return {"tags": vehicle_tags.save(folder, int(track), tag, views), "note": note}

    def align(self, ref, run, start):
        """Empate propuesto desde los recorridos; no se guarda hasta que la página lo confirma."""
        place = self.place(ref, run)
        if not place["ways"]:
            raise ValueError("este proyecto no tiene su mapa descargado: guárdalo otra vez en el paso 1")
        origin = (place["location"]["lat"], place["location"]["lon"])
        vehicles = self.scene(ref, run)["vehicles"]
        found, inside = viewer_fit.auto_align(vehicles, place["ways"], origin, viewer_data.checked_align(start))
        return {"align": found, "inside": inside}


def make_server(port=0, root=None):
    studies, exporter, pictures = Studies(root), Exporter(), {}

    def folder_of(where):
        return viewer_scene.run_folder(where.get("ref", ""), where.get("run", ""), root) / "videos"

    class Handler(LocalHandler):
        accepts = {**LocalHandler.accepts, "image/jpeg": 12_000_000}

        def get(self, path, query):
            if path == "/":
                return self.send_web("viewer.html")
            if path == "/api/catalog":
                return self.send(viewer_data.catalog(root))
            if path == "/api/progress":
                return self.send(studies.progress)
            if path == "/api/place":
                return self.send(studies.place(query.get("ref", ""), query.get("run", "")))
            if path == "/api/times":
                return self.send(studies.times(query.get("ref", ""), query.get("run", "")))
            if path == "/api/scene":
                return self.send(studies.file(query.get("ref", ""), query.get("run", ""), viewer_scene.SCENE))
            if path == "/api/photo":
                return self.send(studies.file(query.get("ref", ""), query.get("run", ""), viewer_scene.PHOTO), "image/jpeg")
            if path == "/api/tags":
                folder = viewer_scene.run_folder(query.get("ref", ""), query.get("run", ""), root)
                return self.send({"tags": vehicle_tags.load(folder), "names": vehicle_tags.TAGS})
            if path == "/api/look":
                views = studies.look(query.get("ref", ""), query.get("run", ""), query.get("id", ""))
                return self.send(vehicle_tags.picture(views), "image/jpeg")
            if path == "/api/report":
                name = query.get("name", "")
                if not projects.valid_name(name) or not name.startswith("reporte-"):
                    raise ValueError("nombre de reporte inválido")
                page = folder_of(query).parent / "reportes" / name
                return self.send(page.read_bytes(), "text/html; charset=utf-8")
            if path == "/api/exported":
                name = query.get("name", "")
                if not projects.valid_name(name) or not name.startswith("simulacion-"):
                    raise ValueError("nombre de video inválido")
                return self.send_video(folder_of(query) / name)
            self.send_script(path)

        def upload(self, path, query, image):
            if path == "/api/report-image":
                pictures[query.get("name", "")] = image
                return self.send({"ok": True})
            if path != "/api/export-frame":
                return self.not_found()
            exporter.add(int(query["n"]), image)
            self.send({"ok": True})

        def post(self, path, body):
            if path == "/api/project":
                return self.send({"ref": viewer_data.save_project(body, root)})
            if path == "/api/map":
                return self.send({"ways": len(viewer_data.site_map(body.get("ref", ""), root)["ways"])})
            if path == "/api/prepare":
                return self.send(studies.prepare(body.get("ref", ""), body.get("run", "")))
            if path == "/api/report":
                made = {name: pictures.pop(name) for name in ("portada", "recorridos") if name in pictures}
                where = body.get("ref", ""), body.get("run", "")
                page = study_report.build(*where, made, studies.times(*where), root)
                return self.send({"path": str(page), "name": page.name})
            if path == "/api/tag":
                return self.send(studies.tag(body.get("ref", ""), body.get("run", ""), body.get("id", ""), body.get("tag") or ""))
            if path == "/api/align":
                return self.send(studies.align(body.get("ref", ""), body.get("run", ""), body.get("align")))
            if path == "/api/export":
                action = body.get("action")
                if action == "start":
                    exporter.start(folder_of(body))
                elif action == "finish":
                    video = exporter.finish()
                    return self.send({"path": str(video), "name": video.name})
                else:
                    exporter.cancel()
                return self.send({"ok": True})
            if path == "/api/place":
                viewer_data.save_place(body.get("ref", ""), body, root)
                return self.send(studies.place(body["ref"], body.get("run", "")))
            self.not_found()

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
