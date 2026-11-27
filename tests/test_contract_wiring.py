import json
from types import SimpleNamespace

import pytest

from java_agent.agent.orchestrator import AgentOrchestrator
from java_agent.agent.pipeline import MultiAgentPipeline
from java_agent.core.analysis.dependency_graph import DependencyAnalysisError, DependencyGraph
from java_agent.core.refactor.editor import (
    CONTRACT_INSTRUCTIONS,
    EditorOutputInvalidError,
    build_multi_file_editor_prompt,
)
from java_agent.tools.schemas import RefactoringContract

from java_agent.tests.test_pipeline import (  # noqa: F401  (fixtures autouse y helpers compartidos)
    FakeMultiFileEditor,
    FakeVerifier,
    _multi_project,
    _override_step,
    isolate_default_results_log,
    offline_dependency_graph,
)

FIRST = "src/main/java/example/First.java"
SECOND = "src/main/java/example/Second.java"
HELPER = "src/main/java/example/Helper.java"


def _plans(*paths):
    plan = {
        "target_file": "X.java",
        "baseline_metrics": {},
        "refactoring_plan": [],
    }
    return {path: dict(plan, target_file=path) for path in paths}


def _contract(targets, context=()):
    return RefactoringContract(
        plan_mode="auto",
        target_files=list(targets),
        dependent_context_files=list(context),
        preservation_constraints=["public example.First#calculate(int): int"],
        test_file_hashes={"src/test/java/example/FirstTest.java": "a" * 64},
    )


def test_prompt_without_contract_is_unchanged():
    prompt = build_multi_file_editor_prompt(_plans(FIRST), {FIRST: "class First {}"})

    assert "contract" not in prompt
    assert CONTRACT_INSTRUCTIONS not in prompt


def test_prompt_with_contract_includes_all_four_fields_and_read_only_context():
    contract = _contract([FIRST], [HELPER])

    prompt = build_multi_file_editor_prompt(
        _plans(FIRST), {FIRST: "class First {}"}, contract, {HELPER: "class Helper {}"}
    )

    assert CONTRACT_INSTRUCTIONS in prompt
    payload = json.loads(prompt.split("ARCHIVOS Y PLANES:\n", 1)[1])
    sent = payload["contract"]
    assert sent["plan_contract_version"] == "v2.0-final"
    assert sent["target_files"] == [FIRST]
    assert sent["dependent_context_files"] == {HELPER: "class Helper {}"}
    assert sent["preservation_constraints"] == ["public example.First#calculate(int): int"]
    assert sent["test_file_hashes"] == {"src/test/java/example/FirstTest.java": "a" * 64}
    assert list(payload["files"]) == [FIRST]


@pytest.mark.parametrize(
    "contract, context, message",
    [
        (_contract([SECOND]), {}, "target_files"),
        (_contract([FIRST], [HELPER]), {}, "context_sources"),
        (_contract([FIRST], [FIRST]), {FIRST: "x"}, "no puede ser también"),
    ],
)
def test_prompt_rejects_inconsistent_contract_and_context(contract, context, message):
    with pytest.raises(ValueError, match=message):
        build_multi_file_editor_prompt(_plans(FIRST), {FIRST: "class First {}"}, contract, context)


def test_orchestrator_sends_contract_in_the_real_request_and_still_requires_target_only_output():
    sent = {}

    class Completions:
        def create(self, **kwargs):
            sent.update(kwargs)
            body = {
                "justification": {"structural_changes": "none", "cyclomatic_complexity_risk": "none"},
                "files": {FIRST: "class First {}", HELPER: "class Helper {}"},
            }
            return SimpleNamespace(
                model="m",
                choices=[SimpleNamespace(
                    finish_reason="stop",
                    message=SimpleNamespace(content=json.dumps(body)),
                )],
                usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1),
            )

    client = SimpleNamespace(chat=SimpleNamespace(completions=Completions()))
    orchestrator = AgentOrchestrator(client=client, model="m")

    with pytest.raises(EditorOutputInvalidError, match="inesperadas"):
        orchestrator.edit_files(
            _plans(FIRST),
            {FIRST: "class First {}"},
            contract=_contract([FIRST], [HELPER]),
            context_sources={HELPER: "class Helper {}"},
        )

    user_message = sent["messages"][1]["content"]
    assert "class Helper {}" in user_message
    assert "preservation_constraints" in user_message


