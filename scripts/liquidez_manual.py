"""Entradas editoriales. Importes de agenda en USD, spreads TRACE en pb."""
import csv
import json
from datetime import date, timedelta
from math import isfinite
from statistics import mean, median
from urllib.parse import urlsplit

STATES = {"Verificado", "Estimado", "Tentativo", "Fecha estimada", "Supuesto oficial",
          "Fecha oficial"}
GROUPS = {"crwv": "CoreWeave, deuda propia", "inquilino": "CoreWeave es el inquilino",
          "fluidstack": "Fluidstack, respaldo de Google", "nvda": "Nvidia / Oracle",
          "softbank": "SoftBank / Jane Street", "meta": "Amazon / Meta"}


def projection(score, usd, event_date, horizon, cfg):
    if score is None or usd is None:
        return None
    age = (horizon - event_date).days
    change = usd/1e11 * cfg["points_per_100bn"] if 0 <= age < cfg["event_weeks"]*7 else 0
    return round(max(0, min(100, score + change)), 1)


def agenda(path, today, model, cfg):
    raw = json.loads(path.read_text(encoding="utf-8"))
    stamp = date.fromisoformat(raw["actualizado"])
    base = model["score"] if model else None
    rows = []
    for e in raw["eventos"]:
        start = date.fromisoformat(e["fecha"])
        end = date.fromisoformat(e.get("fin", e["fecha"]))
        if (end < start or not e["evento"].strip() or e["estado"] not in STATES or
                not e["fuente"].strip() or urlsplit(e["url"]).scheme != "https"):
            raise ValueError("evento, fuente o fecha inválidos")
        usd = e.get("impacto_usd")
        if "objetivo_tga_usd" in e:
            if usd is not None:
                raise ValueError("dos impactos en un evento")
            if model:
                usd = round(model["units"]["WTREGEN"] * 1e6 - e["objetivo_tga_usd"])
        if usd is not None and (type(usd) not in (int, float) or not isfinite(usd)):
            raise ValueError("el impacto debe ser numérico o null")
        horizon = max(today, end)
        expires = end + timedelta(weeks=cfg["event_weeks"])
        rows.append({**e, "impacto_usd": usd, "vence": expires.isoformat(),
                     "vigente": end <= today < expires,
                     "score": projection(base, usd, end, horizon, cfg) if today < expires else None})
    return {"date": stamp.isoformat(), "base_date": model["date"] if model else None,
            "base": base, "weeks": cfg["event_weeks"], "factor": cfg["points_per_100bn"],
            "rows": sorted(rows, key=lambda e: e["fecha"])}


def numeric(v):
    if not v.strip():
        return None
    n = float(v.strip().replace(",", "."))
    if not isfinite(n):
        raise ValueError("spread no válido")
    return n


def summary(rows):
    result = {"count": len(rows), "covered": sum(r["last"] is not None for r in rows)}
    for field in ("base", "prev", "last", "delta", "day"):
        values = [r[field] for r in rows if r[field] is not None]
        result[field] = round(mean(values), 3) if values else None
        result[field+"_n"] = len(values)
    return result


def bonds(path, today, cfg):
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    names, pairs, parsed = set(), set(), []
    for r in rows:
        name = r["bono"].strip()
        key = r["grupo"].strip()
        if (not name or name in names or key not in GROUPS or r["fecha_base"] != cfg["bond_base"]
                or None in r or None in r.values()):
            raise ValueError("bono, grupo o fecha base inválidos")
        names.add(name)
        base, prev, last = [numeric(r[f]) for f in ("base_pb", "previo_pb", "ultimo_pb")]
        traded = r["opero"].strip().lower()
        if traded not in ("", "si", "sí", "no"):
            raise ValueError("opero debe ser si, no o vacío")
        if prev is not None or last is not None or traded or r["fecha_previa"] or r["fecha_corte"]:
            p, d = [date.fromisoformat(r[f]) for f in ("fecha_previa", "fecha_corte")]
            if not date.fromisoformat(cfg["bond_base"]) <= p < d <= today:
                raise ValueError("fechas fuera de orden")
            pairs.add((p.isoformat(), d.isoformat()))
        if traded == "no" and last is not None and last != prev:
            raise ValueError("sin rueda no puede declararse un nuevo spread")
        if traded in ("si", "sí") and last is None:
            raise ValueError("falta spread de un bono operado")
        parsed.append({"name": name, "key": key, "base": base, "prev": prev, "last": last,
                       "delta": last-base if None not in (base, last) else None,
                       "day": last-prev if None not in (prev, last) else None, "traded": traded})
    if len(names) != 24 or {r["key"] for r in parsed} != set(GROUPS) or len(pairs) > 1:
        raise ValueError("se esperan 24 bonos, seis grupos y un mismo par de fechas")
    previous, latest = next(iter(pairs), (None, None))
    groups = [{"name": name, "key": key, **summary([r for r in parsed if r["key"] == key])}
              for key, name in GROUPS.items()]
    day = [r["day"] for r in parsed if r["day"] is not None]
    diffs = [r for r in parsed if r["delta"] is not None]
    return {"date": latest, "previous": previous, "base_date": cfg["bond_base"],
            "groups": groups, "bonds": parsed, "total": summary(parsed),
            "wider": sum(d > 0 for d in day), "tighter": sum(d < 0 for d in day),
            "flat": day.count(0), "no_trade": sum(r["traded"] == "no" for r in parsed),
            "median": median(r["delta"] for r in diffs) if diffs else None,
            "farthest": max(diffs, key=lambda r: abs(r["delta"]), default=None)}
