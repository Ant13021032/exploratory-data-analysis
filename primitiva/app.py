#!/usr/bin/env python3
"""
app.py — Orquestador CLI de la peña "Baby Boom" (La Primitiva).

Diseñado para ejecuciones independientes: cada invocación de
`python app.py <comando>` carga el estado persistido (config_peña.json,
finanzas_peña.json, estado_ciclico.json, boletos_generados.json), lo
actualiza si procede, y termina. No hay proceso interactivo de larga
duración: apto para usarse como Skill de Claude, con cada acción como un
subcomando independiente.

Comandos:
    configurar          — crea/actualiza la configuración de la peña.
    generar-boletos      — genera los boletos del sorteo con el método elegido.
    introducir-resultado — introduce el resultado real y genera el informe WhatsApp.
    finanzas aportar     — registra la aportación de un jugador.
    finanzas gasto        — registra un gasto manual (uso excepcional).
    finanzas premio        — registra un premio ganado.
    finanzas conciliar     — cierra las cuentas del mes (conciliación mensual).
    finanzas estado         — muestra el estado financiero actual.

Ejecuta `python app.py <comando> --help` para ver las opciones de cada uno.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from dataclasses import asdict

import almacenamiento
import analisis
import config as config_mod
import finanzas
import generacion
import resultados


BOLETOS_PATH = "boletos_generados.json"
INFORME_PATH = "informe_whatsapp.txt"


# ---------------------------------------------------------------------------
# Utilidades de parsing de argumentos "sueltos" (listas simples separadas
# por comas, o JSON para estructuras complejas)
# ---------------------------------------------------------------------------

def _parse_lista_int(s):
    if s is None:
        return None
    s = s.strip()
    if s.startswith("["):
        return json.loads(s)
    return [int(x.strip()) for x in s.split(",") if x.strip() != ""]


def _parse_lista_float(s):
    if s is None:
        return None
    s = s.strip()
    if s.startswith("["):
        return json.loads(s)
    return [float(x.strip()) for x in s.split(",") if x.strip() != ""]


def _parse_json(s):
    if s is None:
        return None
    return json.loads(s)


# ---------------------------------------------------------------------------
# comando: configurar
# ---------------------------------------------------------------------------

def cmd_configurar(args):
    existe = config_mod.existe_configuracion()

    if args.mostrar:
        if not existe:
            print("No hay configuración guardada todavía.")
            return 0
        cfg = config_mod.cargar_configuracion()
        print(json.dumps(asdict(cfg), ensure_ascii=False, indent=2))
        return 0

    aportaciones_arg = _parse_lista_float(args.aportaciones)

    overrides = {}
    for campo, valor in [
        ("num_boletos", args.num_boletos),
        ("apuestas_por_boleto", _parse_lista_int(args.apuestas_por_boleto)),
        ("num_jugadores", args.num_jugadores),
        ("aportacion_mensual_minima", args.aportacion_minima),
        ("metodo_generacion", args.metodo_generacion),
        ("modo_estructurado", args.modo_estructurado),
        ("n_pool", args.n_pool),
        ("garantia", args.garantia),
        ("modo_pool", args.modo_pool),
        ("pool_manual", _parse_lista_int(args.pool_manual)),
        ("umbral_enumeracion", args.umbral_enumeracion),
        ("num_candidatos_muestreo", args.num_candidatos_muestreo),
        ("semilla_pool", args.semilla_pool),
        ("ruta_estado_ciclico", args.ruta_estado_ciclico),
        ("reserva_seguridad_porcentaje", args.reserva_seguridad),
        ("modo_insuficiencia", args.modo_insuficiencia),
        ("premio_pequeno_umbral", args.premio_pequeno_umbral),
        ("politica_reparto_premios_grandes", _parse_json(args.politica_reparto)),
        ("ruta_finanzas", args.ruta_finanzas),
    ]:
        if valor is not None:
            overrides[campo] = valor

    filtros_override = _parse_json(args.filtros)

    if not existe:
        faltantes = []
        if args.precio_apuesta is None:
            faltantes.append("--precio-apuesta")
        if args.tabla_premios is None:
            faltantes.append("--tabla-premios")
        if aportaciones_arg is None:
            faltantes.append("--aportaciones")
        if faltantes:
            print(
                "ERROR: no existe configuración previa. Debes introducir "
                f"{', '.join(faltantes)} (obligatorios, sin valor por defecto "
                "inventado — son dinero real de la peña) para crear la "
                "configuración inicial.",
                file=sys.stderr,
            )
            return 1
        tabla_premios = _parse_json(args.tabla_premios)
        cfg = config_mod.crear_configuracion_inicial(
            precio_apuesta=args.precio_apuesta,
            tabla_premios_oficial=tabla_premios,
            aportacion_jugador=aportaciones_arg,
            **overrides,
        )
        if filtros_override:
            cfg.filtros.update(filtros_override)
    else:
        cfg = config_mod.cargar_configuracion()
        if args.precio_apuesta is not None:
            cfg.precio_apuesta = args.precio_apuesta
        if args.tabla_premios is not None:
            cfg.tabla_premios_oficial = _parse_json(args.tabla_premios)
        if aportaciones_arg is not None:
            cfg.aportacion_jugador = aportaciones_arg
        for campo, valor in overrides.items():
            setattr(cfg, campo, valor)
        if filtros_override:
            cfg.filtros.update(filtros_override)

    errores = config_mod.validar_configuracion(cfg)
    if errores:
        print("ERROR: configuración inválida, no se ha guardado:", file=sys.stderr)
        for e in errores:
            print(f"  - {e}", file=sys.stderr)
        return 1

    config_mod.guardar_configuracion(cfg)

    print(config_mod.AVISO_OBLIGATORIO)
    print()
    print(f"C(49,6) = {config_mod.C_49_6:,} combinaciones posibles equiprobables.")
    print()
    print(f"Configuración guardada en '{config_mod.CONFIG_PATH}'.")
    print(f"  PRECIO_APUESTA: {cfg.precio_apuesta:.2f} €")
    print(f"  NUM_BOLETOS: {cfg.num_boletos}")
    print(f"  METODO_GENERACION: {cfg.metodo_generacion}")
    print(f"  TABLA_PREMIOS_OFICIAL: {cfg.tabla_premios_oficial}")
    return 0


# ---------------------------------------------------------------------------
# comando: generar-boletos
# ---------------------------------------------------------------------------

def cmd_generar_boletos(args):
    try:
        cfg = config_mod.cargar_configuracion()
    except FileNotFoundError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1

    if args.metodo:
        cfg.metodo_generacion = args.metodo

    if cfg.num_boletos > 10:
        print(
            f"AVISO: con NUM_BOLETOS={cfg.num_boletos} (> 10), los reintegros se "
            f"reasignan cíclicamente (i mod 10): los boletos 11+ REPITEN el reintegro "
            f"de algún boleto anterior. La cobertura de los 10 dígitos 0-9 ya queda "
            f"garantizada con los primeros 10 boletos; los adicionales solo aportan "
            f"más apuestas, no más reintegros distintos.\n"
        )

    ledger = finanzas.cargar_ledger(cfg.ruta_finanzas)
    fondo_total_sorteo = finanzas.saldo_actual(ledger)
    gasto_minimo = finanzas.calcular_gasto_minimo_requerido(cfg.num_boletos, cfg.precio_apuesta)

    print(config_mod.AVISO_OBLIGATORIO)
    print()
    print(f"C(49,6) = {config_mod.C_49_6:,} combinaciones posibles equiprobables.")
    print()
    print(f"Fondo total disponible para este sorteo: {fondo_total_sorteo:.2f} €")
    print(f"Gasto mínimo requerido ({cfg.num_boletos} boletos x {cfg.precio_apuesta:.2f} €): "
          f"{gasto_minimo:.2f} €")

    if fondo_total_sorteo < gasto_minimo:
        resultado_insuf = finanzas.manejar_fondo_insuficiente(
            fondo_total_sorteo, gasto_minimo, cfg.modo_insuficiencia
        )
        print()
        print(resultado_insuf["mensaje"])
        if resultado_insuf["accion"] == "aplazar":
            print(
                "No se registra ningún gasto: el fondo actual permanece como "
                "FONDO_ACUMULADO_PREVIO para el próximo sorteo (no se requiere ninguna acción "
                "adicional, ya que el saldo del libro de operaciones no cambia)."
            )
        return 1

    presupuesto = finanzas.calcular_presupuesto_sorteo(
        cfg.num_boletos, cfg.precio_apuesta, fondo_total_sorteo, cfg.reserva_seguridad_porcentaje
    )
    print()
    print("--- Presupuesto del sorteo ---")
    for k, v in presupuesto.items():
        print(f"  {k}: {v}")

    # Con --semilla la simulación y la confirmación generan exactamente los
    # mismos boletos (lo que se enseña a la peña es lo que luego se juega).
    rng = random.Random(args.semilla) if args.semilla is not None else None
    # persistir_ciclico=args.confirmar: en modo simulación (sin --confirmar)
    # el cursor del método cíclico NO se toca en disco (corrección crítica
    # de la auditoría de QA); solo se avanza y persiste de verdad cuando el
    # usuario confirma la generación con --confirmar.
    resultado_gen = generacion.generar_boletos(
        cfg, presupuesto["num_apuestas_total"], rng, persistir_ciclico=args.confirmar
    )

    print()
    print(f"--- Boletos generados (método {resultado_gen['metodo']}) ---")
    if resultado_gen["metodo"] == "CICLICO" and not args.confirmar:
        print(
            "  (simulación: el cursor del método cíclico NO se ha movido en disco; "
            "estos boletos son reproducibles y son los que se confirmarán si repites "
            "el comando con --confirmar sin que nadie más confirme antes que tú)"
        )
    if resultado_gen["metodo"] == "ANALISIS":
        print(f"  Pool ({cfg.n_pool} números): {resultado_gen['pool']}")
        if resultado_gen.get("semilla_pool") is not None:
            print(f"  Semilla del pool: {resultado_gen['semilla_pool']}")
        print(f"  GARANTIA (t): {cfg.garantia}")
        print(f"  M_min_teorico (cota de Schönheim, informativa): {resultado_gen['m_min_teorico']}")
        print(f"  Cobertura alcanzada: {resultado_gen['subconjuntos_cubiertos']}/"
              f"{resultado_gen['subconjuntos_objetivo']} subconjuntos de {cfg.garantia} "
              f"({resultado_gen['porcentaje_cobertura_alcanzada']*100:.1f}%)")

    if resultado_gen["metodo"] == "DISPERSION":
        print(f"  Números compartidos como máximo entre dos apuestas: "
              f"{resultado_gen['solapamiento_maximo']}")

    for boleto in resultado_gen["boletos"]:
        print(f"  Boleto {boleto['id']} (reintegro {boleto['reintegro']}):")
        for i, apuesta in enumerate(boleto["apuestas"], start=1):
            print(f"    Apuesta {i}: {apuesta}")

    if len(cfg.apuestas_por_boleto) == cfg.num_boletos:
        boletos_por_debajo_de_cuota = [
            b["id"] for b in resultado_gen["boletos"]
            if len(b["apuestas"]) < cfg.apuestas_por_boleto[b["id"] - 1]
        ]
        if boletos_por_debajo_de_cuota:
            print(
                f"\n  AVISO: el presupuesto de este sorteo ({presupuesto['num_apuestas_total']} "
                f"apuestas) no alcanza para cubrir la cuota configurada en APUESTAS_POR_BOLETO "
                f"en los boletos {boletos_por_debajo_de_cuota}; recibieron menos apuestas de las "
                f"configuradas para ese boleto."
            )

    if not args.confirmar:
        print()
        print(
            "*** SIMULACIÓN (no confirmada) *** — no se ha registrado gasto ni se han "
            "guardado los boletos. Repite el comando añadiendo --confirmar para "
            "confirmar la generación y el gasto correspondiente."
        )
        return 0

    # Confirmado: persistir boletos y registrar el gasto
    resultado_gen["fecha_sorteo"] = args.fecha_sorteo
    resultado_gen["gasto_total_sorteo"] = presupuesto["gasto_total_sorteo"]
    almacenamiento.guardar_json_atomico(resultado_gen, BOLETOS_PATH)

    finanzas.registrar_movimiento(
        ledger, "gasto", presupuesto["gasto_total_sorteo"],
        nota=f"Compra de {presupuesto['num_apuestas_total']} apuestas "
             f"({resultado_gen['metodo']}) - sorteo {args.fecha_sorteo or ''}".strip(),
    )
    finanzas.guardar_ledger(ledger, cfg.ruta_finanzas)

    print()
    print(f"Boletos guardados en '{BOLETOS_PATH}'.")
    print(f"Gasto de {presupuesto['gasto_total_sorteo']:.2f} € registrado en "
          f"'{cfg.ruta_finanzas}'. Nuevo saldo: {finanzas.saldo_actual(ledger):.2f} €")
    return 0


# ---------------------------------------------------------------------------
# comando: introducir-resultado
# ---------------------------------------------------------------------------

def cmd_introducir_resultado(args):
    try:
        cfg = config_mod.cargar_configuracion()
    except FileNotFoundError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1

    try:
        with open(BOLETOS_PATH, "r", encoding="utf-8") as f:
            boletos_data = json.load(f)
    except FileNotFoundError:
        print(
            f"ERROR: no existe '{BOLETOS_PATH}'. Genera antes los boletos con "
            f"'python app.py generar-boletos --confirmar'.",
            file=sys.stderr,
        )
        return 1

    numeros = _parse_lista_int(args.numeros)
    if len(numeros) != 6 or len(set(numeros)) != 6 or any(not (1 <= n <= 49) for n in numeros):
        print("ERROR: --numeros debe contener 6 números distintos entre 1 y 49.", file=sys.stderr)
        return 1
    if not (0 <= args.reintegro <= 9):
        print("ERROR: --reintegro debe estar entre 0 y 9.", file=sys.stderr)
        return 1

    informe = resultados.generar_informe_whatsapp(
        boletos_data["boletos"], numeros, args.reintegro,
        tabla_premios_oficial=cfg.tabla_premios_oficial,
        fecha_sorteo=args.fecha_sorteo or boletos_data.get("fecha_sorteo"),
    )

    print(informe)

    with open(INFORME_PATH, "w", encoding="utf-8") as f:
        f.write(informe)
    print(f"\n(Informe guardado también en '{INFORME_PATH}')")
    return 0


# ---------------------------------------------------------------------------
# comando: finanzas ...
# ---------------------------------------------------------------------------

def cmd_finanzas_aportar(args):
    if args.importe <= 0:
        print("ERROR: --importe debe ser un valor positivo (usa 'finanzas gasto' para salidas de dinero).",
              file=sys.stderr)
        return 1
    cfg = config_mod.cargar_configuracion()
    ledger = finanzas.cargar_ledger(cfg.ruta_finanzas)
    finanzas.registrar_movimiento(ledger, "aportacion", args.importe, jugador=args.jugador,
                                   fecha=args.fecha, nota=args.nota)
    finanzas.guardar_ledger(ledger, cfg.ruta_finanzas)
    print(f"Aportación de {args.importe:.2f} € de '{args.jugador}' registrada.")
    print(f"Nuevo saldo del fondo: {finanzas.saldo_actual(ledger):.2f} €")
    return 0


def cmd_finanzas_gasto(args):
    if args.importe <= 0:
        print("ERROR: --importe debe ser un valor positivo.", file=sys.stderr)
        return 1
    cfg = config_mod.cargar_configuracion()
    ledger = finanzas.cargar_ledger(cfg.ruta_finanzas)
    finanzas.registrar_movimiento(ledger, "gasto", args.importe, fecha=args.fecha, nota=args.nota)
    finanzas.guardar_ledger(ledger, cfg.ruta_finanzas)
    print(f"Gasto de {args.importe:.2f} € registrado.")
    print(f"Nuevo saldo del fondo: {finanzas.saldo_actual(ledger):.2f} €")
    return 0


def cmd_finanzas_premio(args):
    if args.importe <= 0:
        print("ERROR: --importe debe ser un valor positivo.", file=sys.stderr)
        return 1

    cfg = config_mod.cargar_configuracion()

    # Validación de categoría (hallazgo MENOR de la auditoría de QA: antes
    # se aceptaba cualquier cadena sin avisar). Debe ser una de las
    # categorías que la propia peña definió en TABLA_PREMIOS_OFICIAL.
    if args.categoria not in cfg.tabla_premios_oficial:
        print(
            f"ERROR: categoría '{args.categoria}' no está en TABLA_PREMIOS_OFICIAL "
            f"({list(cfg.tabla_premios_oficial.keys())}). Usa una de esas categorías o "
            f"actualiza la tabla de premios con 'configurar --tabla-premios'.",
            file=sys.stderr,
        )
        return 1

    # Validación blanda de boleto_id (hallazgo MENOR): si hay un fichero de
    # boletos vigente y el id no aparece en él, se avisa pero no se bloquea
    # (el premio puede corresponder a un sorteo de un mes ya conciliado,
    # cuyo fichero de boletos ya no está disponible).
    if args.boleto_id is not None:
        try:
            with open(BOLETOS_PATH, "r", encoding="utf-8") as f:
                boletos_vigentes = {b["id"] for b in json.load(f)["boletos"]}
            if args.boleto_id not in boletos_vigentes:
                print(
                    f"AVISO: el boleto_id {args.boleto_id} no aparece en '{BOLETOS_PATH}' "
                    f"(boletos vigentes: {sorted(boletos_vigentes)}). Se registra igualmente "
                    f"por si corresponde a un sorteo de un mes ya conciliado.",
                    file=sys.stderr,
                )
        except (FileNotFoundError, KeyError, json.JSONDecodeError):
            pass

    ledger = finanzas.cargar_ledger(cfg.ruta_finanzas)
    try:
        resultado = finanzas.procesar_premio(
            ledger, args.importe, cfg.premio_pequeno_umbral, args.categoria,
            boleto_id=args.boleto_id, fecha=args.fecha,
            pct_reparto=args.pct_reparto, pct_reinversion=args.pct_reinversion,
            confirmar_grande=args.confirmar_grande,
        )
    except ValueError as e:
        # Corrección (hallazgo MENOR): antes, pct_reparto/pct_reinversion
        # inválidos o ausentes producían un traceback crudo. Ahora se
        # controla y no se guarda nada en el ledger (procesar_premio no
        # llega a mutar el ledger antes de lanzar este error).
        print(f"ERROR: {e}", file=sys.stderr)
        return 1

    finanzas.guardar_ledger(ledger, cfg.ruta_finanzas)
    print(json.dumps(resultado, ensure_ascii=False, indent=2))
    print(f"Saldo del fondo tras procesar el premio: {finanzas.saldo_actual(ledger):.2f} €")
    return 0


def cmd_finanzas_conciliar(args):
    cfg = config_mod.cargar_configuracion()
    ledger = finanzas.cargar_ledger(cfg.ruta_finanzas)

    aportaciones_mes = [m["importe"] for m in ledger["movimientos"] if m["tipo"] == "aportacion"]
    gastos_mes = [m["importe"] for m in ledger["movimientos"] if m["tipo"] == "gasto"]
    reinversion_mes = [m["importe"] for m in ledger["movimientos"] if m["tipo"] == "reinversion"]

    nuevo_fondo = finanzas.conciliacion_mensual(
        ledger["fondo_acumulado_previo"], aportaciones_mes, sum(gastos_mes), reinversion_mes
    )

    ledger.setdefault("historico_mensual", []).append({
        "cerrado_en": args.fecha or None,
        "fondo_acumulado_previo_inicial": ledger["fondo_acumulado_previo"],
        "aportaciones": sum(aportaciones_mes),
        "gastos": sum(gastos_mes),
        "reinversion": sum(reinversion_mes),
        "fondo_acumulado_previo_resultante": round(nuevo_fondo, 2),
        "movimientos": ledger["movimientos"],
    })
    ledger["fondo_acumulado_previo"] = round(nuevo_fondo, 2)
    ledger["movimientos"] = []
    finanzas.guardar_ledger(ledger, cfg.ruta_finanzas)

    print("Conciliación mensual realizada.")
    print(f"Nuevo FONDO_ACUMULADO_PREVIO: {nuevo_fondo:.2f} €")
    return 0


def cmd_finanzas_estado(args):
    cfg = config_mod.cargar_configuracion()
    ledger = finanzas.cargar_ledger(cfg.ruta_finanzas)
    print(f"FONDO_ACUMULADO_PREVIO (base del mes): {ledger['fondo_acumulado_previo']:.2f} €")
    print(f"Saldo actual del fondo: {finanzas.saldo_actual(ledger):.2f} €")
    print(f"Movimientos registrados este periodo: {len(ledger['movimientos'])}")
    for m in ledger["movimientos"]:
        print(f"  [{m['fecha']}] {m['tipo']:12s} {m['importe']:>8.2f} € "
              f"(saldo: {m['saldo_resultante']:>8.2f} €)"
              + (f"  jugador={m['jugador']}" if m.get("jugador") else "")
              + (f"  boleto={m['boleto_id']}" if m.get("boleto_id") else "")
              + (f"  nota={m['nota']}" if m.get("nota") else ""))
    return 0


# ---------------------------------------------------------------------------
# argparse
# ---------------------------------------------------------------------------

def construir_parser():
    parser = argparse.ArgumentParser(
        prog="app.py",
        description="Peña Baby Boom - La Primitiva: gestión de boletos y fondo.",
    )
    sub = parser.add_subparsers(dest="comando", required=True)

    # configurar
    p_cfg = sub.add_parser("configurar", help="Crea o actualiza la configuración de la peña.")
    p_cfg.add_argument("--precio-apuesta", type=float, default=None)
    p_cfg.add_argument("--tabla-premios", type=str, default=None,
                        help='JSON, p.ej. \'{"6":400000,"5R":30000,"5":500,"4":25,"3":8,"R":1}\'')
    p_cfg.add_argument("--num-boletos", type=int, default=None)
    p_cfg.add_argument("--apuestas-por-boleto", type=str, default=None, help="lista separada por comas o JSON")
    p_cfg.add_argument("--num-jugadores", type=int, default=None)
    p_cfg.add_argument("--aportaciones", type=str, default=None, help="lista separada por comas o JSON")
    p_cfg.add_argument("--aportacion-minima", type=float, default=None)
    p_cfg.add_argument("--metodo-generacion", type=str, default=None,
                        choices=["ANALISIS", "ALEATORIO", "CICLICO", "DISPERSION"])
    p_cfg.add_argument("--modo-estructurado", type=lambda s: s.lower() == "true", default=None)
    p_cfg.add_argument("--n-pool", type=int, default=None)
    p_cfg.add_argument("--garantia", type=int, default=None, choices=[3, 4])
    p_cfg.add_argument("--modo-pool", type=str, default=None, choices=["aleatorio", "manual"])
    p_cfg.add_argument("--pool-manual", type=str, default=None, help="lista separada por comas o JSON")
    p_cfg.add_argument("--umbral-enumeracion", type=int, default=None)
    p_cfg.add_argument("--num-candidatos-muestreo", type=int, default=None)
    p_cfg.add_argument("--semilla-pool", type=int, default=None)
    p_cfg.add_argument("--filtros", type=str, default=None, help="JSON parcial a fusionar con los filtros actuales")
    p_cfg.add_argument("--ruta-estado-ciclico", type=str, default=None)
    p_cfg.add_argument("--reserva-seguridad", type=float, default=None)
    p_cfg.add_argument("--modo-insuficiencia", type=str, default=None, choices=["aplazar", "aportacion_extra"])
    p_cfg.add_argument("--premio-pequeno-umbral", type=float, default=None)
    p_cfg.add_argument("--politica-reparto", type=str, default=None, help="JSON")
    p_cfg.add_argument("--ruta-finanzas", type=str, default=None)
    p_cfg.add_argument("--mostrar", action="store_true", help="Solo muestra la configuración actual.")
    p_cfg.set_defaults(func=cmd_configurar)

    # generar-boletos
    p_gen = sub.add_parser("generar-boletos", help="Genera los boletos del sorteo.")
    p_gen.add_argument("--metodo", type=str, default=None, choices=["ANALISIS", "ALEATORIO", "CICLICO", "DISPERSION"])
    p_gen.add_argument("--fecha-sorteo", type=str, default=None)
    p_gen.add_argument("--semilla", type=int, default=None,
                       help="Semilla para que simulación y confirmación den los mismos boletos.")
    p_gen.add_argument("--confirmar", action="store_true",
                        help="Confirma la generación: guarda los boletos y registra el gasto. "
                             "Sin este flag, se ejecuta en modo simulación.")
    p_gen.set_defaults(func=cmd_generar_boletos)

    # introducir-resultado
    p_res = sub.add_parser("introducir-resultado", help="Introduce el resultado del sorteo y genera el informe.")
    p_res.add_argument("--numeros", type=str, required=True, help="6 números separados por comas, p.ej. 3,12,18,25,33,49")
    p_res.add_argument("--reintegro", type=int, required=True)
    p_res.add_argument("--fecha-sorteo", type=str, default=None)
    p_res.set_defaults(func=cmd_introducir_resultado)

    # finanzas
    p_fin = sub.add_parser("finanzas", help="Consulta y registra movimientos financieros.")
    sub_fin = p_fin.add_subparsers(dest="subcomando", required=True)

    p_fin_ap = sub_fin.add_parser("aportar", help="Registra la aportación de un jugador.")
    p_fin_ap.add_argument("--jugador", type=str, required=True)
    p_fin_ap.add_argument("--importe", type=float, required=True)
    p_fin_ap.add_argument("--fecha", type=str, default=None)
    p_fin_ap.add_argument("--nota", type=str, default=None)
    p_fin_ap.set_defaults(func=cmd_finanzas_aportar)

    p_fin_ga = sub_fin.add_parser("gasto", help="Registra un gasto manual (uso excepcional).")
    p_fin_ga.add_argument("--importe", type=float, required=True)
    p_fin_ga.add_argument("--fecha", type=str, default=None)
    p_fin_ga.add_argument("--nota", type=str, default=None)
    p_fin_ga.set_defaults(func=cmd_finanzas_gasto)

    p_fin_pr = sub_fin.add_parser("premio", help="Registra un premio ganado.")
    p_fin_pr.add_argument("--boleto-id", type=int, default=None)
    p_fin_pr.add_argument("--categoria", type=str, required=True, help="6, 5R, 5, 4, 3 o R")
    p_fin_pr.add_argument("--importe", type=float, required=True)
    p_fin_pr.add_argument("--fecha", type=str, default=None)
    p_fin_pr.add_argument("--confirmar-grande", action="store_true")
    p_fin_pr.add_argument("--pct-reparto", type=float, default=None)
    p_fin_pr.add_argument("--pct-reinversion", type=float, default=None)
    p_fin_pr.set_defaults(func=cmd_finanzas_premio)

    p_fin_co = sub_fin.add_parser("conciliar", help="Realiza la conciliación mensual (cierra el mes).")
    p_fin_co.add_argument("--fecha", type=str, default=None)
    p_fin_co.set_defaults(func=cmd_finanzas_conciliar)

    p_fin_es = sub_fin.add_parser("estado", help="Muestra el estado financiero actual.")
    p_fin_es.set_defaults(func=cmd_finanzas_estado)

    return parser


def main(argv=None):
    parser = construir_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
