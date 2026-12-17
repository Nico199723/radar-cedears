"""Descargas del panel. Ningún secreto ni histórico crudo se publica."""
from __future__ import annotations

import csv
import io
import json
import math
import os
import time
from datetime import datetime
from functools import lru_cache
from threading import Lock
from xml.etree import ElementTree
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

import pandas as pd

DAILY = ("RRPONTSYD", "DTWEXBGS", "BAMLH0A0HYM2", "BAMLH0A3HYC", "BAMLH0A1HYBB",
         "VIXCLS", "SOFR", "IORB")
WEEKLY = ("WALCL", "WTREGEN", "WRESBAL", "TLAACBW027SBOG", "STLFSI4", "NFCI")
RATES = ("DGS3MO", "DGS2", "DGS5", "DGS10", "DGS30")
MONTHLY = ("M2SL", "M2_EU", "M2_CN", "M2_JP")
FX = ("DEXUSEU", "DEXCHUS", "DEXJPUS")
ETFS = ("XLP", "XLU", "XLV", "ARKK", "IWM", "IBIT", "EEM", "ILF")
YAHOO = ("^MOVE", "DX-Y.NYB", "SPY", *ETFS)
MODEL = (*DAILY, *WEEKLY, *MONTHLY, *FX, "^MOVE")
NY = ZoneInfo("America/New_York")


def fetch(url, *, timeout=12, attempts=2, **params):
    request = Request(url + ("?" + urlencode(params) if params else ""),
                      headers={"User-Agent": "Mozilla/5.0 (compatible; RadarCEDEARs/1.0)"})
    for attempt in range(attempts):
        try:
            with urlopen(request, timeout=timeout) as response:
                return response.read().decode("utf-8-sig")
        except OSError:
            if attempt+1 >= attempts:
                raise
            time.sleep(1)


def series(rows, *, monthly=False, scale=1):
    items = {}
    for d, v in rows:
        if v in ("", ".", None, "NA"):
            continue
        value = float(v) * scale
        if not math.isfinite(value):
            raise ValueError("observación no finita")
        stamp = pd.Timestamp(d)
        if pd.isna(stamp):
            raise ValueError("fecha inválida")
        items[stamp.to_period("M").to_timestamp() if monthly else stamp] = value
    if not items:
        raise ValueError("sin observaciones")
    return pd.Series(items, dtype=float).sort_index()


TREASURY_LOCK = Lock()


@lru_cache(maxsize=2)
def treasury(start, end):
    """Las mismas tasas par del Tesoro cuando FRED no entrega las DGS."""
    fields = dict(zip(RATES, ("BC_3MONTH", "BC_2YEAR", "BC_5YEAR", "BC_10YEAR", "BC_30YEAR")))
    result = {k: [] for k in RATES}
    for year in range(int(start[:4]), int(end[:4])+1):
        xml = fetch("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml",
                    data="daily_treasury_yield_curve", field_tdr_date_value=year)
        for row in ElementTree.fromstring(xml).findall(".//{*}properties"):
            values = {el.tag.split("}")[-1]: el.text for el in row}
            d = values["NEW_DATE"][:10]
            for k, v in fields.items():
                if start <= d <= end and values.get(v):
                    result[k].append((d, values[v]))
    return {k: series(rows) for k, rows in result.items()}


def fred(name, start, end):
    key = os.environ.get("FRED_API_KEY", "").strip()
    if key:
        try:
            raw = json.loads(fetch("https://api.stlouisfed.org/fred/series/observations",
                                   series_id=name, api_key=key, file_type="json", timeout=10, attempts=2,
                                   observation_start=start, observation_end=end))
            s = series((r["date"], r["value"]) for r in raw["observations"])
            return s, {"source": "FRED · API"}
        except (OSError, ValueError, KeyError, TypeError) as err:
            # No registrar la URL de una excepción porque podría contener la clave.
            print("::warning::FRED API", name, type(err).__name__, getattr(err, "code", ""))
    for host, label in (("fred", "FRED · CSV"), ("alfred", "ALFRED · CSV")):
        params = {"id": name}
        if host == "alfred":
            params["vintage_date"] = str(pd.Timestamp.now(tz=NY).date())
        try:
            raw = fetch(f"https://{host}.stlouisfed.org/graph/{host}graph.csv",
                        timeout=7, attempts=1, **params)
            rows = csv.DictReader(io.StringIO(raw))
            column = next(k for k in rows.fieldnames if k == name or k.startswith(name+"_"))
            s = series((r.get("observation_date") or r["DATE"], r[column]) for r in rows)
            s = s.loc[start:end]
            if not s.empty:
                return s, {"source": label, "fallback": bool(key) or host == "alfred"}
        except (OSError, ValueError, TypeError, KeyError, StopIteration):
            continue
    if name in RATES:
        with TREASURY_LOCK:
            return treasury(start, end)[name], {"source": "Tesoro de EE. UU. · XML", "fallback": True}
    raise ValueError("sin observaciones de FRED o ALFRED")


