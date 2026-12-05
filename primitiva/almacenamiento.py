"""
almacenamiento.py — Utilidades de persistencia JSON robustas frente a
interrupciones de proceso (hallazgo CRÍTICO de la auditoría de Calidad:
los ficheros de estado no debían corromperse ni dejar la app inutilizable
si el proceso se interrumpe a mitad de una escritura).

Estrategia:
  - Escritura atómica: se escribe primero en un fichero temporal
    ("<path>.tmp"), se hace flush+fsync, y solo entonces se sustituye el
    fichero real mediante os.replace (atómico a nivel de sistema de
    ficheros). El fichero real nunca queda a medio escribir.
  - Copia de seguridad: antes de sustituir el fichero real por la nueva
    versión, la versión anterior (ya validada, porque se leyó/escribió
    correctamente en su momento) se conserva como "<path>.bak".
  - Recuperación: si al cargar el fichero real resulta ilegible (JSON
    corrupto) o ha desaparecido a media escritura, se recupera
    automáticamente desde "<path>.bak" con un aviso claro, en vez de
    lanzar un traceback crudo o inventar un estado vacío que perdería
    historial real.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Callable


def guardar_json_atomico(data, path: str) -> None:
    tmp_path = path + ".tmp"
    bak_path = path + ".bak"

    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())

    if os.path.isfile(path):
        try:
            os.replace(path, bak_path)
        except OSError:
            pass  # si falla la copia de seguridad, seguimos con la escritura atómica igualmente

    os.replace(tmp_path, path)


def cargar_json_seguro(path: str, valor_por_defecto_factory: Callable[[], dict]):
    """Carga un JSON de forma resiliente:

    - Si no existe ni el fichero ni su copia de seguridad: primera ejecución
      real, se devuelve el valor por defecto (no es un error).
    - Si el fichero no existe pero SÍ existe ".bak": probablemente el
      proceso se interrumpió justo entre las dos operaciones de
      renombrado atómico; se recupera desde la copia de seguridad.
    - Si el fichero existe pero está corrupto (JSON inválido, p.ej. por
      una escritura no atómica anterior o un disco lleno a mitad de
      escritura): se intenta recuperar desde ".bak" con un aviso.
    - Si tampoco la copia de seguridad es legible: se lanza un error claro
      y controlado (nunca un traceback crudo), indicando qué ficheros
      revisar manualmente, en vez de dejar la app en un estado en el que
      cualquier comando vuelve a fallar igual sin indicar cómo salir.
    """
    bak_path = path + ".bak"

    if not os.path.isfile(path):
        if os.path.isfile(bak_path):
            print(
                f"AVISO: '{path}' no existe pero se encontró una copia de seguridad "
                f"'{bak_path}' (probable interrupción durante un guardado anterior). "
                f"Se restaura automáticamente desde la copia de seguridad.",
                file=sys.stderr,
            )
            with open(bak_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            guardar_json_atomico(data, path)
            return data
        return valor_por_defecto_factory()

    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError:
        if os.path.isfile(bak_path):
            try:
                with open(bak_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except json.JSONDecodeError:
                pass
            else:
                print(
                    f"AVISO: '{path}' está dañado (probable interrupción a mitad de "
                    f"escritura). Se ha restaurado la última copia de seguridad válida "
                    f"'{bak_path}'. Es posible que se haya perdido el último movimiento "
                    f"registrado justo antes de la interrupción; revisa el estado con "
                    f"'python app.py finanzas estado' o el fichero correspondiente.",
                    file=sys.stderr,
                )
                guardar_json_atomico(data, path)
                return data

        raise RuntimeError(
            f"ERROR IRRECUPERABLE: '{path}' está dañado y no se pudo leer, y no hay "
            f"ninguna copia de seguridad utilizable en '{bak_path}'. La aplicación no "
            f"puede continuar de forma segura con este fichero. Repara el JSON a mano, "
            f"restaura una copia externa, o elimina el fichero manualmente (esto último "
            f"pierde el historial no respaldado) antes de volver a ejecutar comandos."
        )
