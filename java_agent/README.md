# Java Agent

Agente de análisis y refactorización de código Java. Este README explica cómo instalarlo y ejecutar sus comandos principales.

## Requisitos

- Python 3.11 o superior. Probado con Python 3.13.
- JDK con `javac` disponible en `PATH`. Probado con JDK 22.
- Maven 3.9 o superior. Solo lo necesitan `test`, `verify`, `pipeline` y `pipeline-multi`. Probado con Maven 3.10.
- Docker, para SonarQube local. Solo lo necesitan `sonar-plan`, `verify`, `pipeline` y `pipeline-multi`.
- Una clave de OpenRouter, solo para `ask`, `pipeline` y `pipeline-multi`.

## Estructura de carpetas

El paquete se llama `java_agent` y se ejecuta como módulo. Por eso los comandos de la CLI se lanzan desde la carpeta **padre** del paquete (la carpeta `Tesis`), no desde `java_agent`.

```text
Tesis\
└── java_agent\          <- código del agente, requirements.txt, .env
```

Las rutas de los comandos se escriben relativas a `Tesis`.

## Instalación

Desde la carpeta `java_agent`:

```powershell
cd C:\Users\Usuario\Documents\Tesis\java_agent
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Configuración

Crea el archivo `java_agent\.env` con tus valores. No subas este archivo al repositorio (ya está en `.gitignore`).

```env
OPENROUTER_API_KEY=sk-or-v1-tu_clave
OPENROUTER_MODEL=glm-4.5-air
OPENROUTER_MODELS=glm-4.5-air

# Solo para SonarQube
SONAR_HOST_URL=http://localhost:9000
SONAR_TOKEN=tu_token_de_sonarqube

# Opcional: JAR o launcher de RefactoringMiner 3.0 (requiere Java 17 o superior)
REFACTORING_MINER_PATH=
```

`OPENROUTER_MODELS` es la lista de modelos que devuelve `models`. `OPENROUTER_MODEL` es el modelo por defecto. Usa los identificadores que admite tu proveedor. En la prueba documentada, el proveedor aceptó `glm-4.5-air`.

Los comandos de esta guía usan la ruta directa al Python del entorno virtual, así que no hace falta activarlo. Si prefieres activarlo, usa `.\java_agent\.venv\Scripts\Activate.ps1` y luego `python` en lugar de `.\java_agent\.venv\Scripts\python.exe`.

## Pruebas automáticas (sin API ni SonarQube)

```powershell
cd C:\Users\Usuario\Documents\Tesis\java_agent
.\.venv\Scripts\python.exe -m pytest tests -q
```

Resultado esperado: `235 passed`.

## Comandos de la CLI sin SonarQube

Ejecuta estos comandos desde `C:\Users\Usuario\Documents\Tesis`.

```powershell
$py = ".\java_agent\.venv\Scripts\python.exe"
```

### models

```powershell
& $py -m java_agent.main models
```

Resultado esperado: una lista JSON con los modelos de `OPENROUTER_MODELS`. Con la configuración de ejemplo, `["glm-4.5-air"]`.

### list

```powershell
& $py -m java_agent.main list java_agent/tests/fixtures/test_project_java
```

Resultado esperado: lista JSON con dos rutas, `Calculadora.java` y `Validador.java`. Si la carpeta del fixture no existe, la CLI extrae `test_project_java.zip` automáticamente.

### analyze

```powershell
& $py -m java_agent.main analyze java_agent/tests/fixtures/test_project_java/src/main/java/com/example/Calculadora.java
```

Resultado esperado: objeto JSON con `lines: 11`, `classes: 1`, `methods: 2`, `cyclomatic_complexity: 1` y `code_smells: []`.

### compile

`compile` escribe `.class` en el proyecto. Para no ensuciar el fixture, ejecútalo sobre una copia temporal:

```powershell
$tmp = Join-Path $env:TEMP "java-agent-check"
Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
Copy-Item -Recurse java_agent\tests\fixtures\test_project_java $tmp
& $py -m java_agent.main compile $tmp
Remove-Item -Recurse -Force $tmp
```

Resultado esperado: `"success": true` y `"return_code": 0`.

### test

`test` ejecuta `mvn -q clean verify` y necesita un proyecto Maven con `pom.xml`. El fixture `test_project_java` no tiene `pom.xml`, así que usa `demo-analyzer` en una copia temporal:

```powershell
$tmp = Join-Path $env:TEMP "java-agent-check-test"
Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
Copy-Item -Recurse java_agent\tests\fixtures\demo-analyzer $tmp
& $py -m java_agent.main test $tmp
Remove-Item -Recurse -Force $tmp
```

Resultado esperado: `"success": true` y `"return_code": 0`.

### ask

Requiere `OPENROUTER_API_KEY`. Cada llamada consume créditos.

```powershell
& $py -m java_agent.main ask "Responde solo con la palabra OK"
```

Resultado esperado: `"OK"`.

Con `--project-root`, el agente recibe la ruta del proyecto y, si existe, el contenido de `plan.json` de esa carpeta:

```powershell
& $py -m java_agent.main ask --project-root java_agent/tests/fixtures/test_project_java "Resume los code smells del proyecto"
```

## Verificación con SonarQube

Esta sección usa el proyecto de prueba de `java_agent\workspace\prueba-readme-sonar`. Su contenido se documenta en `workspace\prueba-readme-sonar\README.md`. Las claves `readme-demo-*` quedan guardadas en el servidor local.

### Preparación

1. Levanta SonarQube y PostgreSQL:

   ```powershell
   cd C:\Users\Usuario\Documents\Tesis\java_agent
   docker compose -f docker-compose.sonar.yml up -d
   ```

   Abre `http://localhost:9000`, cambia la contraseña de `admin` y genera un token. Guárdalo en `SONAR_TOKEN` dentro de `.env`.

