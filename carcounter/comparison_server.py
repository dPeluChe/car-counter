"""Servidor local de la página que compara una pasada humana con el sistema."""
from http.server import ThreadingHTTPServer

from carcounter.count_server import FPS
from carcounter.local_server import LocalHandler


def make_server(comparison, video, port=0):
    class Handler(LocalHandler):
        def get(self, path, _query):
            if path == "/":
                return self.send_web("compare_counts.html")
            if path == "/player.js":
                return self.send_web("player.js")
            if path == "/api/state":
                return self.send({**comparison.state(), "fps": FPS})
            if path == "/video":
                return self.send_video(video)
            self.not_found()

        def post(self, path, body):
            if path == "/api/note":
                return self.send({**comparison.note(body), "fps": FPS})
            self.not_found()

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
