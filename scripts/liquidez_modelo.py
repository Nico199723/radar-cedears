"""Cálculos puros. Tasas en %, spreads en pb y balances en miles de millones."""
from __future__ import annotations

from math import isfinite
from statistics import NormalDist

import pandas as pd

from liquidez_fuentes import FX, MONTHLY, RATES, max_age

NORMAL = NormalDist()
NAMES = {
    "net": "Liquidez neta de EE. UU.", "m2": "M2 global a cambio fijo",
    "usd": "Dólar amplio", "hy": "Spread high yield", "ccc": "Crédito CCC menos BB",
    "vix": "VIX", "move": "MOVE", "stl": "Estrés de la Fed de St. Louis",
    "nfci": "Condiciones financieras · NFCI", "sofr": "SOFR − IORB sobre cero",
    "reserve": "Colchón de reservas",
}
FLOW = ("net", "m2", "usd")
RISK = ("hy", "ccc", "vix", "move", "stl", "nfci")
BANDS = ("Sequía", "Ajuste", "Neutral", "Expansión", "Inundación")


def regime(score):
    n = round(score, 1)
    i = sum((n >= 20, n >= 40, n >= 60, n > 80))
    target = (20, 40, 60, 80.1, None)[i]
    return {"band": i, "name": BANDS[i],
            "next": BANDS[i+1] if target is not None else None,
            "distance": round(target-n, 1) if target is not None else None,
            "neutral": round(40-n if i < 2 else 59.9-n if i > 2 else 0, 1)}


def score_one(z, spread_bp, cushion, cfg):
    weights = cfg["weights"]
    fund = cfg["funding"]
    if (set(weights) != set(FLOW + RISK) or
            any(not isfinite(w) or w < 0 for w in [*weights.values(), *fund.values()]) or
            abs(sum(weights.values()) - 1) > 1e-6):
        raise ValueError("revisá pesos y penalizaciones")
    signed = {k: z[k] * w * (1 if k in ("net", "m2") else -1) for k, w in weights.items()}
    raw = sum(signed.values())
    before = 100 * NORMAL.cdf(raw)
    penalty = min(fund["sofr_cap_z"], fund["z_per_bp"] * max(spread_bp, 0))
    after_sofr = 100 * NORMAL.cdf(raw - penalty)
    lack = max(fund["reserve_threshold_pct"] - cushion, 0)
    reserve_pts = min(lack * fund["points_per_pp"], fund["reserve_cap"], after_sofr)
    # Expresar el costo fijo en puntos como distancia inversa de Φ.
    target = after_sofr - reserve_pts
    reserve_z = (max(0., raw - penalty - NORMAL.inv_cdf(max(1e-15, target/100)))
                 if reserve_pts else 0.)
    value = 100 * NORMAL.cdf(raw - penalty - reserve_z) if target > 0 else 0.
    # Integral de la pendiente desde z=0 al agregado. La suma de aportes
    # en puntos reconstruye el puntaje desde 50, incluso si raw es casi cero.
    slope = (before - 50)/raw if abs(raw) > 1e-9 else 100 * NORMAL.pdf(0)
    pts = {k: v*slope for k, v in signed.items()}
    pts.update(sofr=after_sofr-before, reserve=-reserve_pts)
    signed.update(sofr=-penalty, reserve=-reserve_z)
    rows = [{"id": k, "name": NAMES[k], "z": round(signed[k], 5),
             "pts": round(pts[k], 5)} for k in signed]
    blocks = {}
    for key, group in (("flow", FLOW), ("risk", RISK), ("funding", ("sofr", "reserve"))):
        weight = sum(weights.get(k, 0) for k in group) or 1
        blocks[key] = {"z": round(sum(signed[k] for k in group)/weight, 4),
                       "pts": round(sum(pts[k] for k in group), 3)}
    return {"score": round(value, 4), **regime(value), "before": round(before, 4),
            "penalty": round(value-before, 4), "reserve_cost": round(reserve_pts, 4),
            "contributions": sorted(rows, key=lambda r: r["pts"]), "blocks": blocks}


def asof(series, days, tolerance):
    return series.reindex(days, method="ffill", tolerance=pd.Timedelta(days=tolerance))


