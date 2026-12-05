"""
finanzas.py — Política financiera y libro de operaciones (ledger) de la peña
(sección 5 del documento de diseño).

El ledger se persiste en JSON (finanzas_peña.json por defecto, configurable
vía config.ruta_finanzas) porque es el formato más práctico para reabrir y
actualizar estructuras anidadas (movimientos + fondo acumulado) entre
ejecuciones independientes del script, manteniéndose legible como texto.
"""

from __future__ import annotations

import datetime
import json
import math
import os
from typing import Dict, List, Optional

import almacenamiento


def _ledger_por_defecto() -> Dict:
    return {"fondo_acumulado_previo": 0.0, "movimientos": []}


# ---------------------------------------------------------------------------
# Persistencia del ledger
# ---------------------------------------------------------------------------

def cargar_ledger(path: str) -> Dict:
    # Escritura/lectura atómica con copia de seguridad automática (ver
    # almacenamiento.py): una interrupción a mitad de escritura ya no deja
    # finanzas_peña.json corrupto ni inutiliza permanentemente la app
    # (hallazgo crítico de la auditoría de QA).
    return almacenamiento.cargar_json_seguro(path, _ledger_por_defecto)


def guardar_ledger(ledger: Dict, path: str) -> None:
    almacenamiento.guardar_json_atomico(ledger, path)


def saldo_actual(ledger: Dict) -> float:
    if ledger["movimientos"]:
        return ledger["movimientos"][-1]["saldo_resultante"]
    return ledger["fondo_acumulado_previo"]


def registrar_movimiento(ledger: Dict, tipo: str, importe: float, fecha: Optional[str] = None,
                          jugador: Optional[str] = None, boleto_id: Optional[int] = None,
                          nota: Optional[str] = None) -> Dict:
    """Añade una entrada al ledger y devuelve el ledger actualizado (in place).

    Convención de signo sobre el saldo del fondo:
        aportacion   -> saldo += importe
        gasto        -> saldo -= importe
        reinversion  -> saldo += importe
        premio       -> informativo, NO afecta al saldo por sí solo (el
                         importe reinvertido se registra aparte como
                         "reinversion"; el resto se entiende repartido fuera
                         del fondo de la peña).
    """
    if fecha is None:
        fecha = datetime.date.today().isoformat()

    saldo_anterior = saldo_actual(ledger)
    if tipo == "aportacion":
        nuevo_saldo = saldo_anterior + importe
    elif tipo == "gasto":
        nuevo_saldo = saldo_anterior - importe
    elif tipo == "reinversion":
        nuevo_saldo = saldo_anterior + importe
    elif tipo == "premio":
        nuevo_saldo = saldo_anterior  # informativo
    else:
        raise ValueError(f"Tipo de movimiento desconocido: {tipo}")

    entrada = {
        "fecha": fecha,
        "tipo": tipo,
        "jugador": jugador,
        "boleto_id": boleto_id,
        "importe": round(importe, 2),
        "saldo_resultante": round(nuevo_saldo, 2),
        "nota": nota,
    }
    ledger["movimientos"].append(entrada)
    return ledger


# ---------------------------------------------------------------------------
# 5. Fórmulas del fondo y del presupuesto del sorteo
# ---------------------------------------------------------------------------

def calcular_fondo_total_sorteo(aportaciones: List[float], fondo_acumulado_previo: float) -> float:
    """FONDO_TOTAL_SORTEO = suma(APORTACION_JUGADOR) + FONDO_ACUMULADO_PREVIO"""
    return sum(aportaciones) + fondo_acumulado_previo


def calcular_gasto_minimo_requerido(num_boletos: int, precio_apuesta: float) -> float:
    """GASTO_MINIMO_REQUERIDO = NUM_BOLETOS x PRECIO_APUESTA"""
    return num_boletos * precio_apuesta


