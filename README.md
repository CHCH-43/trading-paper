# Trading System (cripto, paper trading)

**Estado:** Fase 7 hecha (API de solo lectura). Paper trading en marcha desde 2026-09-16 21:00 UTC. Sin dinero real, sin credenciales, sin ejecución automática.

## Cómo retomarlo en un chat nuevo (sin subir nada)

1. Abre el chat con esta carpeta conectada (`Documentos\trading-system`).
2. Di: "ejecuta el paper trading".
3. `python scripts/run_paper_trading.py` descarga solo lo que falte (si no hay base de datos, reconstruye ~3 años de velas 1h en ~40 s), recalcula todo con los parámetros congelados y muestra el resumen del forward test desde el inicio fijo (`FORWARD_TEST_START` en `config.py`).
4. No hace falta subir zips ni la base de datos: los datos son públicos y el resultado es determinista.

Bloque 2 (ensemble diario, `src/strategies/ensemble_daily.py`): réplica de Zarattini, Pagani y Barbon (2025), reglas fijadas antes de probarla, en paper trading junto a la cartera principal.

Reglas: parámetros congelados (`config.py`), no se retocan mirando datos posteriores al inicio del forward test.

Test de regresión (17-dic-2026, BD borrada): 46 operaciones cerradas, 4 ganadoras, -20.3 R. 

---

# Trading System — Fase 1: Datos e Indicadores

## Qué hace esto ahora mismo

- Descarga histórico OHLCV de **BTC/USDT** y **ETH/USDT** en **15m** y **1h**
  desde la API pública de Binance (sin API key).
- Lo guarda en SQLite (`db/market_data.sqlite`), sin duplicados aunque
  vuelvas a ejecutar la descarga.
- Calcula el set de indicadores acordado: EMA 20/50/200, RSI, MACD, ATR,
  ADX, media de volumen, VWAP aproximado (rolling, ver nota abajo).
- Incluye un script de **verificación de calidad de datos** (huecos,
  duplicados, valores inconsistentes) — no avances a estrategias sin
  pasar esto en limpio.

## Qué NO hace todavía (a propósito)

- Índices (Nasdaq 100, S&P 500, DAX): necesitan otra fuente de datos
  (Binance no los tiene). Se añadirán en la siguiente iteración.
- Ninguna lógica de estrategia, señal, scoring ni backtesting.
- Ninguna conexión a dinero real ni credenciales de exchange.

## Instalación

```bash
cd trading-system
python3 -m venv venv
source venv/bin/activate    # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

## Uso

1. Descargar datos (por defecto, 180 días de histórico):

```bash
python scripts/fetch_data.py
```

Opciones:
```bash
python scripts/fetch_data.py --days 90
python scripts/fetch_data.py --symbols BTCUSDT
python scripts/fetch_data.py --timeframes 15m 1h
```

2. Verificar calidad de los datos descargados:

```bash
python scripts/verify_data.py
```

Revisa cualquier ⚠️ en la salida antes de seguir. Si hay huecos grandes
o valores inconsistentes, hay que decidir cómo tratarlos (¿rellenar?
¿descartar el rango? ¿investigar por qué?) antes de construir nada encima.

3. (Opcional) Probar que los indicadores calculan correctamente con
   datos sintéticos, sin necesidad de red:

```bash
python tests/test_indicators_smoke.py
```

## Nota sobre el VWAP

El VWAP implementado es una **media móvil ponderada por volumen sobre
una ventana** (20 velas por defecto), no el VWAP de sesión clásico que
verás en mercados con horario definido. Cripto cotiza 24/7 y no tiene
una "apertura de sesión" natural, así que no hay un punto de reseteo
obvio. Cuando incorporemos índices habrá que revisar si tiene sentido
usar VWAP de sesión ahí y dejar este rolling VWAP solo para cripto.

## Siguiente paso

Con datos verificados y limpios, el siguiente paso es construir las
reglas exactas de las estrategias #1 (Trend Following EMA+ADX) y
#2 (Breakout con volumen) sobre estos datos reales, ya con umbrales
concretos — no antes.

## Datos FRED

This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis. [Terms of Use](https://fred.stlouisfed.org/docs/api/terms_of_use.html).
Para usar la API, crear el secret `FRED_API_KEY` en Settings > Secrets and variables > Actions.
