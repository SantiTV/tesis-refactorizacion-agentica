import json

import pytest

from java_agent.core.analysis.dependency_graph import DependencyGraph
from java_agent.core.analysis.java_ast import analyze_source
from java_agent.core.analysis.planner import (SONAR_BASELINE_METRICS,
                                              build_preservation_constraints,
                                              build_refactoring_contract,
                                              build_refactoring_plan)
from java_agent.core.refactor.editor import (build_editor_prompt,
                                             build_multi_file_editor_prompt,
                                             extract_java_code,
                                             parse_single_file_editor_output,
                                             parse_multi_file_editor_output,
                                             validate_editor_output)
from java_agent.tools.schemas import RefactoringContract, RefactoringPlan


def test_planner_maps_complexity_and_issue_to_catalog():
    plan = build_refactoring_plan(
        "OrderService.java",
        {
            "metrics": {
                "complexity": 18,
                "cognitive_complexity": 22,
                "code_smells": 2,
                "sqale_index": 20,
                "coverage": 88.5,
                "duplicated_lines_density": 3,
            },
            "issues": [{"message": "Method has 6 parameters and a magic number"}],
        },
    )
    assert [step.technique for step in plan.refactoring_plan] == ["Extract Function", "Introduce Parameter Object"]
    assert plan.baseline_metrics.test_coverage_pct == 88.5


def test_editor_removes_fence_but_rejects_deleted_assertion():
    original = "class A { void run() { assert true; } }"
    edited = extract_java_code("```java\nclass A { void run() { assert true; } }\n```")
    assert "```" not in edited
    plan = build_refactoring_plan(
        "A.java",
        {"metrics": {
            "complexity": 1,
            "cognitive_complexity": 1,
            "code_smells": 0,
            "sqale_index": 1,
            "coverage": 100,
            "duplicated_lines_density": 0,
        }, "issues": []},
    )
    validate_editor_output(original, edited, plan)


def test_single_file_output_requires_structured_rationale_and_strips_it():
    response = """/* REFACTORING JUSTIFICATION
 * Structural changes: Extracted the conditional branch into a helper.
 * Cyclomatic complexity risk: none; no conditional branches were added.
 */
class A {}
"""

    source, rationale = parse_single_file_editor_output(response)

    assert source == "class A {}"
    assert rationale == {
        "structural_changes": "Extracted the conditional branch into a helper.",
        "cyclomatic_complexity_risk": "none; no conditional branches were added.",
    }


def test_single_file_output_rejects_missing_or_empty_rationale():
    with pytest.raises(ValueError, match="REFACTORING JUSTIFICATION"):
        parse_single_file_editor_output("class A {}")
    with pytest.raises(ValueError, match="no pueden estar vacíos"):
        parse_single_file_editor_output(
            "/* REFACTORING JUSTIFICATION\n"
            " * Structural changes: \n"
            " * Cyclomatic complexity risk: none\n"
            " */\nclass A {}"
        )


def test_multi_file_output_requires_rationale_and_exact_plan_routes():
    plans = {"A.java": _minimal_plan("A.java")}
    sources = {"A.java": "class A {}"}
    response = {
        "justification": {
            "structural_changes": "No structural changes.",
            "cyclomatic_complexity_risk": "No new branches.",
        },
        "files": {"A.java": "class A {}"},
    }

    assert parse_multi_file_editor_output(
        json.dumps(response),
        plans,
        sources,
    ) == sources
    response["files"]["Unplanned.java"] = "class Unplanned {}"
    with pytest.raises(ValueError, match="no coinciden"):
        parse_multi_file_editor_output(json.dumps(response), plans, sources)


def test_multi_file_output_strips_justification_header_from_file_content():
    plans = {"A.java": _minimal_plan("A.java")}
    sources = {"A.java": "class A {}"}
    header = (
        "/* REFACTORING JUSTIFICATION\n"
        " * Structural changes: none\n"
        " * Cyclomatic complexity risk: none\n"
        " */\n"
    )
    response = {
        "justification": {
            "structural_changes": "No structural changes.",
            "cyclomatic_complexity_risk": "No new branches.",
        },
        "files": {"A.java": header + "class A { int x; }"},
    }

    result = parse_multi_file_editor_output(json.dumps(response), plans, sources)

    assert result == {"A.java": "class A { int x; }"}


def test_justification_only_multi_file_output_is_not_a_change():
    plans = {"A.java": _minimal_plan("A.java")}
    sources = {"A.java": "class A {}"}
    header = (
        "/* REFACTORING JUSTIFICATION\n"
        " * Structural changes: none\n"
        " * Cyclomatic complexity risk: none\n"
        " */\n"
    )
    response = {
        "justification": {
            "structural_changes": "none",
            "cyclomatic_complexity_risk": "none",
        },
        "files": {"A.java": header + "class A {}\n"},
    }

    result = parse_multi_file_editor_output(json.dumps(response), plans, sources)

    assert result["A.java"] == sources["A.java"] + "\n"
    response["files"]["A.java"] = header + "class A {}"
    result = parse_multi_file_editor_output(json.dumps(response), plans, sources)
    assert result == sources


