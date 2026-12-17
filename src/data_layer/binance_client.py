"""
Cliente mínimo para la API pública de Binance (sin autenticación).

Solo se usa el endpoint de klines (velas OHLCV), que es público y no
requiere API key. No se guarda ni se necesita ninguna credencial.

Referencia: https://binance-docs.github.io/apidocs/spot/en/#kline-candlestick-data
"""

import time
from datetime import datetime, timezone
from typing import List, Dict

import requests

from config import (
    BINANCE_BASE_URL,
    BINANCE_KLINES_ENDPOINT,
    BINANCE_MAX_LIMIT,
    BINANCE_INTERVAL_MAP,
)

# Columnas que devuelve Binance en cada vela, en este orden exacto
_KLINE_FIELDS = [
    "open_time", "open", "high", "low", "close", "volume",
    "close_time", "quote_asset_volume", "num_trades",
    "taker_buy_base_volume", "taker_buy_quote_volume", "ignore",
]


class BinanceClientError(Exception):
    pass


def _to_ms(dt: datetime) -> int:
    return int(dt.replace(tzinfo=timezone.utc).timestamp() * 1000)


def fetch_klines(
    symbol: str,
    timeframe: str,
    start_time: datetime,
    end_time: datetime,
    max_retries: int = 3,
) -> List[Dict]:
    """
    Descarga velas OHLCV para un símbolo y timeframe entre dos fechas,
    paginando automáticamente porque la API limita a 1000 velas por request.

    No hace ningún cálculo ni indicador: solo trae los datos crudos.
    """
    if timeframe not in BINANCE_INTERVAL_MAP:
        raise ValueError(f"Timeframe no soportado: {timeframe}")

    interval = BINANCE_INTERVAL_MAP[timeframe]
    all_klines: List[Dict] = []

    current_start = _to_ms(start_time)
    final_end = _to_ms(end_time)

    session = requests.Session()
    url = BINANCE_BASE_URL + BINANCE_KLINES_ENDPOINT

    while current_start < final_end:
        params = {
            "symbol": symbol,
            "interval": interval,
            "startTime": current_start,
            "endTime": final_end,
            "limit": BINANCE_MAX_LIMIT,
        }

        attempt = 0
        while True:
            try:
                resp = session.get(url, params=params, timeout=10)
                resp.raise_for_status()
                break
            except requests.RequestException as exc:
                attempt += 1
                if attempt > max_retries:
                    raise BinanceClientError(
                        f"Fallo al descargar {symbol} {timeframe}: {exc}"
                    ) from exc
                time.sleep(1.5 * attempt)  # backoff simple

        raw = resp.json()
        if not raw:
            break

        for row in raw:
            record = dict(zip(_KLINE_FIELDS, row))
            all_klines.append(record)

        # Avanzar el cursor a la vela siguiente a la última recibida
        last_open_time = raw[-1][0]
        current_start = last_open_time + 1

        # Respeto básico del rate limit público de Binance
        time.sleep(0.25)

    return all_klines