def inputs(data, dates):
    # Reunir los cuatro M2 en un mismo mes. Una serie faltante nunca vale cero.
    m = pd.concat([data[k].rename(k) for k in MONTHLY], axis=1).dropna()
    eur, cny, jpy = [float(data[k].iloc[-1]) for k in FX]
    m2 = m.M2SL + m.M2_EU * eur + m.M2_CN / cny + m.M2_JP / jpy
    # Mes de referencia + un mes de publicación. Evitar adelantar un dato mensual.
    m2.index = m2.index + pd.offsets.MonthEnd(2)
    valid = m2[m2.index <= dates[-1]]
    if valid.empty or (dates[-1] - valid.index[-1]).days > 45:
        raise ValueError("sin mes común reciente")
    frame = pd.DataFrame(index=dates)
    for k in ("WALCL", "WTREGEN", "WRESBAL", "TLAACBW027SBOG", "STLFSI4", "NFCI"):
        frame[k] = asof(data[k], dates, 17)
    for k in ("RRPONTSYD", "DTWEXBGS", "BAMLH0A0HYM2", "VIXCLS", "^MOVE"):
        frame[k] = asof(data[k], dates, max_age(k))
    for out, a, b in (("ccc", "BAMLH0A3HYC", "BAMLH0A1HYBB"), ("sofr", "SOFR", "IORB")):
        frame[out] = asof((data[a]-data[b]).dropna() * 100, dates, 6)
    frame["reserves"] = frame.WRESBAL / 1000
    frame["cushion"] = (frame.reserves + frame.RRPONTSYD) * 100 / frame.TLAACBW027SBOG
    frame["net_level"] = (frame.WALCL - frame.WTREGEN) / 1000 - frame.RRPONTSYD
    frame["global"] = asof(m2, dates, 45)
    for src, key in (("net_level", "net"), ("global", "m2"), ("DTWEXBGS", "usd")):
        anchor = asof(frame[src], dates - pd.Timedelta(weeks=13), 6)
        frame[key] = 100 * (frame[src]/anchor.to_numpy() - 1)
    frame = frame.rename(columns={"BAMLH0A0HYM2": "hy", "VIXCLS": "vix", "^MOVE": "move",
                                  "STLFSI4": "stl", "NFCI": "nfci"})
    return frame, str((valid.index[-1] - pd.offsets.MonthEnd()).date())[:7]


def liquidity(data, cfg):
    # Viernes completos y, entre cierres, último día observado en VIX o MOVE.
    day = max(data["VIXCLS"].index[-1], data["^MOVE"].index[-1])
    dates = pd.date_range(day - pd.DateOffset(years=5), day, freq="W-FRI").union([day])
    f, month = inputs(data, dates)
    hist = []
    for d in dates[dates >= day - pd.DateOffset(years=1)]:
        row = f.loc[d]
        block = f.loc[(dates > d-pd.DateOffset(years=3)) & (dates <= d), list(FLOW + RISK)]
        weeks = int(block.count().min())
        # ICE limita el historial inicial. No descartar las semanas con una
        # ventana incompleta sin informarlo, ni imputar z=0 por falta de datos.
        z = (block.iloc[-1] - block.mean()) / block.std(ddof=0)
        if (weeks < 100 or not all(map(isfinite, z)) or
                not all(map(isfinite, (row.sofr, row.cushion)))):
            if d == day:
                raise ValueError("historial o cobertura insuficiente")
            continue
        result = score_one(z, row.sofr, row.cushion, cfg)
        hist.append({"date": str(d.date()), "score": result["score"], "weeks": weeks})
    if len(hist) < 48 or hist[-1]["weeks"] < 150:
        raise ValueError("cobertura de tres años insuficiente")
    for n in (4, 13):
        cutoff = str((day - pd.Timedelta(weeks=n)).date())
        result[f"ago{n}"] = next((r for r in reversed(hist) if r["date"] <= cutoff), None)
    values = {k: round(float(row[k]), 5) for k in (*FLOW, *RISK, "sofr", "cushion",
              "reserves", "net_level", "global", "TLAACBW027SBOG", "WTREGEN", "RRPONTSYD")}
    return {**result, "date": str(day.date()), "units": values, "month": month,
            "history": hist, "funding": cfg["funding"], "weights": cfg["weights"],
            "fx_date": cfg["fx_date"]}