def test_justification_only_output_keeps_leading_whitespace_of_source_unchanged():
    plans = {"A.java": _minimal_plan("A.java")}
    sources = {"A.java": "\nclass A {}"}
    header = (
        "/* REFACTORING JUSTIFICATION\n"
        " * Structural changes: none\n"
        " * Cyclomatic complexity risk: none\n"
        " */\n"
    )
    response = {
        "justification": {
            "structural_changes": "none",
            "cyclomatic_complexity_risk": "none",
        },
        "files": {"A.java": header + "\nclass A {}"},
    }

    result = parse_multi_file_editor_output(json.dumps(response), plans, sources)

    assert result == sources


UNUSED_PARAMETER_SOURCE = """package p;

public class PricingService {
    public double quote(String sku, int quantity) {
        return quantity * 2.0;
    }

    public double total(int quantity) {
        return quantity;
    }
}
"""
UNUSED_PARAMETER_METRICS = {
    "complexity": 1,
    "cognitive_complexity": 1,
    "code_smells": 1,
    "sqale_index": 1,
    "coverage": 100,
    "duplicated_lines_density": 0,
}


def test_unused_parameter_plan_names_method_and_releases_its_signature():
    report = {
        "metrics": UNUSED_PARAMETER_METRICS,
        "issues": [{
            "message": 'Remove this unused method parameter "sku".',
            "rule": "java:S1172",
            "line": 4,
        }],
    }
    plan = build_refactoring_plan("PricingService.java", report, source=UNUSED_PARAMETER_SOURCE)
    step = plan.refactoring_plan[0].model_dump()

    assert step["technique"] == "Remove Unused Parameter"
    assert step["target_location"].startswith("PricingService.java -> quote -> ")

    constraints, excluded, warnings = build_preservation_constraints(
        {"PricingService.java": analyze_source(UNUSED_PARAMETER_SOURCE)},
        {"PricingService.java": plan.model_dump()},
    )
    assert excluded == ["public p.PricingService#quote(String,int): double"]
    assert "public p.PricingService#total(int): double" in constraints
    assert not any("#quote(" in item for item in constraints)
    assert warnings == []

    edited_quote = "public double quote(int quantity) {\n        return quantity * 2.0;\n    }"
    edited = UNUSED_PARAMETER_SOURCE.replace(
        "public double quote(String sku, int quantity) {\n        return quantity * 2.0;\n    }",
        edited_quote,
    )
    response = {
        "justification": {
            "structural_changes": "Removed unused parameter sku from quote.",
            "cyclomatic_complexity_risk": "none; no branches added.",
        },
        "files": {"PricingService.java": edited},
    }
    result = parse_multi_file_editor_output(
        json.dumps(response),
        {"PricingService.java": plan.model_dump()},
        {"PricingService.java": UNUSED_PARAMETER_SOURCE},
    )
    assert "quote(int quantity)" in result["PricingService.java"]
    assert "String sku" not in result["PricingService.java"]


def test_unused_parameter_without_line_keeps_signature_and_warns():
    report = {
        "metrics": UNUSED_PARAMETER_METRICS,
        "issues": [{"message": 'Remove this unused method parameter "sku".', "rule": "java:S1172"}],
    }
    plan = build_refactoring_plan("PricingService.java", report, source=UNUSED_PARAMETER_SOURCE)

    assert plan.refactoring_plan[0].technique == "Remove Unused Parameter"
    assert "quote" not in plan.refactoring_plan[0].target_location
    constraints, excluded, warnings = build_preservation_constraints(
        {"PricingService.java": analyze_source(UNUSED_PARAMETER_SOURCE)},
        {"PricingService.java": plan.model_dump()},
    )
    assert excluded == []
    assert "public p.PricingService#quote(String,int): double" in constraints
    assert any("no nombra un método público" in item for item in warnings)


def test_unused_parameter_keeps_signature_when_a_read_only_caller_exists():
    report = {
        "metrics": UNUSED_PARAMETER_METRICS,
        "issues": [{
            "message": 'Remove this unused method parameter "sku".',
            "rule": "java:S1172",
            "line": 4,
        }],
    }
    plan = build_refactoring_plan("PricingService.java", report, source=UNUSED_PARAMETER_SOURCE)

    constraints, excluded, warnings = build_preservation_constraints(
        {"PricingService.java": analyze_source(UNUSED_PARAMETER_SOURCE)},
        {"PricingService.java": plan.model_dump()},
        read_only_callers=["src/main/java/p/CheckoutController.java"],
    )

    assert excluded == []
    assert "public p.PricingService#quote(String,int): double" in constraints
    assert "public p.PricingService#total(int): double" in constraints
    assert any("CheckoutController.java" in item for item in warnings)