2. Para los comandos de `mvn`, copia el token al entorno de la sesión. Estos comandos no leen `.env`:

   ```powershell
   cd C:\Users\Usuario\Documents\Tesis\java_agent
   $env:SONAR_TOKEN = ((Get-Content .env | Where-Object { $_ -match '^SONAR_TOKEN=' }) -replace '^SONAR_TOKEN=','').Trim('"',"'")
   ```

3. Cada proyecto que vaya a `verify`, `pipeline` o `pipeline-multi` necesita `pom.xml` con JaCoCo. `verify` lee la cobertura de `target\site\jacoco\jacoco.xml`. El `pom.xml` de la prueba incluye este plugin:

   ```xml
   <plugin>
       <groupId>org.jacoco</groupId>
       <artifactId>jacoco-maven-plugin</artifactId>
       <version>0.8.12</version>
       <executions>
           <execution>
               <goals><goal>prepare-agent</goal></goals>
           </execution>
           <execution>
               <id>report</id>
               <phase>test</phase>
               <goals><goal>report</goal></goals>
           </execution>
       </executions>
   </plugin>
   ```

### Paso 1: analizar el baseline

Desde `java_agent\workspace\prueba-readme-sonar\base`:

```powershell
cd C:\Users\Usuario\Documents\Tesis\java_agent\workspace\prueba-readme-sonar\base
mvn -q clean verify
mvn -q org.sonarsource.scanner.maven:sonar-maven-plugin:5.8.0.7211:sonar "-Dsonar.projectKey=readme-demo-base" "-Dsonar.host.url=http://localhost:9000" "-Dsonar.login=$env:SONAR_TOKEN"
```

Resultado esperado: ambos comandos terminan con código 0. La clave `readme-demo-base` aparece en SonarQube con su análisis completado.

**Espera a que el análisis termine** antes de seguir. El escáner devuelve el control antes de que SonarQube procese el informe. En la prueba, un `sonar-plan` ejecutado justo después devolvió métricas del análisis anterior. Si `sonar-plan` no muestra el hallazgo esperado, espera unos segundos y repite el paso 2.

### Paso 2: sonar-plan

Desde `C:\Users\Usuario\Documents\Tesis`:

```powershell
$t = "java_agent\workspace\prueba-readme-sonar"
& $py -m java_agent.main sonar-plan "$t\base\src\main\java\com\example\demo\service\CheckoutService.java" readme-demo-base --project-root "$t\base"
```

