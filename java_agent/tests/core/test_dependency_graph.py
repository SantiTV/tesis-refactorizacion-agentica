import os
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from java_agent.core.analysis import dependency_graph as dg
from java_agent.core.analysis.dependency_graph import (
    DependencyAnalysisError,
    DependencyGraph,
    build_dependency_graph,
    graph_from_jdeps_output,
    map_classes_to_files,
    parse_jdeps_output,
)

# Formato real de `jdeps -verbose:class -filter:none -cp classes classes` (JDK 22).
JDEPS_SAMPLE = """\
classes -> java.base
   com.acme.Service                                   -> com.acme.Repo                                      classes
   com.acme.Service                                   -> com.acme.Repo$Entry                                classes
   com.acme.Service                                   -> java.lang.Object                                   java.base
   com.acme.Service                                   -> java.util.List                                     java.base
   com.acme.Repo                                      -> java.lang.Object                                   java.base
   com.acme.Repo$Entry                                -> com.acme.Repo                                      classes
   com.acme.Marker                                    -> com.acme.Marker                                    classes
   com.acme.Cli                                       -> com.acme.Marker                                    classes
   com.acme.Cli                                       -> org.missing.Thing                                  not found
"""


def _write(root: Path, relative: str, content: str = "class X {}") -> None:
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def test_parse_jdeps_output_keeps_only_internal_edges_and_drops_self_edges():
    edges = parse_jdeps_output(JDEPS_SAMPLE, {"classes"})

    assert edges["com.acme.Service"] == {"com.acme.Repo", "com.acme.Repo$Entry"}
    assert edges["com.acme.Repo$Entry"] == {"com.acme.Repo"}
    assert edges["com.acme.Repo"] == set()
    assert edges["com.acme.Marker"] == set()
    assert edges["com.acme.Cli"] == {"com.acme.Marker"}


def test_marker_class_without_outgoing_edges_is_still_a_valid_target(tmp_path):
    _write(tmp_path, "src/main/java/com/acme/Cli.java")
    _write(tmp_path, "src/main/java/com/acme/Marker.java")
    output = (
        "classes -> java.base\n"
        "   com.acme.Cli      -> java.lang.Object      java.base\n"
        "   com.acme.Cli      -> com.acme.Marker       classes\n"
    )
    classes = tmp_path / "target" / "classes"
    classes.mkdir(parents=True)

    graph = graph_from_jdeps_output(tmp_path, output, classes)

    assert graph.file_edges["src/main/java/com/acme/Cli.java"] == {
        "src/main/java/com/acme/Marker.java"
    }


def test_map_classes_to_files_handles_inner_classes_and_reports_unmapped(tmp_path):
    _write(tmp_path, "src/main/java/com/acme/Repo.java")
    _write(tmp_path, "mod-b/src/main/java/org/other/Util.java")

    mapping, unmapped = map_classes_to_files(
        tmp_path, {"com.acme.Repo", "com.acme.Repo$Entry", "org.other.Util", "com.acme.Ghost"}
    )

    assert mapping["com.acme.Repo$Entry"] == "src/main/java/com/acme/Repo.java"
    assert mapping["org.other.Util"] == "mod-b/src/main/java/org/other/Util.java"
    assert unmapped == ["com.acme.Ghost"]


def test_source_roots_ignore_build_output_directories(tmp_path):
    _write(tmp_path, "src/main/java/com/acme/Real.java")
    _write(tmp_path, "target/generated/src/main/java/com/acme/Generated.java")

    mapping, unmapped = map_classes_to_files(tmp_path, {"com.acme.Real", "com.acme.Generated"})

    assert "com.acme.Real" in mapping
    assert unmapped == ["com.acme.Generated"]


def test_graph_neighbors_distinguish_callers_from_dependencies():
    a, b, c, d = "A.java", "B.java", "C.java", "D.java"
    graph = DependencyGraph(
        class_edges={},
        class_to_file={},
        file_edges={
            a: frozenset({b}),
            b: frozenset({c}),
            d: frozenset({a}),
        },
    )

    assert graph.dependents_of([b]) == [a]
    assert graph.dependencies_of([b]) == [c]
    assert graph.context_files([b]) == [a, c]
    assert graph.context_files([a, b]) == [c, d]
    assert graph.edges_among([a, b, c]) == [(a, b), (b, c)]
    assert graph.context_files([a, b, c, d]) == []


def test_graph_to_dict_is_serializable_and_omits_empty_adjacency():
    graph = DependencyGraph(
        class_edges={},
        class_to_file={},
        file_edges={"A.java": frozenset({"B.java"}), "B.java": frozenset()},
        tool_version="22.0.2",
        classes_dir="target/classes",
    )

    data = graph.to_dict()

    assert data["file_edges"] == {"A.java": ["B.java"]}
    assert data["granularity"] == "class"
    assert data["tool_version"] == "22.0.2"


