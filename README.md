# Radar-Oro (TradingBot V2)

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![MetaTrader 5](https://img.shields.io/badge/MetaTrader-5-2962FF)
![MCP](https://img.shields.io/badge/FastMCP-activo-10B981)
![Estado](https://img.shields.io/badge/Estado-en%20desarrollo-F59E0B)

Sistema modular de automatización, vigilancia y control contable para operar **XAUUSD** en **MetaTrader 5**, con servidor **FastMCP**, reglas evolutivas en JSON, módulos en `Skills V2` y scripts de arranque para Linux.

> **Aviso:** Este repositorio tiene fines técnicos y de organización de código. No constituye asesoría financiera ni garantiza resultados en cuentas demo o reales.

## Estructura del proyecto

| Ruta | Función |
| --- | --- |
| `config_v2.py` | Parámetros generales, rutas y configuración del sistema. |
| `motor_mt5_v2.py` | Conexión y ejecución de operaciones hacia MetaTrader 5. |
| `vigilante_mt5_v2.py` | Supervisión continua de posiciones y zonas activas. |
| `cerebro_evolutivo.py` | Lectura y actualización de parámetros de estrategia. |
| `contabilidad_v2.py` | Registro y cierre contable de operaciones. |
| `servidor_mcp_v2.py` | Servidor FastMCP para herramientas y consultas externas. |
| `adn_estrategias.json` | Definición y parámetros activos de estrategias. |
| `zonas_activas_v2.json` | Zonas de precio monitoreadas por el sistema. |
| `iniciar_mt5.sh` | Script de arranque de MetaTrader 5 en Linux. |
| `vigilante_total.sh` | Script de arranque y supervisión de procesos del bot. |
| `Skills V2/` | 5 módulos `.md` (`Depto_01` a `Depto_05`) con reglas operativas. |

## Requisitos del sistema

- **Sistema operativo:** Linux (con Wine para MetaTrader 5) o Windows para `MetaTrader5` nativo.
- **Python:** 3.10 o superior con `pip` y `venv`.
- **Terminal:** MetaTrader 5 instalado con sesión iniciada.
- **Librerías:** listadas en `requirements.txt` (`MetaTrader5`, `fastmcp`, `requests`). Base de datos con `sqlite3` estándar.

## Instalación

1. Clona el repositorio y entra a la carpeta:
```bash
git clone https://github.com/francast3-byte/Radar-Oro.git
cd Radar-Oro
```
2. Crea el entorno virtual e instala dependencias:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip && pip install -r requirements.txt
```

## Uso

1. Da permisos a los scripts Bash si clonaste el proyecto en otra máquina:
```bash
chmod +x iniciar_mt5.sh vigilante_total.sh
```
2. Inicia MetaTrader 5 y la supervisión general:
```bash
./iniciar_mt5.sh
./vigilante_total.sh
```
3. Para levantar módulos por separado con `.venv` activo:
```bash
python3 servidor_mcp_v2.py
python3 vigilante_mt5_v2.py
python3 contabilidad_v2.py
```

## Archivos locales excluidos

`.gitignore` excluye cachés (`__pycache__/`, `*.pyc`), registros (`*.log`), respaldos (`*.bak`, `*.bak*`), bases de datos (`*.db`), variables privadas (`.env`) y entornos virtuales (`venv/`, `.venv/`).