def lookback(s, days):
    ref = s.index[-1] - pd.Timedelta(days=days)
    d = s.index.asof(ref)
    if pd.isna(d) or (ref-d).days > 6:
        raise ValueError("referencia histórica ausente")
    return float(s.loc[d])


def curves(data):
    daily = pd.concat([data[k].rename(k) for k in RATES], axis=1).dropna()
    date = daily.index[-1]
    if any((s.index[-1] - date).days > 5 for k, s in data.items() if k in RATES):
        raise ValueError("tasas sin corte común")
    terms = ("3m", "2a", "5a", "10a", "30a")
    rows = []
    for title, lo, hi in (("2s5s", 1, 2), ("2s10s", 1, 3), ("3m10y", 0, 3),
                          ("5s30s", 2, 4), ("10s30s", 3, 4)):
        s = ((daily.iloc[:, hi] - daily.iloc[:, lo])*100).round(4)
        level = float(s.iloc[-1])
        sign = (s > 0).astype(int) - (s < 0).astype(int)
        start = sign[sign != sign.shift()].index[-1]
        kind = "Positiva" if level > 0 else "Invertida" if level < 0 else "Plana"
        if start == daily.index[0]:
            state = kind + " al menos desde"
        elif (date-start).days < 7 and level:
            state = "Se invirtió esta semana" if level < 0 else "Volvió a positiva esta semana"
        else:
            state = kind + " desde"
        rows.append({"name": title, "level": level, "week": round(level-lookback(s, 7), 2),
                     "quarter": round(level-lookback(s, 91), 2),
                     "state": state, "since": str(start.date())})
    return {"date": str(date.date()), "rates": dict(zip(terms, daily.iloc[-1])), "rows": rows,
            "prior_rates": {str(n): [lookback(daily[k], 7*n) for k in RATES] for n in (1, 13)}}


def wilder(prices, n=14):
    delta = prices.diff().dropna()
    if len(delta) < n:
        raise ValueError("faltan ruedas de RSI")
    gains, losses = delta.clip(lower=0), -delta.clip(upper=0)
    up, down = gains.iloc[:n].mean(), losses.iloc[:n].mean()
    result = {}
    for i in range(n-1, len(delta)):
        if i >= n:
            up = (up*(n-1) + gains.iloc[i])/n
            down = (down*(n-1) + losses.iloc[i])/n
        result[delta.index[i]] = 100 * up / (up+down) if up+down else 50.
    return pd.Series(result)


def dxy(prices, quoted_at):
    rsi = wilder(prices)
    last = prices.index[-1]
    window = prices.loc[last - pd.DateOffset(years=1):]
    if len(window) < 230:
        raise ValueError("DXY incompleto")
    return {"date": str(last.date()), "quoted_at": quoted_at, "price": prices.iloc[-1],
            "day": (prices.iloc[-1]/prices.iloc[-2]-1)*100,
            "week": (prices.iloc[-1]/lookback(prices, 7)-1)*100,
            "rsi": round(rsi.iloc[-1], 2),
            "history": [[str(d.date()), round(p, 4), round(rsi.loc[d], 2)]
                        for d, p in window.items()]}


def relative(etf, spy):
    # Ratio ajustado vs SPY. Percentil móvil del exceso de retorno a 13 semanas.
    ratio = (etf / spy).dropna()
    if ratio.index[-1] != spy.index[-1]:
        raise ValueError("cierres no coincidentes")
    past = asof(ratio, ratio.index - pd.Timedelta(weeks=13), 6)
    momentum = (ratio/past.to_numpy()-1).dropna().tail(252)
    if len(momentum) < 220 or momentum.index[-1] != spy.index[-1]:
        raise ValueError("histórico relativo insuficiente")
    rs = (momentum.rank().iloc[-1]-1) * 100 / (len(momentum)-1)
    return {"date": str(ratio.index[-1].date()), "rs": round(rs),
            "excess": round(momentum.iloc[-1]*100, 3)}
