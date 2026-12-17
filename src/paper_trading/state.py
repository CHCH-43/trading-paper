"""
Fase 6 — Paper trading.

Persistencia del estado necesario para que cada ejecución del script
sepa qué operaciones ya se registraron en ejecuciones anteriores (para
no duplicarlas) y desde cuándo hay que "ponerse al día".

Diseño: NO hay un proceso corriendo en segundo plano entre ejecuciones
(este entorno no lo permite). Cada vez que se ejecuta
scripts/run_paper_trading.py, se corre el motor de backtesting ya
validado sobre TODO el histórico hasta el momento actual, y se
consideran "nuevas" las operaciones cerradas después de la última vez
que se miró. Es una continuación en vivo del mismo backtest, no un
motor distinto — evita reintroducir divergencias entre lo validado y
lo que corre en paper trading.
"""

import sqlite3
from contextlib import contextmanager
from typing import Optional

import pandas as pd

from config import DB_PATH

_CREATE_STATE_SQL = """
CREATE TABLE IF NOT EXISTS paper_trading_state (
    strategy        TEXT NOT NULL,
    symbol          TEXT NOT NULL,
    timeframe       TEXT NOT NULL,
    last_checked_at TEXT NOT NULL,  -- ISO 8601, UTC
    PRIMARY KEY (strategy, symbol, timeframe)
);
"""

_CREATE_TRADES_SQL = """
CREATE TABLE IF NOT EXISTS paper_trades (
    strategy        TEXT NOT NULL,
    symbol          TEXT NOT NULL,
    timeframe       TEXT NOT NULL,
    entry_time      TEXT NOT NULL,
    entry_price     REAL NOT NULL,
    stop_price      REAL NOT NULL,
    size            REAL NOT NULL,
    exit_time       TEXT NOT NULL,
    exit_price      REAL NOT NULL,
    exit_reason     TEXT NOT NULL,
    pnl             REAL NOT NULL,
    pnl_pct         REAL NOT NULL,
    r_multiple      REAL,
    logged_at       TEXT NOT NULL,   -- cuándo se registró (no cuándo se cerró)
    PRIMARY KEY (strategy, symbol, timeframe, entry_time)
);
"""


@contextmanager
def get_connection():
    conn = sqlite3.connect(DB_PATH)
    try:
        yield conn
    finally:
        conn.close()


def init_paper_trading_db() -> None:
    with get_connection() as conn:
        conn.execute(_CREATE_STATE_SQL)
        conn.execute(_CREATE_TRADES_SQL)
        conn.commit()


def get_last_checked(strategy: str, symbol: str, timeframe: str) -> Optional[pd.Timestamp]:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT last_checked_at FROM paper_trading_state "
            "WHERE strategy=? AND symbol=? AND timeframe=?",
            (strategy, symbol, timeframe),
        ).fetchone()
    if row is None:
        return None
    return pd.Timestamp(row[0], tz="UTC")


def set_last_checked(strategy: str, symbol: str, timeframe: str, ts: pd.Timestamp) -> None:
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO paper_trading_state (strategy, symbol, timeframe, last_checked_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(strategy, symbol, timeframe)
            DO UPDATE SET last_checked_at = excluded.last_checked_at
            """,
            (strategy, symbol, timeframe, ts.isoformat()),
        )
        conn.commit()


def log_trade(strategy: str, symbol: str, timeframe: str, trade, logged_at: pd.Timestamp) -> None:
    """trade: un objeto Trade de src.backtest.engine, ya cerrado."""
    with get_connection() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO paper_trades
            (strategy, symbol, timeframe, entry_time, entry_price, stop_price, size,
             exit_time, exit_price, exit_reason, pnl, pnl_pct, r_multiple, logged_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                strategy, symbol, timeframe,
                trade.entry_time.isoformat(), trade.entry_price, trade.stop_price, trade.size,
                trade.exit_time.isoformat(), trade.exit_price, trade.exit_reason,
                trade.pnl, trade.pnl_pct, trade.r_multiple, logged_at.isoformat(),
            ),
        )
        conn.commit()


def load_paper_trades_log() -> pd.DataFrame:
    with get_connection() as conn:
        return pd.read_sql_query("SELECT * FROM paper_trades ORDER BY exit_time ASC", conn)
