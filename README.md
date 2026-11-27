# Tesis: refactorización agéntica de código Java

Repositorio con el material de la tesis: el agente que propone y aplica refactorizaciones sobre proyectos Java, las herramientas de análisis estático que usa, los fixtures de prueba, las corridas del lote final, los scripts que calculan las cifras y la plantilla LaTeX del documento.

## Contenido

- `agent/`, `core/`, `tools/`, `main.py`, `config.py`: código del agente, con análisis de Java (tree-sitter), planificación, edición, verificación con SonarQube, RefactoringMiner y pruebas.
- `tests/`: suite de pruebas (pytest) y fixtures pequeños (`demo-analyzer`, `refactor-lab`, `test_project_java`).
- `workspace/fixtures/`: los cuatro proyectos de las categorías 1 a 4 de la tesis.
- `workspace/experiments/`: 56 corridas del lote vigente, con `metrics.json`, `plan.json`, `source-provenance.json`, registros del Editor (`editor_raw/`), `rejected/`, `.java_agent_backups/` y el `*-stdout.json` de cada corrida.
- `workspace/benchmark/`: scripts de comparación y verificación usados para las corridas.
- `scripts/`: scripts que calculan las tablas y el análisis cualitativo de los resultados.
- `docs/`: informes citados en la tesis y el README original del agente (`docs/README-agente.md`).
- `thesis-template/`: fuentes LaTeX de la tesis (capítulos, bibliografía, figuras).

## Requisitos

- Python 3.13 (versión usada en el desarrollo) y las dependencias de `requirements.txt`.
- Para ejecutar el agente sobre los proyectos Java de los fixtures, hacen falta JDK y Maven.
- Para compilar la tesis: una distribución de LaTeX con `pdflatex` y `bibtex`.

## Reproducir las pruebas

Los módulos de prueba importan el paquete como `java_agent`. Por eso, la carpeta local debe llamarse `java_agent`:

```powershell
git clone https://github.com/SantiTV/tesis-refactorizacion-agentica.git java_agent
cd java_agent
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
python -m pytest tests -q
```

En Linux o macOS, activa el entorno con `source .venv/bin/activate`.

## Compilar la tesis

```powershell
cd thesis-template
pdflatex main.tex
bibtex main
pdflatex main.tex
pdflatex main.tex
```

## Corridas del agente

Ejecutar el agente requiere dos servicios externos que este repositorio no incluye:

- Una instancia de SonarQube. El archivo `docker-compose.sonar.yml` levanta una local.
- Una clave de API de OpenRouter, para los modelos de lenguaje.

Copia `.env.example` a `.env` y completa los valores. `.env` no se versiona. Los detalles de uso del agente están en `docs/README-agente.md`.

Los scripts de `scripts/` leen `workspace/experiments/` para recalcular las cifras de la tesis sin volver a ejecutar las corridas. Tienen rutas absolutas del equipo de desarrollo, así que hay que cambiar la variable de ruta base antes de usarlos.

## Qué no se publica y por qué

- Corridas inválidas, piloto, de versiones anteriores del agente (v1 y v2) y de modelos que no forman parte del análisis final. Su criterio de exclusión se explica en la tesis. Se publican solo las 56 corridas del lote vigente.
- Carpetas de trabajo, borradores, notas internas y el historial de agentes de desarrollo.
- Corridas con modelos ajenos al análisis, fixtures experimentales y registros de ejecución (`*-runner.log`).
- Archivos generados: PDF de la tesis, archivos auxiliares de LaTeX, `target/`, `.m2/` y cachés de Python. Se reconstruyen con los comandos de arriba.
- Credenciales: `.env` y cualquier token. Solo se publica `.env.example`, sin valores.

## Licencia

Pendiente de definir. Hasta entonces, el contenido no tiene licencia de reutilización explícita.
