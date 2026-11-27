from pathlib import Path

from java_agent.core.analysis import JavaStaticAnalyzer
from java_agent.core.analysis.planner import build_refactoring_plan
from java_agent.core.analysis.sonarqube import SonarQubeClient
from java_agent.core.io import JavaFileLoader


def list_java_files(project_root: str) -> list[str]:
    return [str(path) for path in JavaFileLoader().find_java_files(project_root)]


def read_java_file(path: str) -> dict:
    content = JavaFileLoader().read_java_file(path)
    if content is None:
        raise ValueError(f"No se pudo leer el archivo: {path}")
    return {"path": str(Path(path)), "content": content}


def analyze_file(path: str) -> dict:
    loader = JavaFileLoader()
    content = loader.read_java_file(path)
    if content is None:
        raise ValueError(f"No se pudo leer el archivo: {path}")
    return JavaStaticAnalyzer().analyze(path, content).to_dict()


def analyze_project(project_root: str) -> list[dict]:
    """Analiza todos los archivos Java válidos de un proyecto."""
    loader = JavaFileLoader()
    analyzer = JavaStaticAnalyzer()
    return [
        analyzer.analyze(path, content).to_dict()
        for path in loader.find_java_files(project_root)
        if (content := loader.read_java_file(path)) is not None
    ]


def fetch_sonar_metrics(project_key: str, base_url: str | None = None) -> dict:
    return SonarQubeClient(base_url=base_url).report(project_key)


def generate_refactoring_plan(path: str, project_key: str, base_url: str | None = None) -> dict:
    source_path = Path(path)
    if not source_path.is_file():
        raise FileNotFoundError(
            f"No existe el archivo Java local: {path}. "
            "Usa la ruta real del proyecto analizado y ejecuta el scanner antes de pedir el plan."
        )
    absolute_path = source_path.resolve()
    project_root = next((parent for parent in (absolute_path.parent, *absolute_path.parents) if (parent / "pom.xml").is_file()), None)
    component_path = absolute_path.relative_to(project_root).as_posix() if project_root else source_path.as_posix()
    report = SonarQubeClient(base_url=base_url).report(project_key, component=f"{project_key}:{component_path}")
    return build_refactoring_plan(path, report, source=JavaFileLoader().read_java_file(source_path)).model_dump()
