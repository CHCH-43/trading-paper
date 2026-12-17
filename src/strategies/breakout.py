"""
Estrategia Breakout con volumen: ruptura del máximo de N velas previas,
confirmada por volumen por encima de su media móvil.

Igual que trend_following.py, este módulo solo decide cuándo se genera
la señal de entrada; la salida la gestiona el motor de backtesting.
"""

import pandas as pd


def prior_high_series(df: pd.DataFrame, range_period: int) -> pd.Series:
    """
    Máximo de las `range_period` velas ANTERIORES a cada vela (la vela
    actual queda excluida — de ahí el .shift(1) antes del .rolling).
    Se expone por separado de generate_signals para poder reutilizarla
    en el módulo de scoring (Fase 5), que necesita saber cuánto superó
    el cierre a este nivel, no solo si lo superó.
    """
    return df["high"].shift(1).rolling(window=range_period).max()


def generate_signals(
    df: pd.DataFrame,
    range_period: int = 20,
    volume_mult: float = 1.5,
) -> pd.Series:
    """
    df debe incluir ya 'high', 'close', 'volume' y 'volume_sma_20'
    (calculadas con src.indicators.indicators.add_all_indicators).

    Señal de entrada larga en la vela t: el cierre de t supera el máximo
    de las `range_period` velas ANTERIORES a t, y el volumen de t supera
    volume_sma_20 de t multiplicado por volume_mult.

    Devuelve una Series booleana alineada con df.index, con la misma
    garantía anti-look-ahead que el resto de estrategias: la señal en t
    solo usa información hasta el cierre de t.
    """
    prior_high = prior_high_series(df, range_period)
    breakout = df["close"] > prior_high

    volume_confirm = df["volume"] > (df["volume_sma_20"] * volume_mult)

    return (breakout & volume_confirm).fillna(False)
