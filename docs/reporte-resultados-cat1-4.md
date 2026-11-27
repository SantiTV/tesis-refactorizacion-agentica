# Reporte de resultados: cat 1, 2, 3 y 4 con modelos de la tesis

Generado en solo lectura por `scripts\cat1_4_reporte_v3.py`. No se ejecutaron modelos, Maven, SonarQube ni tests. El repositorio `java_agent` no se modificó (ver sección 7).

Fuentes:
- Métricas: `java_agent\workspace\experiments\<carpeta>\metrics.json` (campo indicado en cada cifra).
- Tabla plana por corrida: `reporte-resultados-cat1-4.csv` (205 filas, 56 con `valida = si`).
- Hash: `scripts\hash_unificado.py`, función `hash_codigo`. Es la única función de hash de este reporte.
- Copias de la versión 2: `reporte-resultados-cat1-4.v2.md` y `reporte-resultados-cat1-4.v2.csv`. Se conservan sin cambios.

Abreviaturas: `Δcc` = delta de cyclomatic_complexity; `Δcog` = cognitive_complexity; `Δsmells` = code_smells_count; `Δsqale` = sqale_index_minutes; `Δcov` = test_coverage_pct (puntos); `Tok sal` = tokens_out; `Dur` = finished_at menos started_at (s); `Lat` = editor_latency_s.

---

## 1. Resumen ejecutivo

Corridas válidas: 56 de 205 carpetas leídas. Las 149 restantes están en la sección 6.

| Cat | Modelo | Válidas (lote oficial) | Aprobadas | Rechazadas | Errores | Soluciones únicas (aprobadas) |
|---|---|---|---|---|---|---|
| 1 inheritance-shapes | glm45air | 5 | 2 | 1 | 2 | 2 |
| 1 inheritance-shapes | haiku55 | 5 | 5 | 0 | 0 | 5 |
| 1 inheritance-shapes | qwen3a3b | 5 | 5 | 0 | 0 | 3 |
| 2 dijkstra-multifile | glm45air | 5 | 5 | 0 | 0 | 1 |
| 2 dijkstra-multifile | haiku55 | 5 | 5 | 0 | 0 | 1 |
| 2 dijkstra-multifile | qwen3a3b | 3 | 2 | 1 | 0 | 1 |
| 3 godclass-report | glm45air | 4 | 0 | 4 | 0 | 0 |
| 3 godclass-report | haiku55 | 5 | 1 | 4 | 0 | 1 |
| 3 godclass-report | qwen3a3b | 4 | 1 | 3 | 0 | 1 |
| 4 crossmodule-api | glm45air | 5 | 5 | 0 | 0 | 1 |
| 4 crossmodule-api | haiku55 | 5 | 5 | 0 | 0 | 1 |
| 4 crossmodule-api | qwen3a3b | 5 | 1 | 4 | 0 | 1 |
| **Total** |  | 56 | 37 | 17 | 2 | - |

Fuente: columnas `status`, `categoria` y `valida` del CSV, y la columna `hash_normalizado` (SHA-256 de `hash_codigo`, 12 caracteres en esta tabla).

Puntos clave:
- Cat 4, lote oficial: 11 aprobadas de 15 corridas. Hashes únicos entre esas aprobadas: 1.
- Hashes únicos globales entre las 37 aprobadas válidas: 14. Entre aprobadas y rechazadas válidas con código: 22.
- Hashes compartidos entre modelos dentro de una categoría: a7df78d586f9 en cat 4 glm45air, cat 4 haiku55, cat 4 qwen3a3b; c93d75811075 en cat 2 glm45air, cat 2 haiku55, cat 2 qwen3a3b.
- Rechazos del lote válido por `failure_stage`: compile: 5, gate: 12. Errores del lote válido por `failure_stage`: editor_output_invalid: 2.

---

## 2. Metodología y criterios de validez

Corridas incluidas: las carpetas de `workspace/experiments` cuyo nombre sigue el patrón `<tarea>-<modelo>[-<tanda>]-r<N>` de las cuatro tareas. Se leyó el `metrics.json` de cada una.

Criterios:
- Modelo: solo `haiku55`, `glm45air` y `qwen3a3b`. Las carpetas con `model` distinto (glm45 o qwen30coder) quedan fuera de la tesis.
- Cat 1, 2 y 3: válidas las de tanda `v3` (`*-v3-rN`). La tanda v3 solo repitió las 41 corridas de la tanda v2 que fallaron en SonarQube. Esa selección fue por diseño.
- Cat 4: válidas las carpetas `crossmodule-api-<modelo>-r26..r35` sin sufijo de tanda, con `gate_version = "4"` y `agent_dirty = false`.
- Cat 4, lote oficial: haiku55 r26-r30, glm45air r26-r30 y qwen3a3b r31-r35 (5 corridas por celda).
- Cat 4, qwen3a3b r26-r30: cumplen las banderas, pero se generaron con el prompt anterior al commit 947ad36. Su CSV tiene `valida = no` y `lote = evolucion`. Se describen solo en la sección 3.5.
- Banderas revisadas en cada corrida: `agent_dirty`, `fixture_dirty_at_start`, `rollback_performed`, `tests_modified`, `compile_success`, `tests_success`, `failure_stage`, `status`, `truncated`, `refactoring_miner_status`. El resultado está en la columna `anomalias` del CSV.

Código aplicado y comparación:
- Código aplicado: `hash_unificado.mapa_codigo`. Parte de `src` de la carpeta. Si la corrida no está aprobada y existe `rejected/src`, sus ficheros reemplazan a los de la misma ruta.
- Diff: `difflib.unified_diff` por fichero `.java` frente a `workspace/fixtures/<fixture>/src`. Se cuentan líneas añadidas y eliminadas. Una entrada `+0/-0` indica que el fichero cambió solo en el fin de línea o en el salto final, sin cambio de líneas. Esos ficheros no cuentan como tocados.
- Hash: `hash_codigo` de `scripts\hash_unificado.py`. Toma los `.java` de `src/main/` del código aplicado, quita comentarios y espacios fuera de literales, e incluye la ruta de cada fichero. El CSV guarda el SHA-256 completo y las tablas muestran 12 caracteres.
- Soluciones únicas: número de hashes distintos entre las corridas aprobadas de cada celda. Las rechazadas y los errores no cuentan como soluciones.
- Commit de resultados: se busca en `git log` el mensaje que contiene `resultados`, el modelo, la tanda y la repetición. Algunas corridas tienen más de un commit que coincide (ver anomalías).

### 2.1 Historia del algoritmo de hash

- Versión 1: cat 4 usaba `cat4_hash_soluciones.py` (lista fija de 3 ficheros, sin ruta en el hash). Cat 1-3 usaban `cat123_v3_soluciones.py` (solo `rejected/src` si existía, sin overlay). Ambos scripts están en `scripts\deprecated`. Sus valores (por ejemplo `165ede3d421f` para cat 4) no son comparables con los actuales.
- Versión 2: `hash_unificado.py` con la misma regla para cat 1-4. Se conservan los scripts v2 de recálculo.
- Versión 3 (este reporte): sin cambio de algoritmo. Todos los hashes salen de `hash_codigo`. El CSV guarda el valor completo.

