import threading
import time
import json
from datetime import datetime
import requests
import MetaTrader5 as mt5
from mcp.server.fastmcp import FastMCP

from config_v2 import (
    PUERTO_MCP, TELEGRAM_TOKEN, TELEGRAM_CHAT_ID,
    TZ_PUQ, ZONAS_PATH, CUENTAS_MT5,
    HORA_BRIEFING, HORA_CIERRE_CONTABLE
)
from cerebro_evolutivo import CerebroEvolutivo
from motor_mt5_v2 import GestorMT5
from vigilante_mt5_v2 import vigilar_posiciones_y_cierres, cerrar_todas_las_cuentas
from contabilidad_v2 import generar_reporte_contable

mcp = FastMCP("GestorMultiBrokerMT5_V2", host="0.0.0.0", port=PUERTO_MCP)
cerebro = CerebroEvolutivo()
gestor = GestorMT5(cerebro)

ESTADO_BOT = {
    "modo_autonomo": True,
    "ultimo_setup_pendiente": None,
    "briefing_enviado_fecha": "",
    "cierre_enviado_fecha": ""
}
TECLADO_TRADING_V2 = {
    "keyboard": [
        [{"text": "⚡ Ejecutar"}, {"text": "🛑 Cancelar"}],
        [{"text": "🟢 Comprar"}, {"text": "🔴 Vender"}],
        [{"text": "📊 Estado"}, {"text": "📒 Contabilidad"}],
        [{"text": "🤖 Autónomo ON"}, {"text": "⏸️ Autónomo OFF"}],
        [{"text": "🚨 Cerrar Todo"}]
    ],
    "resize_keyboard": True,
    "is_persistent": True
}

def enviar_telegram(texto: str):
    if "PON_AQUI" in TELEGRAM_TOKEN:
        return
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        requests.post(
            url,
            json={
                "chat_id": TELEGRAM_CHAT_ID,
                "text": texto,
                "reply_markup": TECLADO_TRADING_V2
            },
            timeout=10
        )
    except Exception as e:
        print(f"[Error Telegram]: {e}")

def cancelar_pendientes_v2() -> str:
    resumen = []
    for cta, cfg in CUENTAS_MT5.items():
        if not gestor.conectar(cta):
            resumen.append(f"⚠️ {cta}: Desconectada")
            continue
        ords = [o for o in (mt5.orders_get(symbol=cfg["simbolo"]) or []) if o.magic == cfg["magic"]]
        canceladas = 0
        for o in ords:
            r = mt5.order_send({"action": mt5.TRADE_ACTION_REMOVE, "order": o.ticket})
            if r and r.retcode == mt5.TRADE_RETCODE_DONE:
                canceladas += 1
        resumen.append(f"• {cta}: {canceladas} pendientes canceladas")
    return "\n".join(resumen)

@mcp.tool()
def actualizar_zonas_interes(compra: list[float], venta: list[float], nota: str = "") -> str:
    """Actualiza las zonas institucionales de compra y venta para XAUUSD en V2."""
    datos = {
        "compra": compra,
        "venta": venta,
        "nota": nota,
        "ultima_alerta_ts": time.time(),
        "ultima_alerta_setup": "ZONA_INTERES_CLAUDE"
    }
    with open(ZONAS_PATH, "w", encoding="utf-8") as f:
        json.dump(datos, f, indent=2, ensure_ascii=False)
    enviar_telegram(f"📍 Zonas V2 Actualizadas\nCompra: {compra}\nVenta: {venta}\nNota: {nota}")
    return f"Zonas V2 guardadas: Compra={compra}, Venta={venta}"

