import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from espectro import CFG, FAMILIES, clean_row, decide, indicators, macro_policy
from medicion import events, summarize


def sample(n=700):
    dates=pd.bdate_range("2023-01-02",periods=n)
    c=pd.Series(100*np.exp(np.cumsum(np.random.default_rng(2).normal(.0005,.016,n))),index=dates)
    return pd.DataFrame(dict(Close=c,Open=c,High=c*1.01,Low=c*.99,Volume=1e6))


class Spectrum(unittest.TestCase):
    def test_causal_and_capped(self):
        p=sample()
        f=indicators(p,p.Close)
        pd.testing.assert_frame_equal(f.iloc[:450],indicators(p.iloc[:450],p.Close.iloc[:450]))
        for fam in FAMILIES:
            self.assertTrue(f[fam].dropna().between(0,CFG["family_caps"][fam]).all())
        self.assertTrue((f.entry==(f.score.ge(70)&~f.extended)).all())
        self.assertTrue((f.exit==f.score.lt(50)).all())
        for i in range(300,len(f)):
            if 50<=f.score.iloc[i]<70:
                self.assertEqual(f.active.iloc[i],f.active.iloc[i-1])

    def test_earnings_does_not_change_score(self):
        p=sample()
        f=indicators(p,p.Close)
        row=clean_row(f[f.entry].iloc[-1])
        a,b=decide(row,{"sessions":4}),decide(row,{"sessions":5})
        self.assertEqual(a["score_decision"],b["score_decision"])
        self.assertAlmostEqual(a["size_factor"],b["size_factor"]*.5)
        self.assertTrue(a["entry"])
        self.assertLess(decide(row)["size_factor"],b["size_factor"])

    def test_risk(self):
        up=dict(price=105,ma50=100)
        down=dict(price=98,ma50=100)
        calm=dict(price=16,ma50=19)
        self.assertEqual([macro_policy(a,b,calm)["factor"] for a,b in
                          [(up,up),(up,down),(down,down)]],[1,.5,.25])

    def test_measures_open_and_suppression(self):
        p=sample()
        f=indicators(p,p.Close)
        f["onset"]=False
        f.loc[f.index[-7],"onset"]=True
        rows=list(events(f,p,p))
        self.assertEqual([x[1] for x in rows],[5])
        self.assertAlmostEqual(rows[0][3],100*(p.Close.iloc[-2]/p.Open.iloc[-6]-1))
        self.assertLess(rows[0][2],rows[0][3])
        self.assertEqual(summarize(rows*29),[])
        self.assertEqual(summarize(rows*30)[0]["count"],30)
        self.assertFalse(list(events(f,p.drop(p.index[-5]),p)))

    def test_oversold_needs_turn_and_size_depends_on_sma200(self):
        for base,weak in [(50,True),(110,False)]:
            p=sample()
            p.iloc[:,:4]=100.
            p.iloc[-45:-15,:4]=base+20.
            for n in range(14):
                p.iloc[-15+n,:4]=base+18-n
            p.iloc[-1,:4]=base+6.
            p.High+=.2
            p.Low-=.2
            f=indicators(p,p.Close)
            self.assertFalse(f.rebound.iloc[-2])
            self.assertTrue(f.rebound.iloc[-1])
            self.assertEqual(f.weak.iloc[-1],weak)
            decision=decide(clean_row(f.iloc[-1]),{"sessions":10})
            self.assertEqual(decision["max_hold"],5 if weak else None)
            self.assertEqual(decision["size_factor"],.35 if weak else .65)
            self.assertAlmostEqual(decision["stop_distance"],f.atr14.iloc[-1]*(1.25 if weak else 2),places=4)
            self.assertEqual(decision["entry"],decision["score_decision"]>=70)
            self.assertFalse(indicators(p,p.Close,False).rebound.any())

    def test_extension_keeps_attractiveness(self):
        p=sample()
        f=indicators(p,p.Close)
        a=clean_row(f[f.extended & (f.score>=70)].iloc[-1])
        result=decide(a,{"sessions":7})
        self.assertEqual(result['score_decision'],a['score'])
        self.assertEqual(result['signal'],'ESPERAR RETROCESO')
        self.assertEqual(result['size_factor'],.5)
        self.assertFalse(result['entry'])
