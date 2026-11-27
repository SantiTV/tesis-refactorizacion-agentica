import sys

from java_agent.core.verify.refactoring_miner import RefactoringMiner


def test_churn_counts_added_and_deleted_lines():
    added, deleted = RefactoringMiner._churn({
        "Example.java": ("class Example {\n  int value;\n}\n", "class Example {\n  long value;\n  int extra;\n}\n")
    })

    assert added == 2
    assert deleted == 1


def test_operations_extract_formal_refactorings_from_miner_json():
    operations = RefactoringMiner._operations({
        "commits": [{
            "refactorings": [{
                "type": "Extract Method",
                "description": "Extracted method calculate",
                "leftSideLocations": [{"filePath": "A.java"}],
                "rightSideLocations": [{"filePath": "A.java"}],
            }]
        }]
    })

    assert operations == [{
        "type": "Extract Method",
        "description": "Extracted method calculate",
        "leftSideLocations": [{"filePath": "A.java"}],
        "rightSideLocations": [{"filePath": "A.java"}],
    }]


def test_unconfigured_miner_is_explicit_but_does_not_affect_churn(tmp_path, monkeypatch):
    monkeypatch.delenv("REFACTORING_MINER_PATH", raising=False)

    result = RefactoringMiner().analyze(
        tmp_path,
        {"src/A.java": ("class A {}\n", "class A { int value; }\n")},
    )

    assert result.status == "unavailable"
    assert result.error == "REFACTORING_MINER_PATH no está configurado."
    assert result.churn_added_lines == 1
    assert result.churn_deleted_lines == 1


def test_miner_runs_on_temporary_before_after_git_snapshots(tmp_path, monkeypatch):
    source = tmp_path / "src/A.java"
    source.parent.mkdir(parents=True)
    source.write_text("class A { int before; }\n", encoding="utf-8")
    fake_cli = tmp_path / "fake_refactoring_miner.py"
    fake_cli.write_text(
        "import json, sys\n"
        "with open(sys.argv[-1], 'w', encoding='utf-8') as output:\n"
        "    json.dump({'commits': [{'refactorings': "
        "[{'type': 'Extract Method', 'description': 'extracted'}]}]}, output)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        RefactoringMiner,
        "_executable",
        staticmethod(lambda: ([sys.executable, str(fake_cli)], None)),
    )

    result = RefactoringMiner().analyze(
        tmp_path,
        {"src/A.java": ("class A { int before; }\n", "class A { int after; }\n")},
    )

    assert result.status == "completed"
    assert [operation["type"] for operation in result.operations] == ["Extract Method"]
    assert result.churn_added_lines == result.churn_deleted_lines == 1
