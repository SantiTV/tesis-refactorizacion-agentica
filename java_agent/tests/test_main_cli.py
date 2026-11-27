import json
import sys
from pathlib import Path

import pytest

from java_agent import main


def test_sonar_plan_saves_plan_in_project_root(tmp_path, monkeypatch, capsys):
    project_root = tmp_path / "project"
    source_file = project_root / "src" / "Main.java"
    source_file.parent.mkdir(parents=True)
    source_file.write_text("class Main {}", encoding="utf-8")
    (project_root / "pom.xml").write_text("<project />", encoding="utf-8")
    expected_plan = {"target_file": str(source_file), "refactoring_plan": []}
    monkeypatch.setattr(main, "generate_refactoring_plan", lambda *args: expected_plan)
    monkeypatch.setattr(sys, "argv", [
        "java_agent", "sonar-plan", str(source_file), "sample-project",
    ])

    main.main()

    saved_plan = json.loads((project_root / "plan.json").read_text(encoding="utf-8"))
    assert saved_plan == expected_plan
    assert json.loads(capsys.readouterr().out) == expected_plan


def test_ask_loads_plan_from_project_root(tmp_path, monkeypatch, capsys):
    project_root = tmp_path / "project"
    project_root.mkdir()
    plan = {"target_file": "src/Main.java", "refactoring_plan": []}
    (project_root / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    captured = {}

    class FakeOrchestrator:
        def ask(self, message):
            captured["message"] = message
            return "ok"

    monkeypatch.setattr(main, "AgentOrchestrator", FakeOrchestrator)
    monkeypatch.setattr(sys, "argv", [
        "java_agent", "ask", "Aplica el plan", "--project-root", str(project_root),
    ])

    main.main()

    assert "Proyecto Java objetivo:" in captured["message"]
    assert "PLAN DE REFACTORIZACIÓN (plan.json):" in captured["message"]
    assert json.dumps(plan, indent=2, ensure_ascii=False) in captured["message"]
    assert json.loads(capsys.readouterr().out) == "ok"


def test_pipeline_multi_dispatches_all_requested_files(tmp_path, monkeypatch, capsys):
    project_root = tmp_path / "project"
    project_root.mkdir()
    captured = {}

    class FakePipeline:
        def run_many(self, **kwargs):
            captured.update(kwargs)
            return {"status": "approved"}

    monkeypatch.setattr(main, "MultiAgentPipeline", FakePipeline)
    monkeypatch.setattr(sys, "argv", [
        "java_agent",
        "pipeline-multi",
        str(project_root),
        "original",
        "after",
        "src/First.java",
        "src/Second.java",
        "--model",
        "model-x",
        "--plan-override",
        "override.json",
    ])

    main.main()

    assert captured["project_root"] == str(project_root)
    assert captured["baseline_project_key"] == "original"
    assert captured["result_project_key"] == "after"
    assert captured["target_files"] == ["src/First.java", "src/Second.java"]
    assert captured["model"] == "model-x"
    assert captured["plan_override"] == "override.json"
    assert captured["temperature"] == 0
    assert captured["max_tokens"] == 8192
    assert captured["sdk_max_retries"] == 2
    assert captured["system_prompt"]
    assert captured["extra_body"] is None
    assert json.loads(capsys.readouterr().out) == {"status": "approved"}


def test_pipeline_multi_parses_optional_editor_settings(tmp_path, monkeypatch, capsys):
    project_root = tmp_path / "project"
    project_root.mkdir()
    prompt_path = tmp_path / "prompt.txt"
    prompt_path.write_text("prompt override", encoding="utf-8")
    extra_body_path = tmp_path / "extra-body.json"
    extra_body_path.write_text('{"reasoning":{"effort":"medium"}}', encoding="utf-8")
    captured = {}

    class FakePipeline:
        def run_many(self, **kwargs):
            captured.update(kwargs)
            return {"status": "approved"}

    monkeypatch.setattr(main, "MultiAgentPipeline", FakePipeline)
    monkeypatch.setattr(sys, "argv", [
        "java_agent", "pipeline-multi", str(project_root), "original", "after",
        "src/Main.java", "--temperature", "0.5", "--max-tokens", "1200",
        "--system-prompt-file", str(prompt_path), "--extra-body-json",
        f"@{extra_body_path}", "--task-id", "task-17",
        "--repetition", "3", "--results-log", str(tmp_path / "runs.jsonl"),
    ])

    main.main()

    assert captured["temperature"] == 0.5
    assert captured["max_tokens"] == 1200
    assert captured["system_prompt"] == "prompt override"
    assert captured["extra_body"] == {"reasoning": {"effort": "medium"}}
    assert captured["task_id"] == "task-17"
    assert captured["repetition"] == 3
    assert captured["results_log"] == str(tmp_path / "runs.jsonl")
    assert captured["sdk_max_retries"] == 2
    assert json.loads(capsys.readouterr().out) == {"status": "approved"}


def test_pipeline_cli_passes_editor_settings(tmp_path, monkeypatch, capsys):
    project_root = tmp_path / "project"
    project_root.mkdir()
    captured = {}

    class FakePipeline:
        def run(self, **kwargs):
            captured.update(kwargs)
            return {"status": "approved"}

    monkeypatch.setattr(main, "MultiAgentPipeline", FakePipeline)
    monkeypatch.setattr(sys, "argv", [
        "java_agent", "pipeline", str(project_root), "src/Main.java",
        "base", "after", "--temperature", "1.25", "--max-tokens", "512",
        "--max-retries", "4",
        "--task-id", "task-single", "--repetition", "2",
    ])

    main.main()

    assert captured["temperature"] == 1.25
    assert captured["max_tokens"] == 512
    assert captured["system_prompt"] == main.EDITOR_SYSTEM_PROMPT
    assert captured["extra_body"] is None
    assert captured["task_id"] == "task-single"
    assert captured["repetition"] == 2
    assert captured["sdk_max_retries"] == 4
    assert json.loads(capsys.readouterr().out) == {"status": "approved"}


@pytest.mark.parametrize(
    ("option", "value"),
    [
        ("--temperature", "2.01"),
        ("--temperature", "nan"),
        ("--max-tokens", "0"),
        ("--max-tokens", "1.5"),
        ("--max-retries", "-1"),
        ("--extra-body-json", "[]"),
    ],
)
def test_pipeline_options_reject_invalid_values(tmp_path, monkeypatch, option, value):
    monkeypatch.setattr(sys, "argv", [
        "java_agent", "pipeline-multi", str(tmp_path), "base", "after",
        "src/Main.java", option, value,
    ])
    with pytest.raises(SystemExit) as error:
        main.main()
    assert error.value.code == 2
