#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Motor de señales 15m — Versión final confirmada ✅
--------------------------------------------------
Analiza las 4 últimas velas cerradas de 15 minutos
y genera una señal LONG, SHORT o NO_TRADE según:

LONG:
  - ADX ≥ 20 en las 4 velas y estrictamente creciente o decreciente
  - EMA20 > EMA50 en las 4 velas
  - RSI estrictamente creciente

SHORT:
  - ADX ≥ 20 en las 4 velas y estrictamente creciente o decreciente
  - EMA20 < EMA50 en las 4 velas
  - RSI estrictamente decreciente

ATR solo se usa para sugerir SL y TP (no condiciona la señal)
"""

from dataclasses import dataclass
from datetime import datetime, timezone
import requests
import pandas as pd
import numpy as np

# =========================
# ===== CONFIGURACIÓN =====
# =========================
INTERVAL = "15m"
LIMIT = 300  # suficiente para cálculos estables
EMA_FAST = 20
EMA_SLOW = 50
RSI_LEN = 14
ADX_LEN = 14
ATR_LEN = 14
ADX_MIN = 20
ATR_MULT_SL = 1.2  # sugerencia, no condición

# =========================
# ===== DESCARGA DATOS ====
# =========================
def fetch_klines_binance(symbol: str, interval: str = INTERVAL, limit: int = LIMIT) -> pd.DataFrame:
    """Descarga velas OHLCV desde Binance."""
    url = "https://data-api.binance.vision/api/v3/klines"
    params = {"symbol": symbol, "interval": interval, "limit": limit}
    r = requests.get(url, params=params, timeout=15)
    r.raise_for_status()
    raw = r.json()
    cols = ["open_time","open","high","low","close","volume","close_time",
            "quote_volume","trades","taker_base","taker_quote","ignore"]
    df = pd.DataFrame(raw, columns=cols)
    df["open_time"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
    df["close_time"] = pd.to_datetime(df["close_time"], unit="ms", utc=True)
    for c in ["open","high","low","close","volume"]:
        df[c] = df[c].astype(float)
    return df[["open_time","open","high","low","close","volume","close_time"]]

def get_ohlcv(symbol: str, interval: str = INTERVAL, limit: int = LIMIT) -> pd.DataFrame:
    """Obtiene el DataFrame OHLCV listo para análisis."""
    return fetch_klines_binance(symbol, interval, limit)

# =========================
# ===== INDICADORES =======
# =========================
def ema(series: pd.Series, n: int) -> pd.Series:
    return series.ewm(span=n, adjust=False).mean()

def rsi(series: pd.Series, n: int = 14) -> pd.Series:
    delta = series.diff()
    up = delta.clip(lower=0).ewm(alpha=1/n, adjust=False).mean()
    down = -delta.clip(upper=0).ewm(alpha=1/n, adjust=False).mean()
    rs = up / (down + 1e-12)
    return 100 - (100 / (1 + rs))

def _true_range(df: pd.DataFrame) -> pd.Series:
    prev_close = df["close"].shift()
    ranges = pd.concat([
        df["high"] - df["low"],
        (df["high"] - prev_close).abs(),
        (df["low"] - prev_close).abs(),
    ], axis=1)
    return ranges.max(axis=1)

def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    tr = _true_range(df)
    return tr.ewm(alpha=1/n, adjust=False).mean()

def adx(df: pd.DataFrame, n: int = 14) -> pd.Series:
    high, low = df["high"], df["low"]
    up_move = high.diff()
    down_move = -low.diff()
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
    tr = _true_range(df)
    atr_ = tr.ewm(alpha=1/n, adjust=False).mean()
    plus_di = 100 * pd.Series(plus_dm, index=df.index).ewm(alpha=1/n, adjust=False).mean() / (atr_ + 1e-12)
    minus_di = 100 * pd.Series(minus_dm, index=df.index).ewm(alpha=1/n, adjust=False).mean() / (atr_ + 1e-12)
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di + 1e-12)
    return dx.ewm(alpha=1/n, adjust=False).mean()

# =========================
# ===== FUNCIONES AUX =====
# =========================
def strictly_increasing(values: pd.Series) -> bool:
    """True si todos los valores son estrictamente crecientes."""
    return all(values.iloc[i] > values.iloc[i-1] for i in range(1, len(values)))

def strictly_decreasing(values: pd.Series) -> bool:
    """True si todos los valores son estrictamente decrecientes."""
    return all(values.iloc[i] < values.iloc[i-1] for i in range(1, len(values)))

# =========================
# ===== SEÑALES 15M =======
# =========================
@dataclass
class Signal:
    action: str            # "LONG" | "SHORT" | "NO_TRADE"
    entry: float | None
    sl: float | None       # sugerencia
    tp1: float | None      # sugerencia
    tp2: float | None      # sugerencia
    atr: float | None      # referencia
    reason: str

def generate_signal_15m_seq4(df: pd.DataFrame) -> tuple[Signal, dict]:
    """
    Evalúa las últimas 4 velas CERRADAS (excluye la actual).
    Requiere:
      - ADX ≥ 20 y estrictamente creciente o decreciente
      - LONG:  EMA20 > EMA50 en las 4, RSI creciente
      - SHORT: EMA20 < EMA50 en las 4, RSI decreciente
    """
    d = df.copy()
    d["ema20"] = ema(d["close"], EMA_FAST)
    d["ema50"] = ema(d["close"], EMA_SLOW)
    d["rsi"]   = rsi(d["close"], RSI_LEN)
    d["adx"]   = adx(d, ADX_LEN)
    d["atr"]   = atr(d, ATR_LEN)

    recent = d.iloc[-5:-1].copy()  # 4 velas cerradas
    if len(recent) < 4:
        return Signal("NO_TRADE", None, None, None, None, None, "Historial insuficiente"), {}

    adx_seq = recent["adx"]
    rsi_seq = recent["rsi"]
    ema20_seq = recent["ema20"]
    ema50_seq = recent["ema50"]

    # ADX válido si >=20 en todas y creciente o decreciente
    adx_ok = (adx_seq >= ADX_MIN).all() and (strictly_increasing(adx_seq) or strictly_decreasing(adx_seq))

    long_ok = adx_ok and (ema20_seq > ema50_seq).all() and strictly_increasing(rsi_seq)
    short_ok = adx_ok and (ema20_seq < ema50_seq).all() and strictly_decreasing(rsi_seq)

    last_closed = d.iloc[-2]
    price = float(last_closed["close"])
    atr_val = float(last_closed["atr"])

    # Señal LONG
    if long_ok and not short_ok:
        sl = round(price - ATR_MULT_SL * atr_val, 2)
        R = price - sl
        tp1 = round(price + R, 2)
        tp2 = round(price + 2*R, 2)
        sig = Signal(
            "LONG", round(price, 2), sl, tp1, tp2, round(atr_val, 2),
            f"LONG confirmado 4/4 (ADX≥{ADX_MIN} y ↑/↓, EMA20>EMA50, RSI↑)."
        )
        return sig, {"adx_ok": adx_ok, "long_ok": True, "short_ok": False}

    # Señal SHORT
    if short_ok and not long_ok:
        sl = round(price + ATR_MULT_SL * atr_val, 2)
        R = sl - price
        tp1 = round(price - R, 2)
        tp2 = round(price - 2*R, 2)
        sig = Signal(
            "SHORT", round(price, 2), sl, tp1, tp2, round(atr_val, 2),
            f"SHORT confirmado 4/4 (ADX≥{ADX_MIN} y ↑/↓, EMA20<EMA50, RSI↓)."
        )
        return sig, {"adx_ok": adx_ok, "long_ok": False, "short_ok": True}

    # Sin señal
    return Signal("NO_TRADE", None, None, None, None, round(atr_val, 2), "Sin confirmación 4/4"), {
        "adx_ok": adx_ok, "long_ok": False, "short_ok": False
    }

# =========================
# ===== DEBUG LOCAL =======
# =========================
if __name__ == "__main__":
    sym = "BTCUSDT"
    df = get_ohlcv(sym)
    sig, meta = generate_signal_15m_seq4(df)
    import json
    print(json.dumps({
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "symbol": sym,
        "timeframe": INTERVAL,
        "signal": sig.__dict__,
        "meta": meta
    }, ensure_ascii=False, indent=2))
