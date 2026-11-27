# Fixture multiarchivo: Dijkstra

Fixture aislado para probar refactorizaciones coordinadas con `pipeline-multi`.

## Procedencia

El código de producción procede del repositorio [eugenp/tutorials](https://github.com/eugenp/tutorials), del módulo `algorithms-modules/algorithms-miscellaneous-1`, fijado al commit `a3fe553570fe58f80b6cc0893e38ae4c86921169`.

El subgrafo elegido contiene tres clases relacionadas:

- `Dijkstra.java`: ejecuta el algoritmo y actualiza los nodos.
- `Graph.java`: mantiene el conjunto de nodos.
- `Node.java`: representa distancias, vecinos y caminos mínimos.

`DijkstraAlgorithmLongRunningUnitTest.java` crea un grafo, ejecuta Dijkstra y comprueba los caminos esperados.

La procedencia y las adaptaciones del aislamiento están registradas en `source-provenance.json`.

## Qué se adaptó

- Se reemplazó el POM heredado del monorepo por un POM independiente.
- Se conservaron únicamente el subgrafo Dijkstra y su test.
- El test usa JUnit 4.13.2 mediante `org.junit.Test`.
- Se añadió JaCoCo para producir `target/site/jacoco/jacoco.xml`.
- Se añadió configuración de SonarQube para que el Verifier pueda comparar métricas.

La lógica de las tres clases de producción se conserva del commit de origen. El fixture se usa como una tarea de nivel **Multiarchivo**: el Editor recibe las tres clases juntas y debe mantener sus relaciones.

## Relación con el plan experimental

La imagen propone cuatro niveles:

| Nivel | Ejemplo | Uso de este fixture |
|---|---|---|
| Fácil | Renombrar o extraer un método | No es el objetivo principal de este fixture. |
| Medio | Reducir anidamiento o duplicación | Puede evaluarse con un override dirigido a `Dijkstra.java`. |
| Difícil | Separar responsabilidades de una clase | Puede evaluarse sobre `Dijkstra.java`, pero requiere una tarea y un plan específicos. |
| Multiarchivo | Refactor que toca varias clases | Es el objetivo de este fixture: `Dijkstra`, `Graph` y `Node`. |

Este fixture representa **una tarea**, no las cinco tareas completas del cribado. Para reproducir la matriz de la imagen hay que definir otras cuatro tareas independientes, ejecutar cada modelo con la misma baseline y repetir cada combinación con una copia limpia.

## Validación local

Desde la raíz del proyecto:

```powershell
$env:JAVA_HOME="C:\Program Files\Java\jdk-22"
$env:Path="C:\ProgramData\chocolatey\lib\maven\apache-maven-3.10.0\bin;$env:JAVA_HOME\bin;$env:Path"
mvn -q clean verify
```

El comando debe compilar, ejecutar el test y crear `target/site/jacoco/jacoco.xml`. En el fixture preparado el resultado es un test ejecutado sin fallos.

## Baseline SonarQube

La baseline ya fue creada con la clave `eugenp-dijkstra-multifile-baseline`. La referencia informativa está en `baseline-metrics.json`; la fuente de verdad es SonarQube.

Si se prepara otra instalación o se desea regenerarla, ejecuta desde la raíz del fixture:

```powershell
$env:SONAR_TOKEN="tu-token-sonarqube"
mvn -q org.sonarsource.scanner.maven:sonar-maven-plugin:5.8.0.7211:sonar `
  -Dsonar.projectKey=eugenp-dijkstra-multifile-baseline `
  -Dsonar.host.url=http://localhost:9000 `
  -Dsonar.login=$env:SONAR_TOKEN
```

La baseline debe existir antes de ejecutar `pipeline-multi`. No rellenes métricas ausentes con cero.

## Preparar una copia limpia por corrida

`pipeline-multi` escribe `plan.json` y `metrics.json`, guarda respuestas en `editor_raw/` y puede crear `rejected/`. Por eso no se debe reutilizar la carpeta base ni una copia ya ejecutada.

Desde `c:\Users\Usuario\Documents\Tesis`, un ejemplo es:

```powershell
$fixture = "java_agent\workspace\fixtures\eugenp-dijkstra-multifile"
$run = "java_agent\workspace\experiments\dijkstra-glm45-r1"
Copy-Item -Recurse $fixture $run
Remove-Item -Recurse -Force "$run\target" -ErrorAction SilentlyContinue
Remove-Item -Force "$run\baseline-metrics.json" -ErrorAction SilentlyContinue
```

Si la carpeta destino ya existe, usa otro nombre de corrida. Cada modelo y repetición debe tener su propia copia.

## Ejecución automática con pipeline-multi

Configura Maven/JDK en la shell y ejecuta desde la carpeta padre del paquete (`Tesis`):

```powershell
$env:JAVA_HOME="C:\Program Files\Java\jdk-22"
$env:Path="C:\ProgramData\chocolatey\lib\maven\apache-maven-3.10.0\bin;$env:JAVA_HOME\bin;$env:Path"

python -m java_agent.main pipeline-multi `
  java_agent\workspace\experiments\dijkstra-glm45-r1 `
  eugenp-dijkstra-multifile-baseline `
  eugenp-dijkstra-multifile-glm45-r1 `
  src\main\java\com\baeldung\algorithms\dijkstra\Dijkstra.java `
  src\main\java\com\baeldung\algorithms\dijkstra\Graph.java `
  src\main\java\com\baeldung\algorithms\dijkstra\Node.java `
  --model z-ai/glm-4.5-air `
  --task-id dijkstra-multifile `
  --repetition 1
```

El Analyzer consulta SonarQube por proyecto y por archivo, y genera los planes. El Editor recibe los tres archivos en **una sola llamada**. La salida debe ser un JSON con exactamente esas tres rutas. El Verifier compila, ejecuta tests, comprueba JaCoCo, escanea SonarQube y revierte todos los cambios si el gate rechaza.

La clave `eugenp-dijkstra-multifile-glm45-r1` debe ser nueva. Para otro modelo usa otra clave, por ejemplo `eugenp-dijkstra-gemini-r1`, aunque todos comparen contra la misma baseline.

## Ejecución con plan override

El análisis automático puede producir `no_candidates` si SonarQube no encuentra una mejora aplicable en alguna clase pequeña. `plan-override.json` permite probar de forma controlada el contrato multiarchivo y está limitado a las técnicas ya permitidas por el agente:

```powershell
python -m java_agent.main pipeline-multi `
  java_agent\workspace\experiments\dijkstra-glm45-override-r1 `
  eugenp-dijkstra-multifile-baseline `
  eugenp-dijkstra-multifile-glm45-override-r1 `
  src\main\java\com\baeldung\algorithms\dijkstra\Dijkstra.java `
  src\main\java\com\baeldung\algorithms\dijkstra\Graph.java `
  src\main\java\com\baeldung\algorithms\dijkstra\Node.java `
  --model z-ai/glm-4.5-air `
  --plan-override java_agent\workspace\fixtures\eugenp-dijkstra-multifile\plan-override.json `
  --task-id dijkstra-multifile-override `
  --repetition 1
```

El override no cambia las reglas del agente ni el quality gate. Solo sustituye `refactoring_plan` para las rutas que declara y queda registrado con SHA-256 en `metrics.json`.

## Ejecutar varios modelos y repeticiones

Repite el comando con:

- una copia limpia distinta;
- un `--model` diferente;
- una `result_project_key` distinta;
- otro `--repetition` o `--task-id`.

Ejemplo para un segundo modelo:

```powershell
$run = "java_agent\workspace\experiments\dijkstra-gemini-r1"
Copy-Item -Recurse "java_agent\workspace\fixtures\eugenp-dijkstra-multifile" $run
Remove-Item -Recurse -Force "$run\target" -ErrorAction SilentlyContinue

python -m java_agent.main pipeline-multi `
  $run `
  eugenp-dijkstra-multifile-baseline `
  eugenp-dijkstra-gemini-r1 `
  src\main\java\com\baeldung\algorithms\dijkstra\Dijkstra.java `
  src\main\java\com\baeldung\algorithms\dijkstra\Graph.java `
  src\main\java\com\baeldung\algorithms\dijkstra\Node.java `
  --model google/gemini-2.0-flash-001 `
  --task-id dijkstra-multifile `
  --repetition 1
```

Para el cribado de la imagen, un modelo se descarta por su resultado funcional en las tareas fáciles, no por el gate Sonar. El gate se analiza aparte porque puede rechazar una salida que compile y pase tests si las métricas no mejoran según sus reglas.

## Resultados

Una corrida aprobada o rechazada deja en la copia del proyecto:

- `plan.json`: baseline y planes por archivo.
- `metrics.json`: modelo, archivos, compilación, tests, métricas antes/después, deltas, tokens y rollback.
- `editor_raw/`: petición y respuesta sanitizadas del Editor.
- `rejected/`: versiones propuestas si el gate rechaza.

Los campos principales del resultado multiarchivo son `target_files`, `changed_files`, `metrics_before`, `metrics_after`, `deltas`, `compile_success`, `tests_success` y `rollback_performed`.

No reutilices una copia que ya tenga `metrics.json`, `rejected/` o `editor_raw/`. Crea una copia limpia para cada modelo y repetición.
