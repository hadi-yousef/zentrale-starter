"""regeln_verteilen.py: Der Prüflauf (--pruefen) schreibt nichts, auch nicht REGELN.ziele.txt bei --ziel.

  python3 -I -m unittest tests.test_regeln_pruefen_ziel -v        (Windows: py -I -m unittest tests.test_regeln_pruefen_ziel -v)

Läuft nur in Testordnern: eigenes Heim (HOME, USERPROFILE), eine Kopie des Skripts, CLAUDE_CONFIG_DIR und CODEX_HOME aus.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HIER = Path(__file__).resolve().parent.parent


class PruefenMitZiel(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp(prefix="regeln-pruefen-")).resolve()
        self.addCleanup(shutil.rmtree, self.t, True)
        self.heim = self.t / "heim"
        self.heim.mkdir()
        self.o = self.t / "zentrale"
        self.o.mkdir()
        shutil.copy(HIER / "regeln_verteilen.py", self.o / "regeln_verteilen.py")
        (self.o / "REGELN.md").write_text("# Regeln\n\n## Sprache\n- Deutsch.\n", encoding="utf-8")
        self.env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CONFIG_DIR", "CODEX_HOME")}
        self.env.update(HOME=str(self.heim), USERPROFILE=str(self.heim))
        self.ziel = self.t / "zweiter" / "AGENTS.md"
        self.liste = self.o / "REGELN.ziele.txt"

    def verteilen(self, *args):
        return subprocess.run([sys.executable, "-B", str(self.o / "regeln_verteilen.py"), *args], env=self.env, cwd=self.t,
                              capture_output=True, text=True, encoding="utf-8", errors="replace")

    def test_pruefen_mit_ziel_merkt_nichts_und_prueft_das_ziel(self):
        r = self.verteilen("--pruefen", "--ziel", str(self.ziel))
        self.assertFalse(self.liste.exists(), "der Prüflauf darf REGELN.ziele.txt nicht anlegen")
        self.assertIn("veraltet: " + str(self.ziel), r.stdout, "das Ziel gehört trotzdem in diesen Prüflauf")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertFalse(self.ziel.exists())
        self.assertNotIn("gemerkt:", r.stdout)

    def test_pruefen_mit_ordner_als_ziel_bricht_ab(self):
        (self.t / "zweiter").mkdir()
        r = self.verteilen("--pruefen", "--ziel", str(self.t / "zweiter"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("kein Ordner", r.stderr)
        self.assertFalse(self.liste.exists())

    def test_gegenfall_ohne_pruefen_wird_das_ziel_gemerkt_und_beschrieben(self):
        r = self.verteilen("--ziel", str(self.ziel))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.liste.read_text(encoding="utf-8").splitlines(), [str(self.ziel)])
        self.assertIn("- Deutsch.", self.ziel.read_text(encoding="utf-8"))
        r = self.verteilen("--pruefen")
        self.assertIn("aktuell:  " + str(self.ziel), r.stdout, "gemerkt: auch der nächste Lauf ohne --ziel kennt es")


if __name__ == "__main__":
    unittest.main()