---

## 3. Resultados por categoría (corridas válidas)

Cada tabla tiene una fila por corrida válida. Los deltas son `after - before` de `metrics_before` y `metrics_after`. Fuente: `metrics.json` (`status`, `failure_stage`, `duration`, `editor_latency_s`, `tokens_out`, `metrics_before/after`, `deltas`) y `hash_codigo`.

### 3.1 Cat 1: inheritance-shapes

Valores base (`metrics_before`): cc 15, cog 23, smells 1, sqale 13, cov 85.7.

| Corrida | Modelo | Estado | Fallo | Dur (s) | Lat (s) | Tok sal | Δcc | Δcog | Δsmells | Δsqale | Δcov | Diff +/- | Hash |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| inheritance-shapes-glm45air-v3-r1 | glm45air | approved | none | 70.5 | 31.34 | 2598 | +3 | -14 | -1 | -13 | +1 | +34/-21 | aa0d00f214aa |
| inheritance-shapes-glm45air-v3-r2 | glm45air | approved | none | 84.8 | 45.56 | 3685 | +4 | -14 | -1 | -13 | +1.3 | +34/-21 | a2f958992c6f |
| inheritance-shapes-glm45air-v3-r3 | glm45air | error | editor_output_invalid | 106.9 | 99.5 | 8192 (length) | - | - | - | - | - | - | (no contado) |
| inheritance-shapes-glm45air-v3-r4 | glm45air | error | editor_output_invalid | 167.6 | 160.24 | 2403 | - | - | - | - | - | - | (no contado) |
| inheritance-shapes-glm45air-v3-r5 | glm45air | rejected | gate / category_4_no_improvement | 71.9 | 32.89 | 2643 | 0 | 0 | 0 | 0 | 0 | +0/-0 | 54884d3f4f81 |
| inheritance-shapes-haiku55-v3-r1 | haiku55 | approved | none | 49.4 | 12.96 | 3197 | +2 | -17 | -1 | -13 | +9.5 | +22/-25 | 44e2c8512be0 |
| inheritance-shapes-haiku55-v3-r2 | haiku55 | approved | none | 54.3 | 15.07 | 3694 | +2 | -17 | -1 | -13 | +9.6 | +23/-25 | dc4f83b7e4b4 |
| inheritance-shapes-haiku55-v3-r3 | haiku55 | approved | none | 49.4 | 11.91 | 2924 | +2 | -17 | -1 | -13 | +9.5 | +22/-24 | 78e06c69a02d |
| inheritance-shapes-haiku55-v3-r4 | haiku55 | approved | none | 54 | 14.23 | 3352 | 0 | -19 | -1 | -13 | +8.4 | +16/-24 | 0220e9051928 |
| inheritance-shapes-haiku55-v3-r5 | haiku55 | approved | none | 53.4 | 15.48 | 3872 | +2 | -17 | -1 | -13 | +9.6 | +22/-22 | 8641fc5c7519 |
| inheritance-shapes-qwen3a3b-v3-r1 | qwen3a3b | approved | none | 45.3 | 7.77 | 814 | +1 | -10 | -1 | -13 | +0.3 | +20/-19 | 97ba03a91a01 |
| inheritance-shapes-qwen3a3b-v3-r2 | qwen3a3b | approved | none | 51.2 | 11.13 | 769 | +1 | -12 | -1 | -13 | +3.5 | +11/-21 | 2f43232d1709 |
| inheritance-shapes-qwen3a3b-v3-r3 | qwen3a3b | approved | none | 51.1 | 11.59 | 813 | +1 | -9 | -1 | -13 | +0.3 | +21/-19 | 20f4bc9cc567 |
| inheritance-shapes-qwen3a3b-v3-r4 | qwen3a3b | approved | none | 66.5 | 26.72 | 811 | +1 | -9 | -1 | -13 | +0.3 | +21/-19 | 20f4bc9cc567 |
| inheritance-shapes-qwen3a3b-v3-r5 | qwen3a3b | approved | none | 49.7 | 12.95 | 769 | +1 | -12 | -1 | -13 | +3.5 | +11/-21 | 2f43232d1709 |

Corridas con status error (sin Δ ni hash contado): 2.
Rechazadas sin cambios de código: inheritance-shapes-glm45air-v3-r5.

### 3.2 Cat 2: dijkstra-multifile

Valores base (`metrics_before`): cc 22, cog 10, smells 9, sqale 32, cov 89.

| Corrida | Modelo | Estado | Fallo | Dur (s) | Lat (s) | Tok sal | Δcc | Δcog | Δsmells | Δsqale | Δcov | Diff +/- | Hash |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dijkstra-multifile-glm45air-v3-r1 | glm45air | approved | none | 87.5 | 36.1 | 3142 | 0 | 0 | -1 | -5 | 0 | +2/-2 | c93d75811075 |
| dijkstra-multifile-glm45air-v3-r2 | glm45air | approved | none | 74.4 | 34.17 | 2777 | 0 | 0 | -1 | -5 | 0 | +2/-2 | c93d75811075 |
| dijkstra-multifile-glm45air-v3-r3 | glm45air | approved | none | 73.4 | 35.42 | 2717 | 0 | 0 | -1 | -5 | 0 | +2/-2 | c93d75811075 |
| dijkstra-multifile-glm45air-v3-r4 | glm45air | approved | none | 72.9 | 35.16 | 2676 | 0 | 0 | -1 | -5 | 0 | +2/-2 | c93d75811075 |
| dijkstra-multifile-glm45air-v3-r5 | glm45air | approved | none | 71.2 | 31.66 | 2884 | 0 | 0 | -1 | -5 | 0 | +2/-2 | c93d75811075 |
| dijkstra-multifile-haiku55-v3-r1 | haiku55 | approved | none | 50.6 | 13.45 | 3276 | 0 | 0 | -1 | -5 | 0 | +2/-2 | c93d75811075 |
| dijkstra-multifile-haiku55-v3-r2 | haiku55 | approved | none | 51.1 | 12.55 | 3240 | 0 | 0 | -1 | -5 | 0 | +2/-2 | c93d75811075 |
| dijkstra-multifile-haiku55-v3-r3 | haiku55 | approved | none | 50.4 | 12.91 | 3320 | 0 | 0 | -1 | -5 | 0 | +2/-2 | c93d75811075 |
| dijkstra-multifile-haiku55-v3-r4 | haiku55 | approved | none | 55.8 | 14.11 | 3633 | 0 | 0 | -1 | -5 | 0 | +2/-2 | c93d75811075 |
| dijkstra-multifile-haiku55-v3-r5 | haiku55 | approved | none | 49.8 | 12.64 | 3271 | 0 | 0 | -1 | -5 | 0 | +2/-2 | c93d75811075 |
| dijkstra-multifile-qwen3a3b-v3-r1 | qwen3a3b | approved | none | 56.9 | 19.03 | 1029 | 0 | 0 | -1 | -5 | 0 | +2/-2 | c93d75811075 |
| dijkstra-multifile-qwen3a3b-v3-r3 | qwen3a3b | rejected | compile / not_evaluated | 30.5 | 17.86 | 1111 | - | - | - | - | - | +11/-4 | 34898ccc54f5 |
| dijkstra-multifile-qwen3a3b-v3-r4 | qwen3a3b | approved | none | 54.9 | 15.21 | 1029 | 0 | 0 | -1 | -5 | 0 | +2/-2 | c93d75811075 |

