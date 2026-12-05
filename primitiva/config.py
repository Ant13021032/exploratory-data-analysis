"""
config.py — Configuración de la peña "Baby Boom" (La Primitiva 6/49 + Reintegro 0-9)

Implementa literalmente la sección 6 del documento de diseño del subagente de
Análisis, más las constantes fijas del juego (sección 0) y el aviso obligatorio
de rigor matemático.

PRECIO_APUESTA y TABLA_PREMIOS_OFICIAL NO tienen valor por defecto: son campos
obligatorios del dataclass `Configuracion` (van primero, sin default, por lo que
Python exige pasarlos explícitamente al construir la configuración inicial).
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field, asdict, fields
from typing import Dict, List, Optional

import almacenamiento


# ---------------------------------------------------------------------------
# 0. NOTACIÓN Y CONSTANTES FIJAS DEL JUEGO
# ---------------------------------------------------------------------------

RANGO_NUMEROS = range(1, 50)          # 1..49
NUMEROS_POR_APUESTA = 6
RANGO_REINTEGRO = range(0, 10)        # 0..9
C_49_6 = math.comb(49, 6)             # 13.983.816

CONFIG_PATH = "config_peña.json"

# ---------------------------------------------------------------------------
# AVISO OBLIGATORIO — texto literal del documento de diseño
# ---------------------------------------------------------------------------

AVISO_OBLIGATORIO = (
    "AVISO DE RIGOR MATEMATICO\n"
    "En La Primitiva, las 13.983.816 combinaciones posibles de 6 números entre "
    "49 (C(49,6)) tienen exactamente la misma probabilidad matemática de "
    "resultar premiadas con el premio mayor: 1/13.983.816. Ningún sistema de "
    "generación —incluido el \"Método Análisis\" descrito en este documento— "
    "altera esa probabilidad ni predice resultados. El Método Análisis "
    "optimiza cobertura combinatoria (maximizar las combinaciones de 3-4 "
    "aciertos garantizadas dado un presupuesto) y gestión financiera del "
    "fondo de la peña, no la probabilidad de acertar. Los métodos Aleatorio y "
    "Cíclico se ofrecen como alternativas de generación sin pretensión "
    "estadística alguna."
)


# ---------------------------------------------------------------------------
# Sub-estructuras de configuración (diccionarios con valores por defecto,
# per sección 6: "Filtros: cada uno activo + parámetros")
# ---------------------------------------------------------------------------

def filtros_por_defecto() -> Dict[str, Dict]:
    """Configuración por defecto de los 6 filtros estadísticos (sección 2)."""
    return {
        "paridad": {"activo": True, "min_pares": 1, "max_pares": 5},
        "consecutivos": {"activo": True, "max_consecutivos": 3},
        "decenas": {"activo": True, "max_por_decena": 3},
        "suma": {"activo": True, "media": 150.0, "desviacion": 32.79, "k_sigma": 1.5},
        "alto_bajo": {"activo": True, "punto_corte": 24, "min_por_lado": 1},
        "terminaciones": {"activo": True, "max_misma_terminacion": 2},
    }


def politica_reparto_por_defecto() -> Dict:
    """POLITICA_REPARTO_PREMIOS_GRANDES: % reparto vs % reinversión.

    Por defecto, confirmación manual obligatoria (no se aplica ningún reparto
    automático a premios grandes sin decisión explícita registrada).
    """
    return {"pct_reparto": 0.5, "pct_reinversion": 0.5, "confirmacion_manual": True}


# ---------------------------------------------------------------------------
# Configuración principal
# ---------------------------------------------------------------------------

@dataclass
class Configuracion:
    # --- Campos OBLIGATORIOS: sin valor por defecto (deben introducirse) ---
    # aportacion_jugador se incluye aquí (sin default) porque el reparto de
    # cuota por jugador es dinero real de personas reales: igual que
    # PRECIO_APUESTA y TABLA_PREMIOS_OFICIAL, no debe asumirse un valor
    # (4€ x 7 jugadores) que nadie ha introducido explícitamente.
    precio_apuesta: float
    tabla_premios_oficial: Dict[str, float]
    aportacion_jugador: List[float]             # euros por jugador; suma >= aportacion_mensual_minima

    # --- Estructura y precio (sección 6) ---
    num_boletos: int = 10                      # >= 10
    apuestas_por_boleto: List[int] = field(default_factory=lambda: [1] * 10)  # 1-8 cada uno
    num_jugadores: int = 7
    aportacion_mensual_minima: float = 28.0

    # --- Método de generación ---
    metodo_generacion: str = "ANALISIS"         # ANALISIS | ALEATORIO | CICLICO | DISPERSION
    metodo_boleto: Dict[str, str] = field(default_factory=dict)   # override por boleto (clave = índice str)
    metodo_apuesta: Dict[str, str] = field(default_factory=dict)  # override por apuesta ("boleto:apuesta")
    modo_estructurado: bool = True              # True = apuestas dentro de los boletos (reintegro fijo)

    # --- Parámetros del Método Análisis (sección 1) ---
    n_pool: int = 25
    garantia: int = 4                           # 3 o 4
    modo_pool: str = "aleatorio"                # "aleatorio" | "manual"
    pool_manual: List[int] = field(default_factory=list)
    umbral_enumeracion: int = 50000
    num_candidatos_muestreo: int = 300
    semilla_pool: Optional[int] = None          # semilla registrada del muestreo del pool

    # --- Filtros estadísticos (sección 2) ---
    filtros: Dict[str, Dict] = field(default_factory=filtros_por_defecto)

    # --- Método Cíclico (sección 3.c) ---
    ruta_estado_ciclico: str = "estado_ciclico.json"

    # --- Política financiera (sección 5) ---
    reserva_seguridad_porcentaje: float = 0.10
    modo_insuficiencia: str = "aplazar"         # "aplazar" | "aportacion_extra"
    premio_pequeno_umbral: float = 5.0
    politica_reparto_premios_grandes: Dict = field(default_factory=politica_reparto_por_defecto)

    # --- Ruta del libro de operaciones financieras ---
    ruta_finanzas: str = "finanzas_peña.json"


def validar_configuracion(cfg: Configuracion) -> List[str]:
    """Devuelve una lista de errores de validación (vacía si todo es correcto)."""
    errores = []

    if cfg.precio_apuesta is None or cfg.precio_apuesta <= 0:
        errores.append("PRECIO_APUESTA debe ser un valor positivo introducido explícitamente.")

    if not cfg.tabla_premios_oficial:
        errores.append(
            "TABLA_PREMIOS_OFICIAL no puede estar vacía: debe introducirse la tabla de "
            "premios del sorteo (no hay valores por defecto)."
        )

    if cfg.num_boletos < 10:
        errores.append("NUM_BOLETOS debe ser >= 10 (los 10 boletos mínimos cubren reintegros 0-9).")

    if len(cfg.apuestas_por_boleto) != cfg.num_boletos:
        errores.append("APUESTAS_POR_BOLETO debe tener exactamente NUM_BOLETOS elementos.")
    else:
        for i, v in enumerate(cfg.apuestas_por_boleto):
            if not (1 <= v <= 8):
                errores.append(f"APUESTAS_POR_BOLETO[{i}]={v} fuera de rango [1,8].")

    if cfg.num_jugadores < 1:
        errores.append("NUM_JUGADORES debe ser >= 1.")

    if len(cfg.aportacion_jugador) != cfg.num_jugadores:
        errores.append("APORTACION_JUGADOR debe tener NUM_JUGADORES elementos.")
    elif sum(cfg.aportacion_jugador) < cfg.aportacion_mensual_minima:
        errores.append(
            f"La suma de APORTACION_JUGADOR ({sum(cfg.aportacion_jugador):.2f}) es menor que "
            f"APORTACION_MENSUAL_MINIMA ({cfg.aportacion_mensual_minima:.2f})."
        )

    if cfg.aportacion_mensual_minima < 28:
        errores.append("APORTACION_MENSUAL_MINIMA debe ser >= 28.")

    if cfg.metodo_generacion not in ("ANALISIS", "ALEATORIO", "CICLICO", "DISPERSION"):
        errores.append("METODO_GENERACION debe ser ANALISIS, ALEATORIO, CICLICO o DISPERSION.")

    if not (6 <= cfg.n_pool <= 49):
        errores.append("N_POOL debe estar entre 6 y 49.")

    if cfg.garantia not in (3, 4):
        errores.append("GARANTIA debe ser 3 o 4.")

    if cfg.modo_pool not in ("aleatorio", "manual"):
        errores.append("MODO_POOL debe ser 'aleatorio' o 'manual'.")

    if cfg.modo_pool == "manual":
        if len(cfg.pool_manual) != cfg.n_pool:
            errores.append("POOL_MANUAL debe tener exactamente N_POOL números.")
        elif len(set(cfg.pool_manual)) != len(cfg.pool_manual):
            errores.append("POOL_MANUAL contiene números repetidos.")
        elif any(not (1 <= n <= 49) for n in cfg.pool_manual):
            errores.append("POOL_MANUAL contiene números fuera de 1-49.")

    if cfg.modo_insuficiencia not in ("aplazar", "aportacion_extra"):
        errores.append("MODO_INSUFICIENCIA debe ser 'aplazar' o 'aportacion_extra'.")

    if not (0 <= cfg.reserva_seguridad_porcentaje < 1):
        errores.append("RESERVA_SEGURIDAD_PORCENTAJE debe estar en [0,1).")

    return errores


# ---------------------------------------------------------------------------
# Persistencia
# ---------------------------------------------------------------------------

def existe_configuracion(path: str = CONFIG_PATH) -> bool:
    return os.path.isfile(path)


def guardar_configuracion(cfg: Configuracion, path: str = CONFIG_PATH) -> None:
    # Escritura atómica con copia de seguridad (ver almacenamiento.py): evita
    # que una interrupción a mitad de escritura deje config_peña.json
    # corrupto e inutilice la app (hallazgo crítico de la auditoría de QA).
    almacenamiento.guardar_json_atomico(asdict(cfg), path)


def cargar_configuracion(path: str = CONFIG_PATH) -> Configuracion:
    """Carga la configuración persistida. Lanza FileNotFoundError si no existe
    todavía (el usuario debe ejecutar primero el comando de configuración)."""
    if not os.path.isfile(path) and not os.path.isfile(path + ".bak"):
        raise FileNotFoundError(
            f"No existe configuración en '{path}'. Ejecuta primero: "
            f"python app.py configurar --precio-apuesta <valor> --tabla-premios '<json>' "
            f"--aportaciones '<lista>'"
        )
    data = almacenamiento.cargar_json_seguro(path, dict)
    campos_validos = {f_.name for f_ in fields(Configuracion)}
    data_filtrada = {k: v for k, v in data.items() if k in campos_validos}
    return Configuracion(**data_filtrada)


def crear_configuracion_inicial(precio_apuesta: float, tabla_premios_oficial: Dict[str, float],
                                 aportacion_jugador: List[float], **overrides) -> Configuracion:
    """Construye una Configuracion nueva. precio_apuesta, tabla_premios_oficial
    y aportacion_jugador son obligatorios: no tienen (ni deben tener) un
    valor por defecto inventado, porque representan dinero real."""
    cfg = Configuracion(
        precio_apuesta=precio_apuesta,
        tabla_premios_oficial=tabla_premios_oficial,
        aportacion_jugador=list(aportacion_jugador),
    )
    for k, v in overrides.items():
        if v is not None and hasattr(cfg, k):
            setattr(cfg, k, v)
    # Si el usuario cambió num_boletos sin ajustar apuestas_por_boleto, se
    # re-genera con la longitud correcta (esto sí es una lista de "1 apuesta
    # por boleto" explícitamente documentada como valor de partida seguro,
    # no dinero inventado). aportacion_jugador NUNCA se reajusta aquí solo:
    # si num_jugadores cambia sin que el usuario también pase --aportaciones
    # con la longitud correcta, validar_configuracion lo rechazará más abajo
    # en vez de inventar una cuota por jugador.
    if len(cfg.apuestas_por_boleto) != cfg.num_boletos:
        cfg.apuestas_por_boleto = [1] * cfg.num_boletos
    return cfg