def manejar_fondo_insuficiente(fondo_total_sorteo: float, gasto_minimo_requerido: float,
                                modo_insuficiencia: str) -> Dict:
    """Caso límite: fondo insuficiente (sección 5, literal).

    Devuelve un diccionario describiendo la acción a tomar; NO genera
    boletos (el llamador debe detener el flujo si "generar_boletos" es False).
    """
    faltante = gasto_minimo_requerido - fondo_total_sorteo
    if modo_insuficiencia == "aplazar":
        return {
            "generar_boletos": False,
            "accion": "aplazar",
            "mensaje": (
                f"Fondo insuficiente ({fondo_total_sorteo:.2f} € < "
                f"{gasto_minimo_requerido:.2f} € requeridos). No se generan boletos "
                f"este sorteo. El fondo total ({fondo_total_sorteo:.2f} €) se traslada "
                f"como FONDO_ACUMULADO_PREVIO al mes siguiente."
            ),
            "fondo_acumulado_previo_siguiente": fondo_total_sorteo,
        }
    elif modo_insuficiencia == "aportacion_extra":
        return {
            "generar_boletos": False,
            "accion": "aportacion_extra",
            "mensaje": (
                f"Fondo insuficiente ({fondo_total_sorteo:.2f} € < "
                f"{gasto_minimo_requerido:.2f} € requeridos). Se requiere una "
                f"aportación extra de {faltante:.2f} € antes de generar boletos."
            ),
            "aportacion_extra_necesaria": round(faltante, 2),
        }
    else:
        raise ValueError(f"MODO_INSUFICIENCIA desconocido: {modo_insuficiencia}")


def calcular_presupuesto_sorteo(num_boletos: int, precio_apuesta: float,
                                 fondo_total_sorteo: float,
                                 reserva_seguridad_porcentaje: float) -> Dict:
    """Calcula el presupuesto disponible para un sorteo dado un fondo total ya
    verificado como suficiente (sección 5, literal). No comprueba el caso de
    insuficiencia: eso lo hace manejar_fondo_insuficiente antes de llamar aquí.
    """
    gasto_minimo_requerido = calcular_gasto_minimo_requerido(num_boletos, precio_apuesta)
    excedente_bruto = max(0.0, fondo_total_sorteo - gasto_minimo_requerido)
    presupuesto_disponible_extra = excedente_bruto * (1 - reserva_seguridad_porcentaje)
    num_apuestas_extra_max = num_boletos * 7  # hasta 8/boleto en total (1 base + 7 extra)
    num_apuestas_extra = min(
        math.floor(presupuesto_disponible_extra / precio_apuesta) if precio_apuesta > 0 else 0,
        num_apuestas_extra_max,
    )
    num_apuestas_total = num_boletos + num_apuestas_extra
    gasto_total_sorteo = num_apuestas_total * precio_apuesta
    sobrante_no_gastado = fondo_total_sorteo - gasto_total_sorteo

    return {
        "gasto_minimo_requerido": round(gasto_minimo_requerido, 2),
        "excedente_bruto": round(excedente_bruto, 2),
        "presupuesto_disponible_extra": round(presupuesto_disponible_extra, 2),
        "num_apuestas_extra_max": num_apuestas_extra_max,
        "num_apuestas_extra": num_apuestas_extra,
        "num_apuestas_total": num_apuestas_total,
        "gasto_total_sorteo": round(gasto_total_sorteo, 2),
        "sobrante_no_gastado": round(sobrante_no_gastado, 2),
    }


# ---------------------------------------------------------------------------
# Premios: reinversión automática (pequeños) vs decisión explícita (grandes)
# ---------------------------------------------------------------------------

def clasificar_umbral_premio(importe_premio: float, premio_pequeno_umbral: float) -> str:
    return "pequeno" if importe_premio < premio_pequeno_umbral else "grande"


