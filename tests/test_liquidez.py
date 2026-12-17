import csv
import io
import json
import math
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"scripts"))
import liquidez as panel
import liquidez_fuentes as sources
import liquidez_modelo as model
import liquidez_manual as manual

CFG = sources.read(ROOT/"config/liquidez.json")
NOW = datetime(2026, 12, 16, 22, tzinfo=timezone.utc)


def fixture(name, *args):
    # Datos sintéticos exclusivamente en el directorio temporal de prueba.
    idx = pd.bdate_range("2021-11-01", NOW.date())
    if name in sources.MONTHLY:
        idx = pd.date_range("2021-10-01", "2026-10-01", freq="MS")
    if name in sources.WEEKLY:
        idx = idx[idx.weekday == 2]
    if name.startswith("BAML"):
        idx = idx[idx >= pd.Timestamp("2023-12-17")]
    if name in sources.FX:
        idx = pd.DatetimeIndex([pd.Timestamp(CFG["fx_date"])])
    t = np.arange(len(idx))
    x = 1 + .05*np.sin(t/(5 + sum(map(ord, name)) % 19)) + t*.00015
    base = {"WALCL": 7000000, "WTREGEN": 850000, "WRESBAL": 2900000,
            "TLAACBW027SBOG": 27000, "RRPONTSYD": 30, "SOFR": 4.0, "IORB": 4.0,
            "BAMLH0A3HYC": 8, "BAMLH0A1HYBB": 2, "M2SL": 21000, "M2_EU": 16000,
            "M2_CN": 300000, "M2_JP": 1200000, "DEXCHUS": 7, "DEXJPUS": 150,
            "DEXUSEU": 1.1}.get(name, 4 if name in sources.RATES else 100)
    meta = {"source": "Test", "last": str(idx[-1].date())}
    if name == "DX-Y.NYB":
        meta["quoted_at"] = NOW.isoformat()
    return pd.Series(x * base, index=idx), meta


class ModelTests(unittest.TestCase):
    def test_thresholds_and_neutral(self):
        for value, band in [(19.9, 0), (20, 1), (40, 2), (60, 3), (80, 3), (80.1, 4)]:
            self.assertEqual(model.regime(value)["band"], band)
        self.assertIsNone(model.regime(100)["distance"])
        self.assertEqual(model.regime(25)["neutral"], 15)

    def test_penalty_is_one_sided_capped_and_additive(self):
        z = dict.fromkeys(CFG["weights"], 0)
        self.assertEqual(model.score_one(z, -20, 19, CFG)["score"], 50)
        self.assertAlmostEqual(model.score_one(z, 0, 10, CFG)["score"], 47.9)
        z.update(hy=1, net=2)
        s = model.score_one(z, 100, 0, CFG)
        self.assertEqual(s["reserve_cost"], 5.2)
        self.assertAlmostEqual(s["score"], 50+sum(r["pts"] for r in s["contributions"]), places=3)
        self.assertLess(s["blocks"]["risk"]["z"], 0)
        self.assertLess(s["score"], s["before"])

    def test_net_units_reserves_and_ice_history(self):
        dataset = {k: fixture(k)[0] for k in sources.MODEL}
        v = model.liquidity(dataset, CFG)
        last = {k: s.iloc[-1] for k, s in dataset.items()}
        self.assertAlmostEqual(v["units"]["net_level"],
            (last["WALCL"] - last["WTREGEN"])/1000-last["RRPONTSYD"], places=4)
        self.assertAlmostEqual(v["units"]["cushion"],
            (last["WRESBAL"]/1000+last["RRPONTSYD"])/last["TLAACBW027SBOG"]*100, places=4)
        self.assertEqual(v["month"], "2026-10")
        self.assertLess(v["history"][0]["weeks"], 150)
        self.assertGreaterEqual(v["history"][-1]["weeks"], 150)
        self.assertGreaterEqual(len(v["history"]), 52)
        self.assertEqual(len(v["contributions"]), 11)
        self.assertLessEqual(v["ago13"]["date"], "2026-09-16")

    def test_wilder_seed_smoothing_and_flat_market(self):
        p = pd.Series([44.34,44.09,44.15,43.61,44.33,44.83,45.10,45.42,45.84,
                       46.08,45.89,46.03,45.61,46.28,46.28,46.00])
        self.assertAlmostEqual(model.wilder(p).iloc[0], 70.4641, places=3)
        self.assertAlmostEqual(model.wilder(p).iloc[1], 66.2496, places=3)
        for diff, expected in [(1, 100), (0, 50), (-1, 0)]:
            self.assertEqual(model.wilder(pd.Series(np.arange(18)*diff)).iloc[-1], expected)

    def test_curves_use_common_date_and_asof_holiday(self):
        idx = pd.bdate_range("2026-06-01","2026-12-16").drop(pd.Timestamp("2026-12-09"))
        rates = {k: pd.Series(4., index=idx) for k in sources.RATES}
        rates["DGS5"].iloc[:-2] = 4.5
        rates["DGS5"].iloc[-2:] = 3.96
        out = model.curves(rates)["rows"][0]
        self.assertEqual((out["level"], out["week"], out["quarter"]), (-4, -54, -54))
        self.assertIn("Se invirtió", out["state"])
        self.assertEqual(out["since"], "2026-12-15")

    def test_relative_neutral_and_strength(self):
        idx = pd.bdate_range("2025-02-01","2026-12-16")
        market = pd.Series(100., index=idx)
        self.assertEqual(model.relative(market, market)["rs"], 50)
        rising = np.exp((np.arange(len(idx))/len(idx))**2)*market
        self.assertEqual(model.relative(rising, market)["rs"], 100)

    def test_event_expiry_and_unknown_are_distinct_from_zero(self):
        d = date(2026, 12, 16)
        for n, expected in [(-1, 50), (0, 52), (90, 52), (91, 50)]:
            self.assertEqual(manual.projection(50, 1e11, d, d+timedelta(days=n), CFG), expected)
        self.assertIsNone(manual.projection(50, None, d, d, CFG))
        self.assertEqual(manual.projection(1, -1e11, d, d, CFG), 0)


