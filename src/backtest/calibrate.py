"""
Calibración por barrido de parámetros (grid search) sobre el tramo
in-sample.

Reutiliza el mismo motor de backtesting (src/backtest/engine.py) para
cada combinación de parámetros — no existe una versión "rápida"
alternativa del motor para calibración: la única fuente de verdad de
la simulación sigue siendo el motor evento-a-evento ya validado, para
no reintroducir el riesgo de look-ahead bias que ese motor existe para
evitar.
"""

import itertools
from typing import Callable, Dict, List

import pandas as pd

from config import STARTING_CAPITAL
from src.backtest.engine import run_backtest
from src.backtest.stats import summarize


def grid_search(
    df: pd.DataFrame,
    signal_fn: Callable[..., pd.Series],
    param_grid: Dict[str, list],
    signal_param_names: List[str],
) -> pd.DataFrame:
    """
    param_grid: todos los parámetros a barrer, incluyendo 'atr_stop_mult'
        (parámetro del motor, no de la función de señales).
    signal_param_names: qué claves de param_grid son argumentos de
        signal_fn; el resto se pasa al motor (hoy en día, solo
        'atr_stop_mult').

    Devuelve un DataFrame con una fila por combinación: los parámetros
    usados + las estadísticas de resultado (src.backtest.stats.summarize).
    No descarta ninguna combinación — el filtrado por robustez (mínimo
    de operaciones, etc.) se hace fuera, sobre este DataFrame completo.
    """
    keys = list(param_grid.keys())
    combos = list(itertools.product(*param_grid.values()))

    rows = []
    for combo in combos:
        params = dict(zip(keys, combo))
        signal_kwargs = {k: params[k] for k in signal_param_names}
        atr_stop_mult = params["atr_stop_mult"]

        signals = signal_fn(df, **signal_kwargs)
        result = run_backtest(df, signals, atr_stop_mult=atr_stop_mult)
        stats = summarize(result, starting_capital=STARTING_CAPITAL)

        rows.append({**params, **stats})

    return pd.DataFrame(rows)