Resultado esperado: JSON con `baseline_metrics` (`cyclomatic_complexity: 4`, `code_smells_count: 1`, `test_coverage_pct: 66.7`) y un `refactoring_plan` con un paso `Remove Unused Parameter` sobre `montoExcedeLimite`. El comando escribe `base\plan.json`.

Si `refactoring_plan` está vacío, revisa que el análisis del paso 1 terminó. Si `sonar-plan` devuelve `404`, la clave no existe en el servidor.

### Paso 3: pipeline

Ejecuta el flujo sobre una copia nueva del baseline. Cada corrida necesita su propia copia, porque `pipeline` modifica el archivo:

```powershell
$t = "java_agent\workspace\prueba-readme-sonar"
Remove-Item -Recurse -Force "$t\pipeline" -ErrorAction SilentlyContinue
Copy-Item -Recurse "$t\base" "$t\pipeline"
Remove-Item -Recurse -Force "$t\pipeline\target" -ErrorAction SilentlyContinue
& $py -m java_agent.main pipeline "$t\pipeline" src\main\java\com\example\demo\service\CheckoutService.java readme-demo-base readme-demo-pipeline --model glm-4.5-air --results-log "$t\results.jsonl" --task-id readme-pipeline --repetition 1 > "$t\pipeline-output.json" 2>&1
```

Resultado esperado:

- `"status": "approved"`
- `"compile_success": true`, `"tests_success": true`, `"sonar_success": true`
- `"evaluation_category": "approved"`
- `"net_code_smells_removed": 1`
- `"backup"` con la ruta del respaldo

Se añade una línea a `results.jsonl`.

### Paso 4: pipeline-multi

Este comando modifica dos archivos en una sola llamada al Editor. El archivo `PedidoValidator.java` no tiene paso automático, así que el plan manual `plan-override.json` le agrega uno (`Extract Variable`). Las técnicas permitidas son `Extract Function`, `Introduce Parameter Object`, `Extract Variable`, `Inline Function`, `Encapsulate Variable` y `Rename Variable`.

Antes de ejecutar, guarda el override como UTF-8 **sin BOM**. `Set-Content -Encoding utf8` de Windows PowerShell 5.1 escribe un BOM y el comando falla con `Unexpected UTF-8 BOM`. Si necesitas crearlo a mano, usa el editor de VS Code o este comando:

```powershell
[IO.File]::WriteAllText((Resolve-Path "$t\plan-override.json"), (Get-Content "$t\plan-override.json" -Raw), (New-Object Text.UTF8Encoding($false)))
```

```powershell
$t = "java_agent\workspace\prueba-readme-sonar"
Remove-Item -Recurse -Force "$t\multi" -ErrorAction SilentlyContinue
Copy-Item -Recurse "$t\base" "$t\multi"
Remove-Item -Recurse -Force "$t\multi\target" -ErrorAction SilentlyContinue
& $py -m java_agent.main pipeline-multi "$t\multi" readme-demo-base readme-demo-multi src\main\java\com\example\demo\service\CheckoutService.java src\main\java\com\example\demo\validation\PedidoValidator.java --model glm-4.5-air --plan-override "$t\plan-override.json" --results-log "$t\results.jsonl" --task-id readme-multi --repetition 1 > "$t\multi-output.json" 2>&1
```

Resultado esperado:

- `"status": "approved"`, `"plan_mode": "enriched"`
- `"target_files"` con los dos archivos
- `"baseline_project_metrics"`: `cyclomatic_complexity: 30`, `cognitive_complexity: 19`, `code_smells_count: 2`, `test_coverage_pct: 78.0`
- `"compile_success": true`, `"tests_success": true`, `"sonar_success": true`
- `"net_code_smells_removed": 1`

### Paso 5: verify

`verify` compara métricas **a nivel de proyecto**, no de archivo. Por eso el argumento `before_metrics` usa las métricas de proyecto del baseline (`baseline_project_metrics` del paso 4), no las de `sonar-plan`.

La cadena JSON se escribe con `\"` dentro de las comillas dobles de PowerShell. Con comillas simples o sin escapar, PowerShell 5.1 quita las comillas y el comando falla con `Expecting property name enclosed in double quotes`.

