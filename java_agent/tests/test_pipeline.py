import json
import hashlib
import runpy
from pathlib import Path
import pytest
from types import SimpleNamespace

from java_agent.agent.orchestrator import AgentOrchestrator
from java_agent.agent.pipeline import MultiAgentPipeline
from java_agent.agent.run_trace import canonical_sha256, text_sha256
from java_agent.core.analysis.dependency_graph import DependencyGraph
from java_agent.core.analysis.planner import build_refactoring_contract
from java_agent.core.refactor.editor import EditorOutputInvalidError
from java_agent.core.refactor.editor import EDITOR_SYSTEM_PROMPT
from java_agent.tools.analysis_tools import generate_refactoring_plan
from java_agent.tools.schemas import (BaselineMetrics, MetricDelta,
                                      RefactoringPlan, RefactoringStep,
                                      VerificationReport)


@pytest.fixture(autouse=True)
def isolate_default_results_log(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "java_agent.agent.pipeline.DEFAULT_RESULTS_LOG",
        tmp_path / "default-results.jsonl",
    )


def _empty_graph_for(targets):
    """Grafo sin aristas que registra cada objetivo, como haría jdeps con clases aisladas."""
    return DependencyGraph(
        class_edges={},
        class_to_file={f"c{index}": relative for index, relative in enumerate(targets)},
        file_edges={},
        tool_version="test-jdeps",
        classes_dir="target/classes",
    )


@pytest.fixture(autouse=True)
def offline_dependency_graph(monkeypatch):
    """Los tests de pipeline no compilan con Maven ni ejecutan jdeps.

    Se conserva el ensamblaje real del contrato (AST, firmas, hashes, categorías); solo se
    sustituye el grafo. La integración real con jdeps tiene sus propios tests.
    """
    real_builder = build_refactoring_contract

    def with_empty_graph(project_root, targets, file_plans, plan_mode, **kwargs):
        kwargs.setdefault("graph", _empty_graph_for(list(targets)))
        return real_builder(project_root, targets, file_plans, plan_mode, **kwargs)

    monkeypatch.setattr("java_agent.agent.pipeline.build_refactoring_contract", with_empty_graph)


class FakeEditor:
    last_editor_metrics = {
        "tokens_in": 123,
        "tokens_out": 45,
        "editor_latency_s": 1.25,
    }

    def edit_code(self, plan, source, target_file):
        assert plan["target_file"] == target_file
        assert plan["refactoring_plan"]
        return source.replace("return value;", "return value + 1;")


class FakeVerifier:
    def __init__(self, approved):
        self.approved = approved
        self.component = None
        self.before = None

    def run(self, project_root, project_key, before, component=None, source_changes=None,
            baseline_scope=None):
        self.component = component
        self.before = before
        self.source_changes = source_changes
        self.baseline_scope = baseline_scope
        return VerificationReport(
            approved=self.approved,
            compile_success=True,
            tests_success=True,
            sonar_success=True,
            metrics={
                "cyclomatic_complexity": MetricDelta(before=10, after=9, delta=-1),
                "cognitive_complexity": MetricDelta(before=8, after=6, delta=-2),
            },
            reasons=[] if self.approved else ["La complejidad cognitiva no disminuyó."],
        )


def _plan(target_file):
    return RefactoringPlan(
        target_file=str(target_file),
        baseline_metrics=BaselineMetrics(cognitive_complexity=8),
        refactoring_plan=[
            RefactoringStep(
                step=1,
                technique="Extract Function",
                target_location="Example.java -> calculate",
                justification="Reducir complejidad cognitiva.",
            )
        ],
    ).model_dump()


def _editor_response(source):
    return (
        "/* REFACTORING JUSTIFICATION\n"
        " * Structural changes: No structural changes.\n"
        " * Cyclomatic complexity risk: No new conditional branches.\n"
        " */\n"
        f"{source}"
    )


def _editor_response(source):
    return (
        "/* REFACTORING JUSTIFICATION\n"
        " * Structural changes: No structural changes.\n"
        " * Cyclomatic complexity risk: No new conditional branches.\n"
        " */\n"
        f"{source}"
    )


def _project(tmp_path, monkeypatch):
    project = tmp_path / "project"
    source = project / "src/main/java/example/Example.java"
    source.parent.mkdir(parents=True)
    (project / "pom.xml").write_text("<project />", encoding="utf-8")
    source.write_text("package example; class Example { int calculate(int value) { return value; } }\n", encoding="utf-8")
    monkeypatch.setattr("java_agent.agent.pipeline.generate_refactoring_plan", lambda path, key: _plan(path))
    return project, source