def m2_foreign(name, start):
    # Todas las salidas en miles de millones de la moneda local.
    if name == "M2_EU":
        raw = fetch("https://data-api.ecb.europa.eu/service/data/BSI/"
                    "M.U2.Y.V.M20.X.1.U2.2300.Z01.E",
                    startPeriod=start[:7], format="csvdata")
        rows = csv.DictReader(io.StringIO(raw))
        s = series(((r["TIME_PERIOD"], r["OBS_VALUE"]) for r in rows),
                   monthly=True, scale=0.001)
        return s, {"source": "BCE · BSI"}
    if name == "M2_JP":
        raw = json.loads(fetch("https://www.stat-search.boj.or.jp/api/v1/getDataCode",
                               format="json", lang="en", db="MD02", code="MAM1NAM2M2MO",
                               startDate=start[:7].replace("-", "")))
        data = raw["RESULTSET"][0]
        if "100 million yen" not in data["UNIT"].lower():
            raise ValueError("unidad BOJ no reconocida")
        v = data["VALUES"]
        s = series(((str(d)[:4]+"-"+str(d)[4:6], x)
                    for d, x in zip(v["SURVEY_DATES"], v["VALUES"], strict=True)),
                   monthly=True, scale=0.1)
        return s, {"source": "BoJ · MD02"}
    raw = json.loads(fetch("https://datacenter-web.eastmoney.com/api/data/v1/get",
                           reportName="RPT_ECONOMY_CURRENCY_SUPPLY", source="WEB", client="WEB",
                           columns="REPORT_DATE,BASIC_CURRENCY", sortColumns="REPORT_DATE",
                           sortTypes="-1", pageNumber=1, pageSize=120))
    s = series(((r["REPORT_DATE"], r["BASIC_CURRENCY"]) for r in raw["result"]["data"]),
               monthly=True, scale=0.1)
    return s, {"source": "Eastmoney · M2 China"}


def yahoo_chart(data, symbol):
    result = data["chart"]["result"][0]
    m = result["meta"]
    if m["symbol"] != symbol:
        raise ValueError("símbolo distinto")
    zone = ZoneInfo(m.get("exchangeTimezoneName") or "America/New_York")
    ind = result["indicators"]
    prices = (ind["adjclose"][0]["adjclose"] if symbol in (*ETFS, "SPY")
              else ind["quote"][0]["close"])
    rows = [(datetime.fromtimestamp(t, zone).date(), p)
            for t, p in zip(result["timestamp"], prices, strict=True)]
    s = series(rows)
    meta = {"source": "Yahoo Finance"}
    # timestamp de la barra diaria suele ser la apertura, no la hora de cotización.
    if symbol == "DX-Y.NYB" and m.get("regularMarketTime") and m.get("regularMarketPrice"):
        clock = datetime.fromtimestamp(m["regularMarketTime"], zone)
        d = pd.Timestamp(clock.date())
        if d >= s.index[-1]:
            s.loc[d] = float(m["regularMarketPrice"])
            meta["quoted_at"] = clock.isoformat()
    return s, meta