def procesar_premio(ledger: Dict, importe_premio: float, premio_pequeno_umbral: float,
                     categoria: str, boleto_id: Optional[int] = None,
                     fecha: Optional[str] = None,
                     pct_reparto: Optional[float] = None,
                     pct_reinversion: Optional[float] = None,
                     confirmar_grande: bool = False) -> Dict:
    """Procesa un premio ganado (sección 5, literal).

    - Premios < PREMIO_PEQUENO_UMBRAL: se reinvierten automáticamente al 100%.
    - Premios >= PREMIO_PEQUENO_UMBRAL ("grandes"): requieren decisión
      explícita (pct_reparto / pct_reinversion) con confirmación manual
      (confirmar_grande=True); si no se confirma, no se registra ningún
      movimiento y se devuelve el aviso para que el usuario decida.

    IMPORTANTE (corrección tras auditoría de QA): el movimiento informativo
    "premio" se registra UNA sola vez, y solo cuando el premio queda
    realmente procesado (pequeño, o grande ya confirmado). La llamada de
    "grande" sin confirmar es de solo lectura: no toca el ledger. Antes, el
    premio se registraba también en la llamada previa sin confirmar, y
    volvía a registrarse al confirmar, duplicando la entrada en el libro de
    auditoría.
    """
    tipo_umbral = clasificar_umbral_premio(importe_premio, premio_pequeno_umbral)

    # Premio grande sin confirmar: solo informativo, NO se toca el ledger.
    if tipo_umbral == "grande" and not confirmar_grande:
        return {
            "procesado": False,
            "tipo_umbral": "grande",
            "mensaje": (
                f"Premio de {importe_premio:.2f} € >= umbral ({premio_pequeno_umbral:.2f} €): "
                f"requiere confirmación manual de reparto/reinversión "
                f"(usa --confirmar-grande junto con --pct-reparto/--pct-reinversion). "
                f"Este premio NO se ha registrado todavía en el libro de operaciones."
            ),
        }

    # A partir de aquí el premio sí se procesa: se registra una única vez.
    registrar_movimiento(ledger, "premio", importe_premio, fecha=fecha, boleto_id=boleto_id,
                          nota=f"Premio categoría {categoria}")

    if tipo_umbral == "pequeno":
        registrar_movimiento(ledger, "reinversion", importe_premio, fecha=fecha, boleto_id=boleto_id,
                              nota="Reinversión automática (premio por debajo del umbral)")
        return {
            "procesado": True,
            "tipo_umbral": "pequeno",
            "importe_reinvertido": round(importe_premio, 2),
            "importe_repartido": 0.0,
        }

    # Premio grande y confirmado
    if pct_reparto is None or pct_reinversion is None:
        raise ValueError("Debe especificarse pct_reparto y pct_reinversion para premios grandes.")
    if round(pct_reparto + pct_reinversion, 6) != 1.0:
        raise ValueError("pct_reparto + pct_reinversion debe sumar 1.0")

    importe_reinvertido = importe_premio * pct_reinversion
    importe_repartido = importe_premio * pct_reparto

    if importe_reinvertido > 0:
        registrar_movimiento(ledger, "reinversion", importe_reinvertido, fecha=fecha, boleto_id=boleto_id,
                              nota=f"Reinversión decidida ({pct_reinversion*100:.0f}%) de premio grande")

    return {
        "procesado": True,
        "tipo_umbral": "grande",
        "importe_reinvertido": round(importe_reinvertido, 2),
        "importe_repartido": round(importe_repartido, 2),
    }


# ---------------------------------------------------------------------------
# Conciliación mensual
# ---------------------------------------------------------------------------

def conciliacion_mensual(fondo_acumulado_previo_mes: float, aportaciones_mes: List[float],
                          gasto_total_sorteo_mes: float, premios_reinvertir_mes: List[float]) -> float:
    """FONDO_ACUMULADO_PREVIO(mes+1) = FONDO_ACUMULADO_PREVIO(mes) +
    suma(aportaciones del mes) - GASTO_TOTAL_SORTEO(mes) +
    suma(premios marcados "reinvertir")"""
    return (
        fondo_acumulado_previo_mes
        + sum(aportaciones_mes)
        - gasto_total_sorteo_mes
        + sum(premios_reinvertir_mes)
    )
