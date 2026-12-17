"""
Comprobación OUT-OF-SAMPLE — se ejecuta UNA sola vez, con los parámetros
ya congelados en config.py (FROZEN_TREND_FOLLOWING_PARAMS /
FROZEN_BREAKOUT_PARAMS), calibrados exclusivamente sobre el tramo
in-sample.

Regla acordada: después de ejecutar esto y ver el resultado, estos
parámetros no se pueden volver a ajustar. Si el resultado aquí es malo,
la conclusión es que la estrategia (tal como está definida) no es
suficientemente robusta — no es una invitación a re-calibrar sobre
estos mismos datos, porque eso los convertiría en in-sample de facto.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from config import (
    IN_SAMPLE_END_DATE,
    FROZEN_TREND_FOLLOWING_PARAMS,
    FROZEN_BREAKOUT_PARAMS,
    STARTING_CAPITAL,
)
from src.data_layer.storage import load_ohlcv
from src.indicators.indicators import add_all_indicators
from src.strategies import trend_following, breakout
from src.backtest.engine import run_backtest
from src.backtest.stats import summarize


def load_out_of_sample(symbol: str, timeframe: str) -> pd.DataFrame:
    df = load_ohlcv(symbol, timeframe)
    df = add_all_indicators(df)
    df = df[df.index >= pd.Timestamp(IN_SAMPLE_END_DATE, tz="UTC")]
    df = df.dropna(subset=["ema_200", "adx_14"])
    return df


def report(strategy_name, symbol, timeframe, df, signals, atr_mult):
    result = run_backtest(df, signals, atr_stop_mult=atr_mult)
    stats = summarize(result, starting_capital=STARTING_CAPITAL)
    pf = stats["profit_factor"]
    print(f"\n=== {strategy_name} | {symbol} [{timeframe}] — OUT-OF-SAMPLE ===")
    print(f"  Periodo: {df.index.min().date()} -> {df.index.max().date()} ({len(df)} velas)")
    print(f"  Operaciones: {stats['num_trades']}")
    if stats["num_trades"] > 0:
        print(f"  Win rate: {stats['win_rate']:.1f}%")
        print(f"  R-múltiplo medio: {stats['avg_r_multiple']:.2f}")
        print(f"  Profit factor: {pf:.2f}" if pf is not None else "  Profit factor: n/a")
        print(f"  Retorno total: {stats['total_return_pct']:.1f}%")
        print(f"  Máximo drawdown: {stats['max_drawdown_pct']:.1f}%")


def main():
    for symbol, params in FROZEN_TREND_FOLLOWING_PARAMS.items():
        df = load_out_of_sample(symbol, "1h")
        signals = trend_following.generate_signals(df, adx_threshold=params["adx_threshold"])
        report("trend_following", symbol, "1h", df, signals, params["atr_stop_mult"])

    for symbol, params in FROZEN_BREAKOUT_PARAMS.items():
        df = load_out_of_sample(symbol, "1h")
        signals = breakout.generate_signals(
            df, range_period=params["range_period"], volume_mult=params["volume_mult"]
        )
        report("breakout", symbol, "1h", df, signals, params["atr_stop_mult"])


if __name__ == "__main__":
    main()
