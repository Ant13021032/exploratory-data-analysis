"""
analisis.py — Combinatoria, cotas de cobertura y filtros estadísticos.

Implementa literalmente las secciones 1 y 2 del documento de diseño. Todas las
funciones son puras (sin I/O): reciben datos y devuelven resultados, sin leer
ni escribir ficheros. La única fuente de aleatoriedad (necesaria para el
muestreo de candidatos cuando el pool es grande) se recibe como parámetro
opcional `rng` (instancia de random.Random) para mantener las funciones
testeables de forma determinista.
"""

from __future__ import annotations

import itertools
import math
import random
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


# ---------------------------------------------------------------------------
# 1.1 / 1.3 — Combinatoria y cotas de cobertura
# ---------------------------------------------------------------------------

def combinaciones(n: int, k: int) -> int:
    """C(n,k). Devuelve 0 si k > n o k < 0 (caso degenerado, no hay combinaciones)."""
    if k < 0 or n < 0 or k > n:
        return 0
    return math.comb(n, k)


def num_subconjuntos_a_cubrir(n_pool: int, t: int) -> int:
    """NUM_SUBCONJUNTOS_A_CUBRIR = C(N_POOL, t)"""
    return combinaciones(n_pool, t)


def cobertura_por_apuesta(t: int) -> int:
    """COBERTURA_POR_APUESTA = C(6, t)"""
    return combinaciones(6, t)


def m_min_ingenuo(n_pool: int, t: int) -> int:
    """Cota inferior ingenua (conteo/Fisher): ceil(C(N_POOL,t) / C(6,t))"""
    cobertura = cobertura_por_apuesta(t)
    if cobertura == 0:
        return 0
    return math.ceil(num_subconjuntos_a_cubrir(n_pool, t) / cobertura)


def schonheim(v: int, k: int, t: int) -> int:
    """Cota de Schönheim recursiva (sección 1.3, literal)."""
    if t == 0:
        return 1
    if t == 1:
        return math.ceil(v / k)
    return math.ceil((v / k) * schonheim(v - 1, k - 1, t - 1))


def m_min_teorico(n_pool: int, garantia: int) -> int:
    """M_min_teorico = schonheim(N_POOL, 6, GARANTIA)"""
    return schonheim(n_pool, 6, garantia)


# ---------------------------------------------------------------------------
# 2. FILTROS ESTADÍSTICOS DE VARIANZA
# ---------------------------------------------------------------------------

def filtro_paridad(apuesta: Sequence[int], min_pares: int = 1, max_pares: int = 5) -> bool:
    pares = sum(1 for n in apuesta if n % 2 == 0)
    return min_pares <= pares <= max_pares


def filtro_consecutivos(apuesta: Sequence[int], max_consecutivos: int = 3) -> bool:
    ordenado = sorted(apuesta)
    racha = 1
    racha_maxima = 1
    for i in range(1, len(ordenado)):
        if ordenado[i] == ordenado[i - 1] + 1:
            racha += 1
            racha_maxima = max(racha_maxima, racha)
        else:
            racha = 1
    return racha_maxima <= max_consecutivos


def decada(n: int) -> int:
    return (n - 1) // 10


def filtro_decenas(apuesta: Sequence[int], max_por_decena: int = 3) -> bool:
    for g in (0, 1, 2, 3, 4):
        if sum(1 for n in apuesta if decada(n) == g) > max_por_decena:
            return False
    return True


def filtro_suma(apuesta: Sequence[int], media: float = 150.0, desviacion: float = 32.79,
                 k_sigma: float = 1.5) -> bool:
    suma = sum(apuesta)
    return (media - k_sigma * desviacion) <= suma <= (media + k_sigma * desviacion)


def filtro_alto_bajo(apuesta: Sequence[int], punto_corte: int = 24, min_por_lado: int = 1) -> bool:
    bajos = sum(1 for n in apuesta if n <= punto_corte)
    altos = len(apuesta) - bajos
    return bajos >= min_por_lado and altos >= min_por_lado


def filtro_terminaciones(apuesta: Sequence[int], max_misma_terminacion: int = 2) -> bool:
    for d in range(10):
        if sum(1 for n in apuesta if (n % 10) == d) > max_misma_terminacion:
            return False
    return True


_FILTROS = {
    "paridad": filtro_paridad,
    "consecutivos": filtro_consecutivos,
    "decenas": filtro_decenas,
    "suma": filtro_suma,
    "alto_bajo": filtro_alto_bajo,
    "terminaciones": filtro_terminaciones,
}


