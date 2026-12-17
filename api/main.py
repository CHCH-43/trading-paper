"""
Fase 7 — Chatbot: capa de API de SOLO LECTURA.

Esta es la frontera dura acordada desde la Fase 0: el LLM nunca calcula
señales, scores, ni decide operar por su cuenta. Todo lo que puede
hacer es LLAMAR a estos endpoints (function calling) y explicar en
lenguaje natural lo que devuelven. Ningún endpoint de este archivo
escribe, ejecuta ni modifica nada — solo lee del motor cuantitativo ya
validado en las Fases 1-6.

Para ejecutar:
    uvicorn api.main:app --reload

Nota de seguridad: sin API keys ni credenciales de exchange en ningún
sitio de este archivo, por diseño.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from typing import List, Optional

import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from config import (
    FROZEN_TREND_FOLLOWING_PARAMS,
    FROZEN_BREAKOUT_PARAMS,
    FROZEN_TRACK_RECORD,
    STARTING_CAPITAL,
)
from src.data_layer.storage import load_ohlcv, init_db
from src.indicators.indicators import add_all_indicators
from src.strategies import trend_following, breakout
from src.backtest.engine import run_backtest
from src.scoring.scoring import score_trend_following_signal, score_breakout_signal
from src.paper_trading.state import init_paper_trading_db, load_paper_trades_log

app = FastAPI(
    title="Trading System — API de solo lectura",
    description="Interfaz de function calling para el chatbot. Ningún endpoint escribe ni ejecuta nada.",
    version="1.0",
)

_STRATEGY_FN = {
    "trend_following": trend_following.generate_signals,
    "breakout": breakout.generate_signals,
}
_FROZEN_PARAMS = {
    "trend_following": FROZEN_TREND_FOLLOWING_PARAMS,
    "breakout": FROZEN_BREAKOUT_PARAMS,
}


# --- Modelos de respuesta ---

class TrackRecord(BaseModel):
    strategy: str
    symbol: str
    profit_factor: float
    win_rate: float


class SignalStatus(BaseModel):
    strategy: str
    symbol: str
    timeframe: str
    has_signal_on_last_closed_candle: bool
    last_candle_time: str
    score: Optional[float] = None
    score_band: Optional[str] = None
    score_breakdown: Optional[dict] = None


class OpenPosition(BaseModel):
    strategy: str
    symbol: str
    timeframe: str
    entry_time: str
    entry_price: float
    initial_stop_price: float
    size: float
    current_price: float
    floating_pnl: float


class ClosedTrade(BaseModel):
    strategy: str
    symbol: str
    timeframe: str
    entry_time: str
    exit_time: str
    exit_reason: str
    pnl: float
    r_multiple: Optional[float]


def _run_full(strategy: str, symbol: str, timeframe: str):
    df = load_ohlcv(symbol, timeframe)
    if df.empty:
        raise HTTPException(status_code=404, detail=f"Sin datos para {symbol} {timeframe}")
    df = add_all_indicators(df)
    df = df.dropna(subset=["ema_200", "adx_14"])

    params = _FROZEN_PARAMS[strategy].get(symbol)
    if params is None:
        raise HTTPException(status_code=404, detail=f"Sin parámetros congelados para {strategy}/{symbol}")

    if strategy == "trend_following":
        signals = trend_following.generate_signals(df, adx_threshold=params["adx_threshold"])
    else:
        signals = breakout.generate_signals(df, range_period=params["range_period"], volume_mult=params["volume_mult"])

    result = run_backtest(df, signals, atr_stop_mult=params["atr_stop_mult"], starting_capital=STARTING_CAPITAL)
    return df, signals, params, result


@app.on_event("startup")
def _startup():
    init_db()
    init_paper_trading_db()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/track-record", response_model=List[TrackRecord])
def track_record():
    """Historial validado (out-of-sample) de cada combinación estrategia+símbolo."""
    return [
        TrackRecord(strategy=s, symbol=sym, profit_factor=r["profit_factor"], win_rate=r["win_rate"])
        for (s, sym), r in FROZEN_TRACK_RECORD.items()
    ]


@app.get("/signals/current", response_model=List[SignalStatus])
def current_signals():
    """
    Para cada combinación estrategia+símbolo ya validada, indica si la
    ÚLTIMA vela cerrada disponible generó una señal de entrada, y si es
    así, su score explicable. No ejecuta nada — solo informa.
    """
    out = []
    for strategy, symbol_params in _FROZEN_PARAMS.items():
        for symbol in symbol_params:
            df, signals, params, _ = _run_full(strategy, symbol, "1h")
            last_ts = df.index[-1]
            has_signal = bool(signals.iloc[-1])

            score_val, band, breakdown = None, None, None
            if has_signal:
                if strategy == "trend_following":
                    sb = score_trend_following_signal(symbol, df.iloc[-1])
                else:
                    prior_high = breakout.prior_high_series(df, params["range_period"]).iloc[-1]
                    sb = score_breakout_signal(symbol, df.iloc[-1], prior_high)
                score_val, band, breakdown = sb.total, sb.band, sb.quality_factors

            out.append(SignalStatus(
                strategy=strategy, symbol=symbol, timeframe="1h",
                has_signal_on_last_closed_candle=has_signal,
                last_candle_time=last_ts.isoformat(),
                score=score_val, score_band=band, score_breakdown=breakdown,
            ))
    return out


@app.get("/positions/open", response_model=List[OpenPosition])
def open_positions():
    """Posiciones actualmente abiertas (simuladas), si las hay, en cualquiera de las combinaciones validadas."""
    out = []
    for strategy, symbol_params in _FROZEN_PARAMS.items():
        for symbol in symbol_params:
            df, _, _, result = _run_full(strategy, symbol, "1h")
            open_trade = next((t for t in result.trades if t.exit_reason == "end_of_data"), None)
            if open_trade is None:
                continue
            last_price = float(df["close"].iloc[-1])
            floating_pnl = (last_price - open_trade.entry_price) * open_trade.size
            out.append(OpenPosition(
                strategy=strategy, symbol=symbol, timeframe="1h",
                entry_time=open_trade.entry_time.isoformat(),
                entry_price=open_trade.entry_price,
                initial_stop_price=open_trade.stop_price,
                size=open_trade.size,
                current_price=last_price,
                floating_pnl=floating_pnl,
            ))
    return out


@app.get("/trades/recent", response_model=List[ClosedTrade])
def recent_trades(limit: int = 10):
    """Últimas operaciones cerradas registradas en paper trading (Fase 6)."""
    log = load_paper_trades_log()
    if log.empty:
        return []
    log = log.sort_values("exit_time", ascending=False).head(limit)
    return [
        ClosedTrade(
            strategy=row["strategy"], symbol=row["symbol"], timeframe=row["timeframe"],
            entry_time=row["entry_time"], exit_time=row["exit_time"],
            exit_reason=row["exit_reason"], pnl=row["pnl"], r_multiple=row["r_multiple"],
        )
        for _, row in log.iterrows()
    ]