@mcp.tool()
def obtener_estado_cuentas_y_adn() -> str:
    """Devuelve balances en vivo de las 3 cuentas MT5 y el estado del Genoma ADN V2."""
    resumen = ["📊 ESTADO CUENTAS MT5 (V2)"]
    for cta, cfg in CUENTAS_MT5.items():
        if gestor.conectar(cta):
            acc = mt5.account_info()
            if acc:
                sim = cfg["simbolo"]
                mag = cfg["magic"]
                pos = [p for p in (mt5.positions_get(symbol=sim) or []) if p.magic == mag]
                flot = sum(p.profit for p in pos)
                resumen.append(f"• {cta}: Bal ${acc.balance:.2f} | Eq ${acc.equity:.2f} | Pos: {len(pos)} (${flot:+.2f})")
            else:
                resumen.append(f"• {cta}: ⚠️ Sin datos de cuenta")
        else:
            resumen.append(f"• {cta}: ❌ Desconectada")

    adn = cerebro.cargar_adn()
    bloq = adn["filtros_aprendidos"]["horas_bloqueadas"]
    resumen.append(f"\n🧬 GENOMA ADN v{adn['version_genoma']} (Horas bloq: {bloq})")
    for k, v in adn["estrategias"].items():
        est = "ON" if v["activa"] else "HIBERNANDO"
        resumen.append(
            f"• {k} [{est}]: Score {v['score']} | {v['wins']}W/{v['losses']}L | "
            f"PnL ${v['pnl_acumulado']:+.2f} | Peso {v['peso_riesgo']}x"
        )
    return "\n".join(resumen)
@mcp.tool()
def ejecutar_orden_manual_v2(direccion: str, estrategia: str = "ZONA_INTERES_CLAUDE", es_manual: bool = True) -> str:
    """Ejecuta una orden BUY o SELL simultanea en las 3 cuentas con prioridad manual."""
    direccion = direccion.upper().strip()
    if direccion not in ("BUY", "SELL"):
        return "Direccion invalida. Usa BUY o SELL."
    resultados = []
    for cta in CUENTAS_MT5.keys():
        r = gestor.ejecutar_orden(cta, direccion, estrategia, es_manual=es_manual)
        if r["ok"]:
            nota = r.get("nota", "")
            resultados.append(f"✅ {cta}: Ticket {r['ticket']} | {r['lotes']} lots | SL {r['sl']} | TP {r['tp']}{nota}")
        else:
            resultados.append(f"⚠️ {cta}: {r['error']}")
    salida = "\n".join(resultados)
    titulo = "⚡ EJECUCIÓN MANUAL V2" if es_manual else "🤖 EJECUCIÓN AUTÓNOMA V2"
    enviar_telegram(f"{titulo} ({direccion}):\n\n{salida}")
    return salida
@mcp.tool()
def alternar_modo_autonomo(activo: bool) -> str:
    """Activa o pausa el disparo autonomo de operaciones del motor V2."""
    ESTADO_BOT["modo_autonomo"] = activo
    txt = "ACTIVADO (Autonomía Total)" if activo else "PAUSADO (Solo alertas)"
    enviar_telegram(f"🤖 Modo Autónomo V2: {txt}")
    return f"Modo autonomo V2: {txt}"

@mcp.tool()
def cerrar_todas_posiciones_v2() -> str:
    """Cierra de emergencia todas las posiciones abiertas con Magic V2."""
    n = cerrar_todas_las_cuentas(gestor)
    enviar_telegram(f"🚨 CIERRE DE EMERGENCIA V2 EN 3 CUENTAS:\n\nSe cerraron {n} posiciones.")
    return f"Posiciones cerradas: {n}"

@mcp.tool()
def analizar_mercado_v2() -> str:
    """Lee velas M15 vivas de XAUUSD, Bid/Ask, Spread, EMAs (21/50), ATR(14) y setup activo."""
    datos = gestor.analizar_mercado("FTMO_10k_Real")
    if not datos:
        return "⚠️ No se pudo leer el mercado XAUUSD en este momento."
    return json.dumps(datos, indent=2, ensure_ascii=False)

