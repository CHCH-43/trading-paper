"""
Barrido de parámetros (grid search) para Trend Following y Breakout,
sobre el tramo in-sample, para BTC/USDT y ETH/USDT en sus timeframes
correspondientes.

Criterio acordado: una combinación necesita >= MIN_TRADES operaciones
in-sample para considerarse una muestra mínimamente fiable. Ese umbral
se usa solo para ETIQUETAR resultados, no para ocultarlos — se muestran
todas las combinaciones, ordenadas, para poder seguir iterando y
mejorando sin perder visibilidad de nada (según lo pedido).

Primera pasada con una rejilla razonable, no exhaustiva: el objetivo es
localizar zonas prometedoras de parámetros para afinar en una siguiente
ronda, no un barrido definitivo de una sola vez.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from config import CRYPTO_SYMBOLS, IN_SAMPLE_END_DATE, STRATEGY_TIMEFRAMES
from src.data_layer.storage import load_ohlcv
from src.indicators.indicators import add_all_indicators
from src.strategies import trend_following, breakout
from src.backtest.calibrate import grid_search

MIN_TRADES = 70

TREND_FOLLOWING_GRID = {
    "adx_threshold": [20, 25, 30],
    "atr_stop_mult": [1.5, 2.0, 2.5, 3.0, 3.5, 4.0],
}

BREAKOUT_GRID_1H = {
    "range_period": [10, 20, 30],
    "volume_mult": [1.3, 1.7, 2.0],
    "atr_stop_mult": [2.0, 2.5, 3.0],
}

# Rejilla más compacta en 15m: cada pasada tarda ~8s por el volumen de
# velas (80k+), así que esta primera ronda explora menos puntos; se
# afina alrededor de lo que salga mejor en una siguiente ronda.
BREAKOUT_GRID_15M = {
    "range_period": [15, 30],
    "volume_mult": [1.3, 2.0],
    "atr_stop_mult": [2.0, 3.0],
}


def load_in_sample(symbol: str, timeframe: str) -> pd.DataFrame:
    df = load_ohlcv(symbol, timeframe)
    df = add_all_indicators(df)
    df = df[df.index < pd.Timestamp(IN_SAMPLE_END_DATE, tz="UTC")]
    df = df.dropna(subset=["ema_200", "adx_14"])
    return df


def run_group(strategy_name, signal_fn, grid, signal_params, symbol, timeframe, all_results):
    df = load_in_sample(symbol, timeframe)
    results = grid_search(df, signal_fn, grid, signal_params)
    results.insert(0, "strategy", strategy_name)
    results.insert(1, "symbol", symbol)
    results.insert(2, "timeframe", timeframe)
    results["meets_min_trades"] = results["num_trades"] >= MIN_TRADES
    all_results.append(results)

    top = results.sort_values(
        "avg_r_multiple", ascending=False, na_position="last"
    ).head(5)
    cols_show = [c for c in results.columns if c not in ("strategy", "symbol", "timeframe")]
    n_robust = int(results["meets_min_trades"].sum())
    print(f"\n=== {strategy_name} | {symbol} [{timeframe}] — "
          f"{len(results)} combinaciones ({n_robust} con >= {MIN_TRADES} trades) ===")
    print(top[cols_show].to_string(index=False))


def main():
    all_results = []

    for symbol in CRYPTO_SYMBOLS.values():
        for tf in STRATEGY_TIMEFRAMES["trend_following"]:
            run_group(
                "trend_following", trend_following.generate_signals,
                TREND_FOLLOWING_GRID, ["adx_threshold"],
                symbol, tf, all_results,
            )

    for symbol in CRYPTO_SYMBOLS.values():
        run_group(
            "breakout", breakout.generate_signals,
            BREAKOUT_GRID_1H, ["range_period", "volume_mult"],
            symbol, "1h", all_results,
        )
        run_group(
            "breakout", breakout.generate_signals,
            BREAKOUT_GRID_15M, ["range_period", "volume_mult"],
            symbol, "15m", all_results,
        )

    full = pd.concat(all_results, ignore_index=True)
    out_path = "/mnt/user-data/outputs/calibracion_in_sample.csv"
    full.to_csv(out_path, index=False)
    print(f"\nTotal: {len(full)} combinaciones probadas. "
          f"Resultado completo guardado en {out_path}")


if __name__ == "__main__":
    main()