### 3.3 Cat 3: godclass-report

Valores base (`metrics_before`): cc 13, cog 4, smells 3, sqale 30, cov 97.7.

| Corrida | Modelo | Estado | Fallo | Dur (s) | Lat (s) | Tok sal | Δcc | Δcog | Δsmells | Δsqale | Δcov | Diff +/- | Hash |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| godclass-report-glm45air-v3-r1 | glm45air | rejected | gate / category_4_no_improvement | 101.8 | 64.78 | 5285 | 0 | 0 | 0 | 0 | 0 | +0/-0 | 924e989b155b |
| godclass-report-glm45air-v3-r2 | glm45air | rejected | gate / category_2_review | 88.8 | 48.61 | 3701 | 0 | -1 | 0 | 0 | -0.4 | +9/-11 | b51d8949c554 |
| godclass-report-glm45air-v3-r4 | glm45air | rejected | gate / category_2_review | 82.4 | 43.17 | 3223 | 0 | -1 | 0 | 0 | -0.4 | +10/-12 | 5706a0640579 |
| godclass-report-glm45air-v3-r5 | glm45air | rejected | gate / category_2_review | 83 | 39.59 | 2978 | 0 | -1 | 0 | 0 | -0.4 | +9/-11 | b51d8949c554 |
| godclass-report-haiku55-v3-r1 | haiku55 | rejected | gate / category_2_review | 50.3 | 10.9 | 2640 | 0 | -1 | 0 | 0 | -0.1 | +8/-6 | 316ebea74d7d |
| godclass-report-haiku55-v3-r2 | haiku55 | rejected | gate / category_2_review | 49.8 | 11.7 | 2922 | 0 | -1 | 0 | 0 | -0.1 | +8/-6 | 316ebea74d7d |
| godclass-report-haiku55-v3-r3 | haiku55 | rejected | gate / category_2_review | 49.6 | 11.45 | 2903 | 0 | -1 | 0 | 0 | -0.1 | +9/-7 | 673d18453d6e |
| godclass-report-haiku55-v3-r4 | haiku55 | rejected | gate / category_2_review | 47 | 10.65 | 2712 | 0 | -1 | 0 | 0 | -0.1 | +8/-6 | 316ebea74d7d |
| godclass-report-haiku55-v3-r5 | haiku55 | approved | none | 50.3 | 12.82 | 3105 | 0 | -1 | 0 | 0 | 0 | +10/-6 | 78da22f8b021 |
| godclass-report-qwen3a3b-v3-r1 | qwen3a3b | rejected | gate / category_2_review | 54.2 | 15.52 | 850 | 0 | -1 | 0 | 0 | -0.1 | +8/-6 | 316ebea74d7d |
| godclass-report-qwen3a3b-v3-r2 | qwen3a3b | rejected | gate / category_2_review | 55.9 | 15.35 | 854 | 0 | -1 | 0 | 0 | -0.1 | +8/-6 | 316ebea74d7d |
| godclass-report-qwen3a3b-v3-r3 | qwen3a3b | approved | none | 54.6 | 13.54 | 837 | 0 | -1 | 0 | 0 | +2.3 | +9/-12 | 106a169ae76f |
| godclass-report-qwen3a3b-v3-r4 | qwen3a3b | rejected | gate / category_2_review | 57.5 | 18.72 | 850 | 0 | -1 | 0 | 0 | -0.1 | +8/-6 | 316ebea74d7d |

Rechazadas sin cambios de código: godclass-report-glm45air-v3-r1.

### 3.4 Cat 4: crossmodule-api-multifile (lote oficial)

Valores base (`metrics_before`): cc 14, cog 8, smells 1, sqale 5, cov 94.7.

| Corrida | Modelo | Estado | Fallo | Dur (s) | Lat (s) | Tok sal | Δcc | Δcog | Δsmells | Δsqale | Δcov | Diff +/- | Hash |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| crossmodule-api-glm45air-r26 | glm45air | approved | none | 102.5 | 66.51 | 6393 | 0 | 0 | 0 | 0 | -2.6 | +4/-4 | a7df78d586f9 |
| crossmodule-api-glm45air-r27 | glm45air | approved | none | 82 | 44.21 | 4578 | 0 | 0 | 0 | 0 | -2.6 | +4/-4 | a7df78d586f9 |
| crossmodule-api-glm45air-r28 | glm45air | approved | none | 88.9 | 51.65 | 3687 | 0 | 0 | 0 | 0 | -2.6 | +4/-4 | a7df78d586f9 |
| crossmodule-api-glm45air-r29 | glm45air | approved | none | 86.8 | 44.11 | 4641 | 0 | 0 | 0 | 0 | -2.6 | +4/-4 | a7df78d586f9 |
| crossmodule-api-glm45air-r30 | glm45air | approved | none | 112.4 | 73.85 | 5127 | 0 | 0 | 0 | 0 | -2.6 | +3/-3 | a7df78d586f9 |
| crossmodule-api-haiku55-r26 | haiku55 | approved | none | 60.3 | 16.34 | 4107 | 0 | 0 | 0 | 0 | -2.6 | +5/-5 | a7df78d586f9 |
| crossmodule-api-haiku55-r27 | haiku55 | approved | none | 50.3 | 14.72 | 3976 | 0 | 0 | 0 | 0 | -2.6 | +4/-4 | a7df78d586f9 |
| crossmodule-api-haiku55-r28 | haiku55 | approved | none | 47.5 | 12.77 | 3183 | 0 | 0 | 0 | 0 | -2.6 | +4/-4 | a7df78d586f9 |
| crossmodule-api-haiku55-r29 | haiku55 | approved | none | 47.1 | 10.7 | 2625 | 0 | 0 | 0 | 0 | -2.6 | +4/-4 | a7df78d586f9 |
| crossmodule-api-haiku55-r30 | haiku55 | approved | none | 55.8 | 15.87 | 4035 | 0 | 0 | 0 | 0 | -2.6 | +4/-4 | a7df78d586f9 |
| crossmodule-api-qwen3a3b-r31 | qwen3a3b | rejected | compile / not_evaluated | 80.9 | 67.34 | 1018 | - | - | - | - | - | +2/-2 | b4d0dc034d30 |
| crossmodule-api-qwen3a3b-r32 | qwen3a3b | approved | none | 60.8 | 19.52 | 1027 | 0 | 0 | 0 | 0 | -2.6 | +3/-3 | a7df78d586f9 |
| crossmodule-api-qwen3a3b-r33 | qwen3a3b | rejected | compile / not_evaluated | 43.9 | 32.31 | 1018 | - | - | - | - | - | +2/-2 | b4d0dc034d30 |
| crossmodule-api-qwen3a3b-r34 | qwen3a3b | rejected | compile / not_evaluated | 33.6 | 21.6 | 1019 | - | - | - | - | - | +2/-2 | b4d0dc034d30 |
| crossmodule-api-qwen3a3b-r35 | qwen3a3b | rejected | compile / not_evaluated | 49.4 | 34.08 | 1018 | - | - | - | - | - | +2/-2 | b4d0dc034d30 |

