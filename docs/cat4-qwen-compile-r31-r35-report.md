# Cat 4 (crossmodule-api-multifile) — fallos de compilación de Qwen3 A3B en r31–r35

Investigación de solo lectura. No se modificó el repositorio, no se ejecutó Maven, tests, Sonar ni modelos.
Repositorio: `c:\Users\Usuario\Documents\Tesis\java_agent`, HEAD `ef0d458`.
Rutas base de las corridas: `workspace\experiments\crossmodule-api-qwen3a3b-rN\`.

## Respuesta corta

- Las cuatro corridas rechazadas por compilación (r31, r33, r34, r35) fallan con el mismo error, en la misma línea: `CheckoutController.java:28`, un llamador que no se actualizó tras cambiar la firma de `PricingService.quote`.
- El modelo eliminó el parámetro `sku` en `PricingService` (correcto según el plan) y dejó sin cambiar la llamada `pricingService.quote(sku, quantity, unitPrice, 0.0, true)` en `CheckoutController.checkoutExempt`. r32 sí la cambió y se aprobó.
- El sistema aplicó y escribió fielmente lo que devolvió el modelo. No hay corrupción de formato ni javadoc, CRLF o justificación colada en el Java.
- Las cuatro corridas no son independientes: r31, r33 y r35 tienen la misma salida cruda (mismo SHA-256), y r34 solo difiere en una frase de la justificación. En la práctica es una salida del modelo repetida.
- Conclusión: es un fallo del modelo (no adaptó un llamador que el prompt le marcaba como editable). Hay un factor de sistema probable pero no probado: la frase que se añadió en 947ad36. Ver la sección final.

## 1. Error de compilación exacto

| Corrida | Estado | Error (`stdout.json` → `verification.compile_output`) |
|---|---|---|
| r31 | rejected | `CheckoutController.java:[28,30] no suitable method found for quote(java.lang.String,int,double,double,boolean)`; candidatos `quote(int,double,double,boolean)` y `quote(PricingRequest,double,double,boolean)`: "actual and formal argument lists differ in length" |
| r33 | rejected | Idéntico a r31 |
| r34 | rejected | Idéntico a r31 |
| r35 | rejected | Idéntico a r31 |
| r32 | approved | `compile_success: true`, `compile_output: ""` |

Un solo grupo de causa. Los cuatro casos tienen el mismo texto de error. El fallo se repite también en r6 y r10 (corridas anteriores, gate 3), con el mismo mensaje en la línea 28.

Fuente: `workspace\experiments\crossmodule-api-qwen3a3b-r3{1,3,4,5}-stdout.json`, campo `verification.compile_output`; también `verification.reasons` = "La compilación falló; no se ejecutan tests ni SonarQube."

## 2. Fichero, línea y tipo de error

- Fichero que falla: `src\main\java\com\example\checkout\CheckoutController.java`, línea 28 (método `checkoutExempt`).
  - Línea en la copia aplicada de r31 (que es el original, sin cambios): `return pricingService.quote(sku, quantity, unitPrice, 0.0, true);`
  - Línea 28 de r32: `return pricingService.quote(quantity, unitPrice, 0.0, true);`
- Tipo de error: incompatibilidad de aridad (5 argumentos frente a 4 parámetros). Verificado por el texto de javac, "actual and formal argument lists differ in length".
- No es de sintaxis, ni de imports, ni de tipos de los argumentos.
- `PricingRequest.java` no es la causa. En r31, r33, r34 y r35 no aparece en `changed_files` (el contenido es igual al original), y la línea 24 (`quote(request, unitPrice, 0.10, false)`) compila, porque el sobrecargado con `PricingRequest` conserva 4 parámetros.
- El error de compilación lo sitúa javac en la columna 30 de la línea 28, que cae sobre la expresión `pricingService.quote`. La interpretación exacta de la columna no está verificada.

## 3. Diferencia entre aprobadas (r32) y no compiladas (r31, r33–r35)

Las dos versiones de `PricingService.java` son idénticas. Las dos cambian la misma firma y la misma llamada interna:

- Línea 23: `quote(String sku, int quantity, ...)` → `quote(int quantity, ...)`. Es el cambio del plan "Remove Unused Parameter".
- Línea 48: `return quote(request.getSku(), request.getQuantity(), ...)` → `return quote(request.getQuantity(), ...)`.

La única diferencia es `CheckoutController.java`, línea 28:

| Corrida | Línea 28 aplicada | ¿Está en `changed_files`? | Resultado |
|---|---|---|---|
| r32 | `quote(quantity, unitPrice, 0.0, true)` | Sí | approved |
| r31, r33, r34, r35 | `quote(sku, quantity, unitPrice, 0.0, true)` (original) | No | rejected, compile |

Verificación: `git diff --no-index` de `.java_agent_backups\...PricingService.java` frente a `src\...PricingService.java` en r32 (2 líneas cambiadas, 23 y 48). En r31/33/34/35, `rejected\...PricingService.java` frente al backup difiere en 2 líneas, las mismas.

## 4. ¿Error de código del modelo o de formato del sistema?

Respuesta cruda `editor_raw\call-1.txt`:

- Es JSON válido: `justification` con dos campos no vacíos, y `files` con los ficheros pedidos. No hay fences Markdown en r31, r33, r34 ni r35 (en r31 la respuesta empieza con `{`).
- La justificación está en el JSON, no dentro del Java. El campo `files` no contiene ningún bloque `/* REFACTORING JUSTIFICATION`.
- El modelo devolvió `CheckoutController.java` con `quote(sku, ...)` sin cambiar. Es decir, el contenido que pidió el prompt para ese fichero lo devolvió, pero la llamada no se adaptó.
- Comprobación byte a byte (tras normalizar CRLF): `rejected\PricingService.java` es igual al contenido JSON del modelo en r31 y r33. El disco de r32 es igual al JSON en los tres ficheros. No hay alteración del sistema.
- El sistema solo descartó `CheckoutController.java` en r31/33/34/35 porque su contenido era igual al original (`pipeline.py`, bloque multiarchivo, líneas 531–536: `changed_files = {... if content != edit_sources[relative]}`). Esto es coherente con el diseño, pero significa que la llamada sin adaptar sigue en el disco y el compilador es quien la detecta.
- Dato a tener en cuenta: r31, r33 y r35 tienen SHA-256 de `call-1.txt` idéntico (`0CDD9BADC2B2AEEB...`). r34 difiere solo en la frase `structural_changes` ("Eliminación de un parámetro no utilizado..." frente a "Eliminación del parámetro..."). Con `temperature=0` (metrics.json) esto explica que las cuatro corridas repitan la misma salida.

Prompt recibido (r31, `editor_raw\call-1.request.json`, mensaje de usuario): el contrato declara `editable_caller_files: ["src/main/java/com/example/checkout/CheckoutController.java"]`, y el texto dice que los llamadores editables "puedes modificarlos, pero solo para adaptar sus llamadas a las firmas cambiadas" y que hay que "aplicar los planes como un cambio coherente". El modelo tenía la instrucción y no la cumplió en 4 de 5 corridas posteriores al cambio.

## 5. Comparación con Haiku y GLM (cat 4, r26–r30) y con otros fallos de compilación

- Haiku (`crossmodule-api-haiku55-r26..r30`): 5/5 approved, `compile_success: true`. `changed_files` incluye `CheckoutController.java` en las cinco.
- GLM (`crossmodule-api-glm45air-r26..r30`): 5/5 approved, `compile_success: true`. `changed_files` incluye `CheckoutController.java` en las cinco.
- Búsqueda de "no suitable method" o "COMPILATION ERROR" en todas las salidas de `workspace\experiments`: solo aparecen Qwen cat 4 (r6, r10, r31, r33, r34, r35) y una corrida GLM de otra tarea, `inheritance-shapes-glm45-r1`.
- Ese fallo de GLM es distinto: `Circle.java:[25,1] class, interface, or enum expected`. El fichero rechazado tiene `![](url)` en la línea 25. Esa cadena está ya en `editor_raw\call-1.txt` (aparece una vez, después del cierre `}` de la clase `Circle`). Es decir, la salida del modelo contiene texto Markdown que no es Java. El sistema lo escribió tal cual. Es un fallo del modelo, de otro tipo.

Qwen cat 4 antes de 947ad36 (r26–r30): el caller sí se adaptó (`quote(quantity, unitPrice, 0.0, true)`) pero el modelo omitió `PricingRequest.java`, y el sistema rechazó la respuesta antes de compilar (`EditorOutputInvalidError`, `faltantes=['src/main/java/com/example/pricing/PricingRequest.java']`).

Resumen comparativo de la misma tarea:

| Corrida | Prompt (gate) | ¿Caller editable en contrato? | Caller adaptado en la respuesta | Resultado |
|---|---|---|---|---|
| r6, r10 | gate 3 | No (sin clave `editable_caller_files` en `request.json`) | No (caller no se devuelve) | compile |
| r26–r30 | gate 4, antes de 947ad36 | Sí | Sí (5/5) | editor_output_invalid (falta PricingRequest) |
| r31–r35 | gate 4, después de 947ad36 | Sí | No en 4/5; sí en r32 | 4 compile, 1 approved |
| haiku r26–r30 | — | — | Sí (5/5) | approved |
| glm r26–r30 | — | — | Sí (5/5) | approved |

## 6. Versión de Java, entorno y dependencias

- `metrics.json` de r31–r35, haiku r30 y glm r30: `jdk_version: 22.0.2`, `maven_version: Apache Maven 3.10.0`, `Java version: 22.0.2, runtime: C:\Program Files\Java\jdk-22`, `gate_version: 4`, `temperature: 0`, `truncated: false`. Iguales en todas las corridas comparadas.
- `pom.xml` (de r31): `maven.compiler.release` = 8 (L14), `maven-compiler-plugin` 3.12.1 (L18), `<release>${maven.compiler.release}</release>` (L45). Con JDK 22 y `--release 8`.
- El error de javac ("no suitable method found ... argument lists differ in length") es un mensaje genérico. No depende de la versión del JDK.
- `dependency_graph.tool_version` = `jdeps 22.0.2` (`stdout.json`, `plan.dependency_graph`). El grafo sí registraba `CheckoutController.java → PricingService.java` y `→ PricingRequest.java`. El plan conocía la dependencia.
- No se guardó la salida completa de Maven (solo las líneas de error en `compile_output`), así que los avisos (warnings) no se pueden revisar.

## Lo no verificado

- No se ejecutó Maven ni se reprodujo la compilación. Todo lo de compilación se basa en `compile_output` guardado.
- No se verificó la causa de la diferencia entre 947ad36 y el resto. La coincidencia temporal (5 corridas antes con caller adaptado, 1 de 5 después) tiene n pequeño, y el prompt cambió en más de una frase. La hipótesis de que la frase "un fichero sin cambios se devuelve igual que el original" induce a copiar el llamador no está probada.
- No se leyó `core/analysis/planner.py` para saber cómo se elige `editable_caller_files`. La ausencia de esa clave en r6 y r10 sale de `request.json`, no del código.
- No se revisó si Haiku o GLM adaptaron el llamador de la misma forma. Solo se confirmó que `CheckoutController.java` figura en `changed_files`, no el contenido del diff.
- No se comprobó si `CheckoutControllerTest.java` llama a `checkoutExempt` (no afecta a la conclusión, la compilación principal ya falla).
- La línea del javadoc en `PricingService.java` (`{@link #quote(String, int, double, double, boolean)}`) quedó obsoleta tras el cambio. Por lo que sé de javac, un enlace javadoc roto no detiene la compilación, pero no lo he probado.
- No se verificó si `CRLF`/`LF` difiere entre el repo y los ficheros experimentales. Git avisa "LF will be replaced by CRLF", pero no lo he relacionado con ningún fallo.

## ¿Es un fallo del modelo o del sistema?

El fallo principal es del modelo. El modelo cambió la firma de `quote` y no actualizó la única llamada que la usa (`checkoutExempt`), aunque el prompt le indicaba que `CheckoutController.java` era editable y que debía adaptar sus llamadas. El sistema aplicó su salida correctamente y el compilador detectó el error. No hay un fallo de formato ni de parseo en este caso.

El tamaño del modelo no explica el fallo: el mismo modelo adaptó el llamador en 5 de 5 corridas antes del cambio de prompt (aunque en esas corridas omitió otro fichero) y en r32. Es un fallo de fiabilidad (una edición de coherencia que no siempre hace), no una prueba de que el modelo no pueda hacerla. Con estos datos no se puede concluir nada sobre el tamaño.

Certeza: alta de que el código generado es incorrecto y lo produjo el modelo. Media-baja de que la frase añadida en 947ad36 empeore la adaptación del llamador. Eso necesita un experimento controlado.

## Recomendaciones (no implementadas)

1. Experimento para probar la hipótesis del prompt: volver a ejecutar r31 con solo la frase de 947ad36 reformulada (conservando la obligación de devolver todos los ficheros) entre 3 y 5 veces, y medir cuántas veces se adapta `CheckoutController`. Si sube la tasa, el prompt es el factor.
2. Comprobación determinista antes de compilar: si una firma de `preservation_exclusions` cambia, y el grafo `dependency_graph.file_edges` tiene llamadores fuera de `changed_files`, rechazar con un mensaje concreto. Ventaja: no gasta tokens. Desventaja: el grafo es por clase y puede no cubrir todos los usos.
3. Alternativa: un reintento con el texto del error de compilación. Ventaja: el modelo puede corregirlo. Desventaja: más tokens y más llamadas, y cambia el protocolo de la corrida.
4. Documentar r31–r35 como un solo caso de fallo del modelo (salida repetida), no como cuatro fallos independientes.
5. Guardar la salida completa de Maven (incluidos avisos y versión) en cada carpeta de corrida, para poder revisar avisos en futuras investigaciones.
