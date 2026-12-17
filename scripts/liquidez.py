"""Genera docs/data en el mismo despliegue de Pages que el radar."""
from __future__ import annotations

import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from liquidez_fuentes import ETFS, MODEL, RATES, NY, fetch, load_one, read, save
from liquidez_manual import agenda, bonds
from liquidez_modelo import liquidity, curves, relative, dxy

ROOT = Path(__file__).resolve().parents[1]
PARTS = ("liquidez", "curvas", "dxy", "fuerza", "agenda", "bonos_ia")


def restore(out, offline):
    # Respaldo adicional cuando GitHub expulsa la caché. Sólo el dominio del radar.
    if offline or os.environ.get("GITHUB_REPOSITORY", "").lower() != "nico199723/radar-cedears":
        return
    def recover(part):
        path = out / (part + ".json")
        if path.exists():
            return
        try:
            old = json.loads(fetch("https://nico199723.github.io/radar-cedears/data/"+path.name))
            if old.get("module") == part and old.get("date") and old.get("version") == 1:
                save(path, old)
        except Exception:
            pass  # primer despliegue
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(recover, PARTS))


def run(root=ROOT, now=None, offline=False):
    now = now or datetime.now(timezone.utc)
    today = pd.Timestamp(now.astimezone(NY).date())
    out, cache = root/"docs/data", root/".cache/liquidez"
    restore(out, offline)
    cfg = read(root/"config/liquidez.json")
    stamp = now.isoformat(timespec="seconds")
    status = {"checked": stamp, "modules": {}, "sources": {}, "offline": offline}
    inputs = {}

    def get(name):
        try:
            return load_one(name, cache, today, cfg["fx_date"], offline)
        except Exception as err:
            # No volcar URLs, parámetros ni respuestas de error al log.
            print("::warning::Liquidez ·", name, type(err).__name__)
            return None, {"failed": True, "reason": type(err).__name__}

    names = (*MODEL, *RATES, "DX-Y.NYB", "SPY", *ETFS)
    with ThreadPoolExecutor(6) as pool:
        for name, (s, info) in zip(names, pool.map(get, names)):
            if s is not None:
                inputs[name] = s
            status["sources"][name] = info

    def publish(part, required, calc, warnings=()):
        target = out / (part + ".json")
        previous = read(target)
        missing = [n for n in required if n not in inputs]
        stale = list(warnings)
        if not missing:
            try:
                body = calc()
                if previous and previous.get("date") and (body.get("date") or "") < previous["date"]:
                    raise ValueError("fecha anterior al último corte válido")
                sources = {n: status["sources"][n] for n in required}
                value = {"module": part, "version": 1, "generated": stamp, "sources": sources, **body}
                save(target, value)
                previous = value
            except Exception as e:
                print(f"::warning::No se pudo calcular {part} ({type(e).__name__})")
                missing = [part]
        status["modules"][part] = {"available": bool(previous),
                                   "stale": bool(missing or stale), "issues": missing + stale}
        return previous

    model = publish("liquidez", MODEL, lambda: liquidity(inputs, cfg))
    publish("curvas", RATES, lambda: curves(inputs))
    publish("dxy", ["DX-Y.NYB"], lambda: dxy(inputs["DX-Y.NYB"],
            status["sources"]["DX-Y.NYB"].get("quoted_at")))
    rs = {}
    failed = []
    last = read(out/"fuerza.json") or {}
    for name in ETFS:
        try:
            rs[name] = relative(inputs[name], inputs["SPY"])
        except (KeyError, ValueError, IndexError):
            failed.append(name)
            if name in last.get("values", {}):
                rs[name] = last["values"][name]
    def strength():
        if len(failed) == len(ETFS):
            raise ValueError("sin cierres relativos")
        return {"date": str(inputs["SPY"].index[-1].date()), "values": rs}
    publish("fuerza", ["SPY"], strength, failed)
    publish("agenda", [], lambda: agenda(root/"data/agenda.json", today.date(), model, cfg),
            ["puntaje"] if status["modules"]["liquidez"]["stale"] else [])
    publish("bonos_ia", [], lambda: bonds(root/"data/bonos_ia.csv", today.date(), cfg))
    save(out/"estado.json", status)
    for name, part in status["modules"].items():
        print(name, "pendiente" if not part["available"] else
              "desactualizado" if part["stale"] else "procesado", *part["issues"])
    return status


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true", help="Usar sólo las series en caché")
    run(offline=parser.parse_args().offline)