Qwen3 A3B r26-r30 no están en esta tabla. Están en la sección 3.5.

### 3.5 Evolución del prompt multiarchivo (Qwen3 A3B, cat 4)

Las corridas qwen3a3b r26-r30 usaron el prompt anterior al commit 947ad36. Los datos de cada corrida están en metrics.json.

Commit 947ad36 (git log): 2026-11-17 18:11:30 -0500, asunto: "cat 4: el prompt multiarchivo pide devolver tambien los ficheros sin cambios".

Inicio de r26-r30: entre 2026-11-17T20:26:05.501278+00:00 y 2026-11-17T20:29:12.635946+00:00 (campo `started_at`).
Inicio de las corridas oficiales de qwen3a3b (r31-r35): entre 2026-11-17T23:14:03.791031+00:00 y 2026-11-17T23:21:35.587432+00:00.

Fallos de las 5 corridas (`failure_stage`): editor_output_invalid: 5. Este reporte no revisó qué fichero falta en cada salida.

| Corrida | Estado | Fallo | Dur (s) | Lat (s) | Tok ent | Tok sal | finish_reasons |
|---|---|---|---|---|---|---|---|
| crossmodule-api-qwen3a3b-r26 | error | editor_output_invalid | 16.3 | 9.5 | 2650 | 845 | stop |
| crossmodule-api-qwen3a3b-r27 | error | editor_output_invalid | 15.2 | 8.76 | 2650 | 845 | stop |
| crossmodule-api-qwen3a3b-r28 | error | editor_output_invalid | 16.8 | 9.6 | 2650 | 845 | stop |
| crossmodule-api-qwen3a3b-r29 | error | editor_output_invalid | 29.6 | 23.25 | 2650 | 846 | stop |
| crossmodule-api-qwen3a3b-r30 | error | editor_output_invalid | 17.7 | 11.15 | 2650 | 847 | stop |

Estas corridas sirven como evidencia del problema. No forman parte del lote oficial de Qwen en cat 4 (r31-r35, sección 3.4).

---

## 4. Cambios de código por categoría y modelo

Fuente de los cambios: diff contra el fixture (sección 2). Las operaciones vienen de `refactoring_operations` en `metrics.json`.

### 4.1 Celdas

| Celda | Modelo | Corridas con código | Aprobadas | Soluciones únicas | Ficheros tocados | Líneas añadidas / eliminadas (rango) | Operaciones RefactoringMiner (suma) |
|---|---|---|---|---|---|---|---|
| 1 inheritance-shapes | glm45air | 3 | 2 | 2 | Shape.java | 0-34 / 0-21 | Extract Method x7; Parameterize Variable x3 |
| 1 inheritance-shapes | haiku55 | 5 | 5 | 5 | Shape.java | 16-23 / 22-25 | Extract Method x7; Replace Conditional With Ternary x15; Extract Variable x1 |
| 1 inheritance-shapes | qwen3a3b | 5 | 5 | 3 | Shape.java | 11-21 / 19-21 | Extract Method x5; Merge Conditional x4 |
| 2 dijkstra-multifile | glm45air | 5 | 5 | 1 | Dijkstra.java | 2 / 2 | Rename Method x5 |
| 2 dijkstra-multifile | haiku55 | 5 | 5 | 1 | Dijkstra.java | 2 / 2 | Rename Method x5 |
| 2 dijkstra-multifile | qwen3a3b | 3 | 2 | 1 | Dijkstra.java | 2-11 / 2-4 | Rename Method x2 |
| 3 godclass-report | glm45air | 4 | 0 | 0 | ReportBuilder.java | 0-10 / 0-12 | Extract Method x6; Parameterize Attribute x2 |
| 3 godclass-report | haiku55 | 5 | 1 | 1 | ReportBuilder.java | 8-10 / 6-7 | Extract Method x10 |
| 3 godclass-report | qwen3a3b | 4 | 1 | 1 | ReportBuilder.java | 8-9 / 6-12 | Extract Method x8; Rename Parameter x1; Extract Variable x1; Parameterize Attribute x1 |
| 4 crossmodule-api | glm45air | 5 | 5 | 1 | CheckoutController.java, PricingService.java | 3-4 / 3-4 | Remove Parameter x5 |
| 4 crossmodule-api | haiku55 | 5 | 5 | 1 | CheckoutController.java, PricingService.java | 4-5 / 4-5 | Remove Parameter x5 |
| 4 crossmodule-api | qwen3a3b | 5 | 1 | 1 | CheckoutController.java, PricingService.java | 2-3 / 2-3 | Remove Parameter x1 |

Corridas con código: aprobadas y rechazadas del lote válido. Los errores no tienen código evaluado. La columna de operaciones suma las operaciones de cada corrida.

### 4.2 Soluciones únicas aprobadas

| Celda | Modelo | Hash | Corridas | Líneas añadidas / eliminadas | Ficheros | Operaciones (primera corrida) |
|---|---|---|---|---|---|---|
| 1 inheritance-shapes | glm45air | aa0d00f214aa | 1 (r1) | 34 / 21 | Shape.java | Extract Method x3; Parameterize Variable x3 |
| 1 inheritance-shapes | glm45air | a2f958992c6f | 1 (r2) | 34 / 21 | Shape.java | Extract Method x4 |
| 1 inheritance-shapes | haiku55 | 44e2c8512be0 | 1 (r1) | 22 / 25 | Shape.java | Extract Method x1; Replace Conditional With Ternary x3 |
| 1 inheritance-shapes | haiku55 | dc4f83b7e4b4 | 1 (r2) | 23 / 25 | Shape.java | Extract Method x1; Replace Conditional With Ternary x3; Extract Variable x1 |
| 1 inheritance-shapes | haiku55 | 78e06c69a02d | 1 (r3) | 22 / 24 | Shape.java | Extract Method x1; Replace Conditional With Ternary x3 |
| 1 inheritance-shapes | haiku55 | 0220e9051928 | 1 (r4) | 16 / 24 | Shape.java | Extract Method x3; Replace Conditional With Ternary x3 |
| 1 inheritance-shapes | haiku55 | 8641fc5c7519 | 1 (r5) | 22 / 22 | Shape.java | Extract Method x1; Replace Conditional With Ternary x3 |
| 1 inheritance-shapes | qwen3a3b | 97ba03a91a01 | 1 (r1) | 20 / 19 | Shape.java | Extract Method x1 |
| 1 inheritance-shapes | qwen3a3b | 2f43232d1709 | 2 (r2, r5) | 11 / 21 | Shape.java | Extract Method x1; Merge Conditional x2 |
| 1 inheritance-shapes | qwen3a3b | 20f4bc9cc567 | 2 (r3, r4) | 21 / 19 | Shape.java | Extract Method x1 |
| 2 dijkstra-multifile | glm45air | c93d75811075 | 5 (r1, r2, r3, r4, r5) | 2 / 2 | Dijkstra.java | Rename Method x1 |
| 2 dijkstra-multifile | haiku55 | c93d75811075 | 5 (r1, r2, r3, r4, r5) | 2 / 2 | Dijkstra.java | Rename Method x1 |
| 2 dijkstra-multifile | qwen3a3b | c93d75811075 | 2 (r1, r4) | 2 / 2 | Dijkstra.java | Rename Method x1 |
| 3 godclass-report | haiku55 | 78da22f8b021 | 1 (r5) | 10 / 6 | ReportBuilder.java | Extract Method x2 |
| 3 godclass-report | qwen3a3b | 106a169ae76f | 1 (r3) | 9 / 12 | ReportBuilder.java | Extract Method x2; Rename Parameter x1; Extract Variable x1; Parameterize Attribute x1 |
| 4 crossmodule-api | glm45air | a7df78d586f9 | 5 (r26, r27, r28, r29, r30) | 3-4 / 3-4 | CheckoutController.java, PricingService.java | Remove Parameter x1 |
| 4 crossmodule-api | haiku55 | a7df78d586f9 | 5 (r26, r27, r28, r29, r30) | 4-5 / 4-5 | CheckoutController.java, PricingService.java | Remove Parameter x1 |
| 4 crossmodule-api | qwen3a3b | a7df78d586f9 | 1 (r32) | 3 / 3 | CheckoutController.java, PricingService.java | Remove Parameter x1 |