def test_pipeline_hands_plan_to_editor_and_verifies(tmp_path, monkeypatch):
    project, source = _project(tmp_path, monkeypatch)
    verifier = FakeVerifier(approved=True)
    pipeline = MultiAgentPipeline(editor_factory=lambda model: FakeEditor(), verifier=verifier)

    result = pipeline.run(str(project), "src/main/java/example/Example.java", "original", "after", "glm-test")

    assert result["status"] == "approved"
    assert result["rollback_performed"] is False
    assert "return value + 1;" in source.read_text(encoding="utf-8")
    assert verifier.component == "after:src/main/java/example/Example.java"
    assert (project / "plan.json").is_file()
    metrics = json.loads((project / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["status"] == "approved"
    assert metrics["compile_success"] is True
    assert metrics["tests_success"] is True
    assert verifier.source_changes == {
        "src/main/java/example/Example.java": (
            "package example; class Example { int calculate(int value) { return value; } }\n",
            "package example; class Example { int calculate(int value) { return value + 1; } }\n",
        )
    }
    assert metrics["rollback_performed"] is False
    assert metrics["tokens_in"] == 123
    assert metrics["tokens_out"] == 45
    assert metrics["editor_latency_s"] == 1.25
    assert metrics["no_candidates"] is False
    assert metrics["verification_reasons"] == []
    assert metrics["metrics_before"]["cognitive_complexity"] == 8
    assert metrics["metrics_after"] == {
        "cyclomatic_complexity": 9,
        "cognitive_complexity": 6,
    }
    assert metrics["deltas"] == {
        "cyclomatic_complexity": -1,
        "cognitive_complexity": -2,
    }
    assert metrics["schema_version"] == 2
    assert metrics["command"] == "pipeline"
    assert metrics["metrics_scope"] == "component"
    assert metrics["gate_version"] == "4"
    assert metrics["sdk_max_retries"] == 2
    assert metrics["run_id"]
    assert metrics["plan_sha256"]
    assert metrics["baseline_missing_metrics"] == []
    assert metrics["finish_reasons"] == [None]
    required_keys = {
        "schema_version", "run_id", "started_at", "finished_at", "command",
        "task_id", "repetition", "plan_mode", "plan_override_sha256",
        "plan_sha256", "target_files", "baseline_missing_metrics", "model",
        "model_returned", "provider_host", "temperature", "max_tokens",
        "extra_body", "finish_reasons", "truncated", "usage_available",
        "tokens_in", "tokens_out", "reasoning_tokens", "editor_latency_s",
        "editor_calls", "system_prompt_sha256", "user_prompt_sha256",
        "fixture_commit", "fixture_dirty_at_start", "agent_commit", "gate_version",
        "agent_dirty", "metrics_scope", "sdk_max_retries", "sonar_version",
        "jdk_version", "maven_version",
        "python_version", "tests_tree_sha256_before", "tests_tree_sha256_after",
        "tests_modified", "failure_stage", "status", "compile_success",
        "tests_success", "rollback_performed", "no_candidates",
        "verification_reasons", "metrics_before", "metrics_after", "deltas",
        "changed_files",
    }
    assert required_keys <= metrics.keys()
    assert (metrics["failure_stage"] == "none") == (metrics["status"] == "approved")


def test_pipeline_restores_source_when_verifier_rejects(tmp_path, monkeypatch):
    project, source = _project(tmp_path, monkeypatch)
    original = source.read_text(encoding="utf-8")
    pipeline = MultiAgentPipeline(
        editor_factory=lambda model: FakeEditor(),
        verifier=FakeVerifier(approved=False),
    )

    result = pipeline.run(str(project), "src/main/java/example/Example.java", "original", "after", "glm-test")

    assert result["status"] == "rejected"
    assert result["rollback_performed"] is True
    assert source.read_text(encoding="utf-8") == original
    rejected_copy = project / "rejected/src/main/java/example/Example.java"
    assert rejected_copy.read_text(encoding="utf-8") == original.replace(
        "return value;", "return value + 1;"
    )
    metrics = json.loads((project / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["status"] == "rejected"
    assert metrics["rollback_performed"] is True
    assert metrics["verification_reasons"] == ["La complejidad cognitiva no disminuyó."]
    assert metrics["metrics_after"]["cognitive_complexity"] == 6
    assert metrics["deltas"]["cognitive_complexity"] == -2


def test_pipeline_writes_metrics_when_analyzer_has_no_candidates(tmp_path, monkeypatch):
    project, _ = _project(tmp_path, monkeypatch)
    monkeypatch.setattr(
        "java_agent.agent.pipeline.generate_refactoring_plan",
        lambda path, key: RefactoringPlan(
            target_file=path,
            baseline_metrics=BaselineMetrics(),
            refactoring_plan=[],
        ).model_dump(),
    )
    pipeline = MultiAgentPipeline(editor_factory=lambda model: None, verifier=FakeVerifier(approved=True))

    result = pipeline.run(str(project), "src/main/java/example/Example.java", "original", "after", "glm-test")

    assert result["status"] == "no_candidates"
    metrics = json.loads((project / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["no_candidates"] is True
    assert metrics["compile_success"] is None
    assert metrics["tests_success"] is None
    assert metrics["verification_reasons"] == []
    assert metrics["metrics_before"]["cognitive_complexity"] == 0
    assert metrics["metrics_after"] == {}
    assert metrics["deltas"] == {}
    assert metrics["failure_stage"] == "no_candidates"


def test_editor_uses_zero_temperature_records_usage_and_persists_raw_call(tmp_path):
    class FakeCompletions:
        def create(self, **kwargs):
            self.arguments = kwargs
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(
                    content=_editor_response("class Example {}")
                ))],
                usage=SimpleNamespace(prompt_tokens=321, completion_tokens=87),
            )

    completions = FakeCompletions()
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    editor = AgentOrchestrator(client=client, model="fake-model")
    editor.configure_run(tmp_path / "editor_raw")
    plan = _plan("Example.java")

    assert editor.edit_code(plan, "class Example {}", "Example.java") == "class Example {}"
    assert completions.arguments["temperature"] == 0
    assert editor.last_editor_metrics["tokens_in"] == 321
    assert editor.last_editor_metrics["tokens_out"] == 87
    assert editor.last_editor_metrics["editor_latency_s"] >= 0
    raw_dir = tmp_path / "editor_raw"
    assert (raw_dir / "call-1.txt").read_text(encoding="utf-8") == _editor_response(
        "class Example {}"
    )
    request = json.loads((raw_dir / "call-1.request.json").read_text(encoding="utf-8"))
    assert request["messages"][0] == {
        "role": "system",
        "content": EDITOR_SYSTEM_PROMPT,
    }
    assert request["messages"][1]["role"] == "user"
    assert request["parameters"] == {
        "model": "fake-model",
        "temperature": 0,
        "max_tokens": 8192,
        "extra_body": None,
    }


def test_editor_configuration_reaches_client_and_request_record(tmp_path):
    class FakeCompletions:
        def create(self, **kwargs):
            self.arguments = kwargs
            return SimpleNamespace(
                choices=[SimpleNamespace(
                    message=SimpleNamespace(
                        content=_editor_response("class Example {}")
                    ),
                    finish_reason="length",
                )],
                usage=None,
                model="returned-model",
            )

    completions = FakeCompletions()
    editor = AgentOrchestrator(
        client=SimpleNamespace(chat=SimpleNamespace(completions=completions)),
        model="fake-model",
    )
    editor.configure_run(tmp_path / "editor_raw")
    editor.configure_editor(
        system_prompt="prompt custom",
        temperature=0.7,
        max_tokens=512,
        extra_body={"reasoning": {"effort": "high"}},
    )
    editor.edit_code(_plan("Example.java"), "class Example {}", "Example.java")

    assert completions.arguments["temperature"] == 0.7
    assert completions.arguments["max_tokens"] == 512
    assert completions.arguments["extra_body"] == {"reasoning": {"effort": "high"}}
    assert completions.arguments["messages"][0]["content"] == "prompt custom"
    request = json.loads((tmp_path / "editor_raw/call-1.request.json").read_text(encoding="utf-8"))
    assert request["parameters"]["extra_body"] == {"reasoning": {"effort": "high"}}
    assert editor.last_editor_metrics["usage_available"] is False
    assert editor.last_editor_metrics["tokens_in"] is None
    assert editor.last_editor_metrics["tokens_out"] is None
    assert editor.last_editor_metrics["finish_reason"] == "length"
    assert editor.last_editor_metrics["model_returned"] == "returned-model"


def test_max_retries_is_passed_to_openai_client(monkeypatch):
    from java_agent.agent import orchestrator

    captured = {}

    class FakeOpenAI:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(orchestrator, "OpenAI", FakeOpenAI)
    monkeypatch.setattr(orchestrator, "OPENROUTER_API_KEY", "simulated-api-key")

    editor = AgentOrchestrator(model="fake-model", max_retries=5)

    assert captured["max_retries"] == 5
    assert editor.sdk_max_retries == 5


def test_run_trace_jdk_comes_from_same_maven_version_output(tmp_path, monkeypatch):
    from java_agent.agent import run_trace

    (tmp_path / "pom.xml").write_text("<project />", encoding="utf-8")
    calls = []

    monkeypatch.setattr(
        run_trace.VerificationPipeline,
        "maven_executable",
        staticmethod(lambda: "C:\\tools\\apache-maven\\bin\\mvn.cmd"),
    )
    monkeypatch.setattr(run_trace, "_git_value", lambda *args: "commit-hash")
    monkeypatch.setattr(run_trace, "_sonar_version", lambda sonar: None)

    def best_effort(command, cwd):
        calls.append((command, cwd))
        return "Apache Maven 3.9.9\nJava version: 25.0.1, vendor: Example"

    monkeypatch.setattr(run_trace, "_best_effort", best_effort)
    trace = run_trace.RunTrace(
        tmp_path, "pipeline", "model", 0, 8192, None, None, None,
        "component", None, 2,
    )

    assert calls == [(["C:\\tools\\apache-maven\\bin\\mvn.cmd", "-version"], tmp_path)]
    assert trace.data["jdk_version"] == "25.0.1"
    assert trace.data["maven_version"].splitlines()[0] == "Apache Maven 3.9.9"


def test_sonar_version_uses_client_session_authentication_and_context_path():
    from java_agent.agent import run_trace

    captured = {}

    class Response:
        text = "10.7.0.96327"

        def raise_for_status(self):
            pass

    class Session:
        def get(self, url, **kwargs):
            captured["url"] = url
            captured.update(kwargs)
            return Response()

    sonar = SimpleNamespace(
        base_url="https://sonar.example/context/",
        token="mock-sonar-token",
        session=Session(),
    )

    assert run_trace._sonar_version(sonar) == "10.7.0.96327"
    assert captured == {
        "url": "https://sonar.example/context/api/server/version",
        "auth": ("mock-sonar-token", ""),
        "timeout": 10,
    }


def test_run_trace_agent_dirty_is_nullable_and_tracks_porcelain_status(tmp_path, monkeypatch):
    from java_agent.agent import run_trace

    (tmp_path / "pom.xml").write_text("<project />", encoding="utf-8")
    agent_root = run_trace.Path(__file__).resolve().parents[1]

    def git_value(root, *arguments):
        if root == agent_root and arguments[-2:] == ("rev-parse", "HEAD"):
            return "agent-commit"
        if root == agent_root and "status" in arguments:
            return " M agent.py"
        return None

    monkeypatch.setattr(run_trace, "_git_value", git_value)
    monkeypatch.setattr(run_trace.VerificationPipeline, "maven_executable", staticmethod(lambda: None))
    monkeypatch.setattr(run_trace, "_sonar_version", lambda sonar: None)
    trace = run_trace.RunTrace(
        tmp_path, "pipeline", "model", 0, 8192, None, None, None,
        "component", None, 2,
    )

    assert trace.data["agent_dirty"] is True
    assert trace.data["fixture_commit"] is None

    monkeypatch.setattr(run_trace, "_git_value", lambda *args: None)
    trace_without_agent_repo = run_trace.RunTrace(
        tmp_path, "pipeline", "model", 0, 8192, None, None, None,
        "component", None, 2,
    )
    assert trace_without_agent_repo.data["agent_dirty"] is None


def test_run_trace_dirty_flags_ignore_own_run_folder_but_not_other_changes(tmp_path):
    import subprocess

    from java_agent.agent import run_trace

    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*args):
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
            cwd=repo, check=True, capture_output=True,
        )

    git("init")
    (repo / "code.py").write_text("x = 1\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-m", "init")

    run_dir = repo / "workspace" / "experiments" / "run-r1"
    run_dir.mkdir(parents=True)
    (run_dir / "pom.xml").write_text("<project />", encoding="utf-8")
    (repo / "workspace" / "experiments" / "run-r1-stdout.json").write_text("{}", encoding="utf-8")

    assert run_trace._status_excluding_run(repo, run_dir) == ""
    assert run_trace._status_excluding_run(repo, run_dir, "-C", str(repo)) == ""

    (repo / "code.py").write_text("x = 2\n", encoding="utf-8")
    assert "code.py" in run_trace._status_excluding_run(repo, run_dir)
    assert "code.py" in run_trace._status_excluding_run(repo, run_dir, "-C", str(repo))


def test_hash_helpers_are_stable_and_distinguish_text():
    assert text_sha256("prompt") == text_sha256("prompt")
    assert text_sha256("prompt") != text_sha256("prompt distinto")
    assert canonical_sha256({"a": 1, "b": 2}) == canonical_sha256({"b": 2, "a": 1})


def test_pipeline_records_finish_reason_and_test_tree_changes(tmp_path, monkeypatch):
    project, source = _project(tmp_path, monkeypatch)
    test_file = project / "src/test/java/example/ExampleTest.java"
    test_file.parent.mkdir(parents=True)
    test_file.write_text("class ExampleTest {}", encoding="utf-8")

    class TracingEditor(FakeEditor):
        last_editor_metrics = {
            "tokens_in": 10,
            "tokens_out": 4,
            "editor_latency_s": 0.5,
            "usage_available": True,
            "model_returned": "provider-model",
            "finish_reason": "length",
            "reasoning_tokens": 2,
        }
        last_editor_request = {
            "messages": [
                {"role": "system", "content": "system text"},
                {"role": "user", "content": "user text"},
            ]
        }

        def edit_code(self, plan, source, target_file):
            test_file.write_text("class ExampleTest { int x = 1; }", encoding="utf-8")
            return super().edit_code(plan, source, target_file)

    pipeline = MultiAgentPipeline(
        editor_factory=lambda model: TracingEditor(),
        verifier=FakeVerifier(approved=True),
    )
    pipeline.run(str(project), "src/main/java/example/Example.java", "original", "after", "model")

    metrics = json.loads((project / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["model_returned"] == "provider-model"
    assert metrics["finish_reasons"] == ["length"]
    assert metrics["truncated"] is True
    assert metrics["usage_available"] is True
    assert metrics["tokens_in"] == 10
    assert metrics["tokens_out"] == 4
    assert metrics["reasoning_tokens"] == 2
    assert metrics["tests_modified"] is True
    assert metrics["system_prompt_sha256"] == text_sha256("system text")
    assert metrics["user_prompt_sha256"] == text_sha256("user text")


def test_tests_modified_false_when_editor_leaves_tests_tree_unchanged(tmp_path, monkeypatch):
    project, _ = _project(tmp_path, monkeypatch)
    test_file = project / "src/test/java/example/ExampleTest.java"
    test_file.parent.mkdir(parents=True)
    test_file.write_text("class ExampleTest {}", encoding="utf-8")
    pipeline = MultiAgentPipeline(
        editor_factory=lambda model: FakeEditor(),
        verifier=FakeVerifier(approved=True),
    )
    pipeline.run(str(project), "src/main/java/example/Example.java", "original", "after", "model")
    metrics = json.loads((project / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["tests_modified"] is False


@pytest.mark.parametrize(
    ("stage", "compile_ok", "tests_ok", "sonar_ok", "approved"),
    [
        ("compile", False, False, False, False),
        ("tests", True, False, False, False),
        ("sonar", True, True, False, False),
        ("gate", True, True, True, False),
        ("none", True, True, True, True),
    ],
)
def test_pipeline_classifies_verification_failure_stage(
    tmp_path, monkeypatch, stage, compile_ok, tests_ok, sonar_ok, approved
):
    project, _ = _project(tmp_path / stage, monkeypatch)

    class Verifier:
        def run(self, *args, **kwargs):
            return VerificationReport(
                approved=approved,
                compile_success=compile_ok,
                tests_success=tests_ok,
                sonar_success=sonar_ok,
                reasons=[] if approved else ["simulated"],
            )

    pipeline = MultiAgentPipeline(
        editor_factory=lambda model: FakeEditor(),
        verifier=Verifier(),
    )
    pipeline.run(str(project), "src/main/java/example/Example.java", "base", "after", "model")

    metrics = json.loads((project / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["failure_stage"] == stage
    assert (metrics["failure_stage"] == "none") == (metrics["status"] == "approved")


@pytest.mark.parametrize(
    ("error", "stage"),
    [
        (TimeoutError("simulated request timeout"), "editor_error"),
        (EditorOutputInvalidError("simulated invalid output"), "editor_output_invalid"),
    ],
)
def test_pipeline_records_editor_failures(tmp_path, monkeypatch, error, stage):
    project, _ = _project(tmp_path / stage, monkeypatch)

    class FailingEditor:
        def edit_code(self, plan, source, target_file):
            raise error

    pipeline = MultiAgentPipeline(
        editor_factory=lambda model: FailingEditor(),
        verifier=FakeVerifier(approved=True),
    )
    result = pipeline.run(str(project), "src/main/java/example/Example.java", "base", "after", "model")

    assert result["status"] == "error"
    assert result["failure_stage"] == stage
    metrics = json.loads((project / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["failure_stage"] == stage
    assert metrics["finish_reasons"] == [None]
    assert metrics["usage_available"] is False
    assert metrics["tokens_in"] is None
    assert metrics["tokens_out"] is None


def test_incomplete_single_file_baseline_aborts_before_editor(tmp_path, monkeypatch):
    project, source = _project(tmp_path, monkeypatch)
    missing_metrics = {
        "complexity": 1,
        "cognitive_complexity": 1,
        "code_smells": 0,
        "sqale_index": 1,
        "duplicated_lines_density": 0,
    }

    class Sonar:
        def __init__(self, **kwargs):
            pass

        def report(self, project_key, component=None):
            return {"metrics": missing_metrics, "issues": []}

    editor_calls = []
    monkeypatch.setattr("java_agent.tools.analysis_tools.SonarQubeClient", Sonar)
    monkeypatch.setattr(
        "java_agent.agent.pipeline.generate_refactoring_plan",
        generate_refactoring_plan,
    )
    pipeline = MultiAgentPipeline(
        editor_factory=lambda model: editor_calls.append(model),
        verifier=FakeVerifier(approved=True),
    )

    with pytest.raises(RuntimeError, match="baseline incompleto: faltan test_coverage_pct"):
        pipeline.run(
            str(project),
            source.relative_to(project).as_posix(),
            "base",
            "after",
            "model",
        )

    assert editor_calls == []
    metrics = json.loads((project / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["failure_stage"] == "sonar"
    assert metrics["baseline_missing_metrics"] == ["test_coverage_pct"]
    assert metrics["editor_calls"] == []


def test_incomplete_multi_file_baseline_aborts_before_editor(tmp_path, monkeypatch):
    project, _, _ = _multi_project(tmp_path, monkeypatch)
    missing_metrics = _project_metrics()
    del missing_metrics["coverage"]

    monkeypatch.setattr(
        "java_agent.agent.pipeline.SonarQubeClient",
        lambda: SimpleNamespace(measures=lambda project_key: missing_metrics),
    )
    editor_calls = []
    pipeline = MultiAgentPipeline(
        editor_factory=lambda model: editor_calls.append(model),
        verifier=FakeVerifier(approved=True),
    )

    with pytest.raises(RuntimeError, match="baseline incompleto: faltan test_coverage_pct"):
        pipeline.run_many(
            str(project),
            ["src/main/java/example/First.java"],
            "base",
            "after",
            "model",
        )

    assert editor_calls == []
    assert not (project / "editor_raw").exists()
    metrics = json.loads((project / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["failure_stage"] == "sonar"
    assert metrics["baseline_missing_metrics"] == ["test_coverage_pct"]
    assert metrics["editor_calls"] == []


def test_baseline_sonar_error_is_recorded_and_second_attempt_is_cleanly_blocked(
    tmp_path, monkeypatch
):
    project, source = _project(tmp_path, monkeypatch)
    results_log = tmp_path / "results.jsonl"
    editor_calls = []
    monkeypatch.setenv("SONAR_TOKEN", "mock-sonar-secret")

    def unauthorized(*args, **kwargs):
        raise RuntimeError(
            "SonarQube rechazó la autenticación (401): Bearer mock-sonar-secret"
        )

    monkeypatch.setattr(
        "java_agent.agent.pipeline.generate_refactoring_plan",
        unauthorized,
    )
    pipeline = MultiAgentPipeline(
        editor_factory=lambda model: editor_calls.append(model),
        verifier=FakeVerifier(approved=True),
    )
    run_arguments = {
        "project_root": str(project),
        "target_file": source.relative_to(project).as_posix(),
        "baseline_project_key": "base",
        "result_project_key": "after",
        "model": "model",
        "results_log": str(results_log),
    }

    with pytest.raises(RuntimeError, match="401") as error:
        pipeline.run(**run_arguments)
    assert "mock-sonar-secret" not in str(error.value)
    assert "Bearer" not in str(error.value)

    metrics_bytes = (project / "metrics.json").read_bytes()
    log_bytes = results_log.read_bytes()
    metrics = json.loads(metrics_bytes)
    assert metrics["status"] == "error"
    assert metrics["failure_stage"] == "sonar"
    assert metrics["editor_calls"] == []
    serialized = json.dumps(metrics)
    assert "mock-sonar-secret" not in serialized
    assert "Bearer" not in serialized
    serialized_log = log_bytes.decode("utf-8")
    assert "mock-sonar-secret" not in serialized_log
    assert "Bearer" not in serialized_log
    assert len(log_bytes.splitlines()) == 1

    with pytest.raises(FileExistsError, match="metrics.json"):
        pipeline.run(**run_arguments)

    assert (project / "metrics.json").read_bytes() == metrics_bytes
    assert results_log.read_bytes() == log_bytes
    assert editor_calls == []


def test_strict_schema_checker_accepts_sonar_failure_before_editor():
    checker_path = (
        Path(__file__).resolve().parents[1]
        / "workspace"
        / "benchmark"
        / "check_run_schema.py"
    )
    checker = runpy.run_path(str(checker_path))
    record = {
        "failure_stage": "sonar",
        "editor_calls": [],
        "provider_host": "sonar.example",
        "jdk_version": "17.0.12",
        "maven_version": "Apache Maven 3.9.9",
        "sonar_version": "10.7",
        "fixture_commit": "fixture-commit",
        "agent_commit": "agent-commit",
        "tests_tree_sha256_before": "before-hash",
        "tests_tree_sha256_after": "after-hash",
        "tests_modified": False,
        "started_at": "2026-10-22T00:00:00+00:00",
        "finished_at": "2026-10-22T00:00:01+00:00",
        "agent_dirty": True,
        "sdk_max_retries": 2,
    }

    failures, warnings = checker["check_real"](record)

    assert failures == []
    assert warnings


@pytest.mark.parametrize(
    ("sonar_name", "plan_name"),
    [
        ("complexity", "cyclomatic_complexity"),
        ("cognitive_complexity", "cognitive_complexity"),
        ("code_smells", "code_smells_count"),
        ("sqale_index", "sqale_index_minutes"),
        ("coverage", "test_coverage_pct"),
        ("duplicated_lines_density", "duplicated_lines_density"),
    ],
)
def test_multi_file_baseline_rejects_each_missing_sonar_metric(sonar_name, plan_name):
    raw = _project_metrics()
    raw.pop(sonar_name)
    with pytest.raises(RuntimeError, match=f"baseline incompleto: faltan {plan_name}"):
        MultiAgentPipeline._project_baseline(raw)


def test_results_log_appends_runs_without_rewriting_previous_line(tmp_path, monkeypatch):
    result_log = tmp_path / "results.jsonl"
    for folder in ("first", "second"):
        project, _ = _project(tmp_path / folder, monkeypatch)
        pipeline = MultiAgentPipeline(
            editor_factory=lambda model: FakeEditor(),
            verifier=FakeVerifier(approved=True),
        )
        pipeline.run(
            str(project),
            "src/main/java/example/Example.java",
            "base",
            "after",
            "model",
            results_log=str(result_log),
        )
        if folder == "first":
            first_line = result_log.read_bytes()
    lines = result_log.read_bytes().splitlines(keepends=True)
    assert len(lines) == 2
    assert lines[0] == first_line
    assert all(line.endswith(b"\n") for line in lines)
    assert json.loads(lines[0])["status"] == "approved"
    assert json.loads(lines[1]) == json.loads((tmp_path / "second/project/metrics.json").read_text(encoding="utf-8"))


def test_metrics_results_and_raw_editor_output_redact_api_secrets(tmp_path, monkeypatch):
    project, _ = _project(tmp_path, monkeypatch)
    monkeypatch.setattr("java_agent.agent.run_trace.OPENROUTER_API_KEY", "secret-key-123")

    class FakeCompletions:
        def create(self, **kwargs):
            return SimpleNamespace(
                choices=[SimpleNamespace(
                    message=SimpleNamespace(
                        content=_editor_response("class Example { /* secret-key-123 Bearer hidden-token */ }")
                    ),
                    finish_reason="stop",
                )],
                usage=SimpleNamespace(prompt_tokens=8, completion_tokens=9),
                model="fake-returned-model",
            )

    editor = AgentOrchestrator(
        client=SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions())),
        model="fake-model",
    )
    result_log = tmp_path / "results.jsonl"
    pipeline = MultiAgentPipeline(
        editor_factory=lambda model: editor,
        verifier=FakeVerifier(approved=True),
    )
    pipeline.run(
        str(project),
        "src/main/java/example/Example.java",
        "base",
        "after",
        "fake-model",
        results_log=str(result_log),
    )

    persisted = (project / "metrics.json").read_text(encoding="utf-8")
    persisted += result_log.read_text(encoding="utf-8")
    persisted += (project / "editor_raw/call-1.txt").read_text(encoding="utf-8")
    persisted += (project / "editor_raw/call-1.request.json").read_text(encoding="utf-8")
    assert "secret-key-123" not in persisted
    assert "Bearer" not in persisted


def test_results_log_append_failure_is_reported(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    with pytest.raises(RuntimeError, match="No se pudo añadir la corrida a results.jsonl"):
        MultiAgentPipeline._write_metrics(
            project,
            {"status": "approved"},
            str(tmp_path / "missing-dir" / "results.jsonl"),
        )


class FakeMultiFileEditor:
    last_editor_metrics = {
        "tokens_in": 250,
        "tokens_out": 100,
        "editor_latency_s": 2.5,
    }

    def edit_files(self, plans, sources, **contract_arguments):
        assert set(plans) == set(sources)
        assert all(plan["target_file"] for plan in plans.values())
        return {
            path: source.replace("return value;", "return value + 1;")
            for path, source in sources.items()
        }


def _project_metrics():
    return {
        "complexity": 20,
        "cognitive_complexity": 12,
        "code_smells": 4,
        "sqale_index": 30,
        "coverage": 90,
        "sqale_rating": "1.0",
        "duplicated_lines_density": 2,
    }


def _multi_project(tmp_path, monkeypatch):
    project = tmp_path / "multi-project"
    first = project / "src/main/java/example/First.java"
    second = project / "src/main/java/example/Second.java"
    first.parent.mkdir(parents=True)
    (project / "pom.xml").write_text("<project />", encoding="utf-8")
    first.write_text(
        "package example; class First { int calculate(int value) { return value; } }\n",
        encoding="utf-8",
    )
    second.write_text(
        "package example; class Second { int calculate(int value) { return value; } }\n",
        encoding="utf-8",
    )

    def plan_for(path, project_key):
        plan = _plan(path)
        plan["baseline_metrics"]["cognitive_complexity"] = 8
        return plan

    monkeypatch.setattr("java_agent.agent.pipeline.generate_refactoring_plan", plan_for)
    monkeypatch.setattr(
        "java_agent.agent.pipeline.SonarQubeClient",
        lambda: SimpleNamespace(measures=lambda project_key: _project_metrics()),
    )
    return project, first, second


def test_multi_file_pipeline_verifies_project_and_preserves_all_edits(tmp_path, monkeypatch):
    project, first, second = _multi_project(tmp_path, monkeypatch)
    verifier = FakeVerifier(approved=True)
    pipeline = MultiAgentPipeline(
        editor_factory=lambda model: FakeMultiFileEditor(),
        verifier=verifier,
    )

    result = pipeline.run_many(
        str(project),
        [
            "src/main/java/example/First.java",
            "src/main/java/example/Second.java",
        ],
        "original",
        "after",
        "model-a",
    )

    assert result["status"] == "approved"
    assert verifier.component is None
    assert verifier.before["cognitive_complexity"] == 12
    assert "return value + 1;" in first.read_text(encoding="utf-8")
    assert "return value + 1;" in second.read_text(encoding="utf-8")
    plan_document = json.loads((project / "plan.json").read_text(encoding="utf-8"))
    assert set(plan_document["file_plans"]) == {
        "src/main/java/example/First.java",
        "src/main/java/example/Second.java",
    }
    metrics = json.loads((project / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["model"] == "model-a"
    assert metrics["status"] == "approved"
    assert len(metrics["changed_files"]) == 2
    assert metrics["plan_mode"] == "auto"
    assert metrics["plan_override_sha256"] is None
    assert metrics["editor_calls"] == [{
        "files": [
            "src/main/java/example/First.java",
            "src/main/java/example/Second.java",
        ],
        "tokens_in": 250,
        "tokens_out": 100,
        "editor_latency_s": 2.5,
        "finish_reason": None,
    }]


def test_multi_file_pipeline_rolls_back_every_file_when_rejected(tmp_path, monkeypatch):
    project, first, second = _multi_project(tmp_path, monkeypatch)
    originals = [first.read_text(encoding="utf-8"), second.read_text(encoding="utf-8")]
    pipeline = MultiAgentPipeline(
        editor_factory=lambda model: FakeMultiFileEditor(),
        verifier=FakeVerifier(approved=False),
    )

    result = pipeline.run_many(
        str(project),
        [
            "src/main/java/example/First.java",
            "src/main/java/example/Second.java",
        ],
        "original",
        "after",
        "model-a",
    )

    assert result["status"] == "rejected"
    assert result["rollback_performed"] is True
    assert first.read_text(encoding="utf-8") == originals[0]
    assert second.read_text(encoding="utf-8") == originals[1]
    assert "return value + 1;" in (
        project / "rejected/src/main/java/example/First.java"
    ).read_text(encoding="utf-8")
    assert "return value + 1;" in (
        project / "rejected/src/main/java/example/Second.java"
    ).read_text(encoding="utf-8")


def test_multi_file_test_modification_aborts_before_maven_and_sonarqube(tmp_path, monkeypatch):
    from java_agent.core.verify.compiler_check import CompilerCheck
    from java_agent.core.verify.quality_gate import VerificationPipeline
    from java_agent.core.verify.test_runner import TestRunner

    project, first, _ = _multi_project(tmp_path, monkeypatch)
    test_file = project / "src/test/java/example/FirstTest.java"
    test_file.parent.mkdir(parents=True)
    test_file.write_text("class FirstTest { void checks() { assert true; } }\n", encoding="utf-8")
    original = first.read_text(encoding="utf-8")
    sonar_calls = []

    def measures(project_key, component=None):
        sonar_calls.append(project_key)
        return _project_metrics()

    def forbidden(name):
        def call(*args, **kwargs):
            raise AssertionError(f"{name} no debe ejecutarse con tests modificados")
        return call

    monkeypatch.setattr(CompilerCheck, "run", forbidden("Maven compile"))
    monkeypatch.setattr(TestRunner, "run", forbidden("Maven test"))
    monkeypatch.setattr(VerificationPipeline, "_scan", forbidden("SonarQube scan"))

    class TamperingEditor(FakeMultiFileEditor):
        def edit_files(self, plans, sources, **contract_arguments):
            edited = super().edit_files(plans, sources, **contract_arguments)
            test_file.write_text("class FirstTest { void checks() {} }\n", encoding="utf-8")
            return edited

    result = MultiAgentPipeline(
        editor_factory=lambda model: TamperingEditor(),
        verifier=VerificationPipeline(sonar=SimpleNamespace(measures=measures)),
    ).run_many(
        str(project),
        ["src/main/java/example/First.java", "src/main/java/example/Second.java"],
        "original",
        "after",
        "model-a",
    )

    assert result["status"] == "rejected"
    assert result["failure_stage"] == "tests_modified"
    assert result["modified_test_files"] == ["src/test/java/example/FirstTest.java"]
    assert result["rollback_performed"] is True
    assert sonar_calls == ["original"]
    assert first.read_text(encoding="utf-8") == original
    metrics = json.loads((project / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["tests_modified"] is True
    assert metrics["failure_stage"] == "tests_modified"
    assert metrics["compile_success"] is None
    assert metrics["tests_success"] is None


def test_multi_file_pipeline_rejects_paths_outside_project(tmp_path, monkeypatch):
    project, _, _ = _multi_project(tmp_path, monkeypatch)
    outside = tmp_path / "Outside.java"
    outside.write_text("class Outside {}\n", encoding="utf-8")
    pipeline = MultiAgentPipeline(
        editor_factory=lambda model: FakeMultiFileEditor(),
        verifier=FakeVerifier(approved=True),
    )

    try:
        pipeline.run_many(
            str(project),
            [str(outside)],
            "original",
            "after",
            "model-a",
        )
    except ValueError as error:
        assert "dentro de project_root" in str(error)
    else:
        raise AssertionError("Se esperaba rechazar una ruta fuera del proyecto")


def test_multi_file_pipeline_reports_no_candidates_without_calling_editor(tmp_path, monkeypatch):
    project, first, second = _multi_project(tmp_path, monkeypatch)
    monkeypatch.setattr(
        "java_agent.agent.pipeline.generate_refactoring_plan",
        lambda path, project_key: RefactoringPlan(
            target_file=path,
            baseline_metrics=BaselineMetrics(),
            refactoring_plan=[],
        ).model_dump(),
    )

    def fail_if_called(model):
        raise AssertionError("El Editor no debe ejecutarse sin candidatos")

    pipeline = MultiAgentPipeline(
        editor_factory=fail_if_called,
        verifier=FakeVerifier(approved=True),
    )
    result = pipeline.run_many(
        str(project),
        ["src/main/java/example/First.java", "src/main/java/example/Second.java"],
        "original",
        "after",
        "model-a",
    )

    assert result["status"] == "no_candidates"
    assert "return value + 1;" not in first.read_text(encoding="utf-8")
    assert "return value + 1;" not in second.read_text(encoding="utf-8")
    metrics = json.loads((project / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["baseline_project_key"] == "original"
    assert metrics["result_project_key"] == "after"
    assert metrics["no_candidates"] is True
    assert metrics["plan_mode"] == "auto"
    assert metrics["plan_override_sha256"] is None


def test_multi_file_pipeline_reports_when_editor_returns_no_changes(tmp_path, monkeypatch):
    project, first, second = _multi_project(tmp_path, monkeypatch)

    class NoChangeEditor:
        last_editor_metrics = {"tokens_in": 20, "tokens_out": 10, "editor_latency_s": 1.0}

        def edit_files(self, plans, sources, **contract_arguments):
            return sources

    pipeline = MultiAgentPipeline(
        editor_factory=lambda model: NoChangeEditor(),
        verifier=FakeVerifier(approved=True),
    )

    result = pipeline.run_many(
        str(project),
        ["src/main/java/example/First.java", "src/main/java/example/Second.java"],
        "original",
        "after",
        "model-a",
    )

    assert result["status"] == "no_changes"
    assert result["verification"] is None
    assert "return value + 1;" not in first.read_text(encoding="utf-8")
    assert "return value + 1;" not in second.read_text(encoding="utf-8")
    metrics = json.loads((project / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["failure_stage"] == "editor_no_change"


def test_single_file_pipeline_records_editor_no_change(tmp_path, monkeypatch):
    project, source = _project(tmp_path, monkeypatch)

    class NoChangeEditor:
        last_editor_metrics = {"tokens_in": 20, "tokens_out": 10, "editor_latency_s": 1.0}

        def edit_code(self, plan, source, target_file):
            return source

    verifier = FakeVerifier(approved=True)
    result = MultiAgentPipeline(
        editor_factory=lambda model: NoChangeEditor(),
        verifier=verifier,
    ).run(
        str(project), "src/main/java/example/Example.java", "base", "after", "model"
    )

    assert result["status"] == "no_changes"
    assert verifier.component is None
    metrics = json.loads((project / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["failure_stage"] == "editor_no_change"
    assert metrics["status"] == "no_changes"


def _override_step(technique="Rename Variable"):
    return {
        "step": 1,
        "technique": technique,
        "target_location": "First.java -> calculate",
        "justification": "Usar un nombre más claro.",
        "preservation_rules": ["Conservar el comportamiento observable."],
    }


def test_multi_file_pipeline_applies_override_and_preserves_unlisted_auto_plan(tmp_path, monkeypatch):
    project, _, _ = _multi_project(tmp_path, monkeypatch)
    override_file = project.parent / "plan-override.json"
    override_data = {
        "file_plans": {
            "src/main/java/example/First.java": {
                "refactoring_plan": [_override_step()],
            },
        },
    }
    override_file.write_text(json.dumps(override_data), encoding="utf-8")
    captured = {}

    class CapturingEditor(FakeMultiFileEditor):
        def edit_files(self, plans, sources, **contract_arguments):
            captured["plans"] = plans
            return super().edit_files(plans, sources, **contract_arguments)

    pipeline = MultiAgentPipeline(
        editor_factory=lambda model: CapturingEditor(),
        verifier=FakeVerifier(approved=True),
    )
    result = pipeline.run_many(
        str(project),
        ["src/main/java/example/First.java", "src/main/java/example/Second.java"],
        "original",
        "after",
        "model-a",
        plan_override=str(override_file),
    )

    assert result["status"] == "approved"
    assert [step["technique"] for step in captured["plans"]["src/main/java/example/First.java"]["refactoring_plan"]] == ["Rename Variable"]
    assert [step["technique"] for step in captured["plans"]["src/main/java/example/Second.java"]["refactoring_plan"]] == ["Extract Function"]
    assert captured["plans"]["src/main/java/example/First.java"]["baseline_metrics"]["cognitive_complexity"] == 8
    metrics = json.loads((project / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["plan_mode"] == "enriched"
    assert metrics["plan_override_sha256"] == hashlib.sha256(
        override_file.read_bytes()
    ).hexdigest()
    assert metrics["tokens_in"] == 250
    assert metrics["tokens_out"] == 100
    assert metrics["editor_latency_s"] == 2.5


def test_multi_file_pipeline_override_target_files_replace_cli_targets(tmp_path, monkeypatch):
    project, first, second = _multi_project(tmp_path, monkeypatch)
    override_file = project.parent / "target-override.json"
    override_file.write_text(json.dumps({
        "target_files": ["src/main/java/example/Second.java"],
        "file_plans": {
            "src/main/java/example/Second.java": {
                "refactoring_plan": [_override_step()],
            },
        },
    }), encoding="utf-8")
    captured = {}

    class CapturingEditor:
        last_editor_metrics = {"tokens_in": 20, "tokens_out": 10, "editor_latency_s": 0.5}

        def edit_files(self, plans, sources, **contract_arguments):
            captured["plans"] = plans
            captured["sources"] = sources
            return sources

    pipeline = MultiAgentPipeline(
        editor_factory=lambda model: CapturingEditor(),
        verifier=FakeVerifier(approved=True),
    )
    result = pipeline.run_many(
        str(project),
        ["src/main/java/example/First.java"],
        "original",
        "after",
        "model-a",
        plan_override=str(override_file),
    )

    assert result["status"] == "no_changes"
    assert list(captured["sources"]) == ["src/main/java/example/Second.java"]
    assert first.is_file() and second.is_file()


def test_multi_file_pipeline_rejects_nonexistent_override_file_before_sonar(tmp_path, monkeypatch):
    project, _, _ = _multi_project(tmp_path, monkeypatch)
    monkeypatch.setattr(
        "java_agent.agent.pipeline.SonarQubeClient",
        lambda: (_ for _ in ()).throw(AssertionError("Sonar no debe consultarse antes de validar")),
    )
    pipeline = MultiAgentPipeline(
        editor_factory=lambda model: FakeMultiFileEditor(),
        verifier=FakeVerifier(approved=True),
    )

    try:
        pipeline.run_many(
            str(project),
            ["src/main/java/example/First.java"],
            "original",
            "after",
            "model-a",
            plan_override=str(project / "missing.json"),
        )
    except ValueError as error:
        assert "No se pudo leer el plan override" in str(error)
    else:
        raise AssertionError("Se esperaba error por archivo override inexistente")


def test_multi_file_pipeline_rejects_malformed_override_json(tmp_path, monkeypatch):
    project, _, _ = _multi_project(tmp_path, monkeypatch)
    override_file = project.parent / "malformed-override.json"
    override_file.write_text('{"file_plans": ', encoding="utf-8")
    pipeline = MultiAgentPipeline(
        editor_factory=lambda model: FakeMultiFileEditor(),
        verifier=FakeVerifier(approved=True),
    )

    try:
        pipeline.run_many(
            str(project),
            ["src/main/java/example/First.java"],
            "original",
            "after",
            "model-a",
            plan_override=str(override_file),
        )
    except ValueError as error:
        assert "JSON UTF-8 válido" in str(error)
    else:
        raise AssertionError("Se esperaba error por JSON inválido")


def test_multi_file_pipeline_rejects_invalid_override_route_and_technique(tmp_path, monkeypatch):
    project, _, _ = _multi_project(tmp_path, monkeypatch)
    pipeline = MultiAgentPipeline(
        editor_factory=lambda model: FakeMultiFileEditor(),
        verifier=FakeVerifier(approved=True),
    )
    for override_data, expected_error in (
        (
            {"file_plans": {"src/main/java/example/Missing.java": {
                "refactoring_plan": [_override_step()],
            }}},
            "no existe como archivo Java",
        ),
        (
            {"file_plans": {"src/main/java/example/First.java": {
                "refactoring_plan": [_override_step("Invented Technique")],
            }}},
            "Técnica 'Invented Technique' no permitida",
        ),
        (
            {"file_plans": {"src/main/java/example/First.java": {
                "refactoring_plan": [],
            }}},
            "debe ser una lista no vacía",
        ),
    ):
        override_file = project.parent / "invalid-override.json"
        override_file.write_text(json.dumps(override_data), encoding="utf-8")
        try:
            pipeline.run_many(
                str(project),
                ["src/main/java/example/First.java"],
                "original",
                "after",
                "model-a",
                plan_override=str(override_file),
            )
        except ValueError as error:
            assert expected_error in str(error)
        else:
            raise AssertionError(f"Se esperaba error que contuviera: {expected_error}")


def test_both_pipeline_commands_reject_dirty_run_directory_without_changes(tmp_path, monkeypatch):
    for marker in ("metrics.json", "rejected", "editor_raw"):
        project, _, _ = _multi_project(tmp_path / marker, monkeypatch)
        marker_path = project / marker
        if marker == "metrics.json":
            marker_path.write_text("{}", encoding="utf-8")
        else:
            marker_path.mkdir()
            (marker_path / "preserve.txt").write_text("untouched", encoding="utf-8")
        pipeline = MultiAgentPipeline(
            editor_factory=lambda model: FakeMultiFileEditor(),
            verifier=FakeVerifier(approved=True),
        )
        calls = [
            lambda: pipeline.run(
                str(project), "src/main/java/example/First.java", "original", "after", "model-a"
            ),
            lambda: pipeline.run_many(
                str(project), ["src/main/java/example/First.java"], "original", "after", "model-a"
            ),
        ]
        for run in calls:
            before = sorted((path.relative_to(project).as_posix(), path.read_bytes())
                            for path in project.rglob("*") if path.is_file())
            try:
                run()
            except FileExistsError as error:
                assert marker in str(error)
            else:
                raise AssertionError(f"Se esperaba abortar al encontrar {marker}")
            after = sorted((path.relative_to(project).as_posix(), path.read_bytes())
                           for path in project.rglob("*") if path.is_file())
            assert after == before


def test_editor_multi_file_requires_exact_json_routes_and_records_usage(tmp_path):
    class FakeCompletions:
        def create(self, **kwargs):
            self.arguments = kwargs
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({
                    "justification": {
                        "structural_changes": "No structural changes.",
                        "cyclomatic_complexity_risk": "No new conditional branches.",
                    },
                    "files": {
                        "First.java": "class First {}",
                        "Second.java": "class Second {}",
                    }
                })))],
                usage=SimpleNamespace(prompt_tokens=200, completion_tokens=80),
            )

    completions = FakeCompletions()
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    editor = AgentOrchestrator(client=client, model="fake-model")
    editor.configure_run(tmp_path / "editor_raw")
    plans = {
        name: _plan(name)
        for name in ("First.java", "Second.java")
    }
    sources = {
        "First.java": "class First {}",
        "Second.java": "class Second {}",
    }

    result = editor.edit_files(plans, sources)

    assert result == sources
    assert completions.arguments["temperature"] == 0
    assert editor.last_editor_metrics["tokens_in"] == 200
    assert editor.last_editor_metrics["tokens_out"] == 80
    assert json.loads(
        (tmp_path / "editor_raw/call-1.txt").read_text(encoding="utf-8")
    ) == {
        "justification": {
            "structural_changes": "No structural changes.",
            "cyclomatic_complexity_risk": "No new conditional branches.",
        },
        "files": {"First.java": "class First {}", "Second.java": "class Second {}"},
    }
    assert (tmp_path / "editor_raw/call-1.request.json").is_file()
