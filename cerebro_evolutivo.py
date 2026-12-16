import sqlite3
import json
import os
from datetime import datetime
from config_v2 import DB_PATH, ADN_PATH, ZONAS_PATH, TZ_PUQ

ADN_INICIAL = {
    "version_genoma": 1,
    "ultima_mutacion": None,
    "estrategias": {
        "FLUJO_INTRADIA_M5": {
            "activa": True,
            "score": 100.0,
            "peso_riesgo": 0.9,
            "rr_objetivo": 2.0,
            "atr_sl_mult": 1.1,
            "colchon_sl_extra": 5.0,
            "nivel_exigencia": 1,
            "wins": 0,
            "losses": 0,
            "pnl_acumulado": 0.0
        },
        "SWEEP_INST_M5": {
            "activa": True,
            "score": 100.0,
            "peso_riesgo": 1.0,
            "rr_objetivo": 3.0,
            "atr_sl_mult": 1.3,
            "colchon_sl_extra": 5.0,
            "nivel_exigencia": 1,
            "atr_dist_ema_min": 0.0,
            "wins": 0,
            "losses": 0,
            "pnl_acumulado": 0.0
        },
        "MODO_REBOTE_EXTREMO": {
            "activa": True,
            "score": 100.0,
            "peso_riesgo": 0.9,
            "rr_objetivo": 1.5,
            "atr_sl_mult": 1.2,
            "colchon_sl_extra": 5.0,
            "nivel_exigencia": 1,
            "atr_dist_ema_min": 1.5,
            "wins": 0,
            "losses": 0,
            "pnl_acumulado": 0.0
        },
        "PULLBACK_TENDENCIA": {
            "activa": True,
            "score": 100.0,
            "peso_riesgo": 1.0,
            "rr_objetivo": 3.0,
            "atr_sl_mult": 1.2,
            "colchon_sl_extra": 5.0,
            "nivel_exigencia": 1,
            "atr_dist_ema_max": 0.4,
            "wins": 0,
            "losses": 0,
            "pnl_acumulado": 0.0
        },
        "ZONA_INTERES_CLAUDE": {
            "activa": True,
            "score": 110.0,
            "peso_riesgo": 1.0,
            "rr_objetivo": 3.0,
            "atr_sl_mult": 1.2,
            "colchon_sl_extra": 5.0,
            "nivel_exigencia": 1,
            "wins": 0,
            "losses": 0,
            "pnl_acumulado": 0.0
        }
    },
    "filtros_aprendidos": {
        "horas_bloqueadas": [],
        "spread_maximo_puntos": 55,
        "sesgos_h1_prohibidos_por_setup": {}
    },
    "historial_mutaciones": []
}

