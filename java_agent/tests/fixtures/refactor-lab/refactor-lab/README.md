# refactor-lab

Proyecto Java 17 / Maven **autocontenido** usado como fixture para probar el pipeline
**Analyzer -> Editor -> Verifier** del agente. Contiene problemas de diseno *intencionales*
(el codigo compila y todos los tests pasan); no deben corregirse de antemano.

Sin frameworks externos (solo JUnit Jupiter 5 en scope `test`), sin red, sin base de datos y sin secretos.

## Requisitos

- JDK 17 o superior (el proyecto compila con `--release 17`)
- Maven 3.8+

## Comandos

```bash
# Compilar
mvn clean compile

# Ejecutar tests (Surefire + JUnit 5)
mvn clean test

# Compilar, probar y generar cobertura JaCoCo
mvn clean verify
```

Tras `mvn clean verify` se genera:

- `target/site/jacoco/jacoco.xml` (importable en SonarQube)
- `target/site/jacoco/index.html` (informe HTML)

## Analisis en SonarQube 9.9

Con un servidor SonarQube 9.9 en marcha y un token de usuario (nunca lo guardes en el repositorio):

```bash
export SONAR_HOST_URL=http://localhost:9000
export SONAR_TOKEN=<tu-token>

mvn clean verify org.sonarsource.scanner.maven:sonar-maven-plugin:3.9.1.2184:sonar \
  -Dsonar.host.url="$SONAR_HOST_URL" \
  -Dsonar.login="$SONAR_TOKEN"
```

(En SonarQube 9.9 el parametro de autenticacion es `sonar.login`; `sonar.token` es de 10.x.)

La ruta del informe de cobertura ya esta configurada en `pom.xml`
(`sonar.coverage.jacoco.xmlReportPaths=target/site/jacoco/jacoco.xml`).
Alternativa con SonarScanner CLI: `mvn clean verify && sonar-scanner -Dsonar.host.url=... -Dsonar.login=...`
(usa `sonar-project.properties`).

## Estructura

Paquete base: `com.example.refactorlab`

| Clase | Paquete | Oportunidad de refactorizacion |
|-------|---------|--------------------------------|
| `PricingService` | `pricing` | Extract Function (complejidad ciclomatica/cognitiva alta) |
| `TaxCalculator` | `tax` | Introduce Parameter Object (8 parametros) |
| `DiscountPolicy` | `discount` | Extract Variable (condicion larga y numeros magicos) |
| `CustomerProfile` (+ `CustomerService`, `CustomerExporter`) | `customer` | Encapsulate Variable (campos publicos mutables) |
| `LegacyFormatter` | `format` | Rename / Inline (nombres pobres y delegacion trivial) |

## Notas para el Verifier

- Los tests solo usan la API publica observable; no dependen de nombres de variables locales,
  parametros ni de la estructura interna de los metodos.
- Los tests de `customer` no leen ni escriben los campos de `CustomerProfile` directamente, por lo que
  siguen valiendo tras encapsularlos.
- Comportamiento 100 % determinista (sin aleatoriedad, fechas ni I/O).
