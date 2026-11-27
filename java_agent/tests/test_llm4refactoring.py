import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from java_agent.workspace.benchmark import run_llm4refactoring
from java_agent.workspace.benchmark.run_llm4refactoring import (
    BenchmarkCase,
    LLM4RefactoringHarness,
    _load_context_manifest,
    _prepare_project_context,
    _write_jsonl,
    discover_cases,
    select_pilot,
)


def editor_response(source):
    return (
        "/* REFACTORING JUSTIFICATION\n"
        " * Structural changes: Applied the requested refactoring.\n"
        " * Cyclomatic complexity risk: No new conditional branches.\n"
        " */\n"
        f"{source}"
    )


class FakeClient:
    def __init__(self, content):
        self.content = content
        self.calls = []
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self.create)
        )

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            model="provider/test-model",
            choices=[
                SimpleNamespace(
                    finish_reason="stop",
                    message=SimpleNamespace(content=self.content),
                )
            ],
            usage=SimpleNamespace(
                prompt_tokens=51,
                completion_tokens=31,
                completion_tokens_details=SimpleNamespace(reasoning_tokens=7),
            ),
        )


def make_case(root: Path, category="Extract Method", case_id="1"):
    data_root = root / "data"
    case_dir = data_root / "dataset" / category / case_id
    case_dir.mkdir(parents=True)
    before = "class Example { void run() { int value = 1; } }\n"
    after = "class Example { void run() { int result = 1; } }\n"
    (case_dir / "before.java").write_text(before, encoding="utf-8")
    (case_dir / "after.java").write_text(after, encoding="utf-8")
    tests_dir = data_root / "tests" / category / case_id
    tests_dir.mkdir(parents=True)
    test_source = "class ExampleTest { String oracleSecret = \"test-only\"; }\n"
    (tests_dir / "test.java").write_text(test_source, encoding="utf-8")
    return BenchmarkCase(
        category=category,
        identifier=case_id,
        before_path=case_dir / "before.java",
        after_path=case_dir / "after.java",
        test_path=tests_dir / "test.java",
    )


def test_discover_and_select_pilot_stratifies_categories(tmp_path):
    for category in ("Rename Method", "Extract Method", "Inline Variable"):
        make_case(tmp_path, category)

    cases = discover_cases(tmp_path)
    selected = select_pilot(cases, limit=3)

    assert [case.category for case in selected] == [
        "Extract Method",
        "Inline Variable",
        "Rename Method",
    ]
    assert all(case.test_path and case.test_path.is_file() for case in selected)


def test_runner_sends_only_before_source_and_records_comparison_and_usage(tmp_path):
    case = make_case(tmp_path)
    source = case.before_path.read_text(encoding="utf-8")
    oracle = case.after_path.read_text(encoding="utf-8")
    test_source = case.test_path.read_text(encoding="utf-8")
    client = FakeClient(editor_response(oracle))
    harness = LLM4RefactoringHarness(
        "provider/test-model",
        client=client,
        temperature=0.4,
        max_tokens=2048,
        extra_body={"reasoning": {"effort": "low"}},
        max_retries=3,
    )

    result = harness.run_case(case, tmp_path / "out" / "case-1", task_id="pilot")

    user_content = client.calls[0]["messages"][1]["content"]
    assert source in user_content
    assert oracle not in user_content
    assert test_source not in user_content
    assert client.calls[0]["temperature"] == 0.4
    assert client.calls[0]["max_tokens"] == 2048
    assert client.calls[0]["extra_body"] == {"reasoning": {"effort": "low"}}
    assert result["case_id"] == "Extract Method/1"
    assert result["exact_match"] is True
    assert result["usage_available"] is True
    assert result["tokens_in"] == 51
    assert result["tokens_out"] == 31
    assert result["reasoning_tokens"] == 7
    assert result["verifier"]["status"] == "not_run"
    assert result["test_file_available"] is True

    request_text = (tmp_path / "out" / "case-1" / "editor.request.json").read_text(encoding="utf-8")
    metrics_text = (tmp_path / "out" / "case-1" / "metrics.json").read_text(encoding="utf-8")
    assert "oracleSecret" not in request_text
    assert "test-only" not in request_text
    assert "oracleSecret" not in metrics_text
    assert "test-only" not in metrics_text


def test_runner_records_empty_editor_output_without_marking_it_success(tmp_path):
    case = make_case(tmp_path)
    client = FakeClient("")
    harness = LLM4RefactoringHarness("provider/test-model", client=client)

    result = harness.run_case(case, tmp_path / "out" / "case-1")

    assert result["failure_stage"] == "editor_output_invalid"
    assert result["exact_match"] is None
    assert result["verifier"]["status"] == "not_run"
    assert (tmp_path / "out" / "case-1" / "metrics.json").is_file()