@pytest.mark.parametrize("override", [False, True])
def test_run_many_records_the_contract_in_plan_and_metrics_for_both_plan_modes(
    tmp_path, monkeypatch, override
):
    project, first, second = _multi_project(tmp_path, monkeypatch)
    # Solo la API pública/protegida genera preservation_constraints.
    first.write_text(
        "package example; public class First { public int calculate(int value) { return value; } }\n",
        encoding="utf-8",
    )
    tests_dir = project / "src/test/java/example"
    tests_dir.mkdir(parents=True)
    (tests_dir / "FirstTest.java").write_text("class FirstTest {}", encoding="utf-8")
    captured = {}

    class CapturingEditor(FakeMultiFileEditor):
        def edit_files(self, plans, sources, **contract_arguments):
            captured.update(contract_arguments)
            return super().edit_files(plans, sources)

    arguments = {}
    if override:
        override_file = project.parent / "override.json"
        override_file.write_text(
            json.dumps({"file_plans": {FIRST: {"refactoring_plan": [_override_step()]}}}),
            encoding="utf-8",
        )
        arguments["plan_override"] = str(override_file)

    result = MultiAgentPipeline(
        editor_factory=lambda model: CapturingEditor(),
        verifier=FakeVerifier(approved=True),
    ).run_many(str(project), [FIRST, SECOND], "original", "after", "model-a", **arguments)

    assert result["status"] == "approved"
    expected_mode = "enriched" if override else "auto"
    plan = json.loads((project / "plan.json").read_text(encoding="utf-8"))
    assert plan["plan_contract_version"] == "v2.0-final"
    assert plan["plan_mode"] == expected_mode
    assert plan["target_files"] == [FIRST, SECOND]
    assert plan["dependency_graph"]["granularity"] == "class"
    assert plan["dependency_graph"]["tool_version"] == "test-jdeps"
    assert "src/test/java/example/FirstTest.java" in plan["test_file_hashes"]
    assert plan["preservation_constraints"] == [
        "public class example.First",
        "public example.First#calculate(int): int",
    ]
    assert plan["dependent_context_files"] == []

    metrics = json.loads((project / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["plan_contract_version"] == "v2.0-final"
    assert metrics["plan_mode"] == expected_mode
    assert metrics["test_file_hashes"] == plan["test_file_hashes"]
    assert len(metrics["contract_sha256"]) == 64
    assert metrics["dependency_tool_version"] == "test-jdeps"

    contract = captured["contract"]
    assert isinstance(contract, RefactoringContract)
    assert contract.target_files == [FIRST, SECOND]
    assert captured["context_sources"] == {}


def test_run_many_sends_dependent_files_as_context_and_callers_as_editable(tmp_path, monkeypatch):
    project, _, _ = _multi_project(tmp_path, monkeypatch)
    helper = project / HELPER
    helper.write_text("package example; class Helper { First first; }\n", encoding="utf-8")
    graph = DependencyGraph(
        class_edges={},
        class_to_file={"example.First": FIRST, "example.Second": SECOND, "example.Helper": HELPER},
        file_edges={HELPER: frozenset({FIRST})},
        tool_version="test-jdeps",
        classes_dir="target/classes",
    )
    real_builder = __import__(
        "java_agent.core.analysis.planner", fromlist=["build_refactoring_contract"]
    ).build_refactoring_contract
    monkeypatch.setattr(
        "java_agent.agent.pipeline.build_refactoring_contract",
        lambda root, targets, plans, mode: real_builder(root, targets, plans, mode, graph=graph),
    )
    captured = {}

    class CapturingEditor(FakeMultiFileEditor):
        def edit_files(self, plans, sources, **contract_arguments):
            captured.update(contract_arguments)
            return super().edit_files(plans, sources)

    result = MultiAgentPipeline(
        editor_factory=lambda model: CapturingEditor(),
        verifier=FakeVerifier(approved=True),
    ).run_many(str(project), [FIRST, SECOND], "original", "after", "model-a")

    assert result["status"] == "approved"
    assert captured["contract"].dependent_context_files == [HELPER]
    assert captured["contract"].editable_caller_files == [HELPER]
    assert captured["context_sources"] == {HELPER: helper.read_text(encoding="utf-8")}
    # El Editor de este test no cambia el llamador, así que no se escribe ni se rastrea como cambio.
    assert helper.read_text(encoding="utf-8") == "package example; class Helper { First first; }\n"
    assert result["changed_files"] == [FIRST, SECOND]


def test_run_many_applies_editor_changes_to_editable_caller(tmp_path, monkeypatch):
    project, _, _ = _multi_project(tmp_path, monkeypatch)
    helper = project / HELPER
    helper.write_text("package example; class Helper { First first; }\n", encoding="utf-8")
    graph = DependencyGraph(
        class_edges={},
        class_to_file={"example.First": FIRST, "example.Second": SECOND, "example.Helper": HELPER},
        file_edges={HELPER: frozenset({FIRST})},
        tool_version="test-jdeps",
        classes_dir="target/classes",
    )
    real_builder = __import__(
        "java_agent.core.analysis.planner", fromlist=["build_refactoring_contract"]
    ).build_refactoring_contract
    monkeypatch.setattr(
        "java_agent.agent.pipeline.build_refactoring_contract",
        lambda root, targets, plans, mode: real_builder(root, targets, plans, mode, graph=graph),
    )

    class CallerEditor(FakeMultiFileEditor):
        def edit_files(self, plans, sources, **contract_arguments):
            assert set(plans) == {FIRST, SECOND, HELPER}
            edited = super().edit_files(plans, sources, **contract_arguments)
            edited[HELPER] = sources[HELPER].replace("First first;", "First first; int adapted;")
            return edited

    result = MultiAgentPipeline(
        editor_factory=lambda model: CallerEditor(),
        verifier=FakeVerifier(approved=True),
    ).run_many(str(project), [FIRST, SECOND], "original", "after", "model-a")

    assert result["status"] == "approved"
    assert set(result["changed_files"]) == {FIRST, SECOND, HELPER}
    assert "int adapted;" in helper.read_text(encoding="utf-8")


def test_contract_failure_is_recorded_as_analysis_not_sonar_and_skips_the_editor(tmp_path, monkeypatch):
    project, _, _ = _multi_project(tmp_path, monkeypatch)
    editor_calls = []

    def failing_builder(root, targets, plans, mode):
        raise DependencyAnalysisError("La compilación previa al análisis falló")

    monkeypatch.setattr("java_agent.agent.pipeline.build_refactoring_contract", failing_builder)
    pipeline = MultiAgentPipeline(
        editor_factory=lambda model: editor_calls.append(model),
        verifier=FakeVerifier(approved=True),
    )

    with pytest.raises(RuntimeError, match="compilación previa"):
        pipeline.run_many(str(project), [FIRST, SECOND], "original", "after", "model-a")

    assert editor_calls == []
    metrics = json.loads((project / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["status"] == "error"
    assert metrics["failure_stage"] == "analysis"