class CerebroEvolutivo:
    def __init__(self):
        self._init_db()
        self._init_adn()
        self._init_zonas()

    def _init_db(self):
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("""
            CREATE TABLE IF NOT EXISTS operaciones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket INTEGER UNIQUE,
                cuenta TEXT,
                simbolo TEXT,
                tipo TEXT,
                estrategia TEXT,
                lotes REAL,
                precio_entrada REAL,
                sl REAL,
                tp REAL,
                hora_puq INTEGER,
                fecha_apertura TEXT,
                spread_puntos REAL,
                atr14_m15 REAL,
                ema21_m15 REAL,
                ema50_m15 REAL,
                sesgo_m5 TEXT,
                sesgo_m15 TEXT,
                sesgo_h1 TEXT,
                sesgo_h4 TEXT,
                estado TEXT DEFAULT 'ABIERTA',
                precio_cierre REAL,
                fecha_cierre TEXT,
                pnl_usd REAL,
                resultado TEXT,
                auditada INTEGER DEFAULT 0
            )
        """)
        conn.commit()
        conn.close()

    def _init_adn(self):
        if not os.path.exists(ADN_PATH):
            self.guardar_adn(ADN_INICIAL)

    def _init_zonas(self):
        if not os.path.exists(ZONAS_PATH):
            with open(ZONAS_PATH, "w", encoding="utf-8") as f:
                json.dump({
                    "compra": [],
                    "venta": [],
                    "nota": "Sin zonas cargadas",
                    "ultima_alerta_ts": 0,
                    "ultima_alerta_setup": ""
                }, f, indent=2)

    def cargar_adn(self):
        with open(ADN_PATH, "r", encoding="utf-8") as f:
            return json.load(f)

    def guardar_adn(self, adn):
        with open(ADN_PATH, "w", encoding="utf-8") as f:
            json.dump(adn, f, indent=2, ensure_ascii=False)

    def calibrar_spread(self, spread_actual: float):
        adn = self.cargar_adn()
        actual_max = adn["filtros_aprendidos"].get("spread_maximo_puntos", 55)
        nuevo_max = min(60, int(math.ceil(spread_actual)) + 3) if "math" in globals() else min(60, int(spread_actual) + 4)
        if nuevo_max > actual_max:
            adn["filtros_aprendidos"]["spread_maximo_puntos"] = nuevo_max
            adn["version_genoma"] += 1
            adn["ultima_mutacion"] = datetime.now(TZ_PUQ).strftime("%Y-%m-%d %H:%M:%S")
            adn["historial_mutaciones"].append({
                "fecha": adn["ultima_mutacion"],
                "ticket": 0,
                "resultado": "CALIBRACION",
                "cambios": [f"Auto-ajuste spread maximo: {actual_max} -> {nuevo_max} pts"]
            })
            self.guardar_adn(adn)

    def registrar_apertura(self, datos: dict):
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("""
            INSERT OR IGNORE INTO operaciones (
                ticket, cuenta, simbolo, tipo, estrategia, lotes, precio_entrada,
                sl, tp, hora_puq, fecha_apertura, spread_puntos, atr14_m15,
                ema21_m15, ema50_m15, sesgo_m5, sesgo_m15, sesgo_h1, sesgo_h4
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            datos["ticket"], datos["cuenta"], datos["simbolo"], datos["tipo"],
            datos["estrategia"], datos["lotes"], datos["precio_entrada"],
            datos["sl"], datos["tp"], datos["hora_puq"], datos["fecha_apertura"],
            datos["spread_puntos"], datos["atr14_m15"], datos["ema21_m15"],
            datos["ema50_m15"], datos["sesgo_m5"], datos["sesgo_m15"],
            datos["sesgo_h1"], datos["sesgo_h4"]
        ))
        conn.commit()
        conn.close()

    def auditar_y_evolucionar(self, ticket: int, precio_cierre: float, pnl_usd: float):
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        c.execute("SELECT * FROM operaciones WHERE ticket = ? AND auditada = 0", (ticket,))
        op = c.fetchone()
        if not op:
            conn.close()
            return None

        ahora = datetime.now(TZ_PUQ)
        ahora_str = ahora.strftime("%Y-%m-%d %H:%M:%S")
        resultado = "WIN" if pnl_usd > 2.5 else ("LOSS" if pnl_usd < -2.0 else "BE")

        duracion_min = 999
        if op["fecha_apertura"]:
            try:
                dt_ap = datetime.strptime(op["fecha_apertura"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ_PUQ)
                duracion_min = (ahora - dt_ap).total_seconds() / 60.0
            except Exception:
                pass

        c.execute("""
            UPDATE operaciones
            SET estado = 'CERRADA', precio_cierre = ?, fecha_cierre = ?,
                pnl_usd = ?, resultado = ?, auditada = 1
            WHERE ticket = ?
        """, (precio_cierre, ahora_str, pnl_usd, resultado, ticket))
        conn.commit()

        adn = self.cargar_adn()
        est_nombre = op["estrategia"]
        mutaciones_log = []

        if est_nombre in adn["estrategias"]:
            est = adn["estrategias"][est_nombre]
            est["activa"] = True
            est.setdefault("colchon_sl_extra", 5.0)
            est.setdefault("nivel_exigencia", 1)
            est["pnl_acumulado"] = round(est["pnl_acumulado"] + pnl_usd, 2)

            if resultado == "WIN":
                est["wins"] += 1
                est["score"] = min(150.0, round(est["score"] + 6.0, 1))
                est["peso_riesgo"] = min(1.15, round(est["peso_riesgo"] + 0.05, 2))
                if est["colchon_sl_extra"] > 5.0:
                    est["colchon_sl_extra"] = max(5.0, round(est["colchon_sl_extra"] - 0.5, 2))
                if est["nivel_exigencia"] > 1 and est["wins"] % 2 == 0:
                    est["nivel_exigencia"] -= 1
                mutaciones_log.append(
                    f"Optimizacion WIN {est_nombre}: score={est['score']}, exigencia=N{est['nivel_exigencia']}, colchon=${est['colchon_sl_extra']}"
                )

            elif resultado == "LOSS":
                est["losses"] += 1
                est["score"] = max(40.0, round(est["score"] - 8.0, 1))
                est["peso_riesgo"] = max(0.65, round(est["peso_riesgo"] - 0.10, 2))

                if duracion_min < 20:
                    est["colchon_sl_extra"] = min(9.5, round(est["colchon_sl_extra"] + 1.5, 2))
                    est["atr_sl_mult"] = min(1.8, round(est["atr_sl_mult"] + 0.1, 2))
                    mutaciones_log.append(
                        f"Auto-correccion Mecha en {est_nombre}: colchon SL -> +${est['colchon_sl_extra']}, atr_mult -> {est['atr_sl_mult']}"
                    )
                else:
                    est["nivel_exigencia"] = min(3, est["nivel_exigencia"] + 1)
                    if est_nombre == "MODO_REBOTE_EXTREMO":
                        est["atr_dist_ema_min"] = min(2.2, round(est.get("atr_dist_ema_min", 1.5) + 0.2, 2))
                    elif est_nombre == "PULLBACK_TENDENCIA":
                        est["atr_dist_ema_max"] = max(0.2, round(est.get("atr_dist_ema_max", 0.4) - 0.05, 2))
                    mutaciones_log.append(
                        f"Auto-correccion Filtro en {est_nombre}: exigencia sube a Nivel {est['nivel_exigencia']} (peso={est['peso_riesgo']}x)"
                    )

        hora = op["hora_puq"]
        c.execute("""
            SELECT SUM(CASE WHEN resultado='LOSS' THEN 1 ELSE 0 END) as losses,
                   SUM(CASE WHEN resultado='WIN' THEN 1 ELSE 0 END) as wins
            FROM operaciones WHERE hora_puq = ? AND auditada = 1
        """, (hora,))
        stat_hora = c.fetchone()
        if (stat_hora["losses"] or 0) >= 3 and (stat_hora["wins"] or 0) == 0:
            if hora not in adn["filtros_aprendidos"]["horas_bloqueadas"]:
                adn["filtros_aprendidos"]["horas_bloqueadas"].append(hora)
                mutaciones_log.append(f"Hora toxica bloqueada: {hora:02d}:00 PUQ")

        conn.close()

        if mutaciones_log:
            adn["version_genoma"] += 1
            adn["ultima_mutacion"] = ahora_str
            adn["historial_mutaciones"].append({
                "fecha": ahora_str,
                "ticket": ticket,
                "resultado": resultado,
                "cambios": mutaciones_log
            })
            adn["historial_mutaciones"] = adn["historial_mutaciones"][-30:]
            self.guardar_adn(adn)

        return {
            "ticket": ticket,
            "cuenta": op["cuenta"],
            "estrategia": est_nombre,
            "resultado": resultado,
            "pnl_usd": pnl_usd,
            "mutaciones": mutaciones_log,
            "genoma": adn["version_genoma"]
        }

    def obtener_metricas_dia(self, fecha_yyyy_mm_dd: str, nombre_cuenta: str = None):
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        if nombre_cuenta:
            c.execute(
                "SELECT * FROM operaciones WHERE fecha_apertura LIKE ? AND cuenta = ?",
                (f"{fecha_yyyy_mm_dd}%", nombre_cuenta)
            )
        else:
            c.execute("SELECT * FROM operaciones WHERE fecha_apertura LIKE ?", (f"{fecha_yyyy_mm_dd}%",))
        filas = c.fetchall()
        conn.close()
        trades_hoy = len(filas)
        perdidas_hoy = sum(1 for f in filas if f["resultado"] == "LOSS")
        ultimo_sl_ts = None
        for f in filas:
            if f["resultado"] == "LOSS" and f["fecha_cierre"]:
                dt = datetime.strptime(f["fecha_cierre"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ_PUQ)
                if ultimo_sl_ts is None or dt > ultimo_sl_ts:
                    ultimo_sl_ts = dt
        return trades_hoy, perdidas_hoy, ultimo_sl_ts