Hash en más de una celda: 2. Corridas válidas con entradas `+0/-0` (solo fin de línea o espacios): 16.

---

## 4bis. Análisis cualitativo del código

Método: `scripts\cat1_4_analisis_cualitativo.py` recorre las 56 corridas válidas, calcula el hash con `hash_unificado.hash_codigo` (coincide con la columna `hash_normalizado` del CSV en las 56) y compara cada fichero con el fixture de su tarea (`workspace\fixtures\<fixture>\src`). La tarea sale de la columna `tarea` del CSV, porque `metrics.json` no guarda el fixture en un campo propio. El código de una corrida aprobada sale de `src`. El de una rechazada sale de `rejected\src` sobre `src`, según la regla de `hash_unificado`. Los diffs de cada hash distinto están en `scripts\cat1_4_diffs_por_hash.txt`. No se compiló ni se ejecutó ningún test: las equivalencias son lectura de diff, no prueba.

### 4bis.1 Conteo verificado

| Medida | Cifra | Desglose |
|---|---|---|
| Aprobadas únicas por celda (categoría, modelo) | 18 | cat 1: glm 2, haiku 5, qwen 3. Cat 2: 1 en cada modelo. Cat 3: haiku 1, qwen 1. Cat 4: 1 en cada modelo. |
| Aprobadas únicas por categoría | 10, 1, 2, 1 | Cat 2 y cat 4 comparten un hash entre sus tres modelos. |
| Aprobadas únicas globales | 14 | 10 + 1 + 2 + 1. Coincide con la sección 1. |
| Patrones únicos de rechazo (corridas `rejected` con código) | 8 | Ver 4bis.3. |

La cifra de 16 del encargo cuenta cat 4 como una sola solución. Por celda, cat 4 aporta 3 (una por modelo), aunque el hash sea el mismo, así que el conteo por celda da 18. Ninguna regla de conteo sobre estos datos da 17 (por celda 18, por categoría 14, global 14). No supongo de dónde sale esa cifra: hace falta confirmarla con quien la indicó. Los 8 patrones de rechazo sí coinciden.

### 4bis.2 Soluciones aprobadas (14 hashes)

| Hash | Celda(s) | Corridas | Fichero(s) | Cambio concreto | Equivalencia con otros del grupo |
|---|---|---|---|---|---|
| aa0d00f214aa | cat 1 glm45air | r1 | Shape.java | Extrae `classifyTiny`, `classifyMedium` y `classifyLarge`. `classify()` conserva el guard `a <= 0` y despacha por tamaño. El parámetro de la extracción se llama `perimeter`. | Equivalente a a2f958992c6f. Difieren en que a2f9 añade un método intermedio `classifyByArea`. |
| a2f958992c6f | cat 1 glm45air | r2 | Shape.java | Igual que aa0d, con un nivel extra: `classifyByArea(a, p)` entre `classify()` y las tres extracciones. Los parámetros de las extracciones se llaman `p`, no `perimeter`. | Equivalente a aa0d. |
| 97ba03a91a01 | cat 1 qwen3a3b | r1 | Shape.java | Un único método `classifyByAreaAndPerimeter(a, p)` que mantiene los if/else anidados del original, con `else if` en el tamaño. | Equivalente a 20f4 y 2f43 (mismo método, otra sintaxis). |
| 20f4bc9cc567 | cat 1 qwen3a3b | r3, r4 | Shape.java | Mismo método único, con `return` directo en cada rama. | Equivalente a 97ba y 2f43. |
| 2f43232d1709 | cat 1 qwen3a3b | r2, r5 | Shape.java | Mismo método único, con ternarios `p < 15 ? "tiny-compact" : "tiny-spread"` en cada tamaño. | Equivalente a 97ba y 20f4. Es el diff más corto de cat 1 (+11/-21). |
| 0220e9051928 | cat 1 haiku55 | r4 | Shape.java | Extrae `classifyPositive(a, p)` y `classifyBySpread(size, p, limit)`. El ternario sustituye los if/else de compact y spread. Cambia el Javadoc. | Misma lógica que 44e2, 78e0, dc4f y 8641. Distinta descomposición: `classifyPositive` despacha por tamaño y `classifyBySpread` decide compact/spread. No usa helpers de tamaño y de límite. |
| 44e2c8512be0 | cat 1 haiku55 | r1 | Shape.java | Helpers estáticos `sizeLabel(a)` y `perimeterLimit(a)`. Devuelve `sizeLabel(a) + "-" + (p < perimeterLimit(a) ? "compact" : "spread")`. Quita el comentario sobre complejidad y cambia la frase del Javadoc de la clase (línea 7). | Equivalente a dc4f, 78e0 y 8641. Solo cambian los nombres, si el resultado va a una variable local y dónde va el guion del sufijo (en 78e0 el ternario va dentro de la concatenación). El resultado es el mismo. |
| dc4f83b7e4b4 | cat 1 haiku55 | r2 | Shape.java | Helpers `sizeName(a)` y `perimeterLimit(a)`. El de tamaño no se llama `sizeLabel` como en 44e2. Usa una variable local `compactness`. | Equivalente a 44e2. |
| 78e06c69a02d | cat 1 haiku55 | r3 | Shape.java | Helpers `sizeCategory(a)` y `perimeterLimit(a)`. Ternario en línea. | Equivalente a 44e2. |
| 8641fc5c7519 | cat 1 haiku55 | r5 | Shape.java | Helpers `sizeTier(a)` y `compactPerimeterLimit(a)`. Variable local `tier`. | Equivalente a 44e2. |
| c93d75811075 | cat 2 glm45air, haiku55, qwen3a3b | glm r1-r5, haiku r1-r5, qwen r1 y r4 (12 corridas) | Dijkstra.java | Solo renombra `CalculateMinimumDistance` a `calculateMinimumDistance` en la definición y en la única llamada. | Es el mismo hash en los tres modelos. Es el cambio más pequeño del conjunto. |
| 78da22f8b021 | cat 3 haiku55 | r5 | ReportBuilder.java | Extrae `indentation()`, que construye los espacios. `formatTitle` y `formatLine` lo usan con `sb.append(indentation())`. El orden de los appends no cambia. | Extracción parecida a 673d18453d6e y 316ebea74d7d, rechazados. Los dos tienen Δcov -0.1 y 78da tiene Δcov 0. |
| 106a169ae76f | cat 3 qwen3a3b | r3 | ReportBuilder.java | Un único `buildIndentedString(text, toUpperCase)` que usan `formatTitle` (con `upperCaseTitle`) y `formatLine` (con `false`). | Distinta factorización del mismo bucle de espacios. Mismo comportamiento que 78da. Δcov +2.3. |
| a7df78d586f9 | cat 4 glm45air r26-r30, haiku55 r26-r30, qwen3a3b r32 | 11 corridas | CheckoutController.java, PricingService.java | Quita el parámetro `String sku` de la sobrecarga de 5 argumentos de `PricingService.quote`. Cambia dos llamadas: `CheckoutController.checkoutExempt` (línea 28 del fixture) y la llamada dentro del cuerpo de `quote(PricingRequest, ...)` (PricingService.java, línea 48 del fixture). La sobrecarga de 5 argumentos está en la línea 23. | Hash idéntico en las 11 corridas. Es la única solución de cat 4 aprobada por los tres modelos. |

