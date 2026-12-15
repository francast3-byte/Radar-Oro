#!/bin/bash
export WINEPREFIX=/home/francast3/.wine_axi
export WINEDEBUG=-all
wine "C:\Program Files\Axi MetaTrader 5 Terminal\terminal64.exe" /portable &
sleep 5
wine "C:\Program Files\FTMO Global Markets MT5 Terminal\terminal64.exe" /portable &
sleep 5
wine "C:\Program Files\MetaTrader 5 Terminal\terminal64.exe" /portable &
sleep 10
cd /home/francast3/TradingBot_V2
nohup wine "C:\Program Files\Python311\python.exe" servidor_mcp_v2.py > bot.log 2>&1 &
