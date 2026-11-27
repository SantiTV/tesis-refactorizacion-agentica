"""Grafo de dependencias entre clases de un proyecto Java usando ``jdeps`` sobre bytecode.

Flujo: compilar el proyecto (``mvn test-compile`` o ``gradle compileJava``), ejecutar
``jdeps -verbose:class -filter:none`` sobre las clases de producción y traducir las
dependencias de clase a dependencias entre archivos fuente.

Limitación importante: ``jdeps`` informa dependencias a nivel de CLASE (qué clase usa a qué
otra), no los puntos de llamada (método y línea). Los archivos que dependen de un objetivo
sirven como contexto de llamada, pero no se localizan los *call sites* exactos.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

JDEPS_FLAGS = ("-verbose:class", "-filter:none")
COMPILE_TIMEOUT_SECONDS = 300
JDEPS_TIMEOUT_SECONDS = 120
_EDGE_LINE = re.compile(r"^\s{3}(\S+)\s+->\s+(\S+)\s+(.+?)\s*$")
_IGNORED_SOURCE_ROOT_PARTS = {"target", "build", "out", ".git", "node_modules"}


class DependencyAnalysisError(RuntimeError):
    """No fue posible construir el grafo de dependencias."""


@dataclass(frozen=True)
class DependencyGraph:
    class_edges: dict[str, frozenset[str]]
    class_to_file: dict[str, str]
    file_edges: dict[str, frozenset[str]]
    unmapped_classes: tuple[str, ...] = ()
    tool_version: str | None = None
    classes_dir: str | None = None

    def dependents_of(self, files: set[str] | list[str]) -> list[str]:
        """Archivos fuera de ``files`` que dependen de alguno de ellos (quién los llama)."""
        targets = set(files)
        return sorted(
            source
            for source, dependencies in self.file_edges.items()
            if source not in targets and dependencies & targets
        )

    def dependencies_of(self, files: set[str] | list[str]) -> list[str]:
        """Archivos fuera de ``files`` de los que dependen (qué usan)."""
        targets = set(files)
        found: set[str] = set()
        for source in targets:
            found.update(self.file_edges.get(source, frozenset()))
        return sorted(found - targets)

    def context_files(self, files: set[str] | list[str]) -> list[str]:
        """Contexto de solo lectura: llamadores y dependencias directas de los objetivos."""
        return sorted(set(self.dependents_of(files)) | set(self.dependencies_of(files)))

    def edges_among(self, files: set[str] | list[str]) -> list[tuple[str, str]]:
        """Aristas archivo -> archivo entre los propios objetivos."""
        targets = set(files)
        return sorted(
            (source, target)
            for source in targets
            for target in self.file_edges.get(source, frozenset())
            if target in targets
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": "jdeps",
            "tool_version": self.tool_version,
            "granularity": "class",
            "classes_dir": self.classes_dir,
            "file_edges": {
                source: sorted(targets)
                for source, targets in sorted(self.file_edges.items())
                if targets
            },
            "unmapped_classes": list(self.unmapped_classes),
        }


# ---------------------------------------------------------------------------
# Compilación previa
# ---------------------------------------------------------------------------

def _maven() -> str | None:
    return shutil.which("mvn.cmd") or shutil.which("mvn")


def compile_command(project_root: Path) -> list[str]:
    """Comando de compilación previo al análisis de bytecode."""
    maven = _maven()
    if (project_root / "pom.xml").is_file() and maven:
        return [maven, "-q", "test-compile"]
    wrapper_names = ("gradlew.bat", "gradlew") if os.name == "nt" else ("gradlew",)
    for name in wrapper_names:
        if (project_root / name).is_file():
            return [str(project_root / name), "compileJava"]
    gradle_files = ("build.gradle", "build.gradle.kts")
    if any((project_root / name).is_file() for name in gradle_files) and shutil.which("gradle"):
        return ["gradle", "compileJava"]
    raise DependencyAnalysisError(
        f"No se encontró Maven (con pom.xml) ni Gradle para compilar {project_root}."
    )


def compile_project(project_root: Path, timeout: int = COMPILE_TIMEOUT_SECONDS) -> None:
    command = compile_command(project_root)
    try:
        completed = subprocess.run(
            command, cwd=project_root, capture_output=True, text=True, timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DependencyAnalysisError(
            f"La compilación previa al análisis falló ({' '.join(command)}): {error}"
        ) from error
    if completed.returncode != 0:
        tail = (completed.stdout + completed.stderr).strip()[-1500:]
        raise DependencyAnalysisError(
            f"La compilación previa al análisis falló ({' '.join(command)}). {tail}"
        )


def find_classes_dir(project_root: Path) -> Path:
    for relative in ("target/classes", "build/classes/java/main"):
        candidate = project_root / relative
        if candidate.is_dir() and any(candidate.rglob("*.class")):
            return candidate
    raise DependencyAnalysisError(
        f"No se encontraron clases compiladas (target/classes o build/classes/java/main) en {project_root}."
    )


# ---------------------------------------------------------------------------
# jdeps
# ---------------------------------------------------------------------------

def resolve_jdeps() -> str:
    """Prefiere el JDK de JAVA_HOME; el ``java`` del PATH puede ser un JDK antiguo."""
    names = ("jdeps.exe", "jdeps") if os.name == "nt" else ("jdeps",)
    java_home = os.getenv("JAVA_HOME")
    if java_home:
        for name in names:
            candidate = Path(java_home) / "bin" / name
            if candidate.is_file():
                return str(candidate)
    found = shutil.which("jdeps")
    if found:
        return found
    raise DependencyAnalysisError(
        "No se encontró 'jdeps'. Define JAVA_HOME apuntando a un JDK (no un JRE) o añádelo al PATH."
    )


def jdeps_version(jdeps: str) -> str | None:
    try:
        completed = subprocess.run(
            [jdeps, "--version"], capture_output=True, text=True, timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = (completed.stdout or completed.stderr).strip()
    return text if completed.returncode == 0 and text else None


def run_jdeps(classes_dir: Path, jdeps: str | None = None) -> str:
    executable = jdeps or resolve_jdeps()
    command = [executable, *JDEPS_FLAGS, "-cp", str(classes_dir), str(classes_dir)]
    try:
        completed = subprocess.run(
            command, capture_output=True, text=True, timeout=JDEPS_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise DependencyAnalysisError(f"jdeps no pudo ejecutarse: {error}") from error
    if completed.returncode != 0:
        raise DependencyAnalysisError(
            f"jdeps terminó con código {completed.returncode}: "
            f"{(completed.stderr or completed.stdout).strip()[-800:]}"
        )
    return completed.stdout


def parse_jdeps_output(output: str, archive_labels: set[str]) -> dict[str, set[str]]:
    """Convierte la salida de ``-verbose:class`` en aristas clase -> clase internas.

    ``jdeps`` etiqueta cada dependencia con el nombre del archivo que la contiene. Las
    dependencias internas llevan el nombre del directorio de clases analizado; las de la
    plataforma llevan ``java.base`` u otros módulos y se descartan.
    """
    edges: dict[str, set[str]] = {}
    for line in output.splitlines():
        match = _EDGE_LINE.match(line)
        if match is None:
            continue
        source, target, archive = match.groups()
        edges.setdefault(source, set())
        if archive in archive_labels and target != source:
            edges[source].add(target)
    return edges


# ---------------------------------------------------------------------------
# Mapeo clase -> archivo fuente
# ---------------------------------------------------------------------------

def source_roots(project_root: Path) -> list[Path]:
    roots: list[Path] = []
    for candidate in sorted(project_root.rglob("main/java")):
        relative = candidate.relative_to(project_root).parts
        if candidate.parent.name != "main" or candidate.parent.parent.name != "src":
            continue
        if any(part in _IGNORED_SOURCE_ROOT_PARTS for part in relative):
            continue
        roots.append(candidate)
    return roots


def map_classes_to_files(
    project_root: Path,
    class_names: set[str],
) -> tuple[dict[str, str], list[str]]:
    """Asocia cada clase con su archivo por convención paquete/Clase.java."""
    roots = source_roots(project_root)
    mapping: dict[str, str] = {}
    unmapped: list[str] = []
    for name in sorted(class_names):
        top_level = name.split("$", 1)[0]
        relative_source = Path(*top_level.split(".")).with_suffix(".java")
        for root in roots:
            candidate = root / relative_source
            if candidate.is_file():
                mapping[name] = candidate.relative_to(project_root).as_posix()
                break
        else:
            unmapped.append(name)
    return mapping, unmapped


# ---------------------------------------------------------------------------
# API principal
# ---------------------------------------------------------------------------

def graph_from_jdeps_output(
    project_root: Path,
    output: str,
    classes_dir: Path,
    tool_version: str | None = None,
) -> DependencyGraph:
    class_edges = parse_jdeps_output(output, {classes_dir.name})
    all_classes = set(class_edges)
    for targets in class_edges.values():
        all_classes.update(targets)
    class_to_file, unmapped = map_classes_to_files(project_root, all_classes)

    file_edges: dict[str, set[str]] = {}
    for source, targets in class_edges.items():
        source_file = class_to_file.get(source)
        if source_file is None:
            continue
        bucket = file_edges.setdefault(source_file, set())
        for target in targets:
            target_file = class_to_file.get(target)
            if target_file is not None and target_file != source_file:
                bucket.add(target_file)
    return DependencyGraph(
        class_edges={source: frozenset(targets) for source, targets in class_edges.items()},
        class_to_file=class_to_file,
        file_edges={source: frozenset(targets) for source, targets in file_edges.items()},
        unmapped_classes=tuple(unmapped),
        tool_version=tool_version,
        classes_dir=classes_dir.relative_to(project_root).as_posix()
        if classes_dir.is_relative_to(project_root)
        else str(classes_dir),
    )


def build_dependency_graph(
    project_root: str | Path,
    *,
    compile_first: bool = True,
    jdeps: str | None = None,
) -> DependencyGraph:
    """Compila (si procede), ejecuta jdeps con ``-filter:none`` y devuelve el grafo."""
    root = Path(project_root).resolve()
    if compile_first:
        compile_project(root)
    classes_dir = find_classes_dir(root)
    executable = jdeps or resolve_jdeps()
    output = run_jdeps(classes_dir, executable)
    return graph_from_jdeps_output(root, output, classes_dir, jdeps_version(executable))
