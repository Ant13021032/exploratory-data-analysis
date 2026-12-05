# Peña "Baby Boom" — La Primitiva (6/49 + Reintegro 0-9)

Aplicación de línea de comandos para gestionar los boletos y el fondo de la
peña. Implementa el documento de diseño del subagente de Análisis: sistema
reducido con cobertura combinatoria (cota de Schönheim + algoritmo voraz),
filtros estadísticos de varianza, tres métodos de generación (Análisis,
Aleatorio, Cíclico), política financiera con reserva de seguridad, y el
informe de resultados con números acertados marcados con círculo Unicode.

No usa librerías externas: solo la biblioteca estándar de Python 3.

## Aviso obligatorio

**Cualquiera de las 13.983.816 combinaciones de La Primitiva tiene la misma
probabilidad de premio mayor. Ningún método de generación de esta app —
incluido el Método Análisis— predice resultados ni altera esa probabilidad.**
El Método Análisis optimiza la cobertura combinatoria de aciertos de 3-4
números dado un presupuesto, y la gestión del fondo, no la probabilidad de
ganar. Este aviso se muestra en la pantalla de configuración, antes de cada
generación de boletos y al principio de cada informe de resultados.

## Método DISPERSION (añadido en este repositorio)

Además de ANALISIS, ALEATORIO y CICLICO, hay un cuarto método, `DISPERSION`.
Ningún método cambia el valor esperado: cada apuesta tiene la misma
probabilidad de sacar tres o más aciertos. Lo que sí cambia de un conjunto de
apuestas a otro es la probabilidad de que **al menos una** salga premiada en
un sorteo. Si las apuestas comparten muchos números, aciertan o fallan a la
vez. DISPERSION busca que cada par de apuestas comparta uno o dos números
como mucho y reparte los 49 números por igual.

Simulación con 400.000 sorteos y 28 apuestas (media de 3 juegos de boletos):

| Método | P(al menos una apuesta con 3+ aciertos) |
|---|---|
| ANALISIS por defecto (pool 25, garantía 4) | 32,0 % |
| ALEATORIO | 41,3 % |
| ANALISIS con pool 49 y garantía 3 | 42,6 % |
| **DISPERSION** | **45,7 %** |
| Techo teórico (número medio de premios) | 52 % |

Con 10 apuestas: 18,3 % frente a 17,2 % al azar. Con 80: 86,7 % frente a 77,9 %.

```bash
python app.py configurar --metodo-generacion DISPERSION
python app.py generar-boletos --semilla 20261205               # simulación
python app.py generar-boletos --semilla 20261205 --confirmar   # mismos boletos
```

`--semilla` hace que la simulación y la confirmación den exactamente los
mismos boletos, sea cual sea el método.

**Corrección en el reparto de apuestas entre boletos**: antes, si el
presupuesto no llegaba para llenar la cuota de `APUESTAS_POR_BOLETO`, los
boletos se llenaban en orden y los últimos se quedaban vacíos (con 28 apuestas
y cuota 8, los reintegros 4 a 9 no se jugaban). Ahora se reparten por turnos:
todos los boletos llevan al menos una apuesta y la diferencia entre ellos es
como mucho de una.

## Cómo funciona (importante)

Cada comando es una ejecución independiente: lee los ficheros JSON de
estado, hace su trabajo y los actualiza. No hay ningún proceso interactivo
en segundo plano.

Ficheros de estado (se crean automáticamente en el directorio de trabajo):

- `config_peña.json` — configuración de la peña.
- `finanzas_peña.json` — libro de operaciones (ledger) del fondo.
- `estado_ciclico.json` — cursor persistente del Método Cíclico.
- `boletos_generados.json` — último sorteo de boletos generado.
- `informe_whatsapp.txt` — último informe de resultados generado.

**Antes de `generar-boletos`, el fondo disponible es el saldo actual del
libro de operaciones** (`finanzas_peña.json`), que ya acumula
`FONDO_ACUMULADO_PREVIO` + todas las aportaciones registradas. Registra las
aportaciones del mes con `finanzas aportar` antes de generar boletos.

## Comandos

### `configurar`

Crea o actualiza la configuración. La primera vez son obligatorios
`--precio-apuesta`, `--tabla-premios` y `--aportaciones` (ninguno tiene
valor por defecto: la app nunca asume un precio, una tabla de premios ni un
reparto de cuota por jugador que nadie haya introducido explícitamente).

