import MetaTrader5 as mt5
from datetime import datetime, timedelta
from config_v2 import (
    CUENTAS_MT5, BE_TRIGGER_R, BE_OFFSET_USD,
    TRAILING_TRIGGER_R, TRAILING_PUNTOS
)

def vigilar_posiciones_y_cierres(gestor):
    eventos = []
    for nombre_cuenta, cfg in CUENTAS_MT5.items():
        if not gestor.conectar(nombre_cuenta):
            continue

        simbolo = cfg["simbolo"]
        info = mt5.symbol_info(simbolo)
        tick = mt5.symbol_info_tick(simbolo)
        if not info or not tick:
            continue

        posiciones = [p for p in (mt5.positions_get(symbol=simbolo) or []) if p.magic in (cfg["magic"], 0)]

        for p in posiciones:
            riesgo_ini = abs(p.price_open - p.sl)
            if riesgo_ini <= 0:
                continue

            if p.type == mt5.POSITION_TYPE_BUY:
                avance = tick.bid - p.price_open
                r_actual = avance / riesgo_ini
                nuevo_sl = None

                if r_actual >= TRAILING_TRIGGER_R:
                    cand = round(tick.bid - (TRAILING_PUNTOS * info.point), 2)
                    if cand > p.sl + 0.50:
                        nuevo_sl = cand
                elif r_actual >= BE_TRIGGER_R:
                    cand = round(p.price_open + BE_OFFSET_USD, 2)
                    if p.sl < cand:
                        nuevo_sl = cand

                if nuevo_sl:
                    mt5.order_send({
                        "action": mt5.TRADE_ACTION_SLTP,
                        "symbol": simbolo,
                        "position": p.ticket,
                        "sl": nuevo_sl,
                        "tp": p.tp
                    })
                    eventos.append(f"🛡️ [{nombre_cuenta}] Ticket {p.ticket} SL movido a {nuevo_sl} ({r_actual:.1f}R)")

            elif p.type == mt5.POSITION_TYPE_SELL:
                avance = p.price_open - tick.ask
                r_actual = avance / riesgo_ini
                nuevo_sl = None

                if r_actual >= TRAILING_TRIGGER_R:
                    cand = round(tick.ask + (TRAILING_PUNTOS * info.point), 2)
                    if cand < p.sl - 0.50:
                        nuevo_sl = cand
                elif r_actual >= BE_TRIGGER_R:
                    cand = round(p.price_open - BE_OFFSET_USD, 2)
                    if p.sl > cand or p.sl == 0:
                        nuevo_sl = cand

                if nuevo_sl:
                    mt5.order_send({
                        "action": mt5.TRADE_ACTION_SLTP,
                        "symbol": simbolo,
                        "position": p.ticket,
                        "sl": nuevo_sl,
                        "tp": p.tp
                    })
                    eventos.append(f"🛡️ [{nombre_cuenta}] Ticket {p.ticket} SL movido a {nuevo_sl} ({r_actual:.1f}R)")

        desde = datetime.now() - timedelta(days=2)
        deals = mt5.history_deals_get(desde, datetime.now() + timedelta(hours=6)) or []
        for d in deals:
            if d.magic == cfg["magic"] and d.entry == mt5.DEAL_ENTRY_OUT:
                pnl_neto = round(d.profit + d.swap + d.commission, 2)
                aud = gestor.cerebro.auditar_y_evolucionar(d.position_id, d.price, pnl_neto)
                if aud:
                    msg = (
                        f"🧬 **AUDITORIA Y APRENDIZAJE V2**\n"
                        f"Cuenta: `{aud['cuenta']}` | Setup: `{aud['estrategia']}`\n"
                        f"Resultado: **{aud['resultado']}** (${aud['pnl_usd']:+.2f} USD)\n"
                        f"Genoma ADN: `v{aud['genoma']}`"
                    )
                    if aud["mutaciones"]:
                        msg += "\nCambios ADN:\n• " + "\n• ".join(aud["mutaciones"])
                    eventos.append(msg)

    return eventos

def cerrar_todas_las_cuentas(gestor):
    cerradas = 0
    for nombre_cuenta, cfg in CUENTAS_MT5.items():
        if not gestor.conectar(nombre_cuenta):
            continue
        simbolo = cfg["simbolo"]
        tick = mt5.symbol_info_tick(simbolo)
        if not tick:
            continue
        for p in (mt5.positions_get(symbol=simbolo) or []):
            tipo_cierre = mt5.ORDER_TYPE_SELL if p.type == mt5.POSITION_TYPE_BUY else mt5.ORDER_TYPE_BUY
            precio = tick.bid if tipo_cierre == mt5.ORDER_TYPE_SELL else tick.ask
            res = mt5.order_send({
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": simbolo,
                "volume": p.volume,
                "type": tipo_cierre,
                "position": p.ticket,
                "price": precio,
                "deviation": 40,
                "magic": cfg["magic"],
                "comment": "CIERRE_TOTAL_V2"
            })
            if res and res.retcode == mt5.TRADE_RETCODE_DONE:
                cerradas += 1
    return cerradas