import json
from types import SimpleNamespace

import pytest

from java_agent.agent.pipeline import MultiAgentPipeline
from java_agent.core.io.file_hashes import TESTS_MODIFIED_REASON, compute_test_file_hashes
from java_agent.core.verify import quality_gate
from java_agent.core.verify.compiler_check import CompilationResult
from java_agent.core.verify.quality_gate import GATE_VERSION, VerificationPipeline
from java_agent.tools.schemas import VerificationReport

from java_agent.tests.test_pipeline import (  # noqa: F401  (fixtures autouse y helpers compartidos)
    FakeEditor,
    FakeMultiFileEditor,
    FakeVerifier,
    _multi_project,
    _project,
    isolate_default_results_log,
    offline_dependency_graph,
)

FIRST = "src/main/java/example/First.java"
SECOND = "src/main/java/example/Second.java"
TEST_FILE = "src/test/java/example/FirstTest.java"
TEST_SOURCE = "package example; class FirstTest { int t(int value) { return value; } }\n"


class ForbiddenVerifier:
    """Falla si se la invoca: demuestra que no hubo compilación, tests ni SonarQube."""

    sonar = None

    def run(self, *args, **kwargs):
        raise AssertionError("El Verifier no debe ejecutarse tras un cambio en las pruebas")


class CompileFailureVerifier:
    sonar = None

    def run(self, *args, **kwargs):
        return VerificationReport(
            approved=False,
            compile_success=False,
            tests_success=False,
            sonar_success=False,
            reasons=["La compilación falló; no se ejecutan tests ni SonarQube."],
        )


def test_gate_version_records_the_new_test_integrity_rule():
    assert GATE_VERSION == "4"


def test_multi_file_rejects_modified_tests_without_running_the_verifier(tmp_path, monkeypatch):
    project, first, second = _multi_project(tmp_path, monkeypatch)
    test_file = project / TEST_FILE
    test_file.parent.mkdir(parents=True)
    test_file.write_text(TEST_SOURCE, encoding="utf-8")
    originals = {path: path.read_text(encoding="utf-8") for path in (first, second, test_file)}

    result = MultiAgentPipeline(
        editor_factory=lambda model: FakeMultiFileEditor(),
        verifier=ForbiddenVerifier(),
    ).run_many(str(project), [FIRST, SECOND, TEST_FILE], "original", "after", "model-a")

    assert result["status"] == "rejected"
    assert result["failure_stage"] == "tests_modified"
    assert result["reason"] == (
        "Rechazado por modificación ilegítima de pruebas unitarias (SHA-256 Mismatch)"
    )
    assert result["modified_test_files"] == [TEST_FILE]
    assert result["rollback_performed"] is True
    # Rollback completo: ningún archivo conserva la edición.
    for path, content in originals.items():
        assert path.read_text(encoding="utf-8") == content
    # La propuesta rechazada se conserva para auditoría.
    assert "return value + 1;" in (project / "rejected" / TEST_FILE).read_text(encoding="utf-8")

    metrics = json.loads((project / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["status"] == "rejected"
    assert metrics["failure_stage"] == "tests_modified"
    assert metrics["reason"] == TESTS_MODIFIED_REASON
    assert metrics["verification_reasons"] == [TESTS_MODIFIED_REASON]
    assert metrics["tests_modified"] is True
    assert metrics["modified_test_files"] == [TEST_FILE]
    assert metrics["compile_success"] is None
    assert metrics["tests_success"] is None
    assert metrics["rollback_performed"] is True
    assert metrics["gate_version"] == "4"
    assert metrics["changed_files"] == [FIRST, SECOND, TEST_FILE]
    assert TEST_FILE in metrics["test_file_hashes"]


def test_multi_file_with_untouched_tests_still_reaches_the_verifier(tmp_path, monkeypatch):
    project, _, _ = _multi_project(tmp_path, monkeypatch)
    test_file = project / TEST_FILE
    test_file.parent.mkdir(parents=True)
    test_file.write_text(TEST_SOURCE, encoding="utf-8")
    verifier = FakeVerifier(approved=True)

    result = MultiAgentPipeline(
        editor_factory=lambda model: FakeMultiFileEditor(),
        verifier=verifier,
    ).run_many(str(project), [FIRST, SECOND], "original", "after", "model-a")

    assert result["status"] == "approved"
    assert verifier.before is not None
    assert test_file.read_text(encoding="utf-8") == TEST_SOURCE


def test_single_file_rejects_modified_tests_without_running_the_verifier(tmp_path, monkeypatch):
    project, source = _project(tmp_path, monkeypatch)
    test_file = project / TEST_FILE
    test_file.parent.mkdir(parents=True)
    test_file.write_text(TEST_SOURCE, encoding="utf-8")

    result = MultiAgentPipeline(
        editor_factory=lambda model: FakeEditor(),
        verifier=ForbiddenVerifier(),
    ).run(str(project), TEST_FILE, "original", "after", "glm-test")

    assert result["status"] == "rejected"
    assert result["failure_stage"] == "tests_modified"
    assert result["reason"] == TESTS_MODIFIED_REASON
    assert test_file.read_text(encoding="utf-8") == TEST_SOURCE
    metrics = json.loads((project / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["failure_stage"] == "tests_modified"
    assert metrics["tests_modified"] is True
    assert metrics["modified_test_files"] == [TEST_FILE]
    assert metrics["rollback_performed"] is True
    assert metrics["compile_success"] is None
    assert metrics["metrics_after"] == {}
    assert source.read_text(encoding="utf-8").count("return value;") == 1


def test_single_file_without_test_changes_reaches_the_verifier(tmp_path, monkeypatch):
    project, _ = _project(tmp_path, monkeypatch)
    verifier = FakeVerifier(approved=True)

    result = MultiAgentPipeline(
        editor_factory=lambda model: FakeEditor(),
        verifier=verifier,
    ).run(str(project), "src/main/java/example/Example.java", "original", "after", "glm-test")

    assert result["status"] == "approved"
    assert verifier.before is not None


@pytest.mark.parametrize("mode", ["single", "multi"])
def test_compile_failure_is_rejected_and_rolled_back(tmp_path, monkeypatch, mode):
    if mode == "single":
        project, source = _project(tmp_path, monkeypatch)
        files = [source]
        result = MultiAgentPipeline(
            editor_factory=lambda model: FakeEditor(),
            verifier=CompileFailureVerifier(),
        ).run(str(project), "src/main/java/example/Example.java", "original", "after", "glm-test")
    else:
        project, first, second = _multi_project(tmp_path, monkeypatch)
        files = [first, second]
        result = MultiAgentPipeline(
            editor_factory=lambda model: FakeMultiFileEditor(),
            verifier=CompileFailureVerifier(),
        ).run_many(str(project), [FIRST, SECOND], "original", "after", "model-a")
    originals = {path: path.read_text(encoding="utf-8") for path in files}

    assert result["status"] == "rejected"
    assert result["rollback_performed"] is True
    for path in files:
        assert "return value + 1;" not in path.read_text(encoding="utf-8")
        assert path.read_text(encoding="utf-8") == originals[path]
    metrics = json.loads((project / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["status"] == "rejected"
    assert metrics["failure_stage"] == "compile"
    assert metrics["compile_success"] is False
    assert metrics["rollback_performed"] is True
    assert (project / "rejected").is_dir()


def test_failure_stage_gives_priority_to_modified_tests():
    report = VerificationReport(
        approved=False, compile_success=False, tests_success=False, sonar_success=False,
        tests_modified=True,
    )

    assert MultiAgentPipeline._report_failure_stage(report) == "tests_modified"


def test_verifier_short_circuits_on_hash_mismatch_before_compiling_or_scanning(tmp_path, monkeypatch):
    test_file = tmp_path / TEST_FILE
    test_file.parent.mkdir(parents=True)
    test_file.write_text(TEST_SOURCE, encoding="utf-8")
    expected = compute_test_file_hashes(tmp_path)
    test_file.write_text(TEST_SOURCE + "// manipulado\n", encoding="utf-8")

    def forbidden(*args, **kwargs):
        raise AssertionError("No debe compilarse ni ejecutarse nada")

    monkeypatch.setattr(quality_gate.CompilerCheck, "run", forbidden)
    monkeypatch.setattr(quality_gate.TestRunner, "run", forbidden)
    monkeypatch.setattr(VerificationPipeline, "_scan", forbidden)

    report = VerificationPipeline(sonar=SimpleNamespace()).run(
        str(tmp_path), "key", {}, test_file_hashes=expected,
    )

    assert report.approved is False
    assert report.tests_modified is True
    assert report.modified_test_files == [TEST_FILE]
    assert report.reasons == [TESTS_MODIFIED_REASON]
    assert report.evaluation_category == "tests_modified"


def test_verifier_continues_to_compilation_when_hashes_match(tmp_path, monkeypatch):
    test_file = tmp_path / TEST_FILE
    test_file.parent.mkdir(parents=True)
    test_file.write_text(TEST_SOURCE, encoding="utf-8")
    expected = compute_test_file_hashes(tmp_path)
    monkeypatch.setattr(
        quality_gate.CompilerCheck,
        "run",
        lambda self, root: CompilationResult(False, ["mvn"], "ERROR", 1),
    )

    report = VerificationPipeline(sonar=SimpleNamespace()).run(
        str(tmp_path), "key", {}, test_file_hashes=expected,
    )

    assert report.tests_modified is False
    assert report.compile_success is False
    assert MultiAgentPipeline._report_failure_stage(report) == "compile"
