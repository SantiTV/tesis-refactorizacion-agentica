# Fixture multiarchivo: godclass-report (Cat. 3)

Fixture aislado y **curado** para probar refactorizaciones coordinadas con `pipeline-multi`
en la categoria estructural **Cat. 3: Descomposicion y Encapsulamiento**.

## Procedencia

Codigo **sintetico curado a mano** para esta tesis. No proviene de un repositorio real.
La procedencia y las decisiones de aislamiento estan en `source-provenance.json`.

## Estructura

- `ReportBuilder.java`: **God Class** deliberada con dos responsabilidades disjuntas:
  - Grupo A (estilo): `indent`, `separator`, `upperCaseTitle` usados solo por
    `formatTitle` y `formatLine`.
  - Grupo B (totales): `lines`, `runningTotal`, `lineCount` usados solo por
    `addLine`, `total` y `average`.
- `ReportLine.java`: colaborador auxiliar (descripcion + monto).

`ReportBuilderTest.java` ejercita ambos grupos de responsabilidades.

## Por que clasifica como Cat. 3

`classify_structure` del Analyzer registra evidencia de **Cat. 3** cuando una clase objetivo
tiene `LCOM4 >= 2` (umbral `LCOM4_DECOMPOSITION_THRESHOLD`) o campos publicos mutables.
`ReportBuilder` cumple ambas: los dos grupos de campos no comparten estado (LCOM4 alto) y
expone `indent`, `separator` y `upperCaseTitle` como campos publicos mutables.

## Smells plantados

- Baja cohesion (LCOM4 >= 2): grupos "estilo" y "totales" sin estado compartido.
- Campos publicos mutables: `indent`, `separator`, `upperCaseTitle`.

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
  -Dsonar.projectKey=godclass-report-multifile-baseline `
  -Dsonar.host.url=http://localhost:9000 `
  -Dsonar.login=$env:SONAR_TOKEN
```

`baseline-metrics.json` es solo informativo; la fuente de verdad es SonarQube. No rellenes
metricas ausentes con cero.

## Ejecucion con pipeline-multi

Crea una copia limpia por corrida y ejecuta desde la carpeta padre del paquete (`Tesis`):

```powershell
$run = "java_agent\workspace\experiments\godclass-report-glm45-r1"
Copy-Item -Recurse "java_agent\workspace\fixtures\godclass-report-multifile" $run
Remove-Item -Recurse -Force "$run\target" -ErrorAction SilentlyContinue
Remove-Item -Force "$run\baseline-metrics.json" -ErrorAction SilentlyContinue

python -m java_agent.main pipeline-multi `
  $run `
  godclass-report-multifile-baseline `
  godclass-report-multifile-glm45-r1 `
  src\main\java\com\example\report\ReportBuilder.java `
  src\main\java\com\example\report\ReportLine.java `
  --model z-ai/glm-4.5-air `
  --task-id godclass-report `
  --repetition 1
```

## Ejecucion con plan override

Si el analisis automatico devuelve `no_candidates`, usa el override controlado
(solo tecnicas del catalogo permitido: aqui `Encapsulate Variable` y `Extract Function`):

```powershell
python -m java_agent.main pipeline-multi `
  $run `
  godclass-report-multifile-baseline `
  godclass-report-multifile-glm45-override-r1 `
  src\main\java\com\example\report\ReportBuilder.java `
  src\main\java\com\example\report\ReportLine.java `
  --model z-ai/glm-4.5-air `
  --plan-override java_agent\workspace\fixtures\godclass-report-multifile\plan-override.json `
  --task-id godclass-report-override `
  --repetition 1
```

El override solo sustituye `refactoring_plan` y queda registrado con SHA-256 en
`metrics.json`. No cambia el quality gate.
