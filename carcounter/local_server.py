"""Base de las páginas locales: solo 127.0.0.1 y solo peticiones de su propia página."""
import json
import re
import webbrowser
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

JSON, MAX_BODY = "application/json", 1_000_000
CHUNK = 1 << 20
WEB = Path(__file__).resolve().parent / "web"
KINDS = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8"}


class LocalHandler(BaseHTTPRequestHandler):
    """Las subclases definen ``get(path, query)`` y ``post(path, body)``; ``upload`` si aceptan otro tipo."""
    accepts = {JSON: MAX_BODY}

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

    def send_web(self, name):
        page = WEB / name
        self.send(page.read_bytes(), KINDS[page.suffix])

    def send_script(self, path):
        """JavaScript de carcounter/web por su nombre; cualquier otra ruta no existe."""
        if path[1:] not in {script.name for script in WEB.glob("*.js")}:
            return self.not_found()
        self.send_web(path[1:])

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

    def _target(self):
        url = urlparse(self.path)
        return url.path, {key: values[0] for key, values in parse_qs(url.query).items()}

    def _get(self):
        self.get(*self._target())

    def _post(self):
        # Exigir un tipo declarado obliga a otras páginas a pedir permiso CORS, que aquí nunca se da
        kind = self.headers.get("Content-Type", "").split(";")[0]
        if kind not in self.accepts:
            return self.send({"error": "tipo de contenido no admitido"}, status=415)
        size = int(self.headers.get("Content-Length") or 0)
        if not 0 < size <= self.accepts[kind]:
            return self.send({"error": "tamaño inválido"}, status=413)
        body = self.rfile.read(size)
        if kind != JSON:
            return self.upload(*self._target(), body)
        body = json.loads(body)
        if not isinstance(body, dict):
            raise ValueError("se espera un objeto JSON")
        self.post(self.path, body)

    def not_found(self):
        self.send({"error": "no existe"}, status=404)

    def send_video(self, video):
        """MP4 por rangos: sin ellos el navegador no puede saltar de cuadro."""
        size = Path(video).stat().st_size
        wanted = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        start = int(wanted[1]) if wanted else 0
        end = min(int(wanted[2]), size - 1) if wanted and wanted[2] else size - 1
        if start > end:
            return self.send(b"", "video/mp4", 416, [("Content-Range", f"bytes */{size}")])
        self.send_response(206 if wanted else 200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if wanted:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        with open(video, "rb") as stream:
            stream.seek(start)
            left = end - start + 1
            while left > 0 and (chunk := stream.read(min(CHUNK, left))):
                self.wfile.write(chunk)
                left -= len(chunk)


def add_server_args(parser):
    parser.add_argument("--port", type=int, default=0, help="Puerto local; por defecto uno libre")
    parser.add_argument("--no-browser", action="store_true", help="No abrir el navegador")


def serve(server, title, note="", *, browser=True, fragment=""):
    """Anuncia la dirección, abre la página y atiende hasta Ctrl+C."""
    url = f"http://127.0.0.1:{server.server_address[1]}/{fragment}"
    print(f"{title} en {url}\n{note}Ctrl+C para cerrar", flush=True)
    if browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