CHECKOUT_SOURCE = """package p;
public class CheckoutController {
    private final PricingService pricingService = new PricingService();
    public double checkout(String sku, int quantity) {
        return pricingService.quote(sku, quantity, 2.0, 0.0, true);
    }
}
"""


def _pricing_with_caller(tmp_path):
    target = "src/main/java/p/PricingService.java"
    caller = "src/main/java/p/CheckoutController.java"
    for relative, text in ((target, UNUSED_PARAMETER_SOURCE), (caller, CHECKOUT_SOURCE)):
        (tmp_path / relative).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / relative).write_text(text, encoding="utf-8")
    graph = DependencyGraph(
        class_edges={},
        class_to_file={"p.PricingService": target, "p.CheckoutController": caller},
        file_edges={target: frozenset(), caller: frozenset({target})},
    )
    report = {
        "metrics": UNUSED_PARAMETER_METRICS,
        "issues": [{
            "message": 'Remove this unused method parameter "sku".',
            "rule": "java:S1172",
            "line": 4,
        }],
    }
    plan = build_refactoring_plan("PricingService.java", report, source=UNUSED_PARAMETER_SOURCE)
    return target, caller, graph, {target: plan.model_dump()}


def test_contract_releases_signature_when_every_caller_is_editable(tmp_path):
    target, caller, graph, file_plans = _pricing_with_caller(tmp_path)

    contract = build_refactoring_contract(
        tmp_path, {target: tmp_path / target}, file_plans, "auto", graph=graph,
    )

    assert contract.editable_caller_files == [caller]
    assert contract.dependent_context_files == [caller]
    assert "public p.PricingService#quote(String,int): double" not in contract.preservation_constraints
    assert contract.preservation_exclusions == ["public p.PricingService#quote(String,int): double"]
    assert any(
        step["technique"] == "Remove Unused Parameter"
        for step in file_plans[target]["refactoring_plan"]
    )
    assert not any("se retiró del plan" in item for item in contract.analysis_warnings)


def test_contract_withdraws_signature_step_blocked_by_caller_out_of_scope(tmp_path):
    target, caller, graph, file_plans = _pricing_with_caller(tmp_path)

    # Con límite de contexto 0 el llamador no cabe en el contexto del Editor: queda fuera del alcance.
    contract = build_refactoring_contract(
        tmp_path, {target: tmp_path / target}, file_plans, "auto", graph=graph, max_context_files=0,
    )

    assert contract.dependent_context_files == []
    assert contract.editable_caller_files == []
    assert "public p.PricingService#quote(String,int): double" in contract.preservation_constraints
    assert contract.preservation_exclusions == []
    # El plan que recibe el Editor ya no pide quitar el parámetro de quote.
    assert not any(
        step["technique"] == "Remove Unused Parameter"
        for step in file_plans[target]["refactoring_plan"]
    )
    assert any(
        "se retiró del plan" in item and "CheckoutController.java" in item
        for item in contract.analysis_warnings
    )


def _minimal_plan(target_file):
    return {
        "target_file": target_file,
        "baseline_metrics": {},
        "refactoring_plan": [],
    }


def test_multi_file_prompt_requires_returning_unchanged_files_and_single_file_prompt_is_unchanged():
    phrase = (
        "Devuelve en 'files' todos los target_files y editable_caller_files, también los que no cambian: "
        "un fichero sin cambios se devuelve igual que el original, con su contenido íntegro."
    )
    contract = RefactoringContract(
        plan_mode="auto",
        target_files=["A.java"],
        dependent_context_files=[],
        preservation_constraints=[],
        test_file_hashes={},
    )

    multi_prompt = build_multi_file_editor_prompt(
        {"A.java": _minimal_plan("A.java")}, {"A.java": "class A {}"}, contract
    )
    single_prompt = build_editor_prompt(
        RefactoringPlan.model_validate(_minimal_plan("A.java")), "class A {}"
    )

    assert phrase in multi_prompt
    assert phrase not in single_prompt


@pytest.mark.parametrize(
    ("sonar_name", "plan_name"),
    SONAR_BASELINE_METRICS,
)
def test_planner_rejects_each_incomplete_baseline_metric(sonar_name, plan_name):
    complete_metrics = {
        "complexity": 1,
        "cognitive_complexity": 1,
        "code_smells": 0,
        "sqale_index": 1,
        "coverage": 100,
        "duplicated_lines_density": 0,
    }
    complete_metrics.pop(sonar_name)
    with pytest.raises(RuntimeError, match=f"baseline incompleto: faltan {plan_name}"):
        build_refactoring_plan("A.java", {"metrics": complete_metrics, "issues": []})