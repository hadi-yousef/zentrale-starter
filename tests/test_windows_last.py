"""Viele Agenten gegen eine Zentrale unter Windows: Ersetzen mit offenen Lesern, langsame Antwort beim Prüfen."""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

WURZEL = Path(__file__).resolve().parents[1]


def laden(name, datei):
    spec = importlib.util.spec_from_file_location(name, WURZEL / datei)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


sys.path.insert(0, str(WURZEL))
sys.path.insert(0, str(WURZEL / "zentrale"))
hub = laden("hub_windows_last", "zentrale/hub.py")
client = laden("client_windows_last", "zentrale_client.py")


class ErsetzenMitLesern(unittest.TestCase):
    """Unter Windows scheitert das Ersetzen mit WinError 5, solange ein Leser die Datei offen hat."""

    def ersetzen_scheitert(self, mal):
        echt = Path.replace
        zaehler = {"n": 0}

        def replace(selbst, ziel):
            zaehler["n"] += 1
            if zaehler["n"] <= mal:
                raise PermissionError(13, "Zugriff verweigert (Leser hat die Datei offen)")
            return echt(selbst, ziel)

        return mock.patch.object(Path, "replace", replace), zaehler

    def test_windows_wiederholt_bis_es_klappt(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "wuensche.json"
            patch, zaehler = self.ersetzen_scheitert(3)
            with patch, mock.patch.object(hub, "WINDOWS", True), mock.patch.object(hub.time, "sleep"):
                hub.json_schreiben(p, {"a": 1})
            self.assertEqual(p.read_text(encoding="utf-8"), '{"a": 1}')
            self.assertEqual(zaehler["n"], 4)
            self.assertFalse(p.with_name(p.name + ".tmp").exists())

    def test_windows_gibt_nach_der_frist_auf(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "wuensche.json"
            patch, _ = self.ersetzen_scheitert(10_000)
            with patch, mock.patch.object(hub, "WINDOWS", True), mock.patch.object(hub.time, "sleep"):
                with self.assertRaises(PermissionError):
                    hub.json_schreiben(p, {"a": 1})

    def test_ohne_windows_keine_wiederholung(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "wuensche.json"
            patch, zaehler = self.ersetzen_scheitert(1)
            with patch, mock.patch.object(hub, "WINDOWS", False):
                with self.assertRaises(PermissionError):
                    hub.json_schreiben(p, {"a": 1})
            self.assertEqual(zaehler["n"], 1)


class LangsameZentrale(unittest.TestCase):
    def test_zeitueberschreitung_beim_pruefen_beendet_den_befehl_nicht(self):
        class Langsam:
            url = "http://127.0.0.1:1"

            def get(self, pfad, timeout=None):
                raise TimeoutError("timed out")

        with mock.patch.dict(sys.modules, {"regeln_verteilen": mock.Mock(veraltet=lambda: [])}):
            client.pruefen(Langsam())   # vorher: TimeoutError, und jeder Befehl endete mit Exit 1


class Warteschlange(unittest.TestCase):
    def test_server_nimmt_viele_verbindungen_an(self):
        text = (WURZEL / "zentrale" / "app.py").read_text(encoding="utf-8")
        self.assertTrue("ThreadingHTTPServer.request_queue_size = 64" in text, "Warteschlange fehlt in app.py")


if __name__ == "__main__":
    unittest.main()
