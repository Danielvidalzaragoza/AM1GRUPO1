"""servidor.py -- servidor local de la interfaz (solo escucha en 127.0.0.1).

Sirve la página (interfaz/web) y una pequeña API JSON:
  GET  /api/estado            GMAT, plugin y Claude Code disponibles
  GET  /api/scripts           scripts de PEI_2 y los guardados
  GET  /api/script?ruta=...   texto de un script
  POST /api/plantilla         formulario -> script
  POST /api/claude            petición (+ script actual, errores) -> script de Claude
  POST /api/ejecutar          script -> ejecución en GmatConsole + datos para dibujar
  POST /api/guardar           guarda el script en interfaz/scripts
  POST /api/abrir_gmat        abre el script en la interfaz gráfica de GMAT
  POST /api/paralelo          inicia una campaña en paralelo (variantes del script) -> {id}
  GET  /api/paralelo?id=...   avance y resultados de la campaña
  POST /api/paralelo/cancelar cancela la campaña
  GET  /textura/<nombre>      texturas de GMAT (Tierra, Luna...)
"""
from __future__ import annotations

import json
import mimetypes
import os
import socket
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import claude_gmat, esfuerzo, motor, plantilla

WEB = Path(__file__).resolve().parent / "web"
TEXTURAS_PERMITIDAS = {"ModifiedBlueMarble.jpg", "ModifiedBlueMarble_night.jpg",
                       "Moon_HermesCelestiaMotherlode.jpg"}
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")


class Manejador(BaseHTTPRequestHandler):
    server_version = "PEI2-GMAT/1.0"

    def log_message(self, fmt, *args):          # solo errores en la consola
        if args and str(args[1] if len(args) > 1 else "").startswith(("4", "5")):
            sys.stderr.write("[interfaz] " + fmt % args + "\n")

    # ---------------------------------------------------------------- envío
    def _enviar(self, codigo: int, cuerpo: bytes, tipo: str, cache: bool = False):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
        self.end_headers()
        self.wfile.write(cuerpo)

    def _json(self, datos, codigo: int = 200):
        cuerpo = json.dumps(datos, ensure_ascii=False, allow_nan=False, default=str).encode("utf-8")
        self._enviar(codigo, cuerpo, "application/json; charset=utf-8")

    def _fichero(self, ruta: Path, cache: bool = False):
        if not ruta.is_file():
            return self._json({"error": "no encontrado"}, 404)
        tipo = mimetypes.guess_type(ruta.name)[0] or "application/octet-stream"
        if tipo.startswith("text/") or tipo.endswith("javascript"):
            tipo += "; charset=utf-8"
        self._enviar(200, ruta.read_bytes(), tipo, cache)

    def _cuerpo(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0:
            return {}
        return json.loads(self.rfile.read(n).decode("utf-8"))

    def _origen_local(self) -> bool:
        """Evita que otra web abierta en el navegador llame a la API."""
        origen = self.headers.get("Origin")
        if not origen:
            return True
        return urlparse(origen).hostname in ("127.0.0.1", "localhost")

    # ---------------------------------------------------------------- GET
    def do_GET(self):
        url = urlparse(self.path)
        ruta = unquote(url.path)
        try:
            if ruta in ("/", "/index.html"):
                return self._fichero(WEB / "index.html")
            if ruta.startswith("/web/"):
                p = (WEB / ruta[len("/web/"):]).resolve()
                if WEB not in p.parents:
                    return self._json({"error": "ruta no permitida"}, 403)
                return self._fichero(p, cache=ruta.startswith("/web/vendor/"))
            if ruta.startswith("/textura/"):
                nombre = ruta[len("/textura/"):]
                if nombre not in TEXTURAS_PERMITIDAS:
                    return self._json({"error": "textura no permitida"}, 403)
                return self._fichero(motor.TEXTURAS / nombre, cache=True)
            if ruta == "/api/estado":
                est = motor.estado()
                est["claude"] = claude_gmat.encontrar_cli() is not None
                est["nucleos"] = os.cpu_count() or 1
                return self._json(est)
            if ruta == "/api/scripts":
                return self._json(motor.lista_scripts())
            if ruta == "/api/script":
                q = parse_qs(url.query)
                return self._json({"texto": motor.leer_script(q.get("ruta", [""])[0])})
            if ruta == "/api/paralelo":
                return self._json(esfuerzo.estado(parse_qs(url.query).get("id", [""])[0]))
            if ruta == "/favicon.ico":
                return self._enviar(204, b"", "image/x-icon")
            return self._json({"error": "no encontrado"}, 404)
        except Exception as e:                       # noqa: BLE001
            traceback.print_exc()
            return self._json({"error": str(e)}, 500)

    # ---------------------------------------------------------------- POST
    def do_POST(self):
        if not self._origen_local():
            return self._json({"error": "origen no permitido"}, 403)
        ruta = urlparse(self.path).path
        try:
            d = self._cuerpo()
            if ruta == "/api/plantilla":
                return self._json({"script": plantilla.crear_script(d)})
            if ruta == "/api/claude":
                return self._json(claude_gmat.generar(
                    d.get("peticion", ""), d.get("script", ""), d.get("errores") or None,
                    d.get("resultados", ""), d.get("historial") or None,
                    d.get("modelo") or "sonnet"))
            if ruta == "/api/ejecutar":
                res = motor.ejecutar(d.get("script", ""), d.get("nombre") or "mision")
                if res.get("gbs"):                   # cifras de esfuerzo computacional de esta ejecución
                    res["esfuerzo"] = esfuerzo.resumen(res["gbs"], res.get("segundos"))
                return self._json(res)
            if ruta == "/api/paralelo":
                return self._json(esfuerzo.iniciar(d.get("script", ""), d.get("opciones") or {}))
            if ruta == "/api/paralelo/cancelar":
                return self._json(esfuerzo.cancelar(d.get("id", "")))
            if ruta == "/api/guardar":
                return self._json({"ruta": motor.guardar_script(d.get("script", ""),
                                                                d.get("nombre") or "mision")})
            if ruta == "/api/abrir_gmat":
                return self._json(motor.abrir_en_gmat(d.get("script", ""), d.get("nombre") or "mision"))
            return self._json({"error": "no encontrado"}, 404)
        except Exception as e:                       # noqa: BLE001
            traceback.print_exc()
            return self._json({"ok": False, "error": f"{type(e).__name__}: {e}"}, 500)


def puerto_libre(preferido: int = 8765) -> int:
    for p in range(preferido, preferido + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    return 0


def arrancar(puerto: int = 0) -> tuple[ThreadingHTTPServer, str]:
    servidor = ThreadingHTTPServer(("127.0.0.1", puerto or puerto_libre()), Manejador)
    servidor.daemon_threads = True
    url = f"http://127.0.0.1:{servidor.server_address[1]}/"
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    return servidor, url
