"""
Fase 6 — Paper trading.

Ejecutar este script pone al día el sistema:
1. Descarga las velas más recientes de Binance (datos reales).
2. Corre el motor de backtesting ya validado (el mismo de Fase 4, sin
   ninguna lógica nueva) sobre todo el histórico hasta ahora.
3. Cualquier operación que se haya cerrado desde la última vez que se
   ejecutó este script se registra como resultado de paper trading.
4. Si queda una posición abierta al final de los datos, se informa como
   la posición "en vivo" actual (con su P&L flotante y su stop).

No hay dinero real ni ejecución en un exchange en ningún momento — todo
esto es simulación sobre datos de mercado reales.

Uso:
    python scripts/run_paper_trading.py
"""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from config import (
    FROZEN_TREND_FOLLOWING_PARAMS,
    FROZEN_BREAKOUT_PARAMS,
    STARTING_CAPITAL,
    CRYPTO_SYMBOLS,
    DEFAULT_HISTORY_DAYS,
    FORWARD_TEST_START,
)
from src.data_layer.binance_client import fetch_klines, BinanceClientError
from src.data_layer.storage import save_klines, load_ohlcv, init_db, get_last_open_time
from src.indicators.indicators import add_all_indicators
from src.strategies import trend_following, breakout
from src.backtest.engine import run_backtest
from src.paper_trading.state import (
    init_paper_trading_db, get_last_checked, set_last_checked, log_trade,
)

# Cuántos días hacia atrás se piden en cada actualización — de sobra
# para cubrir el hueco entre ejecuciones aunque pase bastante tiempo
# entre una y otra, sin tener que rehacer todo el histórico.
UPDATE_LOOKBACK_DAYS = 14   # umbral para avisar de hueco largo entre ejecuciones
OVERLAP_CANDLES = 3         # solapamiento con lo ya guardado (INSERT OR IGNORE evita duplicados)

_TF_SECONDS = {"5m": 300, "15m": 900, "1h": 3600, "4h": 14400}


def update_recent_data(symbol: str, timeframe: str) -> None:
    """
    Descarga desde la última vela guardada (con un pequeño solape) hasta
    ahora. Antes pedía siempre los últimos 14 días, lo que dejaba un
    hueco en los datos si pasaban más de 14 días entre ejecuciones.
    """
    end_time = datetime.now(timezone.utc)
    last_open_ms = get_last_open_time(symbol, timeframe)
    if last_open_ms is None:
        # Base de datos vacía o inexistente: se reconstruye todo el
        # histórico necesario (no hace falta subir ningún fichero).
        start_time = end_time - timedelta(days=DEFAULT_HISTORY_DAYS)
        print(f"  [datos] {symbol} {timeframe}: sin datos locales, descargando {DEFAULT_HISTORY_DAYS} días (puede tardar un minuto)")
    else:
        overlap = OVERLAP_CANDLES * _TF_SECONDS[timeframe]
        start_time = datetime.fromtimestamp(last_open_ms / 1000 - overlap, tz=timezone.utc)
        gap_days = (end_time - start_time).total_seconds() / 86400
        if gap_days > UPDATE_LOOKBACK_DAYS:
            print(f"  [datos] {symbol} {timeframe}: hueco de {gap_days:.0f} días desde la última vela, se recupera completo")
    try:
        klines = fetch_klines(symbol, timeframe, start_time, end_time)
    except BinanceClientError as exc:
        print(f"  [datos] ERROR descargando {symbol} {timeframe}: {exc}")
        return
    n_new = save_klines(symbol, timeframe, klines)
    print(f"  [datos] {symbol} {timeframe}: {n_new} velas nuevas guardadas")


