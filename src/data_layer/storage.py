"""
Persistencia de datos OHLCV en SQLite.

Diseño deliberadamente simple: una tabla, clave única compuesta para
evitar duplicados, e inserción idempotente (se puede volver a correr
el fetch sin generar velas repetidas).
"""

import sqlite3
from contextlib import contextmanager
from typing import List, Dict

from config import DB_PATH

_CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS ohlcv_data (
    symbol          TEXT NOT NULL,
    timeframe       TEXT NOT NULL,
    open_time       INTEGER NOT NULL,   -- epoch ms, inicio de la vela
    open            REAL NOT NULL,
    high            REAL NOT NULL,
    low             REAL NOT NULL,
    close           REAL NOT NULL,
    volume          REAL NOT NULL,
    close_time      INTEGER NOT NULL,
    num_trades      INTEGER,
    PRIMARY KEY (symbol, timeframe, open_time)
);
"""

_CREATE_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_ohlcv_lookup
ON ohlcv_data (symbol, timeframe, open_time);
"""


@contextmanager
def get_connection():
    conn = sqlite3.connect(DB_PATH)
    try:
        yield conn
    finally:
        conn.close()


def init_db() -> None:
    from pathlib import Path
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    with get_connection() as conn:
        conn.execute(_CREATE_TABLE_SQL)
        conn.execute(_CREATE_INDEX_SQL)
        conn.commit()


def save_klines(symbol: str, timeframe: str, klines: List[Dict]) -> int:
    """
    Guarda velas en la base de datos. Usa INSERT OR IGNORE para que
    volver a ejecutar el fetch no duplique filas si se solapan rangos.
    Devuelve el número de filas efectivamente insertadas (nuevas).
    """
    if not klines:
        return 0

    rows = [
        (
            symbol,
            timeframe,
            int(k["open_time"]),
            float(k["open"]),
            float(k["high"]),
            float(k["low"]),
            float(k["close"]),
            float(k["volume"]),
            int(k["close_time"]),
            int(k["num_trades"]),
        )
        for k in klines
    ]

    with get_connection() as conn:
        cur = conn.executemany(
            """
            INSERT OR IGNORE INTO ohlcv_data
            (symbol, timeframe, open_time, open, high, low, close,
             volume, close_time, num_trades)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        conn.commit()
        return cur.rowcount


def get_last_open_time(symbol: str, timeframe: str):
    """
    open_time (epoch ms) de la última vela guardada para un símbolo y
    timeframe, o None si todavía no hay ninguna. Sirve para que la
    actualización de datos continúe desde donde se quedó, sin dejar
    huecos aunque pase mucho tiempo entre ejecuciones.
    """
    with get_connection() as conn:
        row = conn.execute(
            "SELECT MAX(open_time) FROM ohlcv_data WHERE symbol = ? AND timeframe = ?",
            (symbol, timeframe),
        ).fetchone()
    return row[0] if row and row[0] is not None else None


def load_ohlcv(symbol: str, timeframe: str):
    """
    Carga todas las velas guardadas para un símbolo/timeframe,
    ordenadas cronológicamente. Devuelve un pandas.DataFrame.
    """
    import pandas as pd

    with get_connection() as conn:
        df = pd.read_sql_query(
            """
            SELECT * FROM ohlcv_data
            WHERE symbol = ? AND timeframe = ?
            ORDER BY open_time ASC
            """,
            conn,
            params=(symbol, timeframe),
        )

    if df.empty:
        return df

    df["datetime"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
    df = df.set_index("datetime")
    return df
