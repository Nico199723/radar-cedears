"""Presentation cadence must match the advertised Argentina schedule."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class RefreshScheduleTest(unittest.TestCase):
    def test_exact_weekday_half_hours(self):
        workflow = (ROOT / '.github/workflows/actualizar.yml').read_text()
        crons = re.findall(r'cron: "([^"]+)"', workflow)
        self.assertEqual(crons, ['30 13-21 * * 1-5', '0 14-21 * * 1-5'])
        self.assertNotIn('timezone:', workflow)
        # Exercise the UTC -> Argentina conversion, not just literal cron strings.
        local_minutes = []
        for expression in crons:
            minute, hours, dom, month, weekday = expression.split()
            self.assertEqual((dom, month, weekday), ('*', '*', '1-5'))
            first, last = map(int, hours.split('-'))
            local_minutes.extend((hour - 3) * 60 + int(minute)
                                 for hour in range(first, last + 1))
        self.assertEqual(sorted(local_minutes), list(range(630, 1111, 30)))
        self.assertIn('Cada 30 min · 10:30–18:30 ARG · lunes a viernes',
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
