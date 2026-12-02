"""Daily migration preserves real ledger history and never replays 15m fills."""
import copy
import sys
import unittest
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from paper_sim import new_ledger, open_tranche
from paper_daily import process, summary, VERSION

def frames():
    f = pd.DataFrame({"Open": [100., 100., 80.], "High": [101., 101., 81.],
                      "Low": [50., 50., 79.], "Close": [100., 100., 80.]},
                     index=pd.to_datetime(["2026-12-01", "2026-12-02", "2026-12-03"]))
    return {"SPY": f, "AAA": f}

class DailyMigrationTests(unittest.TestCase):
    def state(self):
        s = new_ledger("2026-12-02", "2026-11-12T16:00:00Z")
        order = {"usa": "AAA", "ticker": "AAA", "sector": "Tech", "tranche": 1,
                 "issued_day": "2026-12-01", "budget": 120}
        self.assertTrue(open_tranche(s, order, "2026-12-02", 100))
        s["execution_mode"] = "paper-15m-v1"
        s["orders"] = [{**order, "side": "BUY", "issued_at": "2026-12-02T19:00:00Z"}]
        s["intraday_equity"] = [{"date": "2026-12-02T20:00:00Z", "equity": 2000, "cash": s["cash"]}]
        return s

    def run_daily(self, s, day="2026-12-02"):
        return process(s, frames(), [], "FAVORABLE", 18, day, day+"T22:00:00Z")

    def test_migration_keeps_cash_positions_fills_and_audit(self):
        old = self.state()
        original = copy.deepcopy(old)
        s = self.run_daily(old)
        self.assertEqual(old, original)
        self.assertEqual(s["cash"], old["cash"])
        self.assertEqual(s["fills"], old["fills"])
        self.assertEqual(s["closed_trades"], old["closed_trades"])
        self.assertEqual(s["positions"]["AAA"]["shares"], old["positions"]["AAA"]["shares"])
        self.assertEqual(s["positions"]["AAA"]["stop_usd"], old["positions"]["AAA"]["stop_usd"])
        self.assertEqual(s["created_at"], old["created_at"])
        self.assertEqual(s["execution_mode"], VERSION)
        self.assertEqual(s["orders"], [])
        self.assertEqual(s["execution_transitions"][0]["pending_orders"], old["orders"])
        self.assertEqual(s["intraday_equity"], old["intraday_equity"])

    def test_does_not_replay_transition_daily_low_and_is_idempotent(self):
        s = self.run_daily(self.state())
        again = self.run_daily(s)
        self.assertEqual(s, again)
        self.assertEqual(len(s["fills"]), 1)
        self.assertIn("AAA", s["positions"])

    def test_next_complete_session_processes_stop_once(self):
        s = self.run_daily(self.state())
        next_day = self.run_daily(s, "2026-12-03")
        self.assertEqual(len(next_day["fills"]), 2)
        self.assertEqual(next_day["positions"], {})
        self.assertEqual(next_day["fills"][-1]["date"], "2026-12-03")
        self.assertEqual(self.run_daily(next_day, "2026-12-03"), next_day)

    def test_older_daily_cut_cannot_replay_current_intraday_session(self):
        s = self.run_daily(self.state(), "2026-12-01")
        self.assertEqual(s["last_session"], "2026-12-02")
        self.assertEqual(len(s["fills"]), 1)
        self.assertEqual(len(self.run_daily(s)["fills"]), 1)

    def test_public_output_is_daily_only(self):
        s = self.run_daily(self.state())
        p = summary(s, frames())
        self.assertEqual(p["execution_mode"], VERSION)
        self.assertNotIn("intraday_equity", p)
        self.assertNotIn("intraday_status", p)
        self.assertEqual(p["valuation_session"], "2026-12-02")
        self.assertEqual(p["fills"], s["fills"])

    def test_production_does_not_download_intraday_bars(self):
        source = (Path(__file__).resolve().parents[1] / "scripts/actualizar.py").read_text()
        self.assertNotIn("from paper_intraday import", source)
        self.assertIn("process_daily(state,paper_frames", source)
