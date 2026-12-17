"""
Configuración central del proyecto.
Nada de credenciales reales aquí: solo parámetros de datos y riesgo.
"""

# --- Activos iniciales (fase 1: solo cripto, vía Binance público) ---
CRYPTO_SYMBOLS = {
    "BTC/USD": "BTCUSDT",
    "ETH/USD": "ETHUSDT",
}

# Los índices se añadirán en una fase posterior con otra fuente de datos
# (Binance no los tiene). Se deja el mapeo aquí como referencia futura.
INDEX_SYMBOLS = {
    "NASDAQ100": "^NDX",   # vía Yahoo Finance, más adelante
    "SP500": "^GSPC",
    "DAX40": "^GDAXI",
}

# --- Temporalidades a estudiar ---
# 15m y 1h ya estaban acordados (breakout). Se añade 4h porque Trend
# Following se va a operar en 1h y 4h como sub-estrategias separadas.
TIMEFRAMES = ["15m", "1h", "4h"]

# Mapeo de nuestro timeframe -> parámetro que espera la API de Binance
BINANCE_INTERVAL_MAP = {
    "5m": "5m",
    "15m": "15m",
    "1h": "1h",
    "4h": "4h",
}

# --- Binance REST API pública (no requiere API key para datos históricos) ---
# Se usa el espejo oficial de solo-datos (data-api.binance.vision) en vez de
# api.binance.com: este último devuelve 451 (bloqueo por geolocalización)
# desde el entorno donde se ejecuta este pipeline. Los endpoints REST de
# klines son idénticos, así que no cambia nada más.
BINANCE_BASE_URL = "https://data-api.binance.vision"
BINANCE_KLINES_ENDPOINT = "/api/v3/klines"
BINANCE_MAX_LIMIT = 1000  # máximo de velas por request que permite la API

# --- Base de datos ---
DB_PATH = "db/market_data.sqlite"

# --- Ventana histórica a descargar ---
# ~3 años (desde sept. 2023) para cubrir varios regímenes de mercado:
# recuperación 2023, tendencia alcista 2024, tramo más mixto/lateral
# 2025-2026. Un histórico corto (180 días) no permite saber si una
# estrategia funciona en general o solo se ajustó al último tramo.
DEFAULT_HISTORY_DAYS = 1095

# --- Split in-sample / out-of-sample (metodología de validación) ---
# Todo lo anterior a esta fecha es in-sample: aquí se define, prueba y
# afina cada estrategia (umbrales, parámetros, iteración libre).
# Todo lo posterior es out-of-sample: se congela y NO se toca ni se mira
# hasta que los parámetros de la estrategia estén ya fijados. Si se ajusta
# algo después de ver el resultado out-of-sample, ese resultado deja de
# servir para validar nada (deja de ser una prueba independiente).
# Regla dura: los umbrales de una estrategia no pueden cambiar una vez
# que se ha consultado su rendimiento en el tramo out-of-sample.
# Inicio FIJO del forward test (UTC). Solo las operaciones con entrada >= esta
# fecha cuentan como paper trading. Los parámetros están congelados desde
# antes de esta fecha: NO se reajustan mirando lo que ocurra después.
FORWARD_TEST_START = "2026-09-16 21:00:00"

IN_SAMPLE_END_DATE = "2026-01-01"  # UTC, exclusivo: in-sample = [inicio, esta fecha)

# --- Simulación: capital, riesgo y costes ---
# Sin dinero real en ninguna fase actual — esto es capital nocional para
# poder medir rendimiento en % y en R-múltiplos.
STARTING_CAPITAL = 10_000.0  # USD nocional

RISK_PER_TRADE = 0.005  # 0,5% del capital arriesgado por operación (acordado)

# Comisión taker de Binance spot (0,1%), aplicada en la entrada y en la
# salida por separado (no es un coste único de "ida y vuelta").
COMMISSION_RATE = 0.001

# Slippage estimado por lado (entrada y salida), conservador para BTC/ETH
# en spot con tamaños de orden moderados. Se aplica al precio de ejecución,
# no como un coste aparte.
SLIPPAGE_RATE = 0.0005

# --- Qué estrategia se opera en qué timeframe(s) ---
STRATEGY_TIMEFRAMES = {
    "trend_following": ["1h", "4h"],
    "breakout": ["15m", "1h"],
}

# --- Parámetros CONGELADOS tras calibración en in-sample (16 sep 2026) ---
# Estabilidad de vecindario y consistencia por sub-periodos comprobadas
# ambas en in-sample. A partir de aquí, regla dura: no se tocan estos
# valores después de mirar el resultado out-of-sample.
FROZEN_TREND_FOLLOWING_PARAMS = {
    "BTCUSDT": {"adx_threshold": 20.0, "atr_stop_mult": 6.0},
    "ETHUSDT": {"adx_threshold": 20.0, "atr_stop_mult": 7.0},
}

FROZEN_BREAKOUT_PARAMS = {
    "BTCUSDT": {"range_period": 30, "volume_mult": 1.7, "atr_stop_mult": 7.5},
    "ETHUSDT": {"range_period": 30, "volume_mult": 2.0, "atr_stop_mult": 6.5},
}

# Aparcadas tras la investigación de esta fase, no descartadas para siempre:
# - Breakout 15m: sin edge en todo el rango de ATR probado (demasiadas
#   operaciones de bajo valor, el coste se come la ventaja).
# - Trend Following 4h: el resultado agregado en 7 años esconde una
#   degradación real en el tramo más reciente (2024-2025); el óptimo de
#   ATR no es estable en el tiempo. Candidato a revisar con un enfoque
#   adaptativo en la Fase 9 (Optimización), no con un único número fijo.

# --- Parámetros de partida (SIN CALIBRAR) ---
# Se conservan como referencia del smoke test inicial del motor, ya
# superados por los valores congelados de arriba.
TREND_FOLLOWING_DEFAULTS = {
    "adx_threshold": 25.0,
    "atr_stop_mult": 2.5,
}

BREAKOUT_DEFAULTS = {
    "range_period": 20,
    "volume_mult": 1.5,
    "atr_stop_mult": 2.5,
}

# --- Historial validado (out-of-sample, 1 ene 2026 -> 16 sep 2026) ---
# Base del componente de "historial" del score (Fase 5). Son los
# resultados reales de la comprobación out-of-sample con los parámetros
# ya congelados — no se recalculan aquí, se referencian.
FROZEN_TRACK_RECORD = {
    ("trend_following", "BTCUSDT"): {"profit_factor": 2.86, "win_rate": 45.8},
    ("trend_following", "ETHUSDT"): {"profit_factor": 3.41, "win_rate": 44.4},
    ("breakout", "BTCUSDT"): {"profit_factor": 1.50, "win_rate": 37.1},
    ("breakout", "ETHUSDT"): {"profit_factor": 1.42, "win_rate": 38.1},
}