Revisión de la parte A (ver `analisis-resultados-cat1-4.md`): se corrigieron las filas de dc4f83b7e4b4, 0220e9051928 y a7df78d586f9. Se precisaron a2f958992c6f, 44e2c8512be0 y 2f43232d1709. Los demás datos de la tabla coinciden con el diff del fixture.

### 4bis.3 Patrones de rechazo (8 hashes)

| Hash | Corridas | Gate o fase que falló | Intento válido o patrón de fallo | Descripción |
|---|---|---|---|---|
| 54884d3f4f81 | inheritance glm45air r5 | gate `category_4_no_improvement` | Patrón de no-op | `Shape.java` es idéntico al fixture. El editor no aplicó cambio. Las r3 y r4 (`editor_output_invalid`, sin código) dan el mismo hash, pero no cuentan como rechazadas. No se revisó `editor_raw` para ver por qué no hubo cambio. |
| 924e989b155b | godclass glm45air r1 | gate `category_4_no_improvement` | Patrón de no-op | `ReportBuilder.java` es idéntico al fixture. Mismo caso que 54884. |
| 34898ccc54f5 | dijkstra qwen3a3b v3-r3 | compile (no hay tests ni SonarQube) | Patrón de fallo | Sustituye la llamada por un bloque en línea que usa `sourceNode`. Ese nombre no existe en `calculateShortestPathFromSource`, donde la variable es `currentNode`. El método renombrado `calculateMinimumDistance` queda sin llamadas. |
| b4d0dc034d30 | cat 4 qwen3a3b r31, r33, r34, r35 | compile | Patrón de fallo | Quita `sku` de `PricingService.quote` y no cambia `CheckoutController`. El `src` de r31 conserva `pricingService.quote(sku, quantity, unitPrice, 0.0, true)`, así que la llamada no compila. La versión aprobada (a7df, r32) sí actualiza ese controlador. |
| 316ebea74d7d | cat 3 haiku55 r1, r2, r4; qwen3a3b r1, r2, r4 | gate `category_2_review` (Δcov -0.1; el motivo que registra es "la cobertura de tests disminuyó") | Intento válido | Extrae `appendIndent(sb)`, un método `void` que añade los espacios al builder, y lo usa en `formatTitle` y `formatLine`. Compila y pasa los tests. Es el patrón más repetido: 6 corridas. |
| 673d18453d6e | cat 3 haiku55 r3 | gate `category_2_review` (Δcov -0.1) | Intento válido | `indentation()` crea el `StringBuilder` con los espacios. `formatLine` lo reutiliza y hace los appends sobre él. Compila y pasa los tests. |
| b51d8949c554 | cat 3 glm45air r2, r5 | gate `category_2_review` (Δcov -0.4) | Intento válido | `createIndentation()` sin parámetro. `formatTitle` y `formatLine` se reescriben: `formatLine` concatena en lugar de usar el builder. Compila y pasa los tests. |
| 5706a0640579 | cat 3 glm45air r4 | gate `category_2_review` (Δcov -0.4) | Intento válido | `createIndentation(int)` y `formatTitle` reordenado. `formatLine` concatena. Compila y pasa los tests. |

Lectura de conjunto:
- Cat 3: 4 de los 8 patrones son refactors que compilan y pasan tests, y el gate los rechaza por caída de cobertura. El rango de caída es de -0.1 a -0.4 puntos. Haiku r5 (78da) hace la misma extracción sin caída de cobertura y se aprueba. La decisión depende de ese margen de cobertura, no de un fallo de código.
- Cat 4: el único patrón de fallo real es una edición incompleta en dos ficheros. El cambio de firma llega a `PricingService`, pero no a su llamador. Las corridas aprobadas sí lo actualizan.
- Cat 2: el intento rechazado de qwen r3 comete un error de ámbito (`sourceNode`). La solución aprobada es solo el renombrado.
- Dos patrones de no-op (54884 y 924e) son rechazos por "sin mejora" sobre código igual al fixture. No sé por qué el editor no cambió nada. No lo revisé en `editor_raw`.

## 5. Tiempos y tokens (corridas válidas)

Dur = finished_at menos started_at. Lat = editor_latency_s. Incluye aprobadas, rechazadas y errores del lote válido. Fuente: `metrics.json`.

| Cat | Modelo | n | Dur media (s) | Dur min-max (s) | Lat media (s) | Lat min-max (s) | tokens_in media | tokens_out media | reasoning media |
|---|---|---|---|---|---|---|---|---|---|
| 1 | glm45air | 5 | 100.3 | 70.5-167.6 | 73.9 | 31.3-160.2 | 2444 | 3904 | 3485 |
| 1 | haiku55 | 5 | 52.1 | 49.4-54.3 | 13.9 | 11.9-15.5 | 3895 | 3408 | 2110 |
| 1 | qwen3a3b | 5 | 52.8 | 45.3-66.5 | 14.0 | 7.8-26.7 | 2507 | 795 | 0 |
| 2 | glm45air | 5 | 75.9 | 71.2-87.5 | 34.5 | 31.7-36.1 | 2993 | 2839 | 1926 |
| 2 | haiku55 | 5 | 51.5 | 49.8-55.8 | 13.1 | 12.6-14.1 | 5193 | 3348 | 1347 |
| 2 | qwen3a3b | 3 | 47.4 | 30.5-56.9 | 17.4 | 15.2-19.0 | 3060 | 1056 | 0 |
| 3 | glm45air | 4 | 89.0 | 82.4-101.8 | 49.0 | 39.6-64.8 | 2310 | 3797 | 3049 |
| 3 | haiku55 | 5 | 49.4 | 47.0-50.3 | 11.5 | 10.7-12.8 | 3752 | 2856 | 1380 |
| 3 | qwen3a3b | 4 | 55.5 | 54.2-57.5 | 15.8 | 13.5-18.7 | 2370 | 848 | 0 |
| 4 | glm45air | 5 | 94.5 | 82.0-112.4 | 56.1 | 44.1-73.8 | 2562 | 4885 | 4103 |
| 4 | haiku55 | 5 | 52.2 | 47.1-60.3 | 14.1 | 10.7-16.3 | 4133 | 3585 | 1808 |
| 4 | qwen3a3b | 5 | 53.7 | 33.6-80.9 | 35.0 | 19.5-67.3 | 2693 | 1020 | 0 |

