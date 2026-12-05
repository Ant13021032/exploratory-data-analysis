"""
resultados.py — Introducción del resultado del sorteo, comparación contra las
apuestas jugadas, y generación del informe resumen para WhatsApp con números
acertados marcados mediante caracteres Unicode de número-en-círculo.

Mapeo de círculos verificado (sección de números 1-49 + reintegro 0-9):
    0            -> U+24EA  ⓪ (CIRCLED DIGIT ZERO)
    1-20         -> U+2460..U+2473 (CIRCLED DIGIT/NUMBER)
    21-35        -> U+3251..U+325F (CIRCLED NUMBER TWENTY ONE..THIRTY FIVE)
    36-50        -> U+32B1..U+32BF (CIRCLED NUMBER THIRTY SIX..FIFTY)
"""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence

import config as config_mod


def circulo(n: int) -> str:
    """Devuelve el carácter Unicode de número-en-círculo para n (0-49)."""
    if n == 0:
        return "⓪"          # ⓪
    if 1 <= n <= 20:
        return chr(0x2460 + (n - 1))
    if 21 <= n <= 35:
        return chr(0x3251 + (n - 21))
    if 36 <= n <= 50:
        return chr(0x32B1 + (n - 36))
    raise ValueError(f"No hay carácter de círculo definido para {n} (rango soportado: 0-50).")


# ---------------------------------------------------------------------------
# Comparación de una apuesta contra el resultado del sorteo
# ---------------------------------------------------------------------------

def comparar_apuesta(apuesta_numeros: Sequence[int], apuesta_reintegro: int,
                      sorteo_numeros: Sequence[int], sorteo_reintegro: int) -> Dict:
    aciertos_numeros = sorted(set(apuesta_numeros) & set(sorteo_numeros))
    return {
        "aciertos_numeros": aciertos_numeros,
        "num_aciertos": len(aciertos_numeros),
        "acierto_reintegro": apuesta_reintegro == sorteo_reintegro,
    }


def clasificar_premio(num_aciertos: int, acierto_reintegro: bool) -> Optional[str]:
    """Clasifica la apuesta en una categoría de la TABLA_PREMIOS_OFICIAL, o
    None si no hay premio. Categorías: '6', '5R' (5+reintegro), '5', '4', '3',
    'R' (solo reintegro, sin aciertos de número relevantes para premio)."""
    if num_aciertos == 6:
        return "6"
    if num_aciertos == 5 and acierto_reintegro:
        return "5R"
    if num_aciertos == 5:
        return "5"
    if num_aciertos == 4:
        return "4"
    if num_aciertos == 3:
        return "3"
    if acierto_reintegro:
        return "R"
    return None


# ---------------------------------------------------------------------------
# Formato de la apuesta con números en círculo
# ---------------------------------------------------------------------------

def formatear_apuesta_con_circulos(apuesta_numeros: Sequence[int], apuesta_reintegro: int,
                                    aciertos_numeros: Sequence[int], acierto_reintegro: bool) -> str:
    """Los números acertados se muestran con su carácter de círculo; los no
    acertados en texto normal sin círculo. El reintegro se marca con su
    círculo solo si coincidió, si no se muestra en texto normal entre
    paréntesis."""
    aciertos_set = set(aciertos_numeros)
    partes = []
    for n in sorted(apuesta_numeros):
        if n in aciertos_set:
            partes.append(circulo(n))
        else:
            partes.append(str(n))
    numeros_str = " ".join(partes)

    if acierto_reintegro:
        reintegro_str = f"R:{circulo(apuesta_reintegro)}"
    else:
        reintegro_str = f"R:{apuesta_reintegro}"

    return f"{numeros_str}  {reintegro_str}"


# ---------------------------------------------------------------------------
# Informe resumen para WhatsApp
# ---------------------------------------------------------------------------

def generar_informe_whatsapp(boletos: List[Dict], sorteo_numeros: Sequence[int], sorteo_reintegro: int,
                              tabla_premios_oficial: Optional[Dict[str, float]] = None,
                              fecha_sorteo: Optional[str] = None) -> str:
    """Genera el texto plano del informe para WhatsApp: aviso obligatorio +
    resultado del sorteo + cada apuesta con sus aciertos marcados en círculo +
    resumen de premios."""

    lineas: List[str] = []
    lineas.append(config_mod.AVISO_OBLIGATORIO)
    lineas.append("")
    lineas.append("=" * 40)
    lineas.append("RESULTADO PEÑA BABY BOOM - LA PRIMITIVA")
    if fecha_sorteo:
        lineas.append(f"Sorteo: {fecha_sorteo}")
    numeros_sorteo_str = " - ".join(str(n) for n in sorted(sorteo_numeros))
    lineas.append(f"Números: {numeros_sorteo_str}   Reintegro: {sorteo_reintegro}")
    lineas.append("=" * 40)
    lineas.append("")

    total_premios_importe = 0.0
    huella_premios: List[str] = []
    algun_premio = False

    for boleto in boletos:
        boleto_id = boleto["id"]
        reintegro_boleto = boleto["reintegro"]
        lineas.append(f"--- Boleto {boleto_id} (reintegro fijo {reintegro_boleto}) ---")
        for idx, apuesta in enumerate(boleto["apuestas"], start=1):
            comp = comparar_apuesta(apuesta, reintegro_boleto, sorteo_numeros, sorteo_reintegro)
            texto = formatear_apuesta_con_circulos(
                apuesta, reintegro_boleto, comp["aciertos_numeros"], comp["acierto_reintegro"]
            )
            categoria = clasificar_premio(comp["num_aciertos"], comp["acierto_reintegro"])
            sufijo = ""
            if categoria:
                algun_premio = True
                if tabla_premios_oficial and categoria in tabla_premios_oficial:
                    importe = tabla_premios_oficial[categoria]
                    total_premios_importe += importe
                    sufijo = f"  -> PREMIO categoría {categoria}: {importe:.2f} €"
                else:
                    sufijo = f"  -> PREMIO categoría {categoria} (importe no configurado en TABLA_PREMIOS_OFICIAL)"
                huella_premios.append(f"Boleto {boleto_id} / apuesta {idx}: {categoria}")
            lineas.append(f"  Apuesta {idx}: {texto}{sufijo}")
        lineas.append("")

    lineas.append("=" * 40)
    if algun_premio:
        lineas.append(f"PREMIOS TOTALES: {len(huella_premios)} apuesta(s) premiada(s)")
        for h in huella_premios:
            lineas.append(f"  - {h}")
        if tabla_premios_oficial:
            lineas.append(f"Importe total estimado: {total_premios_importe:.2f} €")
    else:
        lineas.append("Sin premios en este sorteo.")
    lineas.append("=" * 40)

    return "\n".join(lineas)
