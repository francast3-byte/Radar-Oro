import os
import csv
import sqlite3
from datetime import datetime
from config_v2 import DB_PATH, CONTA_DIR, TZ_PUQ

def generar_reporte_contable(fecha_obj=None):
    if fecha_obj is None:
        fecha_obj = datetime.now(TZ_PUQ)

    aaaa = fecha_obj.strftime("%Y")
    mm = fecha_obj.strftime("%m")
    carpeta_mes = os.path.join(CONTA_DIR, aaaa, f"{mm}_{aaaa}")
    os.makedirs(carpeta_mes, exist_ok=True)

    csv_path = os.path.join(carpeta_mes, f"Libro_Diario_Operaciones_{aaaa}_{mm}.csv")
    md_path = os.path.join(carpeta_mes, f"Balance_Auditado_{aaaa}_{mm}.md")

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute("""
        SELECT * FROM operaciones
        WHERE fecha_apertura LIKE ? AND estado = 'CERRADA'
        ORDER BY fecha_cierre ASC
    """, (f"{aaaa}-{mm}%",))
    ops = c.fetchall()
    conn.close()

    # 1. Escribir CSV Mensual
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "Ticket", "Fecha_Apertura", "Fecha_Cierre", "Cuenta", "Simbolo",
            "Tipo", "Estrategia", "Lotes", "Entrada", "Cierre", "SL", "TP",
            "PnL_USD", "Resultado", "Sesgo_H1", "Sesgo_H4"
        ])
        for o in ops:
            writer.writerow([
                o["ticket"], o["fecha_apertura"], o["fecha_cierre"], o["cuenta"],
                o["simbolo"], o["tipo"], o["estrategia"], o["lotes"],
                o["precio_entrada"], o["precio_cierre"], o["sl"], o["tp"],
                o["pnl_usd"], o["resultado"], o["sesgo_h1"], o["sesgo_h4"]
            ])

    # 2. Escribir Balance Auditado Markdown
    total_pnl = sum((o["pnl_usd"] or 0.0) for o in ops)
    wins = sum(1 for o in ops if o["resultado"] == "WIN")
    losses = sum(1 for o in ops if o["resultado"] == "LOSS")
    winrate = (wins / len(ops) * 100) if ops else 0.0

    por_cuenta = {}
    for o in ops:
        por_cuenta[o["cuenta"]] = por_cuenta.get(o["cuenta"], 0.0) + (o["pnl_usd"] or 0.0)

    md_lines = [
        f"# Balance Auditado TradingBot V2 ({mm}/{aaaa})",
        f"- **Generado (PUQ):** {fecha_obj.strftime('%Y-%m-%d %H:%M:%S')}",
        f"- **Total Operaciones Cerradas:** {len(ops)}",
        f"- **Ganadas / Perdidas:** {wins}W / {losses}L (Winrate: `{winrate:.1f}%`)",
        f"- **PnL Neto Acumulado:** `${total_pnl:+.2f} USD`",
        "\n## Desglose por Cuenta",
    ]
    for cta, val in por_cuenta.items():
        md_lines.append(f"- **{cta}:** `${val:+.2f} USD`")

    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(md_lines))

    return {
        "csv": csv_path,
        "md": md_path,
        "total_ops": len(ops),
        "pnl": round(total_pnl, 2),
        "winrate": round(winrate, 1)
    }