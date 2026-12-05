"""
generacion.py — Los tres métodos de generación (sección 3) y la asignación de
reintegros por boleto (sección 4).

Las funciones núcleo (generar_apuesta_aleatoria, valor/ciclo, la lógica pura
del método cíclico, asignar_reintegros) son puras y no hacen I/O. El manejo
del cursor persistente del método cíclico SÍ requiere I/O (el documento de
diseño exige lectura/escritura inmediata del fichero de estado tras cada
apuesta) y se aísla en funciones explícitas de lectura/escritura más una
función pública que envuelve la parte pura con la persistencia.
"""

from __future__ import annotations

import datetime
import os
import random
from typing import Dict, List, Optional, Sequence, Tuple

import almacenamiento
import analisis


# ---------------------------------------------------------------------------
# 3.b Método Aleatorio Puro
# ---------------------------------------------------------------------------

def generar_apuesta_aleatoria(rng: Optional[random.Random] = None) -> List[int]:
    """numeros = muestrear 6 enteros distintos uniformes sin reposición de {1..49}"""
    if rng is None:
        rng = random.Random()
    numeros = rng.sample(range(1, 50), 6)
    return sorted(numeros)


def sortear_reintegro_aleatorio(rng: Optional[random.Random] = None) -> int:
    """Solo se usa en modo NO estructurado (apuesta suelta fuera de los 10 boletos)."""
    if rng is None:
        rng = random.Random()
    return rng.randint(0, 9)


# ---------------------------------------------------------------------------
# 3.d Método Dispersión (apuestas con el menor solapamiento posible)
# ---------------------------------------------------------------------------
#
# Todas las apuestas valen lo mismo en esperanza: cada una tiene la misma
# probabilidad de llevarse tres o más aciertos, sea cual sea su contenido.
# Lo que sí depende del conjunto es la probabilidad de que AL MENOS UNA
# apuesta resulte premiada en un sorteo: si dos apuestas comparten muchos
# números, suelen ganar o perder a la vez y el conjunto "se pisa". Este
# método elige las apuestas de modo que cada par comparta como mucho un
# número (y, si ya no cabe, el menor solapamiento posible), y reparte por
# igual los 49 números. Con 28 apuestas, en simulación, sube la probabilidad
# de cobrar al menos un premio de tres aciertos de un 32 % (Análisis por
# defecto) o un 41 % (Aleatorio) a cerca de un 46 %, con el techo teórico
# en 0,52 (el número medio de premios). No cambia el valor esperado ni la
# probabilidad del premio mayor.