```powershell
$t = "java_agent\workspace\prueba-readme-sonar"
& $py -m java_agent.main verify "$t\pipeline" readme-demo-verify "{\`"cyclomatic_complexity\`": 30.0, \`"cognitive_complexity\`": 19.0, \`"code_smells_count\`": 2, \`"sqale_index_minutes\`": 7.0, \`"test_coverage_pct\`": 78.0, \`"maintainability_rating\`": \`"1.0\`", \`"duplicated_lines_density\`": 0.0}" > "$t\verify-output.json" 2>&1
```

Resultado esperado: `"approved": true`, `"evaluation_category": "approved"`, `"metrics_scope": "project"`, `"reasons": []`.

Si ejecutas `verify` con métricas de archivo (por ejemplo, `cyclomatic_complexity: 4`), el resultado es `approved: false` con `category_2_review`. La comparación es entre valores de alcance distinto y no indica un fallo real del cambio.

### Limpieza

Para borrar las claves de prueba del servidor local:

```powershell
$tok = $env:SONAR_TOKEN
$h = @{ Authorization = "Basic " + [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes("$($tok):")) }
foreach ($k in "readme-demo-base","readme-demo-pipeline","readme-demo-multi","readme-demo-verify") {
    Invoke-RestMethod -Method Post -Headers $h -Uri "http://localhost:9000/api/projects/delete" -Body @{ project = $k }
}
```

Este comando borra los análisis de esas claves en el servidor. Los archivos de `workspace\prueba-readme-sonar` no se tocan.

## Pipeline multiagente: parámetros

`pipeline` ejecuta Analyzer → Editor → Verifier sobre un archivo. Si la verificación rechaza el cambio, restaura el archivo original desde el respaldo. `pipeline-multi` hace lo mismo sobre varios archivos con una sola llamada al Editor.

Requisitos: un análisis SonarQube previo con `baseline_project_key`, y una `result_project_key` distinta para la copia modificada. Usa una copia de trabajo independiente por corrida. El pipeline aborta si la carpeta ya contiene `metrics.json`, `rejected\` o `editor_raw\`.

Opciones comunes de ambos comandos:

| Opción | Valor por defecto | Descripción |
| --- | --- | --- |
| `--model` | primer modelo de `OPENROUTER_MODELS` | Modelo del Editor |
| `--temperature` | `0` | Rango 0 a 2 |
| `--max-tokens` | `8192` | Debe ser mayor que 0 |
| `--max-retries` | reintentos por defecto del SDK de OpenAI | Reintentos ante errores del proveedor |
| `--system-prompt-file` | prompt del Editor incluido | Ruta a un prompt alternativo |
| `--extra-body-json` | ninguno | Objeto JSON, o `@ruta.json` |
| `--task-id`, `--repetition` | ninguno | Identificadores para trazabilidad |
| `--results-log` | `java_agent\workspace\results.jsonl` | Registro append-only de corridas |

`pipeline-multi` acepta además `--plan-override ruta.json`. Ese archivo reemplaza el `refactoring_plan` de los archivos que liste en `file_plans`. Los demás archivos conservan el plan automático.

Cada corrida escribe `metrics.json` en la carpeta del proyecto. Ese archivo registra modelo, métricas, veredicto y rollback.

## Resolución de problemas

- **`ModuleNotFoundError: java_agent`**: ejecuta el comando desde `Tesis`, no desde `java_agent`.
- **`SonarQube no encontró el componente (404)`**: la `projectKey` no existe o el análisis Maven no terminó. Repite el paso 1 y espera a que termine.
- **`refactoring_plan` vacío**: el análisis todavía no está completo, o el código no tiene hallazgos que el planificador convierta en pasos.
- **`Unexpected UTF-8 BOM`**: el JSON se guardó con BOM. Guárdalo sin BOM como en el paso 4.
- **`Expecting property name enclosed in double quotes`**: PowerShell quitó las comillas del JSON. Escápalas como en el paso 5.
- **`javac` no encontrado**: instala un JDK y agrega su carpeta `bin` al `PATH`.
- **Error de autenticación con OpenRouter**: revisa `OPENROUTER_API_KEY` en `.env`. Si tienes variables de entorno antiguas, el `.env` del proyecto tiene prioridad.