def process_strategy(strategy_name: str, symbol: str, timeframe: str, signal_fn, signal_kwargs, atr_mult):
    df = load_ohlcv(symbol, timeframe)
    df = add_all_indicators(df)
    df = df.dropna(subset=["ema_200", "adx_14"])

    signals = signal_fn(df, **signal_kwargs)
    result = run_backtest(df, signals, atr_stop_mult=atr_mult, starting_capital=STARTING_CAPITAL)

    now = pd.Timestamp.now(tz="UTC")
    last_checked = get_last_checked(strategy_name, symbol, timeframe)

    print(f"\n=== {strategy_name} | {symbol} [{timeframe}] ===")

    fwd_start = pd.Timestamp(FORWARD_TEST_START, tz="UTC")
    new_trades = []
    fwd_closed = []
    open_position_trade = None
    for trade in result.trades:
        is_open_at_end = trade.exit_reason == "end_of_data"
        if is_open_at_end:
            if trade.entry_time >= fwd_start:
                open_position_trade = trade
            continue
        # Solo cuentan como paper trading las operaciones que ENTRARON
        # después del inicio fijo del forward test.
        if trade.entry_time < fwd_start:
            continue
        fwd_closed.append(trade)
        if last_checked is None or trade.exit_time > last_checked:
            new_trades.append(trade)

    if not new_trades:
        print("  Sin operaciones nuevas cerradas desde la última comprobación.")
    elif last_checked is None or len(new_trades) > 10:
        # Hueco largo entre ejecuciones: resumir en vez de listar todo
        wins = [t for t in new_trades if t.pnl > 0]
        total_pnl = sum(t.pnl for t in new_trades)
        print(f"  {len(new_trades)} operaciones nuevas desde la última comprobación "
              f"({len(wins)} ganadoras, {len(new_trades)-len(wins)} perdedoras, PnL total {total_pnl:+.2f} USD)")
        for t in new_trades:
            log_trade(strategy_name, symbol, timeframe, t, logged_at=now)
    else:
        for t in new_trades:
            log_trade(strategy_name, symbol, timeframe, t, logged_at=now)
            resultado = "GANADORA" if t.pnl > 0 else "PERDEDORA"
            print(f"  [CERRADA - {resultado}] entrada {t.entry_time.date()} @ {t.entry_price:.2f} -> "
                  f"salida {t.exit_time.date()} @ {t.exit_price:.2f} ({t.exit_reason}) | "
                  f"R={t.r_multiple:.2f} | PnL={t.pnl:+.2f} USD")

    if open_position_trade is not None:
        last_price = df["close"].iloc[-1]
        floating_pnl = (last_price - open_position_trade.entry_price) * open_position_trade.size
        print(f"  [POSICIÓN ABIERTA] entrada {open_position_trade.entry_time.date()} @ "
              f"{open_position_trade.entry_price:.2f} | stop actual (inicial) {open_position_trade.stop_price:.2f} | "
              f"precio actual {last_price:.2f} | P&L flotante: {floating_pnl:+.2f} USD "
              f"(nota: el stop mostrado aquí es el inicial registrado en el Trade; el trailing real "
              f"se recalcula internamente en cada ejecución)")
    else:
        print("  Sin posición abierta actualmente.")

    set_last_checked(strategy_name, symbol, timeframe, now)
    return fwd_closed, open_position_trade


def _summary_line(label, trades):
    n = len(trades)
    if n == 0:
        return f"  {label:<18} {0:>3} operaciones"
    wins = [t for t in trades if t.pnl > 0]
    gross_win = sum(t.pnl for t in wins)
    gross_loss = -sum(t.pnl for t in trades if t.pnl <= 0)
    pf = (gross_win / gross_loss) if gross_loss > 0 else float("inf")
    r_tot = sum(t.r_multiple for t in trades)
    pnl = sum(t.pnl for t in trades)
    return (f"  {label:<18} {n:>3} ops | ganadoras {len(wins):>2} ({100*len(wins)/n:4.1f}%) | "
            f"R total {r_tot:+6.1f} | PF {pf:4.2f} | PnL {pnl:+8.0f} USD")


def main():
    init_db()
    init_paper_trading_db()

    print("=== Actualizando datos desde Binance ===")
    for symbol in CRYPTO_SYMBOLS.values():
        update_recent_data(symbol, "1h")

    print(f"\nForward test fijo desde {FORWARD_TEST_START} UTC (parámetros congelados, no se reajustan).")
    all_closed, open_positions = [], []

    for symbol, params in FROZEN_TREND_FOLLOWING_PARAMS.items():
        closed, op = process_strategy(
            "trend_following", symbol, "1h",
            trend_following.generate_signals, {"adx_threshold": params["adx_threshold"]},
            params["atr_stop_mult"],
        )
        all_closed.append((f"TF {symbol}", closed))
        if op is not None:
            open_positions.append((f"TF {symbol}", op))

    for symbol, params in FROZEN_BREAKOUT_PARAMS.items():
        closed, op = process_strategy(
            "breakout", symbol, "1h",
            breakout.generate_signals,
            {"range_period": params["range_period"], "volume_mult": params["volume_mult"]},
            params["atr_stop_mult"],
        )
        all_closed.append((f"BO {symbol}", closed))
        if op is not None:
            open_positions.append((f"BO {symbol}", op))

    print("\n=== RESUMEN FORWARD TEST (acumulado desde el inicio) ===")
    for label, trades in all_closed:
        print(_summary_line(label, trades))
    flat = [t for _, ts in all_closed for t in ts]
    print(_summary_line("TOTAL", flat))
    print(f"  Posiciones abiertas ahora: {len(open_positions)}"
          + "".join(f" | {l} desde {t.entry_time:%Y-%m-%d %H:%M} @ {t.entry_price:.2f}" for l, t in open_positions))


if __name__ == "__main__":
    main()
