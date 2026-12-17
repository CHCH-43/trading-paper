"""
Validación hacia atrás: parámetros CONGELADOS sobre datos anteriores a la
calibración (ago 2017 -> 17 sep 2023), que nunca se usaron para ajustar nada.

Usa una base de datos aparte (db/history_pre2023.sqlite) para no alterar
los datos ni el registro de paper trading del proyecto principal.

Criterios fijados ANTES de ver resultados:
- No se retoca ningún parámetro.
- Pasa una combinación si PF > 1.2 con >= 70 operaciones en todo el periodo.
- Régimen (solo para segmentar, no para operar): alcista si el cierre está
  por encima de su media de 200 días (4800 velas de 1h), bajista si no.

Uso:
    python scripts/run_historical_validation.py --fetch    # descarga datos
    python scripts/run_historical_validation.py            # ejecuta la validación
"""

import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config
config.DB_PATH = "db/history_pre2023.sqlite"   # base aparte, antes de importar storage

import numpy as np
import pandas as pd

from config import (FROZEN_TREND_FOLLOWING_PARAMS, FROZEN_BREAKOUT_PARAMS, STARTING_CAPITAL)
from src.data_layer.storage import init_db, save_klines, load_ohlcv
from src.data_layer.binance_client import fetch_klines
from src.indicators.indicators import add_all_indicators
from src.strategies import trend_following, breakout
from src.backtest.engine import run_backtest
from src.backtest.stats import summarize

HIST_START = datetime(2017, 8, 17, tzinfo=timezone.utc)
HIST_END = datetime(2023, 9, 17, tzinfo=timezone.utc)   # antes de empezar la calibración
SYMBOLS = ["BTCUSDT", "ETHUSDT"]
MIN_TRADES, MIN_PF = 70, 1.2


def fetch():
    init_db()
    for sym in SYMBOLS:
        kl = fetch_klines(sym, "1h", HIST_START, HIST_END)
        n = save_klines(sym, "1h", kl)
        print(f"{sym}: {len(kl)} velas descargadas, {n} guardadas")


def prepare(sym):
    df = load_ohlcv(sym, "1h")
    df = df[df.index < pd.Timestamp(HIST_END)]
    df = add_all_indicators(df)
    df["sma_200d"] = df["close"].rolling(4800).mean()
    return df.dropna(subset=["ema_200", "adx_14", "sma_200d"])


def r_stats(trades):
    if not trades:
        return dict(n=0, win=np.nan, R_total=0.0, R_medio=np.nan)
    r = np.array([t.r_multiple for t in trades if t.r_multiple is not None])
    return dict(n=len(r), win=round((r > 0).mean() * 100, 1), R_total=round(r.sum(), 1), R_medio=round(r.mean(), 2))


def main():
    pd.set_option("display.width", 200)
    summary = []
    for strat, P in [("trend_following", FROZEN_TREND_FOLLOWING_PARAMS), ("breakout", FROZEN_BREAKOUT_PARAMS)]:
        for sym, p in P.items():
            df = prepare(sym)
            if strat == "trend_following":
                sig = trend_following.generate_signals(df, adx_threshold=p["adx_threshold"])
            else:
                sig = breakout.generate_signals(df, range_period=p["range_period"], volume_mult=p["volume_mult"])
            res = run_backtest(df, sig, atr_stop_mult=p["atr_stop_mult"])
            s = summarize(res, STARTING_CAPITAL)
            trades = [t for t in res.trades if t.exit_reason != "end_of_data"]
            bull = df["close"] > df["sma_200d"]
            t_bull = [t for t in trades if bool(bull.loc[t.entry_time])]
            t_bear = [t for t in trades if not bool(bull.loc[t.entry_time])]
            pf = s["profit_factor"]
            ok = (s["num_trades"] >= MIN_TRADES) and pf is not None and pf > MIN_PF
            print(f"\n=== {strat} | {sym} | {df.index.min().date()} -> {df.index.max().date()} ===")
            print(f"  Operaciones {s['num_trades']} | win {s['win_rate']:.1f}% | PF {pf:.2f} | R medio {s['avg_r_multiple']:.2f} "
                  f"| retorno {s['total_return_pct']:.1f}% | DD máx {s['max_drawdown_pct']:.1f}%  ->  {'PASA' if ok else 'NO PASA'}")
            rows = []
            for y in sorted({t.exit_time.year for t in trades}):
                ty = [t for t in trades if t.exit_time.year == y]
                d = df[df.index.year == y]
                bh = (d["close"].iloc[-1] / d["close"].iloc[0] - 1) * 100
                rows.append(dict(año=y, **r_stats(ty), mercado_pct=round(bh, 0)))
            print(pd.DataFrame(rows).to_string(index=False))
            rb, rr = r_stats(t_bull), r_stats(t_bear)
            print(f"  Régimen ALCISTA: {rb}\n  Régimen BAJISTA: {rr}")
            summary.append(dict(estrategia=strat, simbolo=sym, n=s["num_trades"], PF=round(pf, 2), win=round(s["win_rate"], 1),
                                R_alcista=rb["R_total"], R_bajista=rr["R_total"], pasa=ok))
    print("\n=== RESUMEN ===")
    print(pd.DataFrame(summary).to_string(index=False))


if __name__ == "__main__":
    if "--fetch" in sys.argv:
        fetch()
    else:
        main()
