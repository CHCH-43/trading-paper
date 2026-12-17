"""
Comparación con comprar y mantener (listón a batir).
Para cada activo y periodo: rentabilidad y caída máxima de B&H, y de las
dos estrategias congeladas con el riesgo actual (0,5 %) y escaladas.
Uso: python scripts/run_benchmark.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config
import numpy as np, pandas as pd

def run(db, label):
    config.DB_PATH = db
    from src.data_layer import storage
    storage.DB_PATH = db
    from src.indicators.indicators import add_all_indicators
    from src.strategies import trend_following, breakout
    from src.backtest.engine import run_backtest
    rows = []
    for sym in ("BTCUSDT", "ETHUSDT"):
        df = storage.load_ohlcv(sym, "1h")
        df = add_all_indicators(df).dropna(subset=["ema_200", "adx_14"])
        yrs = (df.index[-1] - df.index[0]).days / 365.25
        c = df["close"]
        bh_ret = c.iloc[-1] / c.iloc[0] - 1
        bh_dd = (c / c.cummax() - 1).min()
        rows.append((label, sym, "Comprar y mantener", bh_ret, bh_dd, yrs))
        tf = config.FROZEN_TREND_FOLLOWING_PARAMS[sym]
        bo = config.FROZEN_BREAKOUT_PARAMS[sym]
        s_tf = trend_following.generate_signals(df, adx_threshold=tf["adx_threshold"])
        s_bo = breakout.generate_signals(df, range_period=bo["range_period"], volume_mult=bo["volume_mult"])
        for name, sig, m in (("Trend Following", s_tf, tf["atr_stop_mult"]), ("Breakout", s_bo, bo["atr_stop_mult"])):
            r = run_backtest(df, sig, atr_stop_mult=m, starting_capital=config.STARTING_CAPITAL)
            eq = r.equity_curve
            ret = eq.iloc[-1] / eq.iloc[0] - 1
            dd = (eq / eq.cummax() - 1).min()
            rows.append((label, sym, name + " (0,5% riesgo)", ret, dd, yrs))
    return rows

all_rows = run("db/history_pre2023.sqlite", "2017-08 a 2023-09") + run("db/market_data.sqlite", "2023-09 a 2026-12")
print(f"{'Periodo':<18}{'Activo':<9}{'Método':<28}{'Rent. total':>12}{'Anual':>8}{'Caída máx':>11}{'Rent/Caída':>11}")
for p, s, m, ret, dd, yrs in all_rows:
    ann = (1 + ret) ** (1 / yrs) - 1 if ret > -1 else -1
    print(f"{p:<18}{s:<9}{m:<28}{ret*100:>11.0f}%{ann*100:>7.1f}%{dd*100:>10.0f}%{(ann/abs(dd)):>11.2f}")