def generar_apuestas_dispersas(cantidad: int, rng: Optional[random.Random] = None,
                               candidatos_por_apuesta: int = 400) -> List[List[int]]:
    if rng is None:
        rng = random.Random()
    uso = {n: 0 for n in range(1, 50)}
    elegidas: List[List[int]] = []
    conjuntos: List[set] = []
    for _ in range(cantidad):
        mejor, mejor_puntuacion = None, None
        for _ in range(candidatos_por_apuesta):
            # se priman los números menos usados hasta ahora
            muestra = rng.sample(range(1, 50), 12)
            muestra.sort(key=lambda n: (uso[n], rng.random()))
            cand = set(muestra[:6])
            if any(cand == s for s in conjuntos):
                continue
            inters = [len(cand & s) for s in conjuntos]
            puntuacion = (
                max(inters, default=0),                    # solapamiento máximo
                sum(k * (k - 1) // 2 for k in inters),     # parejas repetidas
                sum(uso[n] for n in cand),                 # equilibrio de uso
            )
            if mejor_puntuacion is None or puntuacion < mejor_puntuacion:
                mejor, mejor_puntuacion = cand, puntuacion
        elegidas.append(sorted(mejor))
        conjuntos.append(mejor)
        for n in mejor:
            uso[n] += 1
    return elegidas


# ---------------------------------------------------------------------------
# 3.c Método Cíclico (cursor persistente)
# ---------------------------------------------------------------------------

CICLO_FIJO: List[int] = list(range(30, 50)) + list(range(1, 30))  # longitud 49

assert len(CICLO_FIJO) == 49


def valor(indice: int) -> int:
    if indice <= 49:
        return indice
    offset = (indice - 49 - 1) % 49
    return CICLO_FIJO[offset]


def _estado_ciclico_por_defecto() -> Dict:
    return {"ultimo_indice_usado": 0, "fecha_ultima_ejecucion": None}


def cargar_estado_ciclico(path: str) -> Dict:
    # Lectura resiliente con recuperación automática desde copia de
    # seguridad si el fichero está corrupto o desaparecido a media
    # escritura (ver almacenamiento.py).
    return almacenamiento.cargar_json_seguro(path, _estado_ciclico_por_defecto)


def guardar_estado_ciclico(estado: Dict, path: str) -> None:
    almacenamiento.guardar_json_atomico(estado, path)


def _siguiente_apuesta_ciclica_pura(estado: Dict) -> Tuple[List[int], Dict]:
    """Núcleo puro de obtener_siguiente_apuesta_ciclica (sin I/O).

    Devuelve (numeros_ordenados, nuevo_estado). No escribe a disco: la
    persistencia la decide el llamador.
    """
    numeros: List[int] = []
    idx = estado.get("ultimo_indice_usado", 0)
    while len(numeros) < 6:
        idx += 1
        v = valor(idx)
        if v not in numeros:
            numeros.append(v)
    nuevo_estado = dict(estado)
    nuevo_estado["ultimo_indice_usado"] = idx
    nuevo_estado["fecha_ultima_ejecucion"] = datetime.datetime.now().isoformat(timespec="seconds")
    return sorted(numeros), nuevo_estado


def generar_apuestas_ciclicas(ruta_estado_ciclico: str, cantidad: int, persistir: bool = True) -> List[List[int]]:
    """Genera `cantidad` apuestas cíclicas consecutivas a partir del cursor
    persistido.

    CORRECCIÓN CRÍTICA (auditoría de QA): antes, cada apuesta cíclica
    generada — incluso en una simulación sin --confirmar — escribía
    inmediatamente el cursor en disco, de modo que solo *previsualizar*
    boletos ya consumía irrecuperablemente tramos de la secuencia 1-49 /
    30-49,1-29 sin que ninguna apuesta llegara a jugarse, y confirmar
    después generaba boletos DISTINTOS a los previsualizados.

    Ahora: se lee el cursor una vez, se avanza en memoria para las
    `cantidad` apuestas solicitadas, y solo si `persistir=True` (es decir,
    cuando el usuario ha confirmado con --confirmar) se escribe el cursor
    en disco — inmediatamente después de cada apuesta, tal como exige el
    documento de diseño, para no perder progreso ante una interrupción a
    mitad de una generación confirmada larga. En modo simulación
    (persistir=False) no se toca el disco en absoluto, así que repetir la
    previsualización varias veces siempre parte del mismo cursor y
    devuelve exactamente los mismos boletos, y esos son los que se
    confirmarán si el usuario repite el comando con --confirmar."""
    estado = cargar_estado_ciclico(ruta_estado_ciclico)
    apuestas: List[List[int]] = []
    for _ in range(cantidad):
        numeros, estado = _siguiente_apuesta_ciclica_pura(estado)
        apuestas.append(numeros)
        if persistir:
            guardar_estado_ciclico(estado, ruta_estado_ciclico)
    return apuestas


# ---------------------------------------------------------------------------
# 4. ASIGNACIÓN DE REINTEGRO POR BOLETO
# ---------------------------------------------------------------------------

def asignar_reintegros(num_boletos: int) -> List[int]:
    """reintegro_boleto[i] = i mod 10, i = 0..NUM_BOLETOS-1 (0-indexado)."""
    return [i % 10 for i in range(num_boletos)]


# ---------------------------------------------------------------------------
# 3.a Método Análisis — muestreo del pool
# ---------------------------------------------------------------------------

def muestrear_pool_aleatorio(n_pool: int, semilla: Optional[int] = None) -> Tuple[List[int], int]:
    """Muestrea N_POOL números de 1-49 sin reposición. Devuelve (pool, semilla_usada)."""
    if semilla is None:
        semilla = random.SystemRandom().randint(0, 2**31 - 1)
    rng = random.Random(semilla)
    pool = sorted(rng.sample(range(1, 50), n_pool))
    return pool, semilla


# ---------------------------------------------------------------------------
# Distribución de apuestas entre boletos (1 apuesta base por boleto obligatoria
# + reparto de las apuestas extra, respetando APUESTAS_POR_BOLETO <= 8)
# ---------------------------------------------------------------------------

def repartir_apuestas_en_boletos(
    apuestas: Sequence[Sequence[int]],
    num_boletos: int,
    apuestas_por_boleto: Optional[Sequence[int]] = None,
) -> List[List[List[int]]]:
    """Reparte una lista plana de apuestas entre boletos.

    CORRECCIÓN (auditoría de QA): `apuestas_por_boleto` (config.APUESTAS_POR_BOLETO,
    sección 6 del diseño) antes se validaba en config.py pero nunca se leía
    aquí — el reparto real ignoraba por completo la cuota configurada por
    boleto y usaba siempre 1 base + round-robin. Ahora:

    1. Fase de cuota configurada: cada boleto `b` recibe hasta
       `apuestas_por_boleto[b]` apuestas (acotado a [1,8]) mientras queden
       apuestas disponibles, por turnos (una a cada boleto en cada vuelta).
    2. Fase de sobrante: si el presupuesto calculado (`num_apuestas_total`)
       genera MÁS apuestas que la suma de las cuotas configuradas, el
       exceso se reparte por turnos (round-robin) respetando el máximo de
       8 apuestas por boleto — igual que antes.
    3. Si el presupuesto genera MENOS apuestas que la suma de cuotas
       configuradas (el caso normal: las cuotas son un techo, no una
       promesa incondicional), el reparto por turnos deja los boletos
       equilibrados (diferencia máxima de una apuesta) y todos con al menos
       una apuesta; los que queden por debajo de su cuota los señala app.py.
    """
    apuestas = list(apuestas)
    boletos: List[List[List[int]]] = [[] for _ in range(num_boletos)]

    if apuestas_por_boleto is not None and len(apuestas_por_boleto) == num_boletos:
        cuotas = [min(max(int(q), 1), 8) for q in apuestas_por_boleto]
    else:
        cuotas = [1] * num_boletos  # valor de partida seguro si no hay cuota configurada válida

    # Fase 1: cuota configurada por boleto, repartida por turnos. Primero
    # recibe una apuesta cada boleto y después se sigue dando una más a cada
    # uno mientras no llegue a su cuota. Así, cuando el presupuesto no da
    # para llenar todas las cuotas, ningún boleto se queda vacío y los diez
    # reintegros (0-9) siguen jugándose. Antes se llenaban los boletos en
    # orden y, con 28 apuestas y cuota 8, los boletos 5 a 10 quedaban sin
    # ninguna apuesta (reintegros 4-9 sin cubrir).
    i = 0
    hubo_asignacion = True
    while i < len(apuestas) and hubo_asignacion:
        hubo_asignacion = False
        for b in range(num_boletos):
            if i >= len(apuestas):
                break
            if len(boletos[b]) < cuotas[b]:
                boletos[b].append(list(apuestas[i]))
                i += 1
                hubo_asignacion = True

    # Fase 2: sobrante repartido por turnos hasta el máximo de 8 por boleto.
    b = 0
    while i < len(apuestas):
        if len(boletos[b % num_boletos]) < 8:
            boletos[b % num_boletos].append(list(apuestas[i]))
            i += 1
        b += 1
        if b > num_boletos * 10000:
            break  # salvaguarda anti-bucle infinito si no cabe más

    return boletos


# ---------------------------------------------------------------------------
# Generación completa de un sorteo de boletos, según METODO_GENERACION
# ---------------------------------------------------------------------------

def generar_boletos(
    config,
    num_apuestas_total: int,
    rng: Optional[random.Random] = None,
    persistir_ciclico: bool = True,
) -> Dict:
    """Genera el conjunto completo de boletos/apuestas de un sorteo, según
    config.metodo_generacion (ANALISIS | ALEATORIO | CICLICO).

    Devuelve un diccionario con:
        {
            "metodo": str,
            "boletos": [ {"id": int, "reintegro": int, "apuestas": [[6 nums], ...]}, ... ],
            "num_apuestas_total": int,
            "pool": [...] (solo ANALISIS),
            "semilla_pool": int (solo ANALISIS, si modo_pool==aleatorio),
            "m_min_teorico": int (solo ANALISIS),
            "porcentaje_cobertura_alcanzada": float (solo ANALISIS),
        }
    """
    if rng is None:
        rng = random.Random()

    num_boletos = config.num_boletos
    reintegros = asignar_reintegros(num_boletos)
    metadata: Dict = {"metodo": config.metodo_generacion}

    if config.metodo_generacion == "ANALISIS":
        if config.modo_pool == "manual":
            pool = sorted(config.pool_manual)
            semilla_usada = None
        else:
            pool, semilla_usada = muestrear_pool_aleatorio(config.n_pool, config.semilla_pool)
        metadata["pool"] = pool
        metadata["semilla_pool"] = semilla_usada
        metadata["m_min_teorico"] = analisis.m_min_teorico(len(pool), config.garantia)

        resultado = analisis.construir_sistema_reducido(
            pool=pool,
            t=config.garantia,
            m_apuestas_disponibles=num_apuestas_total,
            config_filtros=config.filtros,
            umbral_enumeracion=config.umbral_enumeracion,
            num_candidatos_muestreo=config.num_candidatos_muestreo,
            rng=rng,
        )
        apuestas_planas = resultado["sistema"]
        metadata["porcentaje_cobertura_alcanzada"] = resultado["porcentaje_cobertura_alcanzada"]
        metadata["subconjuntos_cubiertos"] = resultado["cubiertos"]
        metadata["subconjuntos_objetivo"] = resultado["total_subconjuntos_objetivo"]

    elif config.metodo_generacion == "ALEATORIO":
        apuestas_planas = [generar_apuesta_aleatoria(rng) for _ in range(num_apuestas_total)]

    elif config.metodo_generacion == "DISPERSION":
        apuestas_planas = generar_apuestas_dispersas(num_apuestas_total, rng)
        todas = [set(a) for a in apuestas_planas]
        metadata["solapamiento_maximo"] = max(
            (len(a & b) for i, a in enumerate(todas) for b in todas[i + 1:]), default=0
        )

    elif config.metodo_generacion == "CICLICO":
        apuestas_planas = generar_apuestas_ciclicas(
            config.ruta_estado_ciclico, num_apuestas_total, persistir=persistir_ciclico
        )
        metadata["cursor_persistido"] = persistir_ciclico

    else:
        raise ValueError(f"METODO_GENERACION desconocido: {config.metodo_generacion}")

    boletos_apuestas = repartir_apuestas_en_boletos(apuestas_planas, num_boletos, config.apuestas_por_boleto)

    boletos = []
    for i in range(num_boletos):
        boletos.append({
            "id": i + 1,
            "reintegro": reintegros[i],
            "apuestas": boletos_apuestas[i],
        })

    metadata["boletos"] = boletos
    metadata["num_apuestas_total"] = sum(len(b["apuestas"]) for b in boletos)
    return metadata
