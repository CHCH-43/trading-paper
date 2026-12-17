"""
Motor de backtesting evento-a-evento (vela a vela), de un solo activo.

Este motor existe además de vectorbt precisamente para validar que un
resultado optimista en vectorbt no esconde look-ahead bias. El diseño
sigue estas reglas, deliberadamente estrictas:

1. Las señales de entrada (src/strategies/*) se generan con datos
   disponibles hasta el CIERRE de la vela t.
2. La orden de entrada se ejecuta en la APERTURA de la vela t+1, nunca
   en el cierre de t: en el instante en que se confirma la señal (cierre
   de t) ya no se puede operar al precio de cierre de t, solo al
   siguiente precio realmente disponible.
3. El stop (inicial o trailing) se evalúa vela a vela contra el mínimo
   (low) de cada vela: si el low toca o perfora el stop, la salida se
   considera ejecutada en esa vela, al precio del stop — aproximación
   estándar y conservadora.
4. Solo una posición abierta a la vez. Mientras hay una posición abierta
   se ignoran nuevas señales de entrada (sin piramidación en esta
   versión).
5. Se aplican comisión y slippage tanto en la entrada como en la salida,
   nunca solo en una de las dos puntas.

Simplificación consciente: el stop se comprueba en la MISMA vela en que
se abre la posición (con el precio de apertura ya conocido), lo que en
teoría permite una entrada y salida en la misma vela si la volatilidad
es extrema. Es una aproximación conservadora, no un error: en la
práctica, curte el resultado a favor de "peor caso", no a favor de la
estrategia.
"""

from dataclasses import dataclass, field
from typing import List, Optional

import pandas as pd

from config import RISK_PER_TRADE, COMMISSION_RATE, SLIPPAGE_RATE, STARTING_CAPITAL


@dataclass
class Trade:
    entry_time: pd.Timestamp
    entry_price: float
    stop_price: float            # stop inicial, en el momento de la entrada
    size: float                  # unidades del activo (ej. BTC)
    exit_time: Optional[pd.Timestamp] = None
    exit_price: Optional[float] = None
    exit_reason: Optional[str] = None   # "initial_stop" | "trailing_stop" | "end_of_data"
    pnl: Optional[float] = None
    pnl_pct: Optional[float] = None
    r_multiple: Optional[float] = None  # pnl / riesgo inicial arriesgado


@dataclass
class BacktestResult:
    trades: List[Trade] = field(default_factory=list)
    equity_curve: Optional[pd.Series] = None


def run_backtest(
    df: pd.DataFrame,
    entry_signals: pd.Series,
    atr_stop_mult: float,
    atr_col: str = "atr_14",
    starting_capital: float = STARTING_CAPITAL,
    risk_per_trade: float = RISK_PER_TRADE,
    commission_rate: float = COMMISSION_RATE,
    slippage_rate: float = SLIPPAGE_RATE,
) -> BacktestResult:
    """
    df: OHLCV + indicadores, índice datetime ordenado ascendente.
    entry_signals: Series booleana alineada con df.index (True = señal
        de entrada detectada al cierre de esa vela; se ejecuta en la
        apertura de la vela siguiente).
    atr_stop_mult: multiplicador de ATR usado tanto para el stop inicial
        como para el trailing (mismo valor para ambos).

    Solo largo. Devuelve un BacktestResult con la lista de operaciones y
    la curva de equity (capital simulado a lo largo del tiempo).
    """
    if not df.index.is_monotonic_increasing:
        raise ValueError("df debe estar ordenado cronológicamente")
    if len(df) < 2:
        raise ValueError("df necesita al menos 2 velas")

    index = df.index
    n = len(df)

    capital = starting_capital
    equity = pd.Series(index=index, dtype=float)

    trades: List[Trade] = []
    position: Optional[Trade] = None
    current_stop: Optional[float] = None
    highest_close_since_entry: Optional[float] = None
    pending_entry = False

    for i in range(n):
        ts = index[i]
        row = df.iloc[i]

        # --- 1. Ejecutar entrada pendiente de la vela anterior, en la
        #        apertura de ESTA vela ---
        if pending_entry and position is None:
            fill_price = row["open"] * (1 + slippage_rate)
            atr_at_signal = df.iloc[i - 1][atr_col]  # conocido al cierre de la vela anterior
            stop_price = fill_price - atr_at_signal * atr_stop_mult

            risk_amount = capital * risk_per_trade
            risk_per_unit = fill_price - stop_price

            if risk_per_unit <= 0:
                # ATR degenerada (no debería pasar con datos reales, pero
                # se protege igualmente): se descarta esta entrada
                pending_entry = False
            else:
                size = risk_amount / risk_per_unit
                entry_cost = size * fill_price * commission_rate
                capital -= entry_cost

                position = Trade(
                    entry_time=ts,
                    entry_price=fill_price,
                    stop_price=stop_price,
                    size=size,
                )
                current_stop = stop_price
                highest_close_since_entry = fill_price
                pending_entry = False

        # --- 2. Si hay posición abierta: actualizar trailing y comprobar
        #        si esta vela dispara la salida ---
        if position is not None:
            highest_close_since_entry = max(highest_close_since_entry, row["close"])
            atr_now = row[atr_col]
            candidate_trailing = highest_close_since_entry - atr_now * atr_stop_mult
            current_stop = max(current_stop, candidate_trailing)

            if row["low"] <= current_stop:
                exit_price = current_stop * (1 - slippage_rate)
                exit_cost = position.size * exit_price * commission_rate

                gross_pnl = (exit_price - position.entry_price) * position.size
                net_pnl = gross_pnl - exit_cost
                initial_risk = (position.entry_price - position.stop_price) * position.size

                position.exit_time = ts
                position.exit_price = exit_price
                position.exit_reason = (
                    "trailing_stop" if current_stop > position.stop_price + 1e-9
                    else "initial_stop"
                )
                position.pnl = net_pnl
                position.pnl_pct = net_pnl / (position.entry_price * position.size)
                position.r_multiple = net_pnl / initial_risk if initial_risk > 0 else None

                capital += net_pnl
                trades.append(position)

                position = None
                current_stop = None
                highest_close_since_entry = None

        # --- 3. Si no hay posición ni entrada pendiente, comprobar señal
        #        de esta vela (se ejecutará en la vela SIGUIENTE) ---
        if position is None and not pending_entry:
            if bool(entry_signals.iloc[i]):
                pending_entry = True

        # --- 4. Registrar equity de esta vela (capital + PnL flotante) ---
        floating_pnl = (
            (row["close"] - position.entry_price) * position.size if position else 0.0
        )
        equity.iloc[i] = capital + floating_pnl

    # Si queda una posición abierta al final de los datos disponibles, se
    # cierra al último precio para poder medir el resultado (no se deja
    # "flotando" fuera del periodo analizado)
    if position is not None:
        last_row = df.iloc[-1]
        exit_price = last_row["close"] * (1 - slippage_rate)
        exit_cost = position.size * exit_price * commission_rate

        gross_pnl = (exit_price - position.entry_price) * position.size
        net_pnl = gross_pnl - exit_cost
        initial_risk = (position.entry_price - position.stop_price) * position.size

        position.exit_time = index[-1]
        position.exit_price = exit_price
        position.exit_reason = "end_of_data"
        position.pnl = net_pnl
        position.pnl_pct = net_pnl / (position.entry_price * position.size)
        position.r_multiple = net_pnl / initial_risk if initial_risk > 0 else None

        capital += net_pnl
        trades.append(position)
        equity.iloc[-1] = capital

    return BacktestResult(trades=trades, equity_curve=equity)
