#!/bin/bash
export WINEPREFIX=/home/francast3/.wine_axi
export WINEDEBUG=-all
export PYTHONUTF8=1

DIR_BOT="/home/francast3/TradingBot_V2"
DIR_BACKUP="$DIR_BOT/respaldo_estable"
LOG_VIG="$DIR_BOT/vigilante.log"
FALLOS=0

registrar() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" >> "$LOG_VIG"; }

notificar_tg() {
    python3 -c '
import sys, requests
sys.path.append("/home/francast3/TradingBot_V2")
try:
    from config_v2 import TELEGRAM_TOKEN, TELEGRAM_CHAT_ID
    requests.post(f"https://telegram.org{TELEGRAM_TOKEN}/sendMessage", json={"chat_id": TELEGRAM_CHAT_ID, "text": sys.argv[1]}, timeout=10)
except Exception:
    pass
' "$1"
}

registrar "=== VIGILANTE TOTAL ACTIVO ==="
while true; do
    pgrep -f "Axi MetaTrader 5 Terminal" > /dev/null || { registrar "Reiniciando Axi MT5"; wine "C:\Program Files\Axi MetaTrader 5 Terminal\terminal64.exe" /portable & sleep 8; }
    pgrep -f "FTMO Global Markets MT5 Terminal" > /dev/null || { registrar "Reiniciando FTMO MT5"; wine "C:\Program Files\FTMO Global Markets MT5 Terminal\terminal64.exe" /portable & sleep 8; }
    pgrep -f "C:\\\\Program Files\\\\MetaTrader 5 Terminal\\\\terminal64.exe" > /dev/null || { registrar "Reiniciando MT5 Generico"; wine "C:\Program Files\MetaTrader 5 Terminal\terminal64.exe" /portable & sleep 8; }

    if ! pgrep -f "servidor_mcp_v2.py" > /dev/null; then
        FALLOS=$((FALLOS + 1))
        registrar "ALERTA: Bot V2 caido (Intento #$FALLOS)"
        pkill -9 -f "servidor_mcp_v2.py" 2>/dev/null
        sleep 2
        if ! python3 -m py_compile "$DIR_BOT"/*.py 2>/dev/null || [ "$FALLOS" -ge 2 ]; then
            registrar "CRITICO: Restaurando respaldo estable..."
            cp "$DIR_BACKUP"/*.py "$DIR_BOT/"
            FALLOS=0
            notificar_tg "🛡️ VIGILANTE: Error en TradingBot V2. Respaldo estable restaurado y servidor reiniciado."
        else
            notificar_tg "🔄 VIGILANTE: TradingBot V2 reiniciado desde ultima actualizacion."
        fi
        cd "$DIR_BOT"
        nohup wine "C:\Program Files\Python311\python.exe" servidor_mcp_v2.py > bot.log 2>&1 &
        sleep 10
    else
        FALLOS=0
        python3 -m py_compile "$DIR_BOT"/*.py 2>/dev/null && cp -u "$DIR_BOT"/*.py "$DIR_BACKUP/"
    fi

    pgrep -f "servidor_compras.py" > /dev/null || { registrar "Reiniciando AppCompras"; cd /home/francast3/AppCompras; nohup /home/francast3/Panel_Control/venv/bin/python servidor_compras.py > compras.log 2>&1 & sleep 5; }
    sleep 15
done
