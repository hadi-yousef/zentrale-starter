"""Geschützte Aufrufe gegen einen lokalen HTTP-Testdienst."""
import http.server
import importlib.util
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

WURZEL = Path(__file__).resolve().parents[1]


def laden(name, datei):
    spec = importlib.util.spec_from_file_location(name, WURZEL / datei)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


class GeschuetzteAufrufe(unittest.TestCase):
    def test_direkt_ohne_proxy_und_umleitung(self):
        aufrufe = []
        testwert = "nur-testdaten"

        class Dienst(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.rfile.read(int(self.headers.get("Content-Length", 0)))
                aufrufe.append(self.path)
                if self.path.startswith("/umleiten/"):
                    self.send_response(302)
                    self.send_header("Location", "/ziel")
                    self.end_headers()
                elif self.headers.get("Authorization") == "Bearer " + testwert:
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b'{"ok": true}')
                else:
                    self.send_error(403)

            do_POST = do_GET

            def log_message(self, *args):
                pass

        with http.server.HTTPServer(("127.0.0.1", 0), Dienst) as srv, tempfile.TemporaryDirectory() as tmp:
            thread = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.02})
            thread.start()
            try:
                basis = "http://%s:%d" % srv.server_address
                # Ein Proxy-Aufruf an diesen Dienst hätte eine absolute URL als Anfragepfad.
                proxy = {"http_proxy": basis, "no_proxy": ""}
                with mock.patch.dict(os.environ, proxy), mock.patch.object(urllib.request, "proxy_bypass", return_value=False):
                    client = laden("starter_client", "zentrale_client.py")
                    setup = laden("starter_einrichten", "einrichten.py")
                    melder = laden("starter_melder", "melder/melder.py")
                    ziel = Path(tmp) / "beleg"

                    def datei(url):
                        client.Zentrale(url, testwert).finanz_eingang_holen(1, ziel)
                        return json.loads(ziel.read_bytes())

                    wege = (
                        ("/api/ich", lambda u: client.Zentrale(u, testwert).get("/api/ich")),
                        ("/api/finanzen/eingang/1/datei", datei),
                        ("/api/test", lambda u: json.loads(setup.holen(u + "/api/test", testwert)[1])),
                        ("/api/geraete/melden", lambda u: melder.schicken({"zentrale": u, "schluessel": testwert}, {})),
                    )
                    for pfad, abruf in wege:
                        with self.subTest(pfad=pfad, fall="direkt"):
                            aufrufe.clear()
                            self.assertEqual(abruf(basis), {"ok": True})
                            self.assertEqual(aufrufe, [pfad])
                        with self.subTest(pfad=pfad, fall="umleitung"), mock.patch.dict(os.environ, {"no_proxy": "*"}), mock.patch.object(urllib.request, "proxy_bypass", return_value=True):
                            aufrufe.clear()
                            ziel.write_bytes(b"vorher")
                            with self.assertRaises((urllib.error.HTTPError, client.Fehler)) as fehler:
                                abruf(basis + "/umleiten")
                            if isinstance(fehler.exception, urllib.error.HTTPError):
                                fehler.exception.close()
                            self.assertIn("302", str(fehler.exception))
                            self.assertEqual(aufrufe, ["/umleiten" + pfad])
                            self.assertEqual(ziel.read_bytes(), b"vorher")
            finally:
                srv.shutdown()
                thread.join()
