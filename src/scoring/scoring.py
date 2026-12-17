"""
Fase 5 — Scoring.

Convierte una señal ya detectada por src/strategies/* en una puntuación
explicable de 0 a 100. El chatbot (Fase 7) usa este score y su desglose
para EXPLICAR la oportunidad — nunca lo calcula ni lo ajusta él mismo.
Este módulo es parte del motor cuantitativo, no del LLM.

Diseño acordado:
- Sin señal, no hay score — la puerta de entrada es la propia función
  de señales de la estrategia (src/strategies/*), no este módulo.
- Cada timeframe puntúa solo con sus propios datos, sin confluencia
  entre timeframes (ej. una señal de 1h no se ve afectada por lo que
  esté haciendo el 4h).
- El score es puramente informativo en esta fase: no modula el tamaño
  de posición, que sigue fijo en RISK_PER_TRADE (0,5%).

Composición del score (0-100):
- 60 puntos máx.: historial validado en OUT-OF-SAMPLE de esa combinación
  exacta estrategia+símbolo (profit factor 1.0 -> 0 puntos, profit
  factor 3.0 o más -> 60 puntos, interpolado linealmente). Es el
  componente dominante a propósito: una señal de una combinación con
  edge demostrado siempre puntúa más que una de una combinación sin
  historial, por buena pinta que tenga esa señal concreta.
- 40 puntos máx.: calidad de la señal concreta en el momento en que se
  dispara — cuánto supera los umbrales mínimos que exige la estrategia
  (no es "si" dispara, ya lo hizo; es "con cuánto margen").
"""

from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple

import pandas as pd

from config import FROZEN_TREND_FOLLOWING_PARAMS, FROZEN_BREAKOUT_PARAMS, FROZEN_TRACK_RECORD

MAX_TRACK_RECORD_POINTS = 60.0
MAX_QUALITY_POINTS = 40.0


@dataclass
class ScoreBreakdown:
    total: float
    track_record_points: float
    signal_quality_points: float
    track_record_profit_factor: Optional[float]
    track_record_win_rate: Optional[float]
    quality_factors: Dict[str, float] = field(default_factory=dict)
    band: str = "débil"


def _track_record_score(strategy: str, symbol: str) -> Tuple[float, Optional[float], Optional[float]]:
    record = FROZEN_TRACK_RECORD.get((strategy, symbol))
    if record is None:
        # Combinación sin historial validado (ej. una estrategia aparcada
        # como Breakout 15m o TF 4h): no se le da ningún punto de
        # confianza histórica, a propósito.
        return 0.0, None, None

    pf = record["profit_factor"]
    wr = record["win_rate"]
    pf_clamped = max(1.0, min(pf, 3.0))
    points = (pf_clamped - 1.0) / (3.0 - 1.0) * MAX_TRACK_RECORD_POINTS
    return points, pf, wr


def _band(total: float) -> str:
    # Umbrales elegidos para que ambas estrategias puedan diferenciar
    # señales dentro de su propio rango: con el historial de Breakout
    # (PF ~1.4-1.5) aportando solo 13-15 de los 60 puntos posibles, un
    # umbral de "moderada" en 60 dejaría a Breakout SIEMPRE en "débil",
    # sin importar la calidad de la señal concreta — no diferenciaría
    # nada. Con 45, una señal de Breakout de alta calidad sí puede
    # llegar a "moderada", reflejando que tiene menos edge validado que
    # Trend Following, pero sigue siendo informativo dentro de sí misma.
    if total >= 70:
        return "fuerte"
    if total >= 45:
        return "moderada"
    return "débil"


def _trend_following_quality(row: pd.Series, params: Dict) -> Tuple[float, Dict[str, float]]:
    """
    0-25 puntos: cuánto supera el ADX al umbral mínimo exigido (el
    doble del umbral = puntuación máxima de este factor).
    0-15 puntos: separación entre EMA20 y EMA50 en el cruce, como % del
    precio (una tendencia que arranca con más separación relativa parte
    con más confirmación).
    """
    adx_threshold = params["adx_threshold"]
    adx = float(row["adx_14"])
    adx_excess = max(0.0, (adx - adx_threshold) / adx_threshold)
    adx_points = min(adx_excess, 1.0) * 25.0

    ema_gap_pct = float((row["ema_20"] - row["ema_50"]) / row["close"] * 100)
    gap_points = min(max(ema_gap_pct, 0.0) / 1.5, 1.0) * 15.0

    return adx_points + gap_points, {
        "adx_actual": round(adx, 1),
        "adx_umbral": adx_threshold,
        "ema_gap_pct": round(ema_gap_pct, 3),
    }


def _breakout_quality(row: pd.Series, prior_high: float, params: Dict) -> Tuple[float, Dict[str, float]]:
    """
    0-25 puntos: cuánto supera el volumen al múltiplo mínimo exigido
    (el doble del múltiplo mínimo = puntuación máxima de este factor).
    0-15 puntos: cuánto supera el cierre al nivel de ruptura, en %
    (una ruptura más decidida parte con más fuerza).
    """
    volume_mult = params["volume_mult"]
    volume_ratio = float(row["volume"] / row["volume_sma_20"])
    volume_excess = max(0.0, (volume_ratio - volume_mult) / volume_mult)
    volume_points = min(volume_excess, 1.0) * 25.0

    breakout_pct = float((row["close"] - prior_high) / prior_high * 100)
    breakout_points = min(max(breakout_pct, 0.0) / 1.0, 1.0) * 15.0

    return volume_points + breakout_points, {
        "volume_ratio": round(volume_ratio, 2),
        "volume_mult_exigido": volume_mult,
        "breakout_pct": round(breakout_pct, 3),
    }


def score_trend_following_signal(symbol: str, row: pd.Series) -> ScoreBreakdown:
    """row debe corresponder a una vela donde ya se sabe que hay señal
    (entry_signals[t] == True) — este módulo no vuelve a comprobar la
    condición de entrada, solo puntúa."""
    params = FROZEN_TREND_FOLLOWING_PARAMS[symbol]
    track_points, pf, wr = _track_record_score("trend_following", symbol)
    quality_points, factors = _trend_following_quality(row, params)
    total = track_points + quality_points

    return ScoreBreakdown(
        total=round(total, 1),
        track_record_points=round(track_points, 1),
        signal_quality_points=round(quality_points, 1),
        track_record_profit_factor=pf,
        track_record_win_rate=wr,
        quality_factors=factors,
        band=_band(total),
    )


def score_breakout_signal(symbol: str, row: pd.Series, prior_high: float) -> ScoreBreakdown:
    """Igual que score_trend_following_signal; prior_high se calcula con
    src.strategies.breakout.prior_high_series y se pasa ya extraído
    para la vela correspondiente."""
    params = FROZEN_BREAKOUT_PARAMS[symbol]
    track_points, pf, wr = _track_record_score("breakout", symbol)
    quality_points, factors = _breakout_quality(row, prior_high, params)
    total = track_points + quality_points

    return ScoreBreakdown(
        total=round(total, 1),
        track_record_points=round(track_points, 1),
        signal_quality_points=round(quality_points, 1),
        track_record_profit_factor=pf,
        track_record_win_rate=wr,
        quality_factors=factors,
        band=_band(total),
    )
