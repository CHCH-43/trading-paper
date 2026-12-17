"""
Script Fase 1: descarga histórico de BTC/USDT y ETH/USDT en 15m y 1h
desde Binance y lo guarda en SQLite.

Uso:
    python scripts/fetch_data.py
    python scripts/fetch_data.py --days 90          # histórico más corto
    python scripts/fetch_data.py --symbols BTCUSDT  # solo un símbolo

Requiere conexión a internet (api.binance.com). No requiere API key:
solo se usa el endpoint público de velas históricas.
"""

import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Permite ejecutar el script desde la raíz del proyecto
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import CRYPTO_SYMBOLS, TIMEFRAMES, DEFAULT_HISTORY_DAYS
from src.data_layer.binance_client import fetch_klines, BinanceClientError
from src.data_layer.storage import init_db, save_klines


def main():
    parser = argparse.ArgumentParser(description="Descarga OHLCV de Binance")
    parser.add_argument("--days", type=int, default=DEFAULT_HISTORY_DAYS,
                         help="Días de histórico a descargar hacia atrás")
    parser.add_argument("--symbols", nargs="+", default=None,
                         help="Símbolos Binance a descargar, ej. BTCUSDT ETHUSDT")
    parser.add_argument("--timeframes", nargs="+", default=None,
                         help="Temporalidades, ej. 15m 1h")
    args = parser.parse_args()

    symbols = args.symbols or list(CRYPTO_SYMBOLS.values())
    timeframes = args.timeframes or TIMEFRAMES

    end_time = datetime.now(timezone.utc)
    start_time = end_time - timedelta(days=args.days)

    print(f"Inicializando base de datos...")
    init_db()

    for symbol in symbols:
        for tf in timeframes:
            print(f"Descargando {symbol} [{tf}] desde {start_time.date()} "
                  f"hasta {end_time.date()}...")
            try:
                klines = fetch_klines(symbol, tf, start_time, end_time)
            except BinanceClientError as exc:
                print(f"  ERROR: {exc}", file=sys.stderr)
                continue

            inserted = save_klines(symbol, tf, klines)
            print(f"  {len(klines)} velas descargadas, "
                  f"{inserted} nuevas guardadas en la base de datos.")

    print("Descarga completada.")


if __name__ == "__main__":
    main()