@mcp.tool()
def limpiar_zonas_interes_v2() -> str:
    """Cancela órdenes pendientes y limpia las zonas de interés programadas."""
    res = cancelar_pendientes_v2()
    with open(ZONAS_PATH, "w", encoding="utf-8") as f:
        json.dump({"compra": [], "venta": [], "nota": ""}, f, indent=2)
    enviar_telegram(f"🧹 Zonas y pendientes limpiadas:\n{res}")
    return f"Zonas limpiadas y pendientes canceladas:\n{res}"

@mcp.tool()
def enviar_alerta_telegram_v2(mensaje: str) -> str:
    """Envía una alerta en texto plano estricto al teléfono del Gestor."""
    texto_limpio = mensaje.replace("*", "").replace("_", "").replace("`", "")
    enviar_telegram(texto_limpio)
    return "Alerta enviada en texto plano a Telegram."

@mcp.tool()
def generar_cierre_contable_v2() -> str:
    """Genera el reporte contable mensual y actualiza el Libro Diario y Balance Auditado."""
    rep = generar_reporte_contable(datetime.now(TZ_PUQ))
    return json.dumps(rep, indent=2, ensure_ascii=False)

def hilo_vigilante():
    ultimo_radar = 0
    while True:
        try:
            ahora = datetime.now(TZ_PUQ)
            fecha_str = ahora.strftime("%Y-%m-%d")
            hm = (ahora.hour, ahora.minute)

            if hm == HORA_BRIEFING and ESTADO_BOT["briefing_enviado_fecha"] != fecha_str:
                ESTADO_BOT["briefing_enviado_fecha"] = fecha_str
                enviar_telegram("🌅 BRIEFING MATINAL V2 (04:55 PUQ)\n\n" + obtener_estado_cuentas_y_adn())

            if hm == HORA_CIERRE_CONTABLE and ESTADO_BOT["cierre_enviado_fecha"] != fecha_str:
                ESTADO_BOT["cierre_enviado_fecha"] = fecha_str
                rep = generar_reporte_contable(ahora)
                enviar_telegram(
                    f"📒 CIERRE CONTABLE DIARIO V2 (17:10 PUQ)\n\n"
                    f"Ops mes: {rep['total_ops']} | Winrate: {rep['winrate']}% | PnL: ${rep['pnl']:+.2f}\n"
                    f"Archivo: {rep['md']}"
                )

            if hm >= (17, 0) and ESTADO_BOT.get("cierre_pos_fecha") != fecha_str:
                ESTADO_BOT["cierre_pos_fecha"] = fecha_str
                cerradas = cerrar_todas_las_cuentas(gestor)
                if cerradas > 0:
                    enviar_telegram(f"CIERRE OBLIGATORIO 17:00 PUQ: {cerradas} posiciones cerradas.")

            eventos = vigilar_posiciones_y_cierres(gestor)
            for ev in eventos:
                enviar_telegram(ev)

            if time.time() - ultimo_radar >= 30:
                ultimo_radar = time.time()
                ok_hora, _ = gestor.en_horario_permitido(es_manual=False)
                if ok_hora:
                    analisis = gestor.analizar_mercado("FTMO_10k_Real")
                    if analisis and analisis["setup"]:
                        ESTADO_BOT["ultimo_setup_pendiente"] = analisis
                        if ESTADO_BOT["modo_autonomo"]:
                            for cta in CUENTAS_MT5.keys():
                                if not gestor.tiene_posicion_cuenta(cta):
                                    ok_g, _ = gestor.verificar_guardianes_cuenta(cta, es_manual=False)
                                    if ok_g:
                                        r = gestor.ejecutar_orden(cta, analisis["direccion"], analisis["setup"], es_manual=False)
                                        if r["ok"]:
                                            nota = r.get("nota", "")
                                            enviar_telegram(
                                                f"🚀 EJECUCIÓN AUTÓNOMA V2 ({analisis['direccion']})\n"
                                                f"Setup: {analisis['setup']}\n"
                                                f"✅ {cta}: Ticket {r['ticket']} | {r['lotes']} lots | SL {r['sl']} | TP {r['tp']}{nota}"
                                            )
                        else:
                            enviar_telegram(
                                f"🎯 Setup Detectado V2: {analisis['setup']} ({analisis['direccion']})\n"
                                f"Precio: {analisis['bid']} | ATR14: {analisis['atr14']}\n"
                                f"Presiona ⚡ Ejecutar o 🔴 Cancelar"
                            )
        except Exception as e:
            print(f"[Error Vigilante]: {e}")

        time.sleep(3)

