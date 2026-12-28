import sys
import unittest
from pathlib import Path
import pandas as pd

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from cartera import process,summary
from paper_sim import new_ledger
from espectro import CFG

D=list(pd.bdate_range('2026-12-01',periods=13).strftime('%Y-%m-%d'))


def run(s,n,rows=None,quotes=None,lo=99,hi=101,factor=1,cfg=CFG):
    f=pd.DataFrame(dict(Open=100.,High=101.,Low=99.,Close=100.),index=pd.to_datetime(D[:n]))
    f.iloc[-1,1:3]=[hi,lo]
    frames={x:f for x in ['SPY','AAA','BBB','CCC','PSQ','DDD']}
    return process(s,frames,rows or [],factor,D,D[n],D[n] if quotes else None,quotes,cfg)


def row(sym='AAA'):
    return dict(usa=sym,ticker=sym,liquid=True,fresh=True,entry=True,sector="Tech",
        score_decision=75,kind="retroceso",size_factor=1,signal="COMPRA",stop_distance=4,
        tp_r=2,max_hold=None,data=dict(price=100,exit=False))


class Simulation(unittest.TestCase):
    def setUp(self):
        self.book=new_ledger(D[0],D[0])

    def test_intraday_once_no_morning_stop(self):
        s=run(self.book,2,[row()])
        self.assertFalse(s['positions'])
        q={'AAA':dict(at=D[2]+'T16:00:00Z',date=D[2],price=100)}
        s=run(run(s,2,quotes=q),2,quotes=q)
        self.assertEqual(len(s['fills']),1)
        self.assertEqual(s['fills'][0]['price_usd'],100.25)
        s=run(s,3,lo=80)
        self.assertIn('AAA',s['positions'])
        s=run(s,4,[row()],lo=85,hi=120)
        self.assertEqual(s['closed_trades'][0]['reason'],'STOP ATR')
        self.assertFalse(s['orders'])
        self.assertEqual(s['cooldown_until']['AAA'],D[6])
        self.assertEqual(s['fills'][1]['kind'],'retroceso')
        self.assertLess(s['closed_trades'][0]['r'],-1)
        self.assertGreater(sum(s['charges'].values()),0)

    def test_caps_and_no_duplicate(self):
        s=run(self.book,2,[row(x) for x in ['AAA','BBB','CCC','DDD','PSQ']])
        s=run(run(s,3),3)
        self.assertLessEqual(sum(p["shares"]*p["last_mark"] for p in s['positions'].values()),700.01)
        self.assertTrue(all(p["spent"]<=320.01 for p in s["positions"].values()))
        self.assertEqual(len(s['positions']),len(s['fills']))
        self.assertEqual(len(s['equity_history']),3)
        small=run(run(self.book,2,[row()],factor=.25),3)
        self.assertAlmostEqual(small['positions']['AAA']['initial_risk'],4)
        self.assertEqual(len(run(self.book,2,[dict(row(),liquid=False)])['orders']),0)

    def test_open_and_sell_next_open(self):
        cfg=dict(CFG,execution='open')
        s=run(self.book,2,[row()],cfg=cfg)
        s=run(s,3,[dict(row(),entry=False,score_decision=48,data=dict(exit=True))],cfg=cfg)
        self.assertIn('AAA',s['positions'])
        s=run(s,4,lo=70,cfg=cfg)
        self.assertEqual(s['closed_trades'][0]['reason'],'Salida por puntaje')
        self.assertEqual(s['fills'][-1]['date'],D[3])

    def test_migration_hedge_summary(self):
        self.book["orders"]=[dict(usa='SHOP',tranche=2)]
        s=run(self.book,2,[row('PSQ')])
        self.assertEqual(len(s['cancelled']),1)
        s=run(s,3)
        p=summary(s,{'SPY':pd.DataFrame(dict(Close=100.),index=pd.to_datetime(D))})
        self.assertEqual(p['spy_equity'],2000)
        self.assertAlmostEqual(p['core_pnl'],0)
        self.assertLess(p['hedge_pnl'],0)
        self.assertGreater(p['turnover_pct'],0)
        self.assertTrue(p['positions'][0]['hedge'])

    def test_closed_kinds_need_thirty_comparable_trades(self):
        s=run(self.book,2)
        frames={'SPY':pd.DataFrame(dict(Close=100.),index=pd.to_datetime(D))}
        s["closed_trades"]=[dict(usa="AAA",kind="rebote",r=-1.2,return_pct=-2,pnl_usd=-1)]*29
        s["closed_trades"].append(dict(usa="SH",kind="rebote",r=2,return_pct=4,pnl_usd=2))
        self.assertEqual(summary(s,frames)['by_kind'],[])
        s["closed_trades"].append(s["closed_trades"][0])
        self.assertEqual(summary(s,frames)['by_kind'][0]["count"],30)

    def test_rebound_expiry_and_no_shortcut(self):
        a=dict(row(),kind='rebote',max_hold=2)
        s=run(self.book,2,[a])
        s=run(s,3,[a])
        s=run(s,4,[a])
        self.assertFalse(s["orders"])
        s=run(s,5,[a])
        self.assertEqual(s['orders'][0]['side'],'SELL')
        s=run(s,6)
        self.assertEqual(s['closed_trades'][0]['reason'],'Plazo de rebote agotado')

    def test_last_closing_signal_once_on_migration(self):
        self.book["execution_mode"]="paper-daily-v2"
        s=run(run(self.book,1,[row()]),1,[row()])
        self.assertEqual(len(s['orders']),1)
        self.assertFalse(s["fills"])