class PipelineTests(unittest.TestCase):
    @patch.dict("os.environ", {"FRED_API_KEY": ""})
    def test_fred_vintage_and_treasury_fallback(self):
        raw = "observation_date,WALCL_20261216\n2026-12-02,123\n2026-12-09,456"
        with patch.object(sources, "fetch", side_effect=[TimeoutError(), raw]):
            s, meta = sources.fred("WALCL", "2026-12-06", "2026-12-16")
        self.assertEqual(s.tolist(), [456])
        self.assertIn("ALFRED", meta["source"])
        xml = """<feed xmlns:m="urn:test"><m:properties><NEW_DATE>2026-12-16T00:00:00</NEW_DATE>
            <BC_3MONTH>4.1</BC_3MONTH><BC_2YEAR>4.2</BC_2YEAR><BC_5YEAR>4.3</BC_5YEAR>
            <BC_10YEAR>4.4</BC_10YEAR><BC_30YEAR>4.5</BC_30YEAR></m:properties></feed>"""
        with patch.object(sources, "fetch", side_effect=[TimeoutError(), TimeoutError(), xml]):
            s, meta = sources.fred("DGS10", "2026-01-01", "2026-12-16")
        self.assertEqual(s.tolist(), [4.4])
        self.assertIn("Tesoro", meta["source"])

    def test_daily_candle_time_does_not_replace_quote_time(self):
        price = {"meta":{"symbol":"DX-Y.NYB", "regularMarketPrice":101.5,
                         "regularMarketTime":int(NOW.timestamp())},
                 "timestamp":[int(NOW.timestamp())-9000],
                 "indicators":{"quote":[{"close":[101]}]}}
        s, meta = sources.yahoo_chart({"chart":{"result":[price]}}, "DX-Y.NYB")
        self.assertEqual(s.iloc[-1], 101.5)
        self.assertEqual(datetime.fromisoformat(meta["quoted_at"]), NOW)

    def test_cache_refresh_follows_friday(self):
        cache = {"last":"2026-12-09", "checked":"2026-12-11"}
        self.assertFalse(sources.due("WALCL", cache, pd.Timestamp("2026-12-16"), ""))
        self.assertTrue(sources.due("WALCL", cache, pd.Timestamp("2026-12-18"), ""))
        self.assertTrue(sources.due("VIXCLS", cache, pd.Timestamp("2026-12-16"), ""))

    def test_failure_keeps_last_good_module_and_retries(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            base = Path(tmp)
            for name in ("config", "data"):
                (base/name).symlink_to(ROOT/name, target_is_directory=True)
            with patch.object(panel, "load_one", side_effect=fixture):
                result = panel.run(base, NOW, offline=True)
            self.assertTrue(all(x["available"] and not x["stale"] for x in result["modules"].values()))
            target = base/"docs/data/liquidez.json"
            before = target.read_bytes()
            def broken(name, *args):
                if name in ("VIXCLS", "XLP"):
                    raise TimeoutError("clave privada")
                return fixture(name)
            with patch.object(panel, "load_one", side_effect=broken):
                second = panel.run(base, NOW+timedelta(days=1), offline=True)
            self.assertEqual(target.read_bytes(), before)
            self.assertTrue(second["modules"]["liquidez"]["stale"])
            self.assertFalse(second["modules"]["curvas"]["stale"])
            self.assertTrue(second["modules"]["agenda"]["stale"])
            self.assertNotIn("clave privada", json.dumps(second))
            self.assertEqual(second["modules"]["fuerza"]["issues"], ["XLP"])
            self.assertIn("XLP", sources.read(base/"docs/data/fuerza.json")["values"])

    def test_manual_coverage_does_not_fill_empty_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/"bonos.csv"
            with (ROOT/"data/bonos_ia.csv").open() as f:
                rows = list(csv.reader(f))
            rows[1][3:] = ["100","2026-12-10","104","2026-12-11","108","si"]
            rows[2][3:] = ["110","2026-12-10","110","2026-12-11","110","no"]
            rows[3][3:] = ["999","2026-12-10","120","2026-12-11","",""]
            with p.open("w") as f:
                csv.writer(f).writerows(rows)
            result = manual.bonds(p, NOW.date(), CFG)
            self.assertEqual(result["total"]["delta"], 4)
            self.assertEqual(result["total"]["day"], 2)
            self.assertEqual(result["wider"], 1)
            self.assertEqual(result["no_trade"], 1)
            self.assertEqual(result["total"]["covered"], 2)
            rows[3][6] = "2026-12-14"
            with p.open("w") as f:
                csv.writer(f).writerows(rows)
            with self.assertRaises(ValueError):
                manual.bonds(p, NOW.date(), CFG)