Otros datos: `temperature` en las corridas válidas: 0. `sdk_max_retries`: 2.
Corridas válidas truncadas por límite de salida: inheritance-shapes-glm45air-v3-r3.
Ventana temporal de las corridas válidas: inicio más temprano crossmodule-api-haiku55-r26 (2026-11-17T19:50:47.605807+00:00); fin más tardío inheritance-shapes-qwen3a3b-v3-r5 (2026-11-20T04:36:05.392685+00:00). Los timestamps se copian tal cual de `metrics.json`.

---

## 6. Corridas no válidas y motivo

Hay 149 corridas no válidas (columna `valida = no` del CSV). Sus métricas y hashes están en el CSV para revisión, pero no entran en el análisis.

| Grupo | Nombre | Corridas | Carpetas |
|---|---|---|---|
| A | Fallos previos a SonarQube en tanda v2 | 4 | dijkstra-multifile-qwen3a3b-v2-r2, dijkstra-multifile-qwen3a3b-v2-r5, godclass-report-glm45air-v2-r3, godclass-report-qwen3a3b-v2-r5 |
| B | Tanda v2 con fallo en SonarQube (repetida en v3) | 41 | dijkstra-multifile-glm45air-v2-r1, dijkstra-multifile-glm45air-v2-r2, dijkstra-multifile-glm45air-v2-r3, dijkstra-multifile-glm45air-v2-r4, dijkstra-multifile-glm45air-v2-r5, dijkstra-multifile-haiku55-v2-r1, dijkstra-multifile-haiku55-v2-r2, dijkstra-multifile-haiku55-v2-r3, dijkstra-multifile-haiku55-v2-r4, dijkstra-multifile-haiku55-v2-r5, dijkstra-multifile-qwen3a3b-v2-r1, dijkstra-multifile-qwen3a3b-v2-r3, dijkstra-multifile-qwen3a3b-v2-r4, godclass-report-glm45air-v2-r1, godclass-report-glm45air-v2-r2, godclass-report-glm45air-v2-r4, godclass-report-glm45air-v2-r5, godclass-report-haiku55-v2-r1, godclass-report-haiku55-v2-r2, godclass-report-haiku55-v2-r3, godclass-report-haiku55-v2-r4, godclass-report-haiku55-v2-r5, godclass-report-qwen3a3b-v2-r1, godclass-report-qwen3a3b-v2-r2, godclass-report-qwen3a3b-v2-r3, godclass-report-qwen3a3b-v2-r4, inheritance-shapes-glm45air-v2-r1, inheritance-shapes-glm45air-v2-r2, inheritance-shapes-glm45air-v2-r3, inheritance-shapes-glm45air-v2-r4, inheritance-shapes-glm45air-v2-r5, inheritance-shapes-haiku55-v2-r1, inheritance-shapes-haiku55-v2-r2, inheritance-shapes-haiku55-v2-r3, inheritance-shapes-haiku55-v2-r4, inheritance-shapes-haiku55-v2-r5, inheritance-shapes-qwen3a3b-v2-r1, inheritance-shapes-qwen3a3b-v2-r2, inheritance-shapes-qwen3a3b-v2-r3, inheritance-shapes-qwen3a3b-v2-r4, inheritance-shapes-qwen3a3b-v2-r5 |
| C | Sin tanda (gate 3, agent_dirty = true) | 30 | godclass-report-glm45air-r1, godclass-report-glm45air-r2, godclass-report-glm45air-r3, godclass-report-glm45air-r4, godclass-report-glm45air-r5, godclass-report-haiku55-r1, godclass-report-haiku55-r2, godclass-report-haiku55-r3, godclass-report-haiku55-r4, godclass-report-haiku55-r5, godclass-report-qwen3a3b-r1, godclass-report-qwen3a3b-r2, godclass-report-qwen3a3b-r3, godclass-report-qwen3a3b-r4, godclass-report-qwen3a3b-r5, inheritance-shapes-glm45air-r1, inheritance-shapes-glm45air-r2, inheritance-shapes-glm45air-r3, inheritance-shapes-glm45air-r4, inheritance-shapes-glm45air-r5, inheritance-shapes-haiku55-r1, inheritance-shapes-haiku55-r2, inheritance-shapes-haiku55-r3, inheritance-shapes-haiku55-r4, inheritance-shapes-haiku55-r5, inheritance-shapes-qwen3a3b-r1, inheritance-shapes-qwen3a3b-r2, inheritance-shapes-qwen3a3b-r3, inheritance-shapes-qwen3a3b-r4, inheritance-shapes-qwen3a3b-r5 |
| D | Tanda rm | 1 | inheritance-shapes-glm45air-rm-r1 |
| E | Tanda override (cat 4) | 1 | crossmodule-api-glm45air-override-r1 |
| F | Cat 4 fuera del corpus o del criterio | 60 | crossmodule-api-glm45air-r1, crossmodule-api-glm45air-r10, crossmodule-api-glm45air-r11, crossmodule-api-glm45air-r12, crossmodule-api-glm45air-r13, crossmodule-api-glm45air-r14, crossmodule-api-glm45air-r15, crossmodule-api-glm45air-r16, crossmodule-api-glm45air-r17, crossmodule-api-glm45air-r18, crossmodule-api-glm45air-r19, crossmodule-api-glm45air-r2, crossmodule-api-glm45air-r20, crossmodule-api-glm45air-r3, crossmodule-api-glm45air-r4, crossmodule-api-glm45air-r5, crossmodule-api-glm45air-r7, crossmodule-api-glm45air-r8, crossmodule-api-glm45air-r9, crossmodule-api-haiku55-r1, crossmodule-api-haiku55-r10, crossmodule-api-haiku55-r11, crossmodule-api-haiku55-r12, crossmodule-api-haiku55-r13, crossmodule-api-haiku55-r14, crossmodule-api-haiku55-r15, crossmodule-api-haiku55-r16, crossmodule-api-haiku55-r2, crossmodule-api-haiku55-r21, crossmodule-api-haiku55-r22, crossmodule-api-haiku55-r23, crossmodule-api-haiku55-r24, crossmodule-api-haiku55-r25, crossmodule-api-haiku55-r3, crossmodule-api-haiku55-r4, crossmodule-api-haiku55-r5, crossmodule-api-haiku55-r6, crossmodule-api-haiku55-r7, crossmodule-api-haiku55-r8, crossmodule-api-haiku55-r9, crossmodule-api-qwen3a3b-r1, crossmodule-api-qwen3a3b-r10, crossmodule-api-qwen3a3b-r11, crossmodule-api-qwen3a3b-r12, crossmodule-api-qwen3a3b-r13, crossmodule-api-qwen3a3b-r14, crossmodule-api-qwen3a3b-r15, crossmodule-api-qwen3a3b-r16, crossmodule-api-qwen3a3b-r17, crossmodule-api-qwen3a3b-r18, crossmodule-api-qwen3a3b-r19, crossmodule-api-qwen3a3b-r2, crossmodule-api-qwen3a3b-r20, crossmodule-api-qwen3a3b-r3, crossmodule-api-qwen3a3b-r4, crossmodule-api-qwen3a3b-r5, crossmodule-api-qwen3a3b-r6, crossmodule-api-qwen3a3b-r7, crossmodule-api-qwen3a3b-r8, crossmodule-api-qwen3a3b-r9 |
| G | Cat 4 qwen3a3b r26-r30 (subseccion de evolucion, 3.5) | 5 | crossmodule-api-qwen3a3b-r26, crossmodule-api-qwen3a3b-r27, crossmodule-api-qwen3a3b-r28, crossmodule-api-qwen3a3b-r29, crossmodule-api-qwen3a3b-r30 |
| H | Modelo fuera de la tesis | 7 | dijkstra-multi-glm45-r1, dijkstra-multi-qwen30coder-r1, dijkstra-multi-qwen30coder-r2, dijkstra-multi-qwen30coder-r3, inheritance-shapes-glm45-r1, inheritance-shapes-glm45-r2, inheritance-shapes-glm45-r6 |

