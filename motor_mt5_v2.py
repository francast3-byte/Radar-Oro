import os
import json
import math
import subprocess
from datetime import datetime, timedelta
import MetaTrader5 as mt5
import pandas as pd
import numpy as np
from config_v2 import (
    CUENTAS_MT5, TZ_PUQ, ZONAS_PATH,
    HORA_INICIO_OPERATIVA, HORA_FIN_OPERATIVA,
    BLOQUEO_ROLLOVER_INI, BLOQUEO_ROLLOVER_FIN,
    MAX_TRADES_DIA, MAX_PERDIDAS_DIA, COOLDOWN_TRAS_SL_MIN,
    SL_MINIMO_USD, SL_PISO_ATR_USD
)

class GestorMT5:
    def __init__(self, cerebro):
        self.cerebro = cerebro
        self.terminales_abiertas = set()
        self.abrir_todas_las_terminales()

    def abrir_todas_las_terminales(self):
        for nombre, cfg in CUENTAS_MT5.items():
            if nombre not in self.terminales_abiertas:
                ruta = cfg["path"]
                if os.path.exists(ruta):
                    subprocess.Popen([ruta], creationflags=0x00000010)
                    self.terminales_abiertas.add(nombre)

    def conectar(self, nombre_cuenta: str) -> bool:
        if nombre_cuenta not in self.terminales_abiertas:
            self.abrir_todas_las_terminales()
        cfg = CUENTAS_MT5[nombre_cuenta]
        mt5.shutdown()
        ok = mt5.initialize(
            path=cfg["path"],
            login=cfg["login"],
            password=cfg["password"],
            server=cfg["server"]
        )
        if not ok:
            return False
        mt5.symbol_select(cfg["simbolo"], True)
        return True

    def tiene_posicion_cuenta(self, nombre_cuenta: str) -> bool:
        cfg = CUENTAS_MT5[nombre_cuenta]
        if not self.conectar(nombre_cuenta):
            return True
        sim = cfg["simbolo"]
        pos = mt5.positions_get(symbol=sim) or []
        ords = mt5.orders_get(symbol=sim) or []
        return len(pos) > 0 or len(ords) > 0

    def hay_posiciones_activas_v2(self) -> bool:
        for cta in CUENTAS_MT5.keys():
            if self.tiene_posicion_cuenta(cta):
                return True
        return False

    def obtener_filling_mode(self, simbolo: str) -> int:
        info = mt5.symbol_info(simbolo)
        if not info:
            return mt5.ORDER_FILLING_IOC
        filling = info.filling_mode
        if filling & 1:
            return mt5.ORDER_FILLING_FOK
        if filling & 2:
            return mt5.ORDER_FILLING_IOC
        return mt5.ORDER_FILLING_RETURN

    def en_horario_permitido(self, es_manual: bool = False):
        ahora = datetime.now(TZ_PUQ)
        if ahora.weekday() >= 5:
            return False, "Fin de semana (Sabado y Domingo cerrado)"
        hm = (ahora.hour, ahora.minute)
        if BLOQUEO_ROLLOVER_INI <= hm <= BLOQUEO_ROLLOVER_FIN:
            return False, "Bloqueo Rollover FTMO (18:45-20:15 PUQ)"
        if not es_manual and not (HORA_INICIO_OPERATIVA <= hm <= HORA_FIN_OPERATIVA):
            return False, "Fuera de horario (05:00-17:00 PUQ)"
        adn = self.cerebro.cargar_adn()
        if not es_manual and ahora.hour in adn["filtros_aprendidos"]["horas_bloqueadas"]:
            return False, f"Hora {ahora.hour:02d}:00 bloqueada por ADN"
        return True, "OK"

    def verificar_guardianes_cuenta(self, nombre_cuenta: str, es_manual: bool = False):
        cfg = CUENTAS_MT5[nombre_cuenta]
        ahora = datetime.now(TZ_PUQ)
        hoy = ahora.strftime("%Y-%m-%d")

        trades, perdidas, ult_sl = self.cerebro.obtener_metricas_dia(hoy, nombre_cuenta)
        if trades >= MAX_TRADES_DIA:
            return False, f"Limite diario en {nombre_cuenta} ({MAX_TRADES_DIA} trades)"
        if perdidas >= MAX_PERDIDAS_DIA:
            return False, f"Bloqueo activo en {nombre_cuenta} ({MAX_PERDIDAS_DIA} perdidas)"
        if not es_manual and ult_sl and (ahora - ult_sl) < timedelta(minutes=COOLDOWN_TRAS_SL_MIN):
            rest = COOLDOWN_TRAS_SL_MIN - int((ahora - ult_sl).total_seconds() // 60)
            return False, f"Enfriamiento activo ({rest} min restantes)"

        if not self.conectar(nombre_cuenta):
            return False, f"Error conexion terminal {nombre_cuenta}"

        acc = mt5.account_info()
        if not acc:
            return False, "Error leyendo account_info"

        if cfg["piso_equidad"] and acc.equity <= cfg["piso_equidad"]:
            return False, f"Equidad ${acc.equity:.2f} <= piso ${cfg['piso_equidad']}"

        sim = cfg["simbolo"]
        pos = mt5.positions_get(symbol=sim) or []
        ords = mt5.orders_get(symbol=sim) or []
        if len(pos) >= 1 or len(ords) >= 1:
            return False, "Anti-acumulacion: ya existe posicion/orden en cuenta"

        limite_diario = acc.balance * cfg["max_perdida_diaria_pct"]
        pnl_dia = acc.equity - acc.balance
        riesgo_req = (acc.balance * cfg["riesgo_val"]) if cfg["tipo_riesgo"] == "porcentaje" else cfg["riesgo_val"]
        if (limite_diario + pnl_dia) < riesgo_req:
            return False, f"Tope diario cercano (Margen: ${limite_diario + pnl_dia:.2f} < Riesgo: ${riesgo_req:.2f})"

        return True, "OK"

    def calcular_lotaje_y_sl_adaptativo(self, simbolo: str, precio: float, direccion: str, dist_sl_inicial: float, balance: float, cfg: dict, peso_adn: float):
        info = mt5.symbol_info(simbolo)
        if not info or dist_sl_inicial <= 0:
            return 0.0, dist_sl_inicial

        r_base = (balance * cfg["riesgo_val"]) if cfg["tipo_riesgo"] == "porcentaje" else cfg["riesgo_val"]
        riesgo_usd = r_base * peso_adn

        if cfg["colchon_max_usd"] and riesgo_usd > cfg["colchon_max_usd"]:
            riesgo_usd = cfg["colchon_max_usd"]

        ticks = dist_sl_inicial / info.trade_tick_size
        perdida_lote = ticks * info.trade_tick_value
        if perdida_lote <= 0:
            return 0.0, dist_sl_inicial

        lotes_brutos = riesgo_usd / perdida_lote
        lotes = round(lotes_brutos / info.volume_step) * info.volume_step
        lotes = round(max(info.volume_min, min(lotes, cfg["techo_lotes"], info.volume_max)), 2)

        perdida_est = lotes * perdida_lote
        dist_sl_final = dist_sl_inicial

        # Reajuste evolutivo automatico si el colchon de riesgo se excede con lote minimo
        if cfg["colchon_max_usd"] and (perdida_est + 2.5) > cfg["colchon_max_usd"]:
            riesgo_permitido = max(4.0, cfg["colchon_max_usd"] - 2.5)
            valor_por_dolar = (1.0 / info.trade_tick_size) * info.trade_tick_value * lotes
            if valor_por_dolar > 0:
                dist_sl_ajustada = round(riesgo_permitido / valor_por_dolar, 2)
                if dist_sl_ajustada >= 4.0:
                    dist_sl_final = dist_sl_ajustada
                else:
                    return 0.0, dist_sl_inicial
            else:
                return 0.0, dist_sl_inicial

        return lotes, dist_sl_final

    def analizar_mercado(self, nombre_cuenta: str):
        cfg = CUENTAS_MT5[nombre_cuenta]
        if not self.conectar(nombre_cuenta):
            return None

        sim = cfg["simbolo"]
        tick = mt5.symbol_info_tick(sim)
        info = mt5.symbol_info(sim)
        if not tick or not info:
            return None

        spread_pts = round((tick.ask - tick.bid) / info.point, 1)

        def get_tf(tf, n=100):
            rates = mt5.copy_rates_from_pos(sim, tf, 0, n)
            df = pd.DataFrame(rates)
            df["ema21"] = df["close"].ewm(span=21, adjust=False).mean()
            df["ema50"] = df["close"].ewm(span=50, adjust=False).mean()
            tr = np.maximum(
                df["high"] - df["low"],
                np.maximum(
                    abs(df["high"] - df["close"].shift(1)),
                    abs(df["low"] - df["close"].shift(1))
                )
            )
            df["atr14"] = tr.rolling(14).mean()
            return df

        df_m5 = get_tf(mt5.TIMEFRAME_M5)
        df_m15 = get_tf(mt5.TIMEFRAME_M15)
        df_h1 = get_tf(mt5.TIMEFRAME_H1)
        df_h4 = get_tf(mt5.TIMEFRAME_H4)

        def sesgo(df):
            u = df.iloc[-1]
            if u["close"] > u["ema21"] > u["ema50"]:
                return "ALCISTA"
            if u["close"] < u["ema21"] < u["ema50"]:
                return "BAJISTA"
            return "RANGO"

        u_m5 = df_m5.iloc[-2]
        prev_m5 = df_m5.iloc[-3]
        u_m15 = df_m15.iloc[-1]
        atr14 = round(float(u_m15["atr14"]), 2)
        ema21 = round(float(u_m15["ema21"]), 2)
        ema50 = round(float(u_m15["ema50"]), 2)
        mecha_min_24 = round(float(df_m15["low"].tail(24).min()), 2)
        mecha_max_24 = round(float(df_m15["high"].tail(24).max()), 2)

        sesgos = {
            "M5": sesgo(df_m5),
            "M15": sesgo(df_m15),
            "H1": sesgo(df_h1),
            "H4": sesgo(df_h4)
        }

        adn = self.cerebro.cargar_adn()
        ests = adn["estrategias"]
        setup = None
        direccion = None
        mecha = None
        dist_ema = abs(tick.bid - ema21)

        if os.path.exists(ZONAS_PATH):
            with open(ZONAS_PATH, "r", encoding="utf-8") as f:
                zonas = json.load(f)
            for z in zonas.get("compra", []):
                if abs(tick.ask - float(z)) <= 2.50:
                    setup, direccion, mecha = "ZONA_INTERES_CLAUDE", "BUY", min(float(z) - 3.0, mecha_min_24)
            if not setup:
                for z in zonas.get("venta", []):
                    if abs(tick.bid - float(z)) <= 2.50:
                        setup, direccion, mecha = "ZONA_INTERES_CLAUDE", "SELL", max(float(z) + 3.0, mecha_max_24)

        if not setup:
            exig_pb = ests["PULLBACK_TENDENCIA"].get("nivel_exigencia", 1)
            dist_max = ests["PULLBACK_TENDENCIA"].get("atr_dist_ema_max", 0.4)
            req_h4_alc = (sesgos["H4"] == "ALCISTA") if exig_pb >= 2 else True
            req_h4_baj = (sesgos["H4"] == "BAJISTA") if exig_pb >= 2 else True

            if sesgos["M15"] == "ALCISTA" and sesgos["H1"] == "ALCISTA" and req_h4_alc:
                if dist_ema <= (dist_max * atr14) and u_m5["close"] > u_m5["open"] and tick.ask > ema21:
                    setup, direccion, mecha = "PULLBACK_TENDENCIA", "BUY", mecha_min_24
            elif sesgos["M15"] == "BAJISTA" and sesgos["H1"] == "BAJISTA" and req_h4_baj:
                if dist_ema <= (dist_max * atr14) and u_m5["close"] < u_m5["open"] and tick.bid < ema21:
                    setup, direccion, mecha = "PULLBACK_TENDENCIA", "SELL", mecha_max_24

        if not setup:
            exig_sw = ests["SWEEP_INST_M5"].get("nivel_exigencia", 1)
            cuerpo_alc = (u_m5["close"] > prev_m5["high"]) if exig_sw >= 2 else (u_m5["close"] > u_m5["open"])
            cuerpo_baj = (u_m5["close"] < prev_m5["low"]) if exig_sw >= 2 else (u_m5["close"] < u_m5["open"])
            m15_ok_alc = (sesgos["M15"] != "BAJISTA") if exig_sw >= 2 else True
            m15_ok_baj = (sesgos["M15"] != "ALCISTA") if exig_sw >= 2 else True

            if sesgos["H1"] == "ALCISTA" and sesgos["H4"] == "ALCISTA" and m15_ok_alc:
                if u_m5["low"] < prev_m5["low"] and u_m5["close"] > prev_m5["low"] and cuerpo_alc:
                    setup, direccion, mecha = "SWEEP_INST_M5", "BUY", min(float(u_m5["low"]), mecha_min_24)
            elif sesgos["H1"] == "BAJISTA" and sesgos["H4"] == "BAJISTA" and m15_ok_baj:
                if u_m5["high"] > prev_m5["high"] and u_m5["close"] < prev_m5["high"] and cuerpo_baj:
                    setup, direccion, mecha = "SWEEP_INST_M5", "SELL", max(float(u_m5["high"]), mecha_max_24)

        if not setup:
            mult = ests["MODO_REBOTE_EXTREMO"].get("atr_dist_ema_min", 1.5)
            if dist_ema >= (mult * atr14):
                if tick.bid < ema21 and u_m5["close"] > u_m5["open"]:
                    setup, direccion, mecha = "MODO_REBOTE_EXTREMO", "BUY", mecha_min_24
                elif tick.bid > ema21 and u_m5["close"] < u_m5["open"]:
                    setup, direccion, mecha = "MODO_REBOTE_EXTREMO", "SELL", mecha_max_24

        if not setup:
            ema21_m5 = float(df_m5["ema21"].iloc[-2])
            cuerpo_m5 = abs(float(u_m5["close"]) - float(u_m5["open"]))
            rango_m5 = float(u_m5["high"]) - float(u_m5["low"])
            vela_solida = (rango_m5 > 0) and ((cuerpo_m5 / rango_m5) >= 0.45)

            if vela_solida and sesgos["M15"] == "ALCISTA" and sesgos["H1"] != "BAJISTA":
                if u_m5["close"] > u_m5["open"] and u_m5["close"] > ema21_m5 and tick.ask > ema21:
                    setup, direccion, mecha = "FLUJO_INTRADIA_M5", "BUY", round(float(df_m5["low"].tail(6).min()), 2)
            elif vela_solida and sesgos["M15"] == "BAJISTA" and sesgos["H1"] != "ALCISTA":
                if u_m5["close"] < u_m5["open"] and u_m5["close"] < ema21_m5 and tick.bid < ema21:
                    setup, direccion, mecha = "FLUJO_INTRADIA_M5", "SELL", round(float(df_m5["high"].tail(6).max()), 2)

        return {
            "cuenta": nombre_cuenta,
            "simbolo": sim,
            "bid": tick.bid,
            "ask": tick.ask,
            "spread_pts": spread_pts,
            "atr14": atr14,
            "ema21": ema21,
            "ema50": ema50,
            "mecha_min": mecha_min_24,
            "mecha_max": mecha_max_24,
            "sesgos": sesgos,
            "setup": setup,
            "direccion": direccion,
            "mecha_clave": mecha
        }

    def ejecutar_orden(self, nombre_cuenta: str, direccion: str, estrategia: str, mecha_clave: float = None, es_manual: bool = False):
        ok_hora, msg_hora = self.en_horario_permitido(es_manual=es_manual)
        if not ok_hora:
            return {"ok": False, "error": msg_hora}

        ok_guard, msg_guard = self.verificar_guardianes_cuenta(nombre_cuenta, es_manual=es_manual)
        if not ok_guard:
            return {"ok": False, "error": msg_guard}

        analisis = self.analizar_mercado(nombre_cuenta)
        if not analisis:
            return {"ok": False, "error": "Fallo lectura mercado"}

        adn = self.cerebro.cargar_adn()
        max_sp_adn = adn["filtros_aprendidos"].get("spread_maximo_puntos", 55)
        max_sp = 65 if es_manual else max_sp_adn

        # Auto-calibracion de spread si el mercado opera normalmente entre 45 y 55 pts
        if analisis["spread_pts"] > max_sp_adn and analisis["spread_pts"] <= 55:
            self.cerebro.calibrar_spread(analisis["spread_pts"])

        if analisis["spread_pts"] > max_sp:
            return {"ok": False, "error": f"Spread alto ({analisis['spread_pts']} pts > max {max_sp})"}

        cfg = CUENTAS_MT5[nombre_cuenta]
        est_adn = adn["estrategias"].get(estrategia, adn["estrategias"]["PULLBACK_TENDENCIA"])
        colchon_dinamico = est_adn.get("colchon_sl_extra", SL_MINIMO_USD)

        precio = analisis["ask"] if direccion == "BUY" else analisis["bid"]
        atr_sl = max(SL_PISO_ATR_USD, analisis["atr14"] * est_adn["atr_sl_mult"])

        if direccion == "BUY":
            ref_mecha = mecha_clave if mecha_clave else analisis["mecha_min"]
            sl_propuesto = round(min(precio - atr_sl, ref_mecha - colchon_dinamico), 2)
            dist_sl_inicial = abs(precio - sl_propuesto)
            o_type = mt5.ORDER_TYPE_BUY
        else:
            ref_mecha = mecha_clave if mecha_clave else analisis["mecha_max"]
            sl_propuesto = round(max(precio + atr_sl, ref_mecha + colchon_dinamico), 2)
            dist_sl_inicial = abs(sl_propuesto - precio)
            o_type = mt5.ORDER_TYPE_SELL

        acc = mt5.account_info()
        lotes, dist_sl_final = self.calcular_lotaje_y_sl_adaptativo(
            cfg["simbolo"], precio, direccion, dist_sl_inicial, acc.balance, cfg, est_adn["peso_riesgo"]
        )
        if lotes <= 0:
            return {"ok": False, "error": "Colchon de riesgo excedido o lotaje invalido"}

        if direccion == "BUY":
            sl = round(precio - dist_sl_final, 2)
            tp = round(precio + (dist_sl_final * est_adn["rr_objetivo"]), 2)
        else:
            sl = round(precio + dist_sl_final, 2)
            tp = round(precio - (dist_sl_final * est_adn["rr_objetivo"]), 2)

        fill_mode = self.obtener_filling_mode(cfg["simbolo"])

        req = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": cfg["simbolo"],
            "volume": lotes,
            "type": o_type,
            "price": precio,
            "sl": sl,
            "tp": tp,
            "deviation": 30,
            "magic": cfg["magic"],
            "comment": f"V2_{estrategia[:12]}",	
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": fill_mode,
        }

        res = mt5.order_send(req)
        if not res or res.retcode != mt5.TRADE_RETCODE_DONE:
            err = res.comment if res else str(mt5.last_error())
            return {"ok": False, "error": f"MT5 rechazo: {err}"}

        ahora = datetime.now(TZ_PUQ)
        self.cerebro.registrar_apertura({
            "ticket": res.order,
            "cuenta": nombre_cuenta,
            "simbolo": cfg["simbolo"],
            "tipo": direccion,
            "estrategia": estrategia,
            "lotes": lotes,
            "precio_entrada": res.price,
            "sl": sl,
            "tp": tp,
            "hora_puq": ahora.hour,
            "fecha_apertura": ahora.strftime("%Y-%m-%d %H:%M:%S"),
            "spread_puntos": analisis["spread_pts"],
            "atr14_m15": analisis["atr14"],
            "ema21_m15": analisis["ema21"],
            "ema50_m15": analisis["ema50"],
            "sesgo_m5": analisis["sesgos"]["M5"],
            "sesgo_m15": analisis["sesgos"]["M15"],
            "sesgo_h1": analisis["sesgos"]["H1"],
            "sesgo_h4": analisis["sesgos"]["H4"]
        })

        nota_ajuste = f" (SL ajustado a ${dist_sl_final})" if dist_sl_final != dist_sl_inicial else ""
        return {
            "ok": True,
            "ticket": res.order,
            "cuenta": nombre_cuenta,
            "direccion": direccion,
            "estrategia": estrategia,
            "lotes": lotes,
            "entrada": res.price,
            "sl": sl,
            "tp": tp,
            "nota": nota_ajuste
        }