def test_runner_refuses_to_overwrite_existing_case_directory(tmp_path):
    case = make_case(tmp_path)
    output_dir = tmp_path / "out" / "case-1"
    output_dir.mkdir(parents=True)
    client = FakeClient(case.after_path.read_text(encoding="utf-8"))
    harness = LLM4RefactoringHarness("provider/test-model", client=client)

    with pytest.raises(FileExistsError):
        harness.run_case(case, output_dir)

    assert client.calls == []


def test_context_manifest_requires_distinct_project_keys(tmp_path):
    manifest = tmp_path / "contexts.json"
    payload = {
        "Extract Method/1": {
            "project_root": str(tmp_path / "project"),
            "target_file": "src/main/java/Outside.java",
            "baseline_project_key": "baseline",
            "result_project_key": "result",
        }
    }
    manifest.write_text(json.dumps(payload), encoding="utf-8")

    contexts = _load_context_manifest(manifest)
    assert contexts["Extract Method/1"]["result_project_key"] == "result"

    payload["Extract Method/1"]["result_project_key"] = "baseline"
    manifest.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="distintas"):
        _load_context_manifest(manifest)


def test_context_project_rejects_target_outside_project_before_copy(tmp_path):
    case = make_case(tmp_path)
    source_root = tmp_path / "source-project"
    source_root.mkdir()
    (source_root / "pom.xml").write_text("<project/>", encoding="utf-8")
    context = {
        "project_root": str(source_root),
        "target_file": "../outside.java",
        "baseline_project_key": "baseline",
        "result_project_key": "result",
    }

    with pytest.raises(ValueError, match="ruta relativa segura"):
        _prepare_project_context(context, case, tmp_path / "out")


def test_runner_uses_simulated_verifier_for_a_project_context(tmp_path, monkeypatch):
    case = make_case(tmp_path)
    copied_root = tmp_path / "output-project"
    copied_root.mkdir()
    target = copied_root / "Example.java"
    target.write_text("original", encoding="utf-8")
    baseline = {"cyclomatic_complexity": 5.0}
    report = SimpleNamespace(
        approved=False,
        compile_success=True,
        tests_success=True,
        sonar_success=True,
        reasons=["gate rejected"],
        metrics={
            "cyclomatic_complexity": SimpleNamespace(after=4.0, delta=-1.0)
        },
    )
    verifier_calls = []
    scope_calls = []

    def prepare_context(context, current_case, run_dir):
        assert current_case == case
        assert run_dir.is_dir()
        return copied_root, target, baseline, None

    class FakeVerifier:
        def __init__(self, sonar):
            assert sonar is not None

        def run(self, project_root, project_key, before, component=None, baseline_scope=None):
            verifier_calls.append((project_root, project_key, before))
            scope_calls.append((component, baseline_scope))
            return report

    monkeypatch.setattr(run_llm4refactoring, "_prepare_project_context", prepare_context)
    monkeypatch.setattr(run_llm4refactoring, "SonarQubeClient", lambda: object())
    monkeypatch.setattr(run_llm4refactoring, "VerificationPipeline", FakeVerifier)
    context = {
        "project_root": str(tmp_path / "original-project"),
        "target_file": "Example.java",
        "baseline_project_key": "baseline",
        "result_project_key": "result",
    }
    output = case.after_path.read_text(encoding="utf-8")
    harness = LLM4RefactoringHarness(
        "provider/test-model",
        client=FakeClient(editor_response(output)),
    )

    result = harness.run_case(
        case,
        tmp_path / "out" / "case-1",
        context=context,
    )

    assert result["verifier"]["status"] == "gate"
    assert result["verifier"]["compile_success"] is True
    assert result["verifier"]["tests_success"] is True
    assert result["verifier"]["metrics_before"] == baseline
    assert result["verifier"]["deltas"]["cyclomatic_complexity"] == -1.0
    assert verifier_calls == [(str(copied_root), "result", baseline)]
    # Archivo único: el Verifier evalúa el componente y declara baseline de componente.
    assert scope_calls == [("result:Example.java", "component")]
    # El adaptador valida y elimina el encabezado estructurado antes de guardar Java.
    assert target.read_text(encoding="utf-8") == output.strip()


def test_results_jsonl_appends_records_without_rewriting_previous_line(tmp_path):
    result_log = tmp_path / "results.jsonl"
    _write_jsonl(result_log, {"case_id": "one"})
    first_line = result_log.read_bytes()
    _write_jsonl(result_log, {"case_id": "two"})

    lines = result_log.read_bytes().splitlines(keepends=True)
    assert lines[0] == first_line
    assert [json.loads(line)["case_id"] for line in lines] == ["one", "two"]
