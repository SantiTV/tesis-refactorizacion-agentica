# Fixture multiarchivo: inheritance-shapes (Cat. 1)

Fixture aislado y **curado** para probar refactorizaciones coordinadas con `pipeline-multi`
en la categoria estructural **Cat. 1: Jerarquia y Herencia**.

## Procedencia

Codigo **sintetico curado a mano** para esta tesis. No proviene de un repositorio real.
La procedencia y las decisiones de aislamiento estan en `source-provenance.json`.

## Estructura

Tres clases relacionadas por herencia:

- `Shape.java`: clase base **abstracta** con `area()` y `perimeter()` abstractos y un metodo
  `classify()` con condicionales anidados (complejidad plantada).
- `Rectangle.java`: subclase concreta.
- `Circle.java`: subclase concreta.

`ShapeHierarchyTest.java` ejercita las subclases y todas las ramas de `classify()`.

## Por que clasifica como Cat. 1

`classify_structure` del Analyzer etiqueta el escenario segun la estructura. Aqui las clases
objetivo tienen relaciones `extends` (Rectangle/Circle heredan de Shape) y una clase
abstracta, que es exactamente la evidencia que el Analyzer registra para
**Cat. 1: Jerarquia y Herencia**.

## Smell plantado

- Complejidad cognitiva y ciclomatica elevada en `Shape.classify()` por los condicionales
  anidados. Deja margen para que el gate acepte una mejora (p. ej. `Extract Function`) sin
  tocar la API publica ni la jerarquia.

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
  -Dsonar.projectKey=inheritance-shapes-multifile-baseline `
  -Dsonar.host.url=http://localhost:9000 `
  -Dsonar.login=$env:SONAR_TOKEN
```

`baseline-metrics.json` es solo informativo; la fuente de verdad es SonarQube. No rellenes
metricas ausentes con cero.

## Ejecucion con pipeline-multi

Crea una copia limpia por corrida (no reutilices esta carpeta base) y ejecuta desde la
carpeta padre del paquete (`Tesis`):

```powershell
$run = "java_agent\workspace\experiments\inheritance-shapes-glm45-r1"
Copy-Item -Recurse "java_agent\workspace\fixtures\inheritance-shapes-multifile" $run
Remove-Item -Recurse -Force "$run\target" -ErrorAction SilentlyContinue
Remove-Item -Force "$run\baseline-metrics.json" -ErrorAction SilentlyContinue

python -m java_agent.main pipeline-multi `
  $run `
  inheritance-shapes-multifile-baseline `
  inheritance-shapes-multifile-glm45-r1 `
  src\main\java\com\example\shapes\Shape.java `
  src\main\java\com\example\shapes\Rectangle.java `
  src\main\java\com\example\shapes\Circle.java `
  --model z-ai/glm-4.5-air `
  --task-id inheritance-shapes `
  --repetition 1
```

## Ejecucion con plan override

Si el analisis automatico devuelve `no_candidates`, usa el override controlado
(solo tecnicas del catalogo permitido):

```powershell
python -m java_agent.main pipeline-multi `
  $run `
  inheritance-shapes-multifile-baseline `
  inheritance-shapes-multifile-glm45-override-r1 `
  src\main\java\com\example\shapes\Shape.java `
  src\main\java\com\example\shapes\Rectangle.java `
  src\main\java\com\example\shapes\Circle.java `
  --model z-ai/glm-4.5-air `
  --plan-override java_agent\workspace\fixtures\inheritance-shapes-multifile\plan-override.json `
  --task-id inheritance-shapes-override `
  --repetition 1
```

El override solo sustituye `refactoring_plan` y queda registrado con SHA-256 en
`metrics.json`. No cambia el quality gate.
