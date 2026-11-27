# Fixture multiarchivo: crossmodule-api (Cat. 4)

Fixture aislado y **curado** para probar refactorizaciones coordinadas con `pipeline-multi`
en la categoria estructural **Cat. 4: Reescritura de API Cross-Module**.

## Procedencia

Codigo **sintetico curado a mano** para esta tesis. No proviene de un repositorio real.
La procedencia y las decisiones de aislamiento estan en `source-provenance.json`.

## Estructura

Dos paquetes para forzar el acoplamiento cross-module:

- `com.example.pricing.PricingService`: expone la API publica `quote(...)` (con muchos
  parametros sueltos y descuentos escalonados anidados).
- `com.example.pricing.PricingRequest`: objeto de solicitud parte de la API publica.
- `com.example.checkout.CheckoutController`: **call site en otro paquete**, consumidor
  directo de `PricingService` y `PricingRequest`.

`CheckoutControllerTest.java` ejercita la API a traves del call site de checkout.

## Por que clasifica como Cat. 4

`classify_structure` del Analyzer registra evidencia de **Cat. 4** cuando existen call sites
(dependents) que usan la API publica de las clases objetivo. Aqui los objetivos
(`PricingService`, `PricingRequest`) viven en `com.example.pricing` y su consumidor
(`CheckoutController`) vive en `com.example.checkout`. Cualquier cambio en la firma publica
de `quote` obliga a actualizar el call site en el otro paquete: eso es reescritura de API
cross-module.

## Smells plantados

- Metodo con demasiados parametros: `PricingService.quote(String, int, double, double, boolean)`.
- Complejidad por descuentos escalonados anidados en `quote`.

## Nota sobre los objetivos del refactor

Los `target_files` son las clases de `pricing` (la API). `CheckoutController` se envia como
**contexto de solo lectura** (dependent/call site): el Editor no debe devolverlo como archivo
modificado salvo que el contrato lo incluya explicitamente como objetivo. Si el refactor
cambia la firma publica, el plan debe exigir la actualizacion coherente de los call sites.

## Validacion local

Desde la raiz del fixture:

```powershell
$env:JAVA_HOME="C:\Program Files\Java\jdk-22"
$env:Path="C:\ProgramData\chocolatey\lib\maven\apache-maven-3.10.0\bin;$env:JAVA_HOME\bin;$env:Path"
mvn -q clean verify
```

Debe compilar, ejecutar los tests y crear `target/site/jacoco/jacoco.xml`.

## Baseline SonarQube

Antes de `pipeline-multi`, genera la baseline del proyecto completo:

```powershell
$env:SONAR_TOKEN="tu-token-sonarqube"
mvn -q org.sonarsource.scanner.maven:sonar-maven-plugin:5.8.0.7211:sonar `
  -Dsonar.projectKey=crossmodule-api-multifile-baseline `
  -Dsonar.host.url=http://localhost:9000 `
  -Dsonar.login=$env:SONAR_TOKEN
```

`baseline-metrics.json` es solo informativo; la fuente de verdad es SonarQube. No rellenes
metricas ausentes con cero.

## Ejecucion con pipeline-multi

Crea una copia limpia por corrida y ejecuta desde la carpeta padre del paquete (`Tesis`).
Pasa como argumentos posicionales solo las rutas objetivo (la API de pricing); el call site
de checkout lo adjunta el Analyzer como contexto:

```powershell
$run = "java_agent\workspace\experiments\crossmodule-api-glm45-r1"
Copy-Item -Recurse "java_agent\workspace\fixtures\crossmodule-api-multifile" $run
Remove-Item -Recurse -Force "$run\target" -ErrorAction SilentlyContinue
Remove-Item -Force "$run\baseline-metrics.json" -ErrorAction SilentlyContinue

python -m java_agent.main pipeline-multi `
  $run `
  crossmodule-api-multifile-baseline `
  crossmodule-api-multifile-glm45-r1 `
  src\main\java\com\example\pricing\PricingService.java `
  src\main\java\com\example\pricing\PricingRequest.java `
  --model z-ai/glm-4.5-air `
  --task-id crossmodule-api `
  --repetition 1
```

## Ejecucion con plan override

Si el analisis automatico devuelve `no_candidates`, usa el override controlado
(solo tecnicas del catalogo permitido: aqui `Introduce Parameter Object` y `Extract Function`):

```powershell
python -m java_agent.main pipeline-multi `
  $run `
  crossmodule-api-multifile-baseline `
  crossmodule-api-multifile-glm45-override-r1 `
  src\main\java\com\example\pricing\PricingService.java `
  src\main\java\com\example\pricing\PricingRequest.java `
  --model z-ai/glm-4.5-air `
  --plan-override java_agent\workspace\fixtures\crossmodule-api-multifile\plan-override.json `
  --task-id crossmodule-api-override `
  --repetition 1
```

El paso `Introduce Parameter Object` que nombra el metodo `quote` relaja la preservacion de
esa firma concreta (ver `build_preservation_constraints`), de modo que el Editor puede
reescribir la API; las demas firmas publicas se conservan. El override queda registrado con
SHA-256 en `metrics.json` y no cambia el quality gate.
