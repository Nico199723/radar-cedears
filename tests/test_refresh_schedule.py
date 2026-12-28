"""Presentation cadence must match the advertised Argentina schedule."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class RefreshScheduleTest(unittest.TestCase):
    def test_daily_close_schedule(self):
        workflow = (ROOT / '.github/workflows/actualizar.yml').read_text()
        crons = re.findall(r'cron: "([^"]+)"', workflow)
        self.assertEqual(crons, ['3 16 * * 1-5','5 21 * * 1-5'])
        self.assertNotIn('timezone:', workflow)
        self.assertEqual([int(c.split()[1])-3 for c in crons],[13,18])
        self.assertIn('cancel-in-progress: false',workflow)
        self.assertIn('git pull --rebase origin main',workflow)
        self.assertIn('radar-cierre-v3-',workflow)
        self.assertIn('13:03 y 18:05 ARG · lunes a viernes',
                      (ROOT / 'docs/index.html').read_text())

    def test_single_snapshot_identifier(self):
        source = (ROOT / 'scripts/actualizar.py').read_text()
        self.assertIn('paper_public["snapshot_id"]=result["meta"]["snapshot_id"]', source)
        self.assertIn("result['meta']['completed_at_utc']", source)

    def test_polls_all_views_and_resumes_on_return(self):
        source = (ROOT / 'docs/app.js').read_text()
        self.assertIn("if(!document.hidden)load({silent:true});},60000)", source)
        self.assertIn("addEventListener('visibilitychange'", source)
        self.assertNotIn("view==='simulador')loadPaper()", source)
