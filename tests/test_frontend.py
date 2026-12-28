"""Controles y contenido del radar."""
import shutil
import subprocess
import unittest
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"


class FrontendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (DOCS / "index.html").read_text(encoding="utf-8")
        cls.js = (DOCS / "app.js").read_text(encoding="utf-8")
        cls.css = (DOCS / "style.css").read_text(encoding="utf-8")

    def test_hold_esperar_filter_unifies_old_options(self):
        self.assertIn('<option value="esperar">Mantener o esperar</option>', self.html)
        self.assertNotIn('<option value="mantener">', self.html)
        self.assertIn("if(s.includes('MANTENER'))return 'esperar'", self.js)

    def test_labels_come_from_data(self):
        self.assertIn("const signalLabel=s=>s", self.js)
        self.assertNotIn("s==='ESPERAR MACRO'", self.js)
        self.assertIn("signalLabel(s||'SIN DATOS')", self.js)

    def test_no_market_humor_section(self):
        self.assertNotIn('Humor de mercado', self.html)
        self.assertNotIn('market-humor', self.html + self.css)
        self.assertNotIn('martin-card', self.html + self.css)

    def test_no_quote_rotation(self):
        self.assertNotIn('martinQuotes', self.js)
        self.assertNotIn('showMartinQuote', self.js)
        self.assertNotIn('martinNext', self.html + self.js)

    @unittest.skipUnless(shutil.which("node"), "Node.js no disponible")
    def test_javascript_has_valid_syntax(self):
        subprocess.run(["node", "--check", str(DOCS / "app.js")],
                       check=True, capture_output=True, text=True)


if __name__ == "__main__":
    unittest.main()
