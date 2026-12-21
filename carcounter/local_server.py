"""Base de las páginas locales: solo 127.0.0.1 y solo peticiones de su propia página."""
import json
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

MAX_BODY = 1_000_000


class LocalHandler(BaseHTTPRequestHandler):
    """Las subclases definen ``get(path, query)`` y ``post(path, body)``."""

    def log_message(self, *_):
        pass

    def send(self, body, kind="application/json", status=200, headers=()):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _run(self, action):
        port = self.server.server_address[1]
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return self.send({"error": "origen no permitido"}, status=403)
        try:
            action()
        except ConnectionError:
            self.close_connection = True
        except (ValueError, OSError, KeyError) as error:
            self.send({"error": str(error)}, status=400)

    def do_GET(self):
        self._run(self._get)

    def do_POST(self):
        self._run(self._post)

    def _get(self):
        url = urlparse(self.path)
        self.get(url.path, {key: values[0] for key, values in parse_qs(url.query).items()})

    def _post(self):
        # Exigir JSON obliga a otras páginas a pedir permiso CORS, que aquí nunca se da
        if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            return self.send({"error": "se espera JSON"}, status=415)
        size = int(self.headers.get("Content-Length") or 0)
        if not 0 < size <= MAX_BODY:
            return self.send({"error": "tamaño inválido"}, status=413)
        body = json.loads(self.rfile.read(size))
        if not isinstance(body, dict):
            raise ValueError("se espera un objeto JSON")
        self.post(self.path, body)

    def not_found(self):
        self.send({"error": "no existe"}, status=404)
