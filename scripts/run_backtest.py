"""
Smoke test del motor de backtesting sobre datos reales.

IMPORTANTE: los parámetros usados aquí (TREND_FOLLOWING_DEFAULTS /
BREAKOUT_DEFAULTS en config.py) NO están calibrados. Este script sirve
para confirmar que el motor funciona de punta a punta sobre datos
reales (genera operaciones con sentido, no revienta con errores, la
curva de equity es coherente) — no para sacar conclusiones sobre si la
estrategia es buena. Eso llega en la fase de calibración, con barrido
de parámetros sobre el tramo in-sample.

Solo opera sobre el tramo IN-SAMPLE (anterior a IN_SAMPLE_END_DATE):
el out-of-sample se queda intocado, como está acordado.

Uso:
    python scripts/run_backtest.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from config import (
    CRYPTO_SYMBOLS,
    IN_SAMPLE_END_DATE,
    STARTING_CAPITAL,
    STRATEGY_TIMEFRAMES,
    TREND_FOLLOWING_DEFAULTS,
    BREAKOUT_DEFAULTS,
)
from src.data_layer.storage import load_ohlcv
from src.indicators.indicators import add_all_indicators
from src.strategies import trend_following, breakout
from src.backtest.engine import run_backtest
from src.backtest.stats import summarize


def load_in_sample(symbol: str, timeframe: str) -> pd.DataFrame:
    df = load_ohlcv(symbol, timeframe)
    df = add_all_indicators(df)
    df = df[df.index < pd.Timestamp(IN_SAMPLE_END_DATE, tz="UTC")]
    # Los indicadores de periodo largo (ema_200) generan NaN al principio
    # de la serie: se recortan esas primeras filas para no operar sobre
    # indicadores todavía no formados.
    df = df.dropna(subset=["ema_200", "adx_14"])
    return df


def run_for(strategy_name: str, symbol: str, timeframe: str) -> None:
    df = load_in_sample(symbol, timeframe)

    if strategy_name == "trend_following":
        params = TREND_FOLLOWING_DEFAULTS
        signals = trend_following.generate_signals(
            df, adx_threshold=params["adx_threshold"]
        )
        atr_mult = params["atr_stop_mult"]
    elif strategy_name == "breakout":
        params = BREAKOUT_DEFAULTS
        signals = breakout.generate_signals(
            df,
            range_period=params["range_period"],
            volume_mult=params["volume_mult"],
        )
        atr_mult = params["atr_stop_mult"]
    else:
        raise ValueError(strategy_name)

    result = run_backtest(df, signals, atr_stop_mult=atr_mult)
    stats = summarize(result, starting_capital=STARTING_CAPITAL)

    print(f"\n--- {strategy_name} | {symbol} [{timeframe}] (in-sample) ---")
    print(f"  Velas analizadas: {len(df)}  "
          f"({df.index.min().date()} → {df.index.max().date()})")
    print(f"  Señales de entrada detectadas: {int(signals.sum())}")
    print(f"  Operaciones ejecutadas: {stats['num_trades']}")
    if stats["num_trades"] > 0:
        print(f"  Win rate: {stats['win_rate']:.1f}%")
        print(f"  R-múltiplo medio: {stats['avg_r_multiple']:.2f}")
        pf = stats["profit_factor"]
        print(f"  Profit factor: {pf:.2f}" if pf is not None else "  Profit factor: n/a (sin pérdidas)")
        print(f"  Retorno total: {stats['total_return_pct']:.1f}%")
        print(f"  Máximo drawdown: {stats['max_drawdown_pct']:.1f}%")


def main():
    for symbol in CRYPTO_SYMBOLS.values():
        for tf in STRATEGY_TIMEFRAMES["trend_following"]:
            run_for("trend_following", symbol, tf)
        for tf in STRATEGY_TIMEFRAMES["breakout"]:
            run_for("breakout", symbol, tf)

    print("\nSmoke test completado. Recuerda: estos parámetros NO están "
          "calibrados todavía — esto solo confirma que el motor funciona "
          "de punta a punta sobre datos reales.")


if __name__ == "__main__":
    main()