def hilo_telegram():
    if "PON_AQUI" in TELEGRAM_TOKEN:
        return
    offset = 0
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getUpdates"
    print("[Telegram V2] Escuchando botones y comandos...")
    while True:
        try:
            r = requests.get(url, params={"timeout": 10, "offset": offset}, timeout=15).json()
            if not r.get("ok"):
                print(f"[Telegram V2 API Error]: {r}")
            for item in r.get("result", []):
                offset = item["update_id"] + 1
                msg = item.get("message", {})
                if str(msg.get("chat", {}).get("id")) != str(TELEGRAM_CHAT_ID).strip():
                    continue
                txt = msg.get("text", "").strip().lower()
                print(f"[Telegram V2 Entrada]: {txt}")

                if txt in ("/estado", "📊 estado"):
                    enviar_telegram("⏳ Consultando las 3 terminales MT5...")
                    enviar_telegram(obtener_estado_cuentas_y_adn())

                elif txt in ("/ejecutar", "⚡ ejecutar"):
                    pend = ESTADO_BOT["ultimo_setup_pendiente"]
                    if not pend:
                        enviar_telegram("⚠️ No hay ninguna alerta reciente guardada para ejecutar.")
                    else:
                        cancelar_pendientes_v2()
                        ejecutar_orden_manual_v2(pend["direccion"], pend["setup"], es_manual=True)
                        ESTADO_BOT["ultimo_setup_pendiente"] = None

                elif txt in ("/cancelar", "🛑 cancelar"):
                    ESTADO_BOT["ultimo_setup_pendiente"] = None
                    res = cancelar_pendientes_v2()
                    enviar_telegram(f"🛑 ÓRDENES PENDIENTES CANCELADAS:\n\n{res}")

                elif txt in ("/comprar", "🟢 comprar"):
                    ejecutar_orden_manual_v2("BUY", "ZONA_INTERES_CLAUDE", es_manual=True)

                elif txt in ("/vender", "🔴 vender"):
                    ejecutar_orden_manual_v2("SELL", "ZONA_INTERES_CLAUDE", es_manual=True)

                elif txt in ("/cerrar_todo", "🚨 cerrar todo"):
                    cerrar_todas_posiciones_v2()

                elif txt in ("/contabilidad", "📒 contabilidad"):
                    rep = generar_reporte_contable()
                    enviar_telegram(
                        f"📒 CIERRE CONTABLE V2:\n\n"
                        f"Ops cerradas mes: {rep['total_ops']}\n"
                        f"Winrate: {rep['winrate']}%\n"
                        f"PnL Neto: ${rep['pnl']:+.2f} USD\n"
                        f"Archivo: {rep['md']}"
                    )

                elif txt in ("/autonomo_on", "🤖 autónomo on"):
                    alternar_modo_autonomo(True)

                elif txt in ("/autonomo_off", "⏸️ autónomo off"):
                    alternar_modo_autonomo(False)

        except Exception as e:
            print(f"[Error Loop Telegram]: {e}")
            time.sleep(5)

if __name__ == "__main__":
    print(f"Iniciando TradingBot V2 Autonomo en puerto {PUERTO_MCP}...")
    threading.Thread(target=hilo_vigilante, daemon=True).start()
    threading.Thread(target=hilo_telegram, daemon=True).start()
    enviar_telegram("🚀 TradingBot V2 (Evolutivo) iniciado en puerto 8081 con panel táctil activo.")
    mcp.run(transport="streamable-http")