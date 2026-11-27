# Recalibración del gate de calidad para Cat. 4

Repositorio `c:\Users\Usuario\Documents\Tesis\java_agent`, último commit `3a08401`. Los cambios quedan sin confirmar (sin commit, reset, checkout, stash ni push). No se ejecutó ningún modelo, Maven, SonarQube ni cat 4. No se tocó `workspace/experiments` ni `workspace/results*.jsonl`. No existía `.agents/tasks/cat4-gate-recalibrado-review/review.json`, así que este es el primer paso de implementación.

## 1. Problema y evidencia

En Cat. 4 el cambio de firma de `PricingService#quote` (quitar `sku`, adaptar la sobrecarga y `CheckoutController`) compila, pasa los tests, no toca tests y RefactoringMiner detecta `Remove Parameter`. `core/verify/quality_gate.py::_classify` lo rechazaba con `category_2_review` por una sola regla: la cobertura bajó 94.7 a 92.1 (delta -2.6).

Causa: `PricingRequest#getSku()` queda sin llamadas y sin cobertura. No puede borrarse (`preservation_constraints`) y los tests están congelados por SHA-256. En el `jacoco.xml` de `glm45air-r16`, el proyecto tiene 28 líneas y 10 ramas, con `getSku` como línea sin cubrir. La fórmula de Sonar da (26+9)/38 = 92.1 %, y antes (27+9)/38 = 94.7 %. Haiku y GLM producen el mismo diff y el mismo rechazo (10/10 corridas), por lo que el defecto es del gate. Además, un cambio de firma puro no mejora CC, cognitiva ni deuda: sin la caída de cobertura habría acabado en `category_4_no_improvement`. El gate no tenía vía de aprobación para Cat. 4.

## 2. Criterio nuevo

Se aplica solo si `structural_categories` del contrato contiene `"Cat. 4: Reescritura de API Cross-Module"` (`STRUCTURAL_CATEGORIES[3]`, el mismo valor que se escribe en `plan.json`). Solo puede convertir en aprobación un resultado que `_classify` ya rechazó; si `_classify` aprueba, no se toca.

Se aprueba (`evaluation_category = "category_4_api_approved"`) cuando se cumple todo:

1. Compila y los tests pasan (ya garantizado por el flujo previo de `_run`).
2. Tests intactos: Puerta 1 sin cambios (se comprueba antes, en `agent/pipeline.py`, y en `_run` si se pasan hashes; `tests_modified` devuelve su propio rechazo antes de llegar aquí).
3. RefactoringMiner terminó (`completed`) y detectó `Remove Parameter`, `Change Method Signature` o `Rename Method`.
4. Sin regresión en CC, complejidad cognitiva, code smells, duplicación ni rating (delta > 0 en alguna, o rating peor, rechaza).
5. La caída de cobertura, si la hay, es como máximo la que explica el código protegido que dejó de usarse, más 0.1 por el redondeo de Sonar.

Si falla alguna condición se conserva la categoría que daba `_classify` y se añaden razones con prefijo `Cat. 4:` (por ejemplo `Cat. 4: La cobertura bajó 5.0 puntos y el código protegido que dejó de usarse solo explica 2.6.`).

### Cómo se detecta que la caída viene solo de código protegido

`VerificationPipeline._protected_coverage_loss`. Para cada método de `preservation_constraints` (patrón `clase#método(`):

- Se cuentan las llamadas `.método(` en el antes y el después de los archivos cambiados (`source_changes`). Solo cuenta si las llamadas disminuyeron.
- En el `jacoco.xml` posterior se suman las líneas sin cubrir de ese método (contador `LINE` con `covered=0`).
- Pérdida atribuible = líneas sin cubrir / (líneas + ramas del proyecto) x 100. Es la fórmula de cobertura de Sonar, y reproduce exacto el caso real: 1/38 = 2.63 frente a 2.6 observado.
- Si la caída observada supera esa pérdida + 0.1, se rechaza.

Esta variante no necesita el JaCoCo de la baseline, que el pipeline no conserva.

## 3. Ficheros y funciones cambiados

- `core/verify/quality_gate.py`
  - `GATE_VERSION` pasa a `"4"`; constantes `CAT4_LABEL`, `CAT4_API_OPERATIONS`, `COVERAGE_ROUNDING_TOLERANCE`.
  - `VerificationPipeline.run` y `_run`: nuevos parámetros opcionales `structural_categories` y `preservation_constraints`.
  - Nuevos: `_apply_api_rewrite_criterion`, `_api_rewrite_failures`, `_protected_coverage_loss`.
  - `_classify` no cambia, por eso las demás categorías se comportan igual.
- `agent/pipeline.py` (`run_many`): pasa esos dos argumentos a `verifier.run` solo cuando el contrato incluye Cat. 4. Con otras categorías la llamada es idéntica a la de antes, de modo que los verificadores falsos de los tests no cambian. Se importa `STRUCTURAL_CATEGORIES`.
- Tests:
  - `tests/core/test_phase4_scope_and_coverage.py`: casos Cat. 4 de aprobación y rechazo, y `test_other_categories_keep_rejecting_any_coverage_drop` (3 categorías distintas de Cat. 4).
  - `tests/core/test_quality_gate.py`: pruebas unitarias de `_api_rewrite_failures`.
  - `tests/test_phase3_gates.py` y `tests/test_pipeline.py`: la aserción de `gate_version` pasa de `"3"` a `"4"` (3 líneas).
  - Las pruebas existentes que fijan `category_2_review` ante cualquier caída siguen intactas y pasan, porque no declaran Cat. 4.

## 4. Decisión sobre `gate_version`

Se sube a `"4"`. Motivo: una corrida Cat. 4 con la misma métrica y el mismo diff se clasifica distinto en v3 y v4 (rechazo frente a `category_4_api_approved`). Con la misma versión, `metrics.json` y `results*.jsonl` mezclarían resultados con criterios distintos y no se podrían separar al analizar. Coste: cambian las tres aserciones de versión de los tests. Las corridas anteriores r16 a r25 conservan `gate_version=3` como evidencia del criterio viejo. Para otras categorías la clasificación no cambia, solo la etiqueta de versión.

## 5. Alternativas descartadas

- **Tolerancia fija de cobertura en Cat. 4** (por ejemplo, aceptar hasta -3): más simple, pero aceptaría caídas por otras causas, que debían seguir rechazándose.
- **Comparar el JaCoCo de la baseline con el posterior** (métodos que pasan de cubiertos a no cubiertos): es lo más exacto, pero el pipeline no guarda el JaCoCo de la baseline y habría que ejecutar o conservar otra corrida de Maven.
- **Excluir los métodos protegidos de la cobertura** (calcularla sin ellos): no coincide con el número de Sonar, que es el que se registra, y exigiría reescribir el delta.
- **Aprobar Cat. 4 solo por la operación de Miner** y quitar la regla de cobertura: dejaría pasar caídas de otro origen.
- **Pasar el contrato completo al verificador**: más acoplamiento. Se pasan solo las dos listas necesarias.

## 6. Tests y comandos

Python del PATH (`C:\Python313`, 3.13.1), desde `java_agent`, un fichero por ejecución con `python -m pytest <fichero> -p no:cacheprovider -q`:

| Fichero | Pasados | Fallidos |
|---|---|---|
| tests/core/test_planner_and_editor.py | 19 | 0 |
| tests/core/test_quality_gate.py | 26 | 0 |
| tests/core/test_phase4_scope_and_coverage.py | 30 | 0 |
| tests/test_pipeline.py | 47 | 0 |
| **Total** | **122** | **0** |

También `tests/test_phase3_gates.py` y `tests/test_contract_wiring.py` (afectados por la versión): 21 pasados, 0 fallidos.

Casos pedidos: (a) aprobado, (b) rechazado por caída de otro origen (más dos variantes: método protegido con las mismas llamadas, y método sin cobertura que no está protegido), (c) `tests_modified`, (d) Miner sin la operación, (e) otras categorías siguen en `category_2_review`.

Hubo un incidente de edición: una reescritura con PowerShell dañó la codificación de `tests/test_phase3_gates.py` y `tests/test_pipeline.py`. Se restauraron desde `git show HEAD:` (lectura) y se reaplicó solo el cambio de versión. El diff actual de esos dos ficheros son solo las aserciones.

## 7. Veredicto sobre Haiku r21-r25 y GLM r16-r20

Verificado leyendo `metrics.json`, `plan.json`, `rejected\`, `.java_agent_backups\` y `jacoco.xml` de cada corrida, y aplicando las funciones nuevas a esos datos (sin ejecutar nada nuevo, solo lectura):

**Las 10 corridas habrían sido aprobadas** con `category_4_api_approved`.

- Todas: `status=rejected`, `failure_stage=gate`, `category_2_review`, `tests_modified=false`, compilan, tests OK, `gate_version=3`, `agent_dirty=false`.
- Miner: `completed` con `Remove Parameter`.
- Deltas: CC, cognitiva, smells, deuda y duplicación en 0; cobertura -2.6.
- Pérdida atribuible calculada: 2.63 en las 10 (`getSku` baja de 1 llamada a 0 en `PricingService.java`; `getSku` sin cubrir en JaCoCo).
- Haiku r21, r22, r23, r25: 2 ficheros (`PricingService`, `CheckoutController`), idénticos entre sí. Haiku r24 además añade un comentario de cabecera en `PricingRequest.java` sin tocar `getSku`. GLM r16-r20: 3 ficheros, idénticos entre sí; `PricingRequest.java` solo difiere en fin de línea (CRLF).

No verificado: el rating de mantenibilidad. `metrics.json` no guarda el rating antes/después, así que no pude comprobar esa condición. Es decir, la condición 4 se evaluó con CC, cognitiva, smells y duplicación.

## 8. Decisiones pendientes del usuario antes de repetir las corridas

1. **Validez de r16-r25 con el criterio nuevo.** Esas corridas están registradas con v3 y rechazadas. Hay que decidir si se repiten con v4 o se reclasifican fuera de línea. Este documento solo dice qué habría pasado. Si se repiten, las 10 deberían aprobar si el modelo repite el diff.
2. **Operaciones aceptadas.** La lista es exactamente Remove Parameter / Change Method Signature / Rename Method. Introduce Parameter Object (Add Parameter) o Change Parameter Type no aprueban. "Change Method Signature" no es un tipo que emita RefactoringMiner. Confirmar si se amplía (por ejemplo, `Add Parameter`, `Change Parameter Type`, `Reorder Parameter`).
3. **Operación esperada vs. cualquiera de la lista.** Se acepta cualquiera de las tres, no se compara con la técnica del plan. Un cambio de otro tipo de firma aprobaría igual. Comparar con el plan exige más código.
4. **Tolerancia de 0.1 y deuda técnica.** Una caída de hasta 0.1 sin explicar queda oculta por la tolerancia. La deuda (sqale) no figura en las regresiones pedidas y no se comprueba; si debe, es una línea.
5. **Cambio de la etiqueta de versión.** Si se prefiere no tocar `gate_version`, hay que revertir tres aserciones y se pierde la separación de resultados.
6. **Árbol sucio.** Los cambios no están confirmados; el plan experimental exige `agent_dirty=false`, así que antes de relanzar hay que confirmarlos.

## 9. No verificado

- No hay test de integración del tramo `run_many` -> `verifier.run` con un contrato Cat. 4 real (los verificadores falsos de `test_pipeline.py` no aceptan los argumentos nuevos). Esa conexión se revisó leyendo el código; la lógica de gate se probó con `VerificationPipeline.run` directo.
- Solo se probó el `jacoco.xml` de un proyecto pequeño; con varias sobrecargas del mismo nombre se suman todas las líneas sin cubrir de ese nombre en la clase.
- Con ramas (`BRANCH`) en el método protegido sin cubrir, la pérdida atribuible solo cuenta líneas y puede subestimar la caída real, lo que lleva a rechazar de más, no de menos.
- No se corrió Sonar ni Maven real; las cifras de cobertura de r16-r25 vienen de sus `metrics.json`.
- No se repitió cat 4.

## 10. Decisión sobre las operaciones aceptadas (pregunta 2 de la sección 8)

El usuario dejó la decisión al criterio del agente, con la condición de documentarla.

**Hecho comprobado.** `core/verify/refactoring_miner.py::_operations` copia el campo `type` del JSON de RefactoringMiner sin transformarlo, y ningún test ni código del repo usa otros nombres. Los nombres exactos salen de la nomenclatura de RefactoringMiner. "Change Method Signature" no es un tipo que emita la herramienta: un cambio de firma aparece como Add Parameter, Remove Parameter, Change Parameter Type, Reorder Parameter o Change Return Type, y el renombrado como Rename Method.

**Lista final** (`CAT4_API_OPERATIONS` en `core/verify/quality_gate.py`):

| Operación | Decisión | Razón |
|---|---|---|
| Remove Parameter | Incluida | Cambia la firma que ven los llamadores. Es el caso real de r16-r25. |
| Add Parameter | Incluida | Cambia la firma pública; los llamadores deben adaptarse. |
| Change Parameter Type | Incluida | Cambia la firma pública. |
| Reorder Parameter | Incluida | Cambia la firma pública (los llamadores deben reordenar argumentos). |
| Change Return Type | Incluida | Cambia el contrato que consumen los llamadores. |
| Rename Method | Incluida | Es la operación "Rename Method Cross-Package" del objetivo de Cat. 4. |
| Rename Parameter | Excluida | El nombre de un parámetro no altera la firma para los llamadores; no es un rediseño de API. |
| Change Method Signature | Eliminada | RefactoringMiner no emite ese tipo, así que la entrada nunca podía coincidir. |

Cambio mínimo: solo cambia la tupla constante. La lógica de `_apply_api_rewrite_criterion` y `_api_rewrite_failures` no cambia, y las demás condiciones (tests intactos, Miner `completed`, sin regresión en CC, cognitiva, smells, duplicación y rating, caída de cobertura limitada a la pérdida atribuible más 0.1) quedan igual.

**Alternativas descartadas.**
- Mantener solo Remove Parameter y Rename Method: deja fuera cambios de firma legítimos (tipo, orden, retorno, añadir parámetro) que el objetivo de Cat. 4 cubre.
- Aceptar también Rename Parameter: aprobaría un cambio que no toca la API vista por los llamadores.
- Aceptar Move Method, Move And Rename Method o Extract Method: cambian la estructura, pero no la firma de un método existente. No forman parte de las operaciones evaluadas.
- Dejar "Change Method Signature" en la lista por compatibilidad: entrada muerta que sugiere una detección que no existe.

**Limitación.** Como se acepta cualquier operación de la lista, Add Parameter puede aparecer también en refactorizaciones internas (por ejemplo Extract Method con parámetros nuevos, si Miner lo reporta así). El criterio sigue sin comparar con la técnica del plan (pregunta 3).

**Tests.** `tests/core/test_quality_gate.py`: una prueba por cada operación aceptada (6) y dos por operación no aceptada (Rename Parameter y Change Method Signature).

**Decisiones que siguen abiertas:** 1 (validez de r16-r25), 3 (comparar con la técnica del plan), 4 (tolerancia 0.1 y deuda técnica / rating), 5 (etiqueta de versión) y 6 (árbol sin confirmar). La 2 queda resuelta por esta sección. Las secciones 2 y 8 describen la lista anterior (Remove Parameter / Change Method Signature / Rename Method); la vigente es la de esta sección.

## 11. Prompt del Editor multiarchivo: devolver también los ficheros sin cambios

Motivo: Qwen3 30B-A3B (`qwen/qwen3-30b-a3b-instruct-2507`) omite `PricingRequest.java` en `files`. Es un `target_file` con `refactoring_plan` vacío, porque no cambia. Ocurre en 12 de 12 corridas (r1, r2, r4, r5, r7, r8, r9 y r16 a r20). El parser `parse_multi_file_editor_output` exige que las claves de `files` coincidan exactamente con las de `plans`, así que rechaza la salida completa con `editor_output_invalid` (`faltantes=['src/main/java/com/example/pricing/PricingRequest.java']`). Ver `cat4-gate-cat2-y-qwen-report.md`, secciones 3.2 y 5, punto 3.

Cambio (solo prompt, `core/refactor/editor.py`):

- `CONTRACT_INSTRUCTIONS`: se añade una frase justo después de "en 'files'." de la primera frase: «Devuelve en 'files' todos los target_files y editable_caller_files, también los que no cambian: un fichero sin cambios se devuelve igual que el original, con su contenido íntegro.» Solo se usa en el prompt multiarchivo con `contract`, así que `build_editor_prompt` (un solo fichero) no cambia. Se usan las tildes del resto del texto.

Qué no cambia:

- `parse_multi_file_editor_output`: sigue exigiendo que las claves de `files` sean exactamente las de `plans`. No hay relleno automático de ficheros omitidos.
- Contrato de rutas (`RefactoringContract`, `target_files`, `editable_caller_files`, `dependent_context_files`): sin cambios.
- Gate (`core/verify/quality_gate.py`): sin cambios.
- `build_editor_prompt` y `EDITOR_SYSTEM_PROMPT`: sin cambios.

Test: `tests/core/test_planner_and_editor.py::test_multi_file_prompt_requires_returning_unchanged_files_and_single_file_prompt_is_unchanged`. Comprueba que la frase está en el prompt multiarchivo con contrato y que no está en el prompt de un solo fichero. No se ajustó ningún test previo, porque ninguno fijaba el texto exacto de `CONTRACT_INSTRUCTIONS`.

Verificación: no se ha ejecutado ningún modelo, así que no se sabe si Qwen cumple la instrucción. Ese es el experimento que falta. La frase no cambia el gate: si Qwen pasa el parser, llegará al mismo rechazo de cobertura descrito en las secciones 2 y 3 de este documento.
