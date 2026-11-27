# Prueba documentada: sonar-plan, verify, pipeline y pipeline-multi

Esta carpeta contiene el proyecto de prueba que usa el README de `java_agent` para validar los comandos que dependen de SonarQube. Los comandos completos y sus resultados esperados están en `java_agent/README.md`, sección "Verificación con SonarQube".

## Contenido

| Ruta | Qué es |
| --- | --- |
| `base/` | Copia de `tests/fixtures/demo-analyzer` con JaCoCo añadido al `pom.xml`. Es el proyecto baseline. Clave SonarQube: `readme-demo-base`. |
| `base/plan.json` | Plan generado por `sonar-plan` sobre `base/`. |
| `pipeline/` | Copia de `base/` en la que `pipeline` aplica el cambio del Editor. Clave de resultado: `readme-demo-pipeline`. |
| `multi/` | Copia de `base/` para `pipeline-multi`. Clave de resultado: `readme-demo-multi`. |
| `plan-override.json` | Plan manual para `PedidoValidator.java`, usado en `pipeline-multi`. |
| `results.jsonl` | Registro append-only de las corridas de `pipeline` y `pipeline-multi`. |
| `*-output.json` | Salida JSON de cada comando. |

## Cambio controlado en `base`

`CheckoutService.java` tiene un método añadido para producir un hallazgo que el planificador puede convertir en un paso:

```java
public boolean montoExcedeLimite(Pedido pedido, String moneda) {
    return pedido.getMonto() > 5000.0;
}
```

SonarQube reporta el parámetro `moneda` como no usado (regla `S1172`). El planificador lo traduce a `Remove Unused Parameter`. Sin ese cambio, `sonar-plan` devuelve `refactoring_plan` vacío y `pipeline` responde `no_candidates`, que no ejercita el Editor ni el Verifier.

## Claves creadas en el servidor local

Estas claves quedan guardadas en el SonarQube local:

- `readme-demo-base`
- `readme-demo-pipeline`
- `readme-demo-multi`
- `readme-demo-verify`

Para borrarlas, consulta la sección "Limpieza" del README de `java_agent`.

## Resultados verificados

Fecha de la última ejecución: 26/11/2026. Modelo del Editor: `glm-4.5-air`.

| Comando | Resultado |
| --- | --- |
| `sonar-plan` sobre `base` | `code_smells_count: 1`, `cyclomatic_complexity: 4`, `test_coverage_pct: 66.7`, plan con 1 paso `Remove Unused Parameter`. |
| `pipeline` sobre `pipeline/` | `status: approved`, `net_code_smells_removed: 1`, compilación, pruebas y Sonar en `true`. |
| `pipeline-multi` sobre `multi/` | `status: approved`, `plan_mode: enriched`, `net_code_smells_removed: 1`. |
| `verify` sobre `pipeline/` | `approved: true`, `evaluation_category: approved`, `metrics_scope: project`. |
