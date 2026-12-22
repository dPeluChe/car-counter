"""Servidor local del visor de estudios."""
import json
import threading
from http.server import ThreadingHTTPServer

from carcounter import projects, viewer_data, viewer_fit, viewer_scene
from carcounter.viewer_export import Exporter
from carcounter.local_server import LocalHandler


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

    def place(self, ref, run):
        """Puntos, nombres, relación con el mapa y calles descargadas del vuelo."""
        place = viewer_data.load_place(ref, self.root)
        location = projects.project_of(ref, self.root)[1].get("location") or {}
        origin = (location.get("lat"), location.get("lon"))
        folder, _ = projects.project_of(ref, self.root)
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
            marks = json.loads(self.file(ref, run, viewer_scene.SCENE))["marks"]
            found["on_map"] = viewer_fit.streets_on_map(marks, found["georef"], found["ways"], origin)
        return found

    def align(self, ref, run, start):
        """Empate propuesto desde los recorridos; no se guarda hasta que la página lo confirma."""
        place = self.place(ref, run)
        if not place["ways"]:
            raise ValueError("este proyecto no tiene su mapa descargado: guárdalo otra vez en el paso 1")
        origin = (place["location"]["lat"], place["location"]["lon"])
        vehicles = json.loads(self.file(ref, run, viewer_scene.SCENE))["vehicles"]
        found, inside = viewer_fit.auto_align(vehicles, place["ways"], origin, viewer_data.checked_align(start))
        return {"align": found, "inside": inside}


def make_server(port=0, root=None):
    studies, exporter = Studies(root), Exporter()

    def folder_of(where):
        return viewer_scene.run_folder(where.get("ref", ""), where.get("run", ""), root) / "videos"

    class Handler(LocalHandler):
        def get(self, path, query):
            if path == "/":
                return self.send_web("viewer.html")
            if path in ("/player.js", "/viewer.js", "/viewer_scene.js", "/viewer_export.js", "/viewer_3d.js", "/viewer_models.js"):
                return self.send_web(path[1:])
            if path == "/api/catalog":
                return self.send(viewer_data.catalog(root))
            if path == "/api/progress":
                return self.send(studies.progress)
            if path == "/api/place":
                return self.send(studies.place(query.get("ref", ""), query.get("run", "")))
            if path == "/api/scene":
                return self.send(studies.file(query.get("ref", ""), query.get("run", ""), viewer_scene.SCENE))
            if path == "/api/photo":
                return self.send(studies.file(query.get("ref", ""), query.get("run", ""), viewer_scene.PHOTO), "image/jpeg")
            if path == "/api/exported":
                name = query.get("name", "")
                if not projects.valid_name(name) or not name.startswith("simulacion-"):
                    raise ValueError("nombre de video inválido")
                return self.send_video(folder_of(query) / name)
            self.not_found()

        def upload(self, path, query, image):
            if path != "/api/export-frame":
                return self.not_found()
            exporter.add(int(query["n"][0]), image)
            self.send({"ok": True})

        def post(self, path, body):
            if path == "/api/project":
                return self.send({"ref": viewer_data.save_project(body, root)})
            if path == "/api/map":
                return self.send({"ways": len(viewer_data.site_map(body.get("ref", ""), root)["ways"])})
            if path == "/api/prepare":
                return self.send(studies.prepare(body.get("ref", ""), body.get("run", "")))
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
