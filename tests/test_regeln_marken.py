"""regeln_verteilen.py: kaputte Regel-Marken dürfen keinen eigenen Text löschen und die Datei nicht wachsen lassen.

  python3 -I -m unittest tests.test_regeln_marken -v        (Windows: py -I -m unittest tests.test_regeln_marken -v)

Läuft nur in Testordnern: eigenes Heim (HOME, USERPROFILE), eine Kopie des Skripts, CLAUDE_CONFIG_DIR und CODEX_HOME aus.
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HIER = Path(__file__).resolve().parent.parent
ANFANG, ENDE = "<!-- REGELN:ANFANG -->", "<!-- REGELN:ENDE -->"


class Wegwerf(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp(prefix="regeln-marken-")).resolve()
        self.addCleanup(shutil.rmtree, self.t, True)
        self.heim = self.t / "heim"
        (self.heim / ".claude").mkdir(parents=True)
        self.o = self.t / "zentrale"
        self.o.mkdir()
        shutil.copy(HIER / "regeln_verteilen.py", self.o / "regeln_verteilen.py")
        (self.o / "REGELN.md").write_text("# Regeln\n\n## Sprache\n- Deutsch.\n", encoding="utf-8")
        self.env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CONFIG_DIR", "CODEX_HOME")}
        self.env.update(HOME=str(self.heim), USERPROFILE=str(self.heim))
        self.datei = self.heim / ".claude" / "CLAUDE.md"

    def verteilen(self, *args):
        r = subprocess.run([sys.executable, "-B", str(self.o / "regeln_verteilen.py"), *args], env=self.env, cwd=self.t,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertNotIn("Traceback", r.stderr, r.stderr)
        return r

    def kopien(self):
        return sorted(p.name for p in self.datei.parent.glob("CLAUDE.md.vor-zentrale-*"))


class KaputteMarken(Wegwerf):
    def test_ende_fehlt_zweiter_lauf_loescht_keinen_text(self):
        alt = f"A\n{ANFANG}\nalter Block\nB eigener Text\n"
        roh = b"\xef\xbb\xbf" + alt.replace("\n", "\r\n").encode("utf-8")
        self.datei.write_bytes(roh)
        for _ in range(2):
            r = self.verteilen()
        self.assertIn("B eigener Text", self.datei.read_text(encoding="utf-8"))
        self.assertEqual(self.datei.read_bytes(), roh)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("kaputt", r.stdout)

    def test_anfangs_marke_als_zitat_loescht_keinen_text(self):
        self.datei.write_text(f"A: die Regeln stehen nach `{ANFANG}`.\nB eigener Text\n{ANFANG}\nalter Block\n{ENDE}\nC\n",
                              encoding="utf-8")
        r = self.verteilen()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        neu = self.datei.read_text(encoding="utf-8")
        for zeile in (f"A: die Regeln stehen nach `{ANFANG}`.", "B eigener Text", "C"):
            self.assertIn(zeile, neu)
        self.assertNotIn("alter Block", neu)
        self.assertIn("- Deutsch.", neu)

    def test_anfang_fehlt_oder_vertauscht_datei_waechst_nicht(self):
        for name, alt in (("vertauscht", f"A\n{ENDE}\nx\n{ANFANG}\nB\n"), ("anfang fehlt", f"A\nalter Block\n{ENDE}\nB\n"),
                          ("zwei Anfänge", f"{ANFANG}\nX\n{ANFANG}\nY\n{ENDE}\nB\n")):
            with self.subTest(name):
                self.datei.write_text(alt, encoding="utf-8")
                for _ in range(3):
                    r = self.verteilen()
                    self.assertEqual(r.returncode, 1, r.stdout)
                self.assertEqual(self.datei.read_text(encoding="utf-8"), alt)
                self.assertNotIn("Fertig.", r.stdout)

    def test_pruefen_und_weg_melden_kaputte_marken(self):
        alt = f"A\n{ANFANG}\nalter Block\nB\n"
        self.datei.write_text(alt, encoding="utf-8")
        for args in (("--pruefen",), ("--weg",)):
            with self.subTest(args):
                r = self.verteilen(*args)
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn("kaputt", r.stdout)
                self.assertEqual(self.datei.read_text(encoding="utf-8"), alt)

    def test_marke_in_eigenen_regeln_wird_gemeldet_statt_verteilt(self):
        (self.o / "REGELN.lokal.md").write_text(f"- So sieht der Block aus:\n\n    {ANFANG}\n", encoding="utf-8")
        self.datei.write_text("A\n", encoding="utf-8")
        for _ in range(2):
            r = self.verteilen()
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertIn("kaputt", r.stdout)
        self.assertEqual(self.datei.read_text(encoding="utf-8"), "A\n")

    def test_anleitung_ohne_utf8_bleibt_unveraendert(self):
        roh = f"A eigener Text äöü\n{ANFANG}\nalt\n{ENDE}\n".encode("utf-16")
        self.datei.write_bytes(roh)
        r = self.verteilen()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("keine UTF-8-Datei", r.stdout)
        self.assertEqual(self.datei.read_bytes(), roh)

    def test_veraltet_nennt_datei_mit_kaputten_marken(self):
        """Die ACHTUNG-Zeile im Client fragt veraltet(); kaputte Marken zählen dort als veraltet statt als Absturz."""
        spec = importlib.util.spec_from_file_location("regeln_marken_test", self.o / "regeln_verteilen.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        self.datei.write_text(f"A\n{ANFANG}\nB\n", encoding="utf-8")
        m.ziele = lambda: [self.datei]
        self.assertEqual(m.veraltet(), [self.datei])
        self.datei.write_bytes("A äöü\n".encode("utf-16"))
        self.assertEqual(m.veraltet(), [self.datei], "keine UTF-8-Datei: auch veraltet, kein Absturz")
        (self.o / "REGELN.lokal.md").write_text(f"{ENDE}\n", encoding="utf-8")
        self.assertEqual(m.veraltet(), [self.datei], "Marke in den eigenen Regeln: kein Absturz")


class Gegenfaelle(Wegwerf):
    def test_ohne_marken_wird_angehaengt_mit_kopie_und_zweiter_lauf_ist_aktuell(self):
        self.datei.write_text("A eigener Text\n", encoding="utf-8")
        r = self.verteilen()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        neu = self.datei.read_text(encoding="utf-8")
        self.assertTrue(neu.startswith("A eigener Text\n"))
        self.assertEqual((neu.count(ANFANG), neu.count(ENDE)), (1, 1))
        self.assertEqual(len(self.kopien()), 1)
        r = self.verteilen()
        self.assertIn("aktuell:  " + str(self.datei), r.stdout)
        self.assertEqual(self.datei.read_text(encoding="utf-8"), neu)

    def test_zitat_ohne_block_wird_angehaengt_mit_kopie(self):
        self.datei.write_text(f"A: siehe `{ANFANG}`.\n", encoding="utf-8")
        r = self.verteilen()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.kopien()), 1, "eigener Text ohne Block: erst eine Kopie daneben")
        self.assertIn(f"A: siehe `{ANFANG}`.", self.datei.read_text(encoding="utf-8"))

    def test_eingerueckte_marken_werden_ersetzt_nicht_doppelt(self):
        self.datei.write_text(f"A\n  {ANFANG}\nalter Block\n\t{ENDE}  \nB\n", encoding="utf-8")
        for _ in range(2):
            self.assertEqual(self.verteilen().returncode, 0)
        neu = self.datei.read_text(encoding="utf-8")
        self.assertNotIn("alter Block", neu)
        self.assertEqual((neu.count(ANFANG), neu.count(ENDE)), (1, 1))
        self.assertTrue(neu.startswith("A\n") and neu.endswith("\nB\n"), neu[-40:])

    def test_ein_paar_wird_ersetzt_und_weg_traegt_aus(self):
        self.datei.write_text(f"A\n\n{ANFANG}\nalter Block\n{ENDE}\n\nB\n", encoding="utf-8")
        self.assertEqual(self.verteilen().returncode, 0)
        neu = self.datei.read_text(encoding="utf-8")
        self.assertNotIn("alter Block", neu)
        self.assertIn("- Deutsch.", neu)
        self.assertTrue(neu.startswith("A\n") and neu.endswith("\nB\n"))
        self.assertEqual(self.verteilen("--weg").returncode, 0)
        self.assertEqual(self.datei.read_text(encoding="utf-8"), "A\nB\n")


if __name__ == "__main__":
    unittest.main()