def yahoo(name, start, end):
    for host in ("query1", "query2"):
        try:
            raw = fetch(f"https://{host}.finance.yahoo.com/v8/finance/chart/{quote(name)}",
                        interval="1d", range="5y" if name == "^MOVE" else "2y",
                        includeAdjustedClose="true")
            return yahoo_chart(json.loads(raw), name)
        except (OSError, ValueError, TypeError, KeyError, IndexError):
            continue
    import yfinance as yf
    asset = yf.Ticker(name)
    candles = asset.history(start=start, end=(pd.Timestamp(end)+pd.Timedelta(days=1)).date(),
                            auto_adjust=True, timeout=12)
    s = series(zip(candles.index.date, candles["Close"]))
    meta = {"source": "Yahoo Finance · yfinance"}
    if name == "DX-Y.NYB":
        info = asset.history_metadata
        if info.get("regularMarketTime") and info.get("regularMarketPrice"):
            t = datetime.fromtimestamp(info["regularMarketTime"], NY)
            if pd.Timestamp(t.date()) >= s.index[-1]:
                s.loc[pd.Timestamp(t.date())] = float(info["regularMarketPrice"])
                meta["quoted_at"] = t.isoformat()
    return s, meta


def download(name, today, fx_date):
    start = (today - pd.DateOffset(years=6 if name in RATES else 5)).date().isoformat()
    end = today.date().isoformat()
    if name in FX:
        return fred(name, fx_date, fx_date)
    if name in MONTHLY[1:]:
        return m2_foreign(name, start)
    if name in YAHOO:
        return yahoo(name, start, end)
    return fred(name, start, end)


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
                   encoding="utf-8")
    tmp.replace(path)


def read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def max_age(name):
    if name in FX:
        return None
    if name in MONTHLY:
        return 88  # se fecha el primer día del mes informado
    if name in WEEKLY:
        return 17
    if name == "DTWEXBGS":
        return 11  # H.10 publica el lunes los datos de la semana previa.
    return 6 if name not in YAHOO else 4


def due(name, cached, today, fx_date):
    if not cached:
        return True
    if name in FX:
        return cached["last"] != fx_date
    if name in WEEKLY + MONTHLY:
        friday = today - pd.Timedelta(days=(today.weekday() - 4) % 7)
        return (pd.Timestamp(cached["checked"]) < friday or
                (today - pd.Timestamp(cached["last"])).days > max_age(name))
    return True


def load_one(name, folder, today, fx_date, offline=False):
    path = folder / (name.replace("^", "INDEX_") + ".json")
    cached = read(path)
    if not offline and due(name, cached, today, fx_date):
        s, info = download(name, today, fx_date)
        s = s[s.index <= today].dropna()
        minimum = (1 if name in FX else 48 if name in MONTHLY else 200 if name in WEEKLY
                   else 300 if name in YAHOO and name != "^MOVE" else 500)
        if len(s) < minimum or not all(map(math.isfinite, s)):
            raise ValueError("serie incompleta")
        if name in FX and s.index[-1] != pd.Timestamp(fx_date):
            raise ValueError("fecha de cambio distinta")
        if name in MONTHLY:
            lo, hi = {"M2SL": (5000, 100000), "M2_EU": (5000, 100000),
                      "M2_JP": (400000, 5000000), "M2_CN": (50000, 1500000)}[name]
            if not s.between(lo, hi).all():
                raise ValueError("revisar escala monetaria")
        if name in (*YAHOO, *FX, "TLAACBW027SBOG", "WALCL", "WRESBAL") and (s <= 0).any():
            raise ValueError("valor no positivo")
        if cached and name not in FX:
            if s.index[-1] < pd.Timestamp(cached["last"]):
                raise ValueError("retroceso de la serie")
            old = series(cached["rows"])
            # Conservar observaciones que van saliendo de la ventana móvil de ICE.
            s = pd.concat([old[old.index < s.index[0]], s])
            s = s[s.index >= today - pd.DateOffset(years=6)]
        cached = {**info, "checked": str(today.date()), "last": str(s.index[-1].date()),
                  "rows": [[str(d.date()), v] for d, v in s.items()]}
        save(path, cached)
    if not cached:
        raise ValueError("sin caché local")
    s = series(cached["rows"])
    if name in FX and cached["last"] != fx_date:
        raise ValueError("cambio histórico pendiente")
    if max_age(name) is not None and (today - s.index[-1]).days > max_age(name):
        raise ValueError("dato vencido")
    return s, {k: v for k, v in cached.items() if k != "rows"}