```bash
python app.py configurar \
  --precio-apuesta 1.0 \
  --tabla-premios '{"6":400000,"5R":30000,"5":500,"4":25,"3":8,"R":1}' \
  --num-boletos 10 \
  --num-jugadores 7 \
  --aportaciones "4,4,4,4,4,4,4" \
  --metodo-generacion ANALISIS \
  --n-pool 25 --garantia 4 --modo-pool aleatorio
```

Ejecuciones posteriores solo actualizan los campos indicados. Usa
`--mostrar` para ver la configuración guardada.

### `generar-boletos`

Genera los boletos del sorteo con el método configurado (o el indicado en
`--metodo`). Por defecto se ejecuta en **modo simulación** (no gasta nada ni
guarda boletos); añade `--confirmar` para confirmar la generación, guardar
`boletos_generados.json` y registrar el gasto correspondiente en el fondo.

```bash
python app.py generar-boletos --fecha-sorteo 2026-08-28          # simulación
python app.py generar-boletos --fecha-sorteo 2026-08-28 --confirmar
python app.py generar-boletos --metodo CICLICO --confirmar
```

Si el fondo es insuficiente para el gasto mínimo (`NUM_BOLETOS x
PRECIO_APUESTA`), no se generan boletos: según `MODO_INSUFICIENCIA` se
aplaza al mes siguiente o se pide una aportación extra.

### `introducir-resultado`

Introduce los 6 números y el reintegro realmente sorteados, compara cada
apuesta jugada y genera el informe para WhatsApp (también se guarda en
`informe_whatsapp.txt`). Los números acertados de cada apuesta se muestran
con su círculo Unicode (①②③...㊿), el reintegro también si coincidió; los
no acertados se muestran en texto normal.

```bash
python app.py introducir-resultado --numeros "3,12,18,25,33,49" --reintegro 7
```

### `finanzas`

```bash
python app.py finanzas aportar --jugador Ana --importe 4.0
python app.py finanzas gasto --importe 2.0 --nota "compra manual"
python app.py finanzas premio --boleto-id 3 --categoria 3 --importe 8.0
python app.py finanzas premio --boleto-id 1 --categoria 5R --importe 12000 \
  --confirmar-grande --pct-reparto 0.7 --pct-reinversion 0.3
python app.py finanzas conciliar
python app.py finanzas estado
```

Premios por debajo de `PREMIO_PEQUENO_UMBRAL` se reinvierten
automáticamente al 100%. Premios iguales o superiores requieren
`--confirmar-grande` junto con `--pct-reparto`/`--pct-reinversion` (deben
sumar 1.0); sin `--confirmar-grande` el comando solo informa de que hace
falta una decisión explícita y no registra nada.

## Módulos

- `config.py` — parámetros de configuración (sección 6 del diseño) y su persistencia.
- `analisis.py` — combinatoria, cota de Schönheim, algoritmo voraz de cobertura, filtros estadísticos (funciones puras).
- `generacion.py` — los tres métodos de generación y la asignación de reintegros por boleto.
- `finanzas.py` — libro de operaciones y fórmulas de la política financiera.
- `resultados.py` — comparación de apuestas y generación del informe WhatsApp con círculos Unicode.
- `almacenamiento.py` — escritura atómica (fichero temporal + `os.replace`) y copia de seguridad automática (`.bak`) de todos los ficheros de estado JSON, con recuperación automática si un proceso se interrumpe a mitad de una escritura. Sin esto, una interrupción podía corromper `config_peña.json`, `finanzas_peña.json` o `estado_ciclico.json` y dejar la app inutilizable.
- `app.py` — CLI (argparse) que orquesta todo lo anterior.

## Notas de robustez

- **Simulación del método cíclico**: previsualizar boletos (`generar-boletos`
  sin `--confirmar`) con método `CICLICO` nunca mueve el cursor persistente
  en disco. El cursor solo avanza y se guarda cuando se confirma con
  `--confirmar`, y los boletos confirmados son exactamente los de la última
  simulación (mientras nadie más confirme entretanto).
- **Interrupciones**: si el proceso se interrumpe a mitad de un guardado,
  el siguiente comando recupera automáticamente el fichero desde su copia
  de seguridad (`*.bak`) y avisa por pantalla; solo si tampoco la copia de
  seguridad es legible se detiene con un error explícito indicando qué
  revisar manualmente.