def test_compile_command_prefers_maven_for_pom_projects(tmp_path, monkeypatch):
    (tmp_path / "pom.xml").write_text("<project/>", encoding="utf-8")
    monkeypatch.setattr(dg.shutil, "which", lambda name: "C:/mvn.cmd" if name == "mvn.cmd" else None)

    assert dg.compile_command(tmp_path) == ["C:/mvn.cmd", "-q", "test-compile"]


def test_compile_command_uses_gradle_compile_java(tmp_path, monkeypatch):
    (tmp_path / "build.gradle").write_text("", encoding="utf-8")
    monkeypatch.setattr(dg.shutil, "which", lambda name: "C:/gradle.bat" if name == "gradle" else None)

    assert dg.compile_command(tmp_path) == ["gradle", "compileJava"]


def test_compile_command_fails_clearly_without_build_tool(tmp_path, monkeypatch):
    monkeypatch.setattr(dg.shutil, "which", lambda name: None)

    with pytest.raises(DependencyAnalysisError, match="Maven"):
        dg.compile_command(tmp_path)


def test_compile_failure_is_reported_with_build_output(tmp_path, monkeypatch):
    (tmp_path / "pom.xml").write_text("<project/>", encoding="utf-8")
    monkeypatch.setattr(dg.shutil, "which", lambda name: "mvn")
    monkeypatch.setattr(
        dg.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=1, stdout="", stderr="COMPILATION ERROR"),
    )

    with pytest.raises(DependencyAnalysisError, match="COMPILATION ERROR"):
        dg.compile_project(tmp_path)


def test_build_graph_compiles_before_analysis(tmp_path, monkeypatch):
    order: list[str] = []
    classes = tmp_path / "target" / "classes"

    def fake_compile(root):
        order.append("compile")
        classes.mkdir(parents=True)
        (classes / "A.class").write_bytes(b"x")

    monkeypatch.setattr(dg, "compile_project", fake_compile)
    monkeypatch.setattr(dg, "resolve_jdeps", lambda: "jdeps")
    monkeypatch.setattr(dg, "jdeps_version", lambda path: "22")
    monkeypatch.setattr(dg, "run_jdeps", lambda directory, path=None: order.append("jdeps") or "")

    build_dependency_graph(tmp_path)

    assert order == ["compile", "jdeps"]


def test_build_graph_requires_compiled_classes(tmp_path):
    with pytest.raises(DependencyAnalysisError, match="clases compiladas"):
        build_dependency_graph(tmp_path, compile_first=False)


def test_resolve_jdeps_prefers_java_home_over_path(tmp_path, monkeypatch):
    bin_dir = tmp_path / "jdk" / "bin"
    bin_dir.mkdir(parents=True)
    name = "jdeps.exe" if os.name == "nt" else "jdeps"
    (bin_dir / name).write_text("", encoding="utf-8")
    monkeypatch.setenv("JAVA_HOME", str(tmp_path / "jdk"))
    monkeypatch.setattr(dg.shutil, "which", lambda command: "C:/old-jdk8/jdeps.exe")

    assert dg.resolve_jdeps() == str(bin_dir / name)


def test_resolve_jdeps_reports_missing_jdk(monkeypatch):
    monkeypatch.delenv("JAVA_HOME", raising=False)
    monkeypatch.setattr(dg.shutil, "which", lambda command: None)

    with pytest.raises(DependencyAnalysisError, match="JAVA_HOME"):
        dg.resolve_jdeps()


def _jdk_tools():
    try:
        jdeps = dg.resolve_jdeps()
    except DependencyAnalysisError:
        return None
    suffix = ".exe" if os.name == "nt" else ""
    javac = Path(jdeps).with_name(f"javac{suffix}")
    return (jdeps, str(javac)) if javac.is_file() else None


@pytest.mark.skipif(_jdk_tools() is None, reason="requiere un JDK con jdeps y javac")
def test_real_jdeps_detects_dependencies_inside_the_same_package(tmp_path):
    jdeps, javac = _jdk_tools()
    _write(tmp_path, "src/main/java/p/Alpha.java", "package p; public class Alpha { Beta b = new Beta(); }")
    _write(tmp_path, "src/main/java/p/Beta.java", "package p; public class Beta { }")
    classes = tmp_path / "target" / "classes"
    classes.mkdir(parents=True)
    subprocess.run(
        [javac, "-d", str(classes), str(tmp_path / "src/main/java/p/Alpha.java"),
         str(tmp_path / "src/main/java/p/Beta.java")],
        check=True,
    )

    graph = build_dependency_graph(tmp_path, compile_first=False, jdeps=jdeps)

    assert graph.file_edges["src/main/java/p/Alpha.java"] == {"src/main/java/p/Beta.java"}
    assert graph.dependents_of(["src/main/java/p/Beta.java"]) == ["src/main/java/p/Alpha.java"]
    assert graph.unmapped_classes == ()
