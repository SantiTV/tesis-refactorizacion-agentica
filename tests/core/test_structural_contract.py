from pathlib import Path

import pytest
from pydantic import ValidationError

from java_agent.core.analysis import planner
from java_agent.core.analysis.dependency_graph import DependencyGraph
from java_agent.core.analysis.planner import build_refactoring_contract
from java_agent.core.io.file_hashes import compute_test_file_hashes, find_modified_tests
from java_agent.tools.schemas import STRUCTURAL_CATEGORIES, RefactoringContract

CAT1, CAT2, CAT3, CAT4 = STRUCTURAL_CATEGORIES
A = "src/main/java/p/A.java"
B = "src/main/java/p/B.java"
CLIENT = "src/main/java/p/Client.java"


def _write(root: Path, relative: str, content: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _graph(edges: dict[str, set[str]], *known: str) -> DependencyGraph:
    """Grafo realista: ``jdeps`` también lista las clases sin aristas internas."""
    files = set(edges) | {target for targets in edges.values() for target in targets} | set(known)
    return DependencyGraph(
        class_edges={},
        class_to_file={f"p.{Path(item).stem}": item for item in files},
        file_edges={source: frozenset(targets) for source, targets in edges.items()},
        tool_version="test",
        classes_dir="target/classes",
    )


def _targets(root: Path, *relatives: str) -> dict[str, Path]:
    return {relative: root / relative for relative in relatives}


def _plans(*relatives: str, steps: list[dict] | None = None) -> dict[str, dict]:
    return {relative: {"refactoring_plan": steps or []} for relative in relatives}


def test_coupled_low_cohesion_targets_get_categories_two_and_three(tmp_path):
    _write(tmp_path, A, "package p; public class A { private B b = new B(); public int run() { return b.value(); } }")
    _write(tmp_path, B, """package p;
public class B {
    private int x;
    private int y;
    public int value() { return x; }
    public int other() { return y; }
}""")
    _write(tmp_path, "src/test/java/p/ATest.java", "class ATest {}")

    contract = build_refactoring_contract(
        tmp_path, _targets(tmp_path, A, B), _plans(A, B), "auto", graph=_graph({A: {B}})
    )

    assert contract.plan_contract_version == "v2.0-final"
    assert contract.target_files == [A, B]
    assert contract.structural_categories == [CAT2, CAT3]
    assert contract.structural_evidence[CAT2] == [f"{A} -> {B}"]
    assert contract.structural_evidence[CAT3] == ["p.B: LCOM4=2"]
    assert contract.dependent_context_files == []
    assert "public p.A#run(): int" in contract.preservation_constraints
    assert "public p.B#value(): int" in contract.preservation_constraints
    assert list(contract.test_file_hashes) == ["src/test/java/p/ATest.java"]
    assert contract.dependency_graph["granularity"] == "class"


def test_hierarchy_and_callers_outside_targets_get_categories_one_and_four(tmp_path):
    _write(tmp_path, A, "package p; public class A implements Runnable { public void run() { } }")
    _write(tmp_path, CLIENT, "package p; public class Client { A a = new A(); }")
    _write(tmp_path, "src/main/java/p/Child.java", "package p; public class Child extends A { }")
    graph = _graph({CLIENT: {A}, "src/main/java/p/Child.java": {A}})

    contract = build_refactoring_contract(
        tmp_path, _targets(tmp_path, A), _plans(A), "enriched", graph=graph
    )

    assert contract.plan_mode == "enriched"
    # Orden determinista (alfabético): Child antes que Client.
    assert contract.dependent_context_files == ["src/main/java/p/Child.java", CLIENT]
    assert contract.structural_categories == [CAT1, CAT4]
    assert any("p.A implementa/extiende Runnable" in item for item in contract.structural_evidence[CAT1])
    assert any("p.Child" in item and "hereda" in item for item in contract.structural_evidence[CAT1])
    assert any(item.startswith(CLIENT) for item in contract.structural_evidence[CAT4])


def test_callers_in_another_module_are_marked_in_the_evidence(tmp_path):
    other = "mod-b/src/main/java/q/Remote.java"
    target = "mod-a/src/main/java/p/Api.java"
    _write(tmp_path, target, "package p; public class Api { public void call() { } }")
    _write(tmp_path, other, "package q; public class Remote { }")

    contract = build_refactoring_contract(
        tmp_path, _targets(tmp_path, target), _plans(target), "auto", graph=_graph({other: {target}})
    )

    assert contract.structural_categories == [CAT4]
    assert "[módulo distinto]" in contract.structural_evidence[CAT4][0]


def test_isolated_simple_target_has_no_structural_category(tmp_path):
    _write(tmp_path, A, "package p; public class A { private int n; public int get() { return n; } public void inc() { n++; } }")

    contract = build_refactoring_contract(
        tmp_path, _targets(tmp_path, A), _plans(A), "auto", graph=_graph({}, A)
    )

    assert contract.structural_categories == []
    assert contract.structural_evidence == {}


def test_public_mutable_field_marks_encapsulation_category(tmp_path):
    _write(tmp_path, A, "package p; public class A { public int counter; public void touch() { counter++; } }")

    contract = build_refactoring_contract(
        tmp_path, _targets(tmp_path, A), _plans(A), "auto", graph=_graph({}, A)
    )

    assert contract.structural_categories == [CAT3]
    assert contract.structural_evidence[CAT3] == ["p.A#counter: campo público mutable"]


def test_parameter_object_step_excludes_only_the_signature_it_names(tmp_path):
    _write(tmp_path, A, """package p;
public class A {
    public int compute(int a, int b, int c) { return a + b + c; }
    public int stable(int a) { return a; }
}""")
    steps = [{
        "step": 1,
        "technique": "Introduce Parameter Object",
        "target_location": "A.java -> compute, demasiados parámetros",
        "justification": "x",
    }]

    contract = build_refactoring_contract(
        tmp_path, _targets(tmp_path, A), _plans(A, steps=steps), "auto", graph=_graph({}, A)
    )

    assert contract.preservation_exclusions == ["public p.A#compute(int,int,int): int"]
    assert "public p.A#stable(int): int" in contract.preservation_constraints
    assert all("compute" not in item for item in contract.preservation_constraints)
    assert contract.analysis_warnings == []


def test_parameter_object_step_without_a_named_method_keeps_all_constraints_and_warns(tmp_path):
    _write(tmp_path, A, "package p; public class A { public int compute(int a, int b) { return a + b; } }")
    steps = [{
        "step": 1,
        "technique": "Introduce Parameter Object",
        "target_location": "A.java -> método reportado por SonarQube",
        "justification": "x",
    }]

    contract = build_refactoring_contract(
        tmp_path, _targets(tmp_path, A), _plans(A, steps=steps), "auto", graph=_graph({}, A)
    )

    assert contract.preservation_exclusions == []
    assert "public p.A#compute(int,int): int" in contract.preservation_constraints
    assert any("no nombra un método público" in item for item in contract.analysis_warnings)


def test_other_techniques_never_relax_preservation_constraints(tmp_path):
    _write(tmp_path, A, "package p; public class A { public int compute(int a) { return a; } }")
    steps = [{
        "step": 1,
        "technique": "Extract Function",
        "target_location": "A.java -> compute",
        "justification": "x",
    }]

    contract = build_refactoring_contract(
        tmp_path, _targets(tmp_path, A), _plans(A, steps=steps), "auto", graph=_graph({}, A)
    )

    assert contract.preservation_exclusions == []
    assert "public p.A#compute(int): int" in contract.preservation_constraints


def test_context_files_are_capped_deterministically_with_a_warning(tmp_path):
    _write(tmp_path, A, "package p; public class A { public void m() { } }")
    callers = {}
    for index in range(5):
        relative = f"src/main/java/p/C{index}.java"
        _write(tmp_path, relative, f"package p; public class C{index} {{ }}")
        callers[relative] = {A}

    contract = build_refactoring_contract(
        tmp_path, _targets(tmp_path, A), _plans(A), "auto",
        graph=_graph(callers), max_context_files=3,
    )

    assert contract.dependent_context_files == [
        "src/main/java/p/C0.java", "src/main/java/p/C1.java", "src/main/java/p/C2.java",
    ]
    assert any("Se omitieron 2" in item for item in contract.analysis_warnings)


def test_unreadable_context_file_is_reported_and_not_sent(tmp_path):
    _write(tmp_path, A, "package p; public class A { public void m() { } }")

    contract = build_refactoring_contract(
        tmp_path, _targets(tmp_path, A), _plans(A), "auto", graph=_graph({CLIENT: {A}})
    )

    assert contract.dependent_context_files == []
    assert any(CLIENT in item and "no se envía" in item for item in contract.analysis_warnings)


def test_syntax_errors_in_a_target_are_reported_as_warnings(tmp_path):
    _write(tmp_path, A, "package p; public class A { void m( { }")

    contract = build_refactoring_contract(
        tmp_path, _targets(tmp_path, A), _plans(A), "auto", graph=_graph({}, A)
    )

    assert any("errores de sintaxis" in item for item in contract.analysis_warnings)


@pytest.mark.parametrize("plan_mode", ["auto", "enriched"])
def test_dependency_graph_is_computed_in_every_multifile_mode(tmp_path, monkeypatch, plan_mode):
    _write(tmp_path, A, "package p; public class A { }")
    calls = []

    def fake_build(root):
        calls.append(Path(root))
        return _graph({}, A)

    monkeypatch.setattr(planner, "build_dependency_graph", fake_build)

    contract = build_refactoring_contract(tmp_path, _targets(tmp_path, A), _plans(A), plan_mode)

    assert calls == [tmp_path.resolve()]
    assert contract.plan_mode == plan_mode


def test_contract_version_is_fixed_to_v2_0_final():
    with pytest.raises(ValidationError):
        RefactoringContract(plan_contract_version="v1", target_files=["A.java"])
    assert RefactoringContract(target_files=["A.java"]).plan_contract_version == "v2.0-final"


def test_test_file_hashes_cover_the_whole_src_test_tree_and_detect_changes(tmp_path):
    _write(tmp_path, "src/test/java/p/ATest.java", "class ATest {}")
    _write(tmp_path, "src/test/resources/data.json", "{}")
    _write(tmp_path, "src/main/java/p/A.java", "class A {}")

    hashes = compute_test_file_hashes(tmp_path)

    assert sorted(hashes) == ["src/test/java/p/ATest.java", "src/test/resources/data.json"]
    assert all(len(value) == 64 for value in hashes.values())
    assert find_modified_tests(tmp_path, hashes) == []

    (tmp_path / "src/test/java/p/ATest.java").write_text("class ATest { /* editado */ }", encoding="utf-8")
    _write(tmp_path, "src/test/java/p/NewTest.java", "class NewTest {}")
    (tmp_path / "src/test/resources/data.json").unlink()

    assert find_modified_tests(tmp_path, hashes) == [
        "src/test/java/p/ATest.java",
        "src/test/java/p/NewTest.java",
        "src/test/resources/data.json",
    ]


def test_project_without_tests_has_empty_hashes(tmp_path):
    assert compute_test_file_hashes(tmp_path) == {}
    assert find_modified_tests(tmp_path, {}) == []
