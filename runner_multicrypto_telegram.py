#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Runner MULTI-CRIPTO 15m — Versión Final con keep_alive y descanso diario
------------------------------------------------------------------------
✅ Analiza múltiples criptos cada 15 minutos.
✅ Usa el motor signal_engine_confirmed_15m.py.
✅ Envía señales LONG / SHORT a Telegram (sin mostrar ATR).
✅ Pausa automáticamente entre 1:00 a.m. y 7:00 a.m. (hora local).
✅ Compatible con Render / Replit (usa keep_alive.py para mantenerse online).
"""

import os
import time
import requests
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from dotenv import load_dotenv

# === Importa el motor de señales (archivo signal_engine_confirmed_15m.py)
from signal_engine_confirmed_15m import (
    get_ohlcv,
    generate_signal_15m_seq4,
    INTERVAL,  # "15m"
)

# === Mantiene vivo el proceso online (Render / Replit)
from keep_alive import keep_alive

# ===============================
# ===== CARGA CONFIGURACIÓN =====
# ===============================
load_dotenv()

SYMBOLS = os.getenv("SYMBOLS", "BTCUSDT,ETHUSDT,BNBUSDT,SOLUSDT,LTCUSDT").split(",")
TELEGRAM_TOKEN = os.getenv("BOT_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("CHAT_ID")
TZ = ZoneInfo(os.getenv("TIMEZONE", "America/La_Paz"))

# ===============================
# ===== FUNCIONES AUXILIARES ====
# ===============================
def send_telegram(msg: str):
    """Envía un mensaje al canal o chat configurado de Telegram."""
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        print("⚠️ Falta BOT_TOKEN o CHAT_ID en .env")
        print(msg)
        return
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        data = {"chat_id": TELEGRAM_CHAT_ID, "text": msg, "parse_mode": "HTML", "disable_web_page_preview": True}
        r = requests.post(url, data=data, timeout=10)
        if not r.ok:
            print(f"⚠️ Error Telegram {r.status_code}: {r.text}")
    except Exception as e:
        print(f"⚠️ Error al enviar a Telegram: {e}")

def seconds_to_next_close_15m() -> int:
    """Calcula los segundos restantes hasta el cierre de la próxima vela de 15m."""
    now = datetime.now(timezone.utc)
    mins = now.minute % 15
    sec = now.second
    remaining = (15 - mins - 1) * 60 + (60 - sec)
    return max(1, remaining)

def dentro_horario():
    """Devuelve True si la hora local está fuera del horario de descanso (01:00 a 07:00)."""
    h = datetime.now(TZ).hour
    return not (1 <= h < 7)  # Activo desde 07:00 hasta 01:00

# ===============================
# ===== LOOP PRINCIPAL ==========
# ===============================
def main_loop():
    print("🚀 Runner MULTI-CRIPTO 15m (versión final con descanso y keep_alive)")
    print(f"📊 Analizando símbolos: {', '.join(SYMBOLS)}")
    print(f"🕒 Zona horaria local: {TZ}\n")

    last_bar_key = None  # evita duplicar dentro del mismo cierre

    while True:
        try:
            wait_s = seconds_to_next_close_15m()
            print(f"⏳ Próximo cierre en ~{wait_s//60} min")
            time.sleep(wait_s + 5)  # colchón de seguridad

            now_local = datetime.now(TZ)
            if not dentro_horario():
                print(f"😴 Descanso horario activo ({now_local.strftime('%H:%M %Z')}). Reanudando a las 07:00 a.m.\n")
                time.sleep(3600)  # espera 1 hora antes de volver a revisar
                continue

            # Timestamp exacto del cierre de vela
            now_utc = datetime.now(timezone.utc)
            block_min = (now_utc.minute // 15) * 15
            ts_close = now_utc.replace(minute=block_min, second=0, microsecond=0)
            key = ts_close.isoformat()

            if last_bar_key == key:
                print("⏭️ Vela ya procesada, esperando siguiente...\n")
                time.sleep(10)
                continue
            last_bar_key = key

            ts_str = ts_close.strftime("%Y-%m-%d %H:%M UTC")

            for symbol in SYMBOLS:
                try:
                    df = get_ohlcv(symbol)
                    sig, meta = generate_signal_15m_seq4(df)

                    if sig.action in ("LONG", "SHORT"):
                        msg = (
                            f"📊 <b>{symbol}</b> {INTERVAL}\n"
                            f"🕒 Cierre: {ts_str}\n"
                            f"🎯 <b>Señal:</b> {sig.action}\n"
                            f"🧭 Motivo: {sig.reason}\n"
                            f"💵 Entrada (ref): {sig.entry}\n"
                            f"🛑 SL sugerido: {sig.sl}\n"
                            f"🎯 TP1 sugerido: {sig.tp1}\n"
                            f"🎯 TP2 sugerido: {sig.tp2}"
                        )

                        print(f"\n✅ Señal generada para {symbol}: {sig.action}")
                        send_telegram(msg)

                    else:
                        print(f"[{symbol}] Sin señal — {sig.reason}")

                except Exception as e:
                    print(f"⚠️ Error analizando {symbol}: {e}")

            print()

        except Exception as e:
            print(f"⚠️ Error general: {e}")
            time.sleep(30)

# ===============================
# ===== EJECUCIÓN ===============
# ===============================
if __name__ == "__main__":
    # Mantiene activo el servidor Flask (Render/Replit)
    keep_alive()

    # Inicia el bot principal
    main_loop()
