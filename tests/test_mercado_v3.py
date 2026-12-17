import sys
import json
import unittest
from unittest.mock import patch
from datetime import datetime,timezone,timedelta
from pathlib import Path
import pandas as pd

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import mercado
import actualizar
from test_espectro import sample


class Market(unittest.TestCase):
    def setUp(self):
        self.f=sample()
        self.clock=self.f.index[-1].to_pydatetime().replace(hour=22,tzinfo=timezone.utc)
        self.cal={str(t.date()):(t.tz_localize('UTC')+pd.Timedelta(hours=14),
                                 t.tz_localize('UTC')+pd.Timedelta(hours=21)) for t in self.f.index}

    def test_exclude_unclosed_gap_split(self):
        f=self.f.copy()
        f.iloc[-2,:4]*=2
        f=f.drop(f.index[-4])
        now=self.clock-timedelta(hours=3)
        data,bad,latest=mercado.daily({'AAA':f},self.cal,now)
        self.assertEqual(latest,str(f.index[-2].date()))
        self.assertEqual(len(data['AAA']),len(f)-1)
        self.assertEqual(len(bad['AAA']),2)
        f['Stock Splits']=2
        self.assertEqual(len(mercado.daily({'AAA':f},self.cal,now)[1]['AAA']),1)

    def test_source_retry_partial_batch(self):
        calls=[]
        def fetch(batch,**kw):
            calls.append(batch)
            return pd.concat({batch[0]:self.f},axis=1)
        d=mercado.download({'AAA','BBB'},fetch=fetch,sleep=lambda s:None)
        self.assertEqual(calls,[['AAA','BBB'],['BBB']])
        self.assertEqual(len(d),2)

    def test_quote_at_close_of_last_five_minutes(self):
        at=self.clock
        f=pd.DataFrame({'Close':[91.,99.]},index=[at-timedelta(minutes=6),at-timedelta(minutes=1)])
        q=mercado.quote(f,at,at-timedelta(hours=1),'day')
        self.assertEqual(q['price'],91)
        self.assertIsNone(mercado.quote(f,at+timedelta(hours=1),at-timedelta(hours=1),'day'))

    @patch('actualizar.earnings_for_universe')
    def test_json_one_score_and_liquidity(self,earnings):
        last=str(self.f.index[-1].date())
        earnings.return_value=({'NVDA':dict(date=last)},dict(stocks=1,nasdaq_days_ok=1,nasdaq_days_requested=1,
                                    with_date=1,from_yahoo=0,yahoo_errors=0,from_cache=0))
        catalog=[dict(cedear='NVDA',subyacente_usa='NVDA',sector='Semiconductores',observacion='')]
        frames={s:self.f for s in ['SPY','NVDA','QQQ','^VIX','SMH']}
        args=(catalog,frames,{})
        d=actualizar.snapshots(*args,{'NVDA.BA':self.f},self.cal,last,self.clock,{})
        a=d['assets'][0]
        self.assertNotIn('score',a['data'])
        self.assertNotIn('rank_score',json.dumps(d,allow_nan=False))
        self.assertIsNotNone(a['score_decision'])
        self.assertTrue(a['liquid'])
        self.assertEqual(a['earnings']['sessions'],0)
        b=actualizar.snapshots(*args,{},self.cal,last,self.clock,d)['assets'][0]
        self.assertFalse(b['liquid'])
        self.assertTrue(b['local']['stale'])
        self.assertEqual(b['score_decision'],a['score_decision'])