Grupo A, fallos previos a SonarQube en tanda v2. Son cuatro corridas con carpeta y `metrics.json`. Sus `finish_reasons` y `tokens_out` indican que la API respondió. Su fallo está en `failure_stage`:

| Carpeta | status | failure_stage | finish_reasons | tokens_out | Dur (s) |
|---|---|---|---|---|---|
| dijkstra-multifile-qwen3a3b-v2-r2 | error | editor_output_invalid | stop | 553 | 15.3 |
| dijkstra-multifile-qwen3a3b-v2-r5 | no_changes | editor_no_change | stop | 1031 | 23.1 |
| godclass-report-glm45air-v2-r3 | error | editor_output_invalid | length | 8192 | 94.6 |
| godclass-report-qwen3a3b-v2-r5 | rejected | tests | stop | 852 | 35.4 |

Grupo B: de las corridas de tanda v2 que no están en el grupo A, 41 de 41 tienen `failure_stage = sonar`. La tanda v3 solo incluyó estas corridas, porque repetía las que fallaron en SonarQube. Por diseño, v3 no incluye las cuatro del grupo A.

Carpetas fuera de la lista de las cuatro tareas o fuera de `experiments` (no entran en el CSV):
- En `experiments` sin patrón de las cuatro tareas: PREF-r1, smoke-v7-T5-r1-glm.
- En `experiments_archivo`: dijkstra-multi-claude35sonnet-r1, dijkstra-multi-deepseekr1-r1, dijkstra-multi-gpt4-r1, dijkstra-multi-gptoss120b-r1, inheritance-shapes-gptoss120b-r1 (modelo fuera de la tesis).

---

## 7. Lo verificado y lo no verificado

Verificado:
- `git status --porcelain` de `java_agent` al terminar: 0 líneas (0 significa sin cambios).
- 205 carpetas leídas desde `metrics.json`, con 56 válidas, 37 aprobadas, 17 rechazadas y 2 errores en el lote válido.
- Hashes: 205 de 205 filas tienen hash SHA-256 completo en el CSV. Sin hash: 0 (filas sin `src/main`).
- Respaldos `.v2`: el `.md` y el `.csv` de la versión 2 son idénticos al reporte de la versión 2 (SHA-256 iguales antes de regenerar).
- Commit 947ad36 existe en `java_agent` (ver 3.5).
- Grupo A: 4 de 4 carpetas tienen `metrics.json`. Fallos por `failure_stage`: editor_output_invalid: 2, editor_no_change: 1, tests: 1 (ver tabla del grupo A).

No verificado:
- No se ejecutaron modelos, Maven, SonarQube ni tests. Los resultados de compilación y tests son los que guardó cada corrida.
- Los diffs no se revisaron línea a línea en todas las corridas. Las operaciones vienen de `refactoring_operations`. El análisis cualitativo del código es un paso posterior.
- No se revisaron los logs de runner. Según el encargo, las corridas del grupo A no tienen log de runner.
- El campo `user_prompt_sha256` cambia en cada corrida. No se investigó la causa, así que no se usa para afirmar que los prompts sean iguales.
- No se verificó que el fixture de cada corrida coincida con `fixture_commit`. Solo se comparó con el directorio actual de `workspace/fixtures`.

Anomalías:
- A1. Corridas truncadas por límite de salida (`finish_reasons` con `length`): crossmodule-api-glm45air-r5, crossmodule-api-glm45air-r9, godclass-report-glm45air-v2-r3, inheritance-shapes-glm45air-r3, inheritance-shapes-glm45air-v3-r3.
- A2. Etiqueta `category_4_*` en corridas de otra categoría: godclass-report-glm45air-v3-r1, inheritance-shapes-glm45air-v3-r5.
- A3. `maintainability_rating` está en `metrics_before` pero no en `metrics_after` en 56 corridas válidas. El delta no se calcula.
- A4. Corridas válidas con más de un commit de resultados que coincide con el patrón: 27. La lista completa está en `commit_resultados` del CSV.
- A5. Corridas válidas con entradas `+0/-0` (solo fin de línea o espacios): crossmodule-api-glm45air-r26, crossmodule-api-glm45air-r27, crossmodule-api-glm45air-r28, crossmodule-api-glm45air-r29, dijkstra-multifile-glm45air-v3-r1, dijkstra-multifile-glm45air-v3-r2, dijkstra-multifile-glm45air-v3-r3, dijkstra-multifile-glm45air-v3-r4, dijkstra-multifile-glm45air-v3-r5, godclass-report-glm45air-v3-r1, godclass-report-glm45air-v3-r2, godclass-report-glm45air-v3-r4, godclass-report-glm45air-v3-r5, inheritance-shapes-glm45air-v3-r1, inheritance-shapes-glm45air-v3-r2, inheritance-shapes-glm45air-v3-r5.

Escrituras realizadas (todas fuera de `java_agent`):
- `c:\Users\Usuario\Documents\Tesis\reporte-resultados-cat1-4.md` (este reporte, versión 3).
- `c:\Users\Usuario\Documents\Tesis\reporte-resultados-cat1-4.csv` (tabla plana, todas las carpetas leídas).
- `c:\Users\Usuario\Documents\Tesis\scripts\cat1_4_reporte_v3.py` (script de esta versión).