def aplicar_filtros(apuesta: Sequence[int], config_filtros: Dict[str, Dict]) -> bool:
    """AND lógico de todos los filtros activos según config_filtros[nombre]['activo']."""
    for nombre, funcion in _FILTROS.items():
        cfg = config_filtros.get(nombre, {})
        if not cfg.get("activo", False):
            continue
        params = {k: v for k, v in cfg.items() if k != "activo"}
        if not funcion(apuesta, **params):
            return False
    return True


# ---------------------------------------------------------------------------
# 1.4 — Construcción del sistema reducido (algoritmo voraz de máxima cobertura)
# ---------------------------------------------------------------------------

def construir_sistema_reducido(
    pool: Sequence[int],
    t: int,
    m_apuestas_disponibles: int,
    config_filtros: Dict[str, Dict],
    umbral_enumeracion: int = 50000,
    num_candidatos_muestreo: int = 300,
    rng: Optional[random.Random] = None,
) -> Dict:
    """Algoritmo voraz de máxima cobertura (sección 1.4, literal).

    Devuelve un diccionario:
        {
            "sistema": [[6 números], ...],
            "cubiertos": int,
            "total_subconjuntos_objetivo": int,
            "porcentaje_cobertura_alcanzada": float,
        }
    """
    if rng is None:
        rng = random.Random()

    pool = sorted(pool)
    n_pool = len(pool)

    if n_pool < 6:
        return {
            "sistema": [],
            "cubiertos": 0,
            "total_subconjuntos_objetivo": 0,
            "porcentaje_cobertura_alcanzada": 0.0,
        }

    subconjuntos_objetivo = set(itertools.combinations(pool, t))
    total_objetivo = len(subconjuntos_objetivo)
    cubiertos: set = set()
    sistema: List[Tuple[int, ...]] = []
    sistema_set: set = set()

    total_hexadas = combinaciones(n_pool, 6)

    # --- Fase 1: cobertura voraz ---
    while len(sistema) < m_apuestas_disponibles and len(cubiertos) < total_objetivo:

        if total_hexadas <= umbral_enumeracion:
            candidatos = [c for c in itertools.combinations(pool, 6) if c not in sistema_set]
        else:
            candidatos = []
            vistos: set = set()
            intentos = 0
            max_intentos = num_candidatos_muestreo * 30
            while len(candidatos) < num_candidatos_muestreo and intentos < max_intentos:
                intentos += 1
                c = tuple(sorted(rng.sample(pool, 6)))
                if c in sistema_set or c in vistos:
                    continue
                vistos.add(c)
                candidatos.append(c)

        candidatos_validos = [c for c in candidatos if aplicar_filtros(c, config_filtros)]
        if not candidatos_validos:
            # relajar filtros estadísticos antes que romper la cobertura
            candidatos_validos = candidatos

        if not candidatos_validos:
            break

        mejor_apuesta = None
        mejor_ganancia = -1
        for candidato in candidatos_validos:
            subsets_candidato = set(itertools.combinations(candidato, t))
            ganancia = len(subsets_candidato - cubiertos)
            if ganancia > mejor_ganancia:
                mejor_ganancia = ganancia
                mejor_apuesta = candidato

        if mejor_apuesta is None or mejor_ganancia == 0:
            break

        sistema.append(mejor_apuesta)
        sistema_set.add(mejor_apuesta)
        cubiertos |= set(itertools.combinations(mejor_apuesta, t))

    # --- Fase 2: relleno hasta m_apuestas_disponibles con combinaciones filtradas ---
    intentos_relleno = 0
    max_intentos_relleno = max(m_apuestas_disponibles, 1) * 300
    while len(sistema) < m_apuestas_disponibles and intentos_relleno < max_intentos_relleno:
        intentos_relleno += 1
        candidato = tuple(sorted(rng.sample(pool, 6)))
        if candidato in sistema_set:
            continue
        if not aplicar_filtros(candidato, config_filtros):
            continue
        sistema.append(candidato)
        sistema_set.add(candidato)

    # --- Fase 3: salvaguarda — si aún faltan apuestas (filtros demasiado
    # estrictos o pool casi agotado), completar sin filtro para no incumplir
    # el número de apuestas presupuestado ---
    if len(sistema) < m_apuestas_disponibles:
        restantes = [c for c in itertools.combinations(pool, 6) if c not in sistema_set]
        rng.shuffle(restantes)
        for c in restantes:
            if len(sistema) >= m_apuestas_disponibles:
                break
            sistema.append(c)
            sistema_set.add(c)

    porcentaje = (len(cubiertos) / total_objetivo) if total_objetivo else 0.0

    return {
        "sistema": [list(c) for c in sistema],
        "cubiertos": len(cubiertos),
        "total_subconjuntos_objetivo": total_objetivo,
        "porcentaje_cobertura_alcanzada": porcentaje,
    }
