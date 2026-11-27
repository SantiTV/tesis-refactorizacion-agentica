from types import SimpleNamespace

import pytest

from java_agent.core.verify.compiler_check import CompilationResult
from java_agent.core.verify.quality_gate import VerificationPipeline
from java_agent.core.verify.test_runner import TestResult as MavenTestResult
from java_agent.tools.schemas import MetricDelta


class FakeSonar:
    def __init__(self, measures):
        self.measures_result = measures
        self.requested_components = []

    def measures(self, project_key, component=None):
        self.requested_components.append(component)
        return self.measures_result


def _baseline(coverage=90.0):
    return {
        "cyclomatic_complexity": 10,
        "cognitive_complexity": 10,
        "code_smells_count": 3,
        "sqale_index_minutes": 30,
        "test_coverage_pct": coverage,
        "duplicated_lines_density": 0,
    }


def _after_measures(coverage):
    """Todo mejora claramente; solo varía la cobertura."""
    return {
        "complexity": 8,
        "cognitive_complexity": 6,
        "code_smells": 1,
        "sqale_index": 5,
        "coverage": coverage,
        "duplicated_lines_density": 0,
    }


def _deltas(coverage_delta, *, cc=-2, cognitive=-4, debt=-25):
    values = {
        "cyclomatic_complexity": cc,
        "cognitive_complexity": cognitive,
        "code_smells_count": -2,
        "sqale_index_minutes": debt,
        "test_coverage_pct": coverage_delta,
        "duplicated_lines_density": 0,
    }
    return {name: MetricDelta(before=0, after=value, delta=value) for name, value in values.items()}


def _verifier(tmp_path, monkeypatch, sonar):
    jacoco = tmp_path / "target" / "site" / "jacoco" / "jacoco.xml"
    jacoco.parent.mkdir(parents=True)
    jacoco.write_text("<report />", encoding="utf-8")
    pipeline = VerificationPipeline(sonar=sonar)
    monkeypatch.setattr(
        "java_agent.core.verify.quality_gate.CompilerCheck.run",
        lambda self, root: CompilationResult(True, ["mvn"], "ok", 0),
    )
    monkeypatch.setattr(
        "java_agent.core.verify.quality_gate.TestRunner.run",
        lambda self, root: MavenTestResult(True, ["mvn"], "ok", 0),
    )
    monkeypatch.setattr(pipeline, "_scan", lambda root, key: (True, "scan ok"))
    monkeypatch.setattr(
        "java_agent.core.verify.quality_gate.RefactoringMiner.analyze",
        lambda self, root, changes: SimpleNamespace(
            status="not_run", error=None, operations=[], churn_added_lines=0, churn_deleted_lines=0
        ),
    )
    return pipeline


# ---------------------------------------------------------------------------
# Protección estricta de cobertura: rechazar si ΔCoverage < 0.0
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("drop", [-0.1, -1.0, -50.0, -1e-9])
def test_any_coverage_drop_is_rejected_even_if_every_other_metric_improves(drop):
    category, approved, reasons = VerificationPipeline._classify(_deltas(drop), "1.0", "1.0")

    assert approved is False
    assert category == "category_2_review"
    assert "La cobertura de tests disminuyó." in reasons


@pytest.mark.parametrize("delta", [0.0, 0.1, 5.0])
def test_unchanged_or_higher_coverage_is_not_a_reason_to_reject(delta):
    category, approved, reasons = VerificationPipeline._classify(_deltas(delta), "1.0", "1.0")

    assert approved is True
    assert "La cobertura de tests disminuyó." not in reasons


def test_coverage_drop_blocks_the_category_three_tradeoff_too():
    # Deuda -25 min y CC +3 normalmente es un trade-off aceptado; con menos cobertura no.
    deltas = _deltas(-0.1, cc=3, cognitive=0, debt=-25)

    category, approved, reasons = VerificationPipeline._classify(deltas, "1.0", "1.0")

    assert approved is False
    assert category == "category_2_review"


def test_full_verification_rejects_a_one_decimal_coverage_drop(tmp_path, monkeypatch):
    sonar = FakeSonar(_after_measures(coverage=89.9))
    pipeline = _verifier(tmp_path, monkeypatch, sonar)

    report = pipeline.run(
        str(tmp_path), "after", _baseline(coverage=90.0), component="after:src/Foo.java",
    )

    assert report.metrics["test_coverage_pct"].delta == pytest.approx(-0.1)
    assert report.approved is False
    assert report.evaluation_category == "category_2_review"
    assert "La cobertura de tests disminuyó." in report.reasons


def test_full_verification_approves_when_coverage_is_preserved(tmp_path, monkeypatch):
    sonar = FakeSonar(_after_measures(coverage=90.0))
    pipeline = _verifier(tmp_path, monkeypatch, sonar)

    report = pipeline.run(
        str(tmp_path), "after", _baseline(coverage=90.0), component="after:src/Foo.java",
    )

    assert report.metrics["test_coverage_pct"].delta == 0
    assert report.approved is True


def test_missing_coverage_measure_is_a_sonar_failure_not_a_silent_pass(tmp_path, monkeypatch):
    measures = _after_measures(coverage=90.0)
    measures.pop("coverage")
    pipeline = _verifier(tmp_path, monkeypatch, FakeSonar(measures))

    report = pipeline.run(
        str(tmp_path), "after", _baseline(), component="after:src/Foo.java",
    )

    assert report.approved is False
    assert report.sonar_success is False
    assert "coverage" in report.reasons[0]


# ---------------------------------------------------------------------------
# Alineación de alcance: componente en archivo único, proyecto en multiarchivo
# ---------------------------------------------------------------------------

def test_component_scope_is_reported_and_queries_the_component(tmp_path, monkeypatch):
    sonar = FakeSonar(_after_measures(90.0))
    pipeline = _verifier(tmp_path, monkeypatch, sonar)

    report = pipeline.run(
        str(tmp_path), "after", _baseline(), component="after:src/Foo.java", baseline_scope="component",
    )

    assert report.metrics_scope == "component"
    assert sonar.requested_components == ["after:src/Foo.java"]


def test_project_scope_is_reported_and_queries_the_whole_project(tmp_path, monkeypatch):
    sonar = FakeSonar(_after_measures(90.0))
    pipeline = _verifier(tmp_path, monkeypatch, sonar)

    report = pipeline.run(str(tmp_path), "after", _baseline(), baseline_scope="project")

    assert report.metrics_scope == "project"
    assert sonar.requested_components == [None]


@pytest.mark.parametrize(
    "component, baseline_scope",
    [
        (None, "component"),                 # baseline de archivo contra métricas de proyecto
        ("after:src/Foo.java", "project"),   # baseline de proyecto contra métricas de archivo
    ],
)
def test_mismatched_scopes_abort_before_any_build_or_scan(tmp_path, monkeypatch, component, baseline_scope):
    def forbidden(*args, **kwargs):
        raise AssertionError("No debe compilarse ni escanearse con ámbitos desalineados")

    monkeypatch.setattr("java_agent.core.verify.quality_gate.CompilerCheck.run", forbidden)
    monkeypatch.setattr(VerificationPipeline, "_scan", forbidden)
    pipeline = VerificationPipeline(sonar=FakeSonar({}))

    with pytest.raises(ValueError, match="Alcance de métricas desalineado"):
        pipeline.run(
            str(tmp_path), "after", _baseline(), component=component, baseline_scope=baseline_scope,
        )


def test_scope_is_reported_even_when_the_build_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "java_agent.core.verify.quality_gate.CompilerCheck.run",
        lambda self, root: CompilationResult(False, ["mvn"], "ERROR", 1),
    )
    pipeline = VerificationPipeline(sonar=FakeSonar({}))

    report = pipeline.run(str(tmp_path), "after", _baseline(), component="after:Foo.java")

    assert report.compile_success is False
    assert report.metrics_scope == "component"


def test_baseline_scope_is_optional_for_callers_that_do_not_declare_it(tmp_path, monkeypatch):
    pipeline = _verifier(tmp_path, monkeypatch, FakeSonar(_after_measures(90.0)))

    report = pipeline.run(str(tmp_path), "after", _baseline())

    assert report.metrics_scope == "project"


# ---------------------------------------------------------------------------
# Cat. 4 (reescritura de API cross-module): la operación bien hecha se aprueba
# ---------------------------------------------------------------------------

CAT4 = "Cat. 4: Reescritura de API Cross-Module"
GET_SKU = "public com.example.pricing.PricingRequest#getSku(): String"
CALLS_BEFORE = "return quote(request.getSku(), request.getQuantity(), unitPrice);"
CALLS_AFTER = "return quote(request.getQuantity(), unitPrice);"
JACOCO_GET_SKU_MISSED = (
    '<report name="x"><package name="com/example/pricing">'
    '<class name="com/example/pricing/PricingRequest">'
    '<method name="getSku" desc="()Ljava/lang/String;" line="20">'
    '<counter type="LINE" missed="1" covered="0"/></method>'
    '<method name="getQuantity" desc="()I" line="24">'
    '<counter type="LINE" missed="0" covered="1"/></method>'
    '</class></package>'
    # Totales del proyecto: 28 líneas + 10 ramas = 38; una línea perdida = 2.6 puntos.
    '<counter type="LINE" missed="2" covered="26"/>'
    '<counter type="BRANCH" missed="1" covered="9"/></report>'
)


def _cat4_verifier(tmp_path, monkeypatch, *, operations, coverage, jacoco=JACOCO_GET_SKU_MISSED,
                   cc=10):
    measures = {
        "complexity": cc,
        "cognitive_complexity": 10,
        "code_smells": 3,
        "sqale_index": 30,
        "coverage": coverage,
        "duplicated_lines_density": 0,
    }
    pipeline = _verifier(tmp_path, monkeypatch, FakeSonar(measures))
    (tmp_path / "target" / "site" / "jacoco" / "jacoco.xml").write_text(jacoco, encoding="utf-8")
    monkeypatch.setattr(
        "java_agent.core.verify.quality_gate.RefactoringMiner.analyze",
        lambda self, root, changes: SimpleNamespace(
            status="completed", error=None, operations=operations,
            churn_added_lines=1, churn_deleted_lines=1,
        ),
    )
    return pipeline


def _run_cat4(pipeline, tmp_path, *, categories=(CAT4,), calls=(CALLS_BEFORE, CALLS_AFTER),
              **kwargs):
    return pipeline.run(
        str(tmp_path), "after", _baseline(coverage=94.7),
        source_changes={"src/PricingService.java": calls},
        structural_categories=list(categories),
        preservation_constraints=[GET_SKU],
        **kwargs,
    )


REMOVE_PARAMETER = [{"type": "Remove Parameter"}]


def test_cat4_correct_signature_change_with_drop_only_from_protected_code_is_approved(
    tmp_path, monkeypatch,
):
    pipeline = _cat4_verifier(tmp_path, monkeypatch, operations=REMOVE_PARAMETER, coverage=92.1)

    report = _run_cat4(pipeline, tmp_path)

    assert report.metrics["test_coverage_pct"].delta == pytest.approx(-2.6)
    assert report.approved is True
    assert report.evaluation_category == "category_4_api_approved"
    assert report.tests_modified is False


def test_cat4_signature_change_without_coverage_drop_is_approved(tmp_path, monkeypatch):
    pipeline = _cat4_verifier(tmp_path, monkeypatch, operations=REMOVE_PARAMETER, coverage=94.7)

    report = _run_cat4(pipeline, tmp_path)

    assert report.approved is True
    assert report.evaluation_category == "category_4_api_approved"


def test_cat4_coverage_drop_from_another_cause_is_rejected(tmp_path, monkeypatch):
    pipeline = _cat4_verifier(tmp_path, monkeypatch, operations=REMOVE_PARAMETER, coverage=85.0)

    report = _run_cat4(pipeline, tmp_path)

    assert report.approved is False
    assert report.evaluation_category == "category_2_review"
    assert any(reason.startswith("Cat. 4: La cobertura bajó") for reason in report.reasons)


def test_cat4_drop_is_rejected_when_the_protected_method_still_has_the_same_callers(
    tmp_path, monkeypatch,
):
    pipeline = _cat4_verifier(tmp_path, monkeypatch, operations=REMOVE_PARAMETER, coverage=92.1)

    report = _run_cat4(pipeline, tmp_path, calls=(CALLS_BEFORE, CALLS_BEFORE))

    assert report.approved is False
    assert report.evaluation_category == "category_2_review"


def test_cat4_drop_is_rejected_when_the_uncovered_method_is_not_protected(tmp_path, monkeypatch):
    pipeline = _cat4_verifier(tmp_path, monkeypatch, operations=REMOVE_PARAMETER, coverage=92.1)

    report = pipeline.run(
        str(tmp_path), "after", _baseline(coverage=94.7),
        source_changes={"src/PricingService.java": (CALLS_BEFORE, CALLS_AFTER)},
        structural_categories=[CAT4],
        preservation_constraints=["public com.example.pricing.PricingRequest#getQuantity(): int"],
    )

    assert report.approved is False
    assert report.evaluation_category == "category_2_review"


def test_cat4_with_modified_tests_is_rejected_before_any_build(tmp_path, monkeypatch):
    pipeline = _cat4_verifier(tmp_path, monkeypatch, operations=REMOVE_PARAMETER, coverage=94.7)
    test_file = tmp_path / "src" / "test" / "java" / "FooTest.java"
    test_file.parent.mkdir(parents=True)
    test_file.write_text("class FooTest {}", encoding="utf-8")

    report = _run_cat4(
        pipeline, tmp_path, test_file_hashes={"src/test/java/FooTest.java": "0" * 64},
    )

    assert report.approved is False
    assert report.tests_modified is True
    assert report.evaluation_category == "tests_modified"


@pytest.mark.parametrize("operations", [[], [{"type": "Extract Method"}]])
def test_cat4_without_miner_confirmation_is_rejected(tmp_path, monkeypatch, operations):
    pipeline = _cat4_verifier(tmp_path, monkeypatch, operations=operations, coverage=92.1)

    report = _run_cat4(pipeline, tmp_path)

    assert report.approved is False
    assert report.evaluation_category == "category_2_review"
    assert any("RefactoringMiner no confirmó" in reason for reason in report.reasons)


def test_cat4_without_miner_confirmation_and_no_drop_stays_no_improvement(tmp_path, monkeypatch):
    pipeline = _cat4_verifier(tmp_path, monkeypatch, operations=[], coverage=94.7)

    report = _run_cat4(pipeline, tmp_path)

    assert report.approved is False
    assert report.evaluation_category == "category_4_no_improvement"


def test_cat4_complexity_regression_is_rejected_even_with_miner_confirmation(
    tmp_path, monkeypatch,
):
    pipeline = _cat4_verifier(
        tmp_path, monkeypatch, operations=REMOVE_PARAMETER, coverage=94.7, cc=12,
    )

    report = _run_cat4(pipeline, tmp_path)

    assert report.approved is False
    assert any("complejidad ciclomática" in reason for reason in report.reasons)


@pytest.mark.parametrize(
    "categories",
    [[], ["Cat. 2: Reubicación y Acoplamiento"], ["Cat. 3: Descomposición y Encapsulamiento"]],
)
def test_other_categories_keep_rejecting_any_coverage_drop(tmp_path, monkeypatch, categories):
    pipeline = _cat4_verifier(tmp_path, monkeypatch, operations=REMOVE_PARAMETER, coverage=92.1)

    report = _run_cat4(pipeline, tmp_path, categories=categories)

    assert report.approved is False
    assert report.evaluation_category == "category_2_review"
    assert "La cobertura de tests disminuyó." in report.reasons
    assert not any(reason.startswith("Cat. 4") for reason in report.reasons)
