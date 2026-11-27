from types import SimpleNamespace

import pytest

from java_agent.core.verify.compiler_check import CompilationResult
from java_agent.core.verify.quality_gate import VerificationPipeline
from java_agent.tools.schemas import MetricDelta
from java_agent.core.verify.test_runner import TestResult as MavenTestResult


class FakeSonar:
    def __init__(self, measures):
        self.measures_result = measures
        self.events = []

    def wait_for_task(self, task_id):
        self.events.append(("wait", task_id))
        return {"status": "SUCCESS"}

    def measures(self, project_key, component=None):
        self.events.append(("measures", component))
        if isinstance(self.measures_result, Exception):
            raise self.measures_result
        return self.measures_result


def _success_metrics():
    return {
        "complexity": 3,
        "cognitive_complexity": 2,
        "code_smells": 0,
        "sqale_index": 0,
        "coverage": 100,
        "duplicated_lines_density": 0,
    }


def test_verifier_waits_for_compute_engine_before_querying_measures(tmp_path, monkeypatch):
    (tmp_path / "pom.xml").write_text("<project />", encoding="utf-8")
    jacoco_report = tmp_path / "target" / "site" / "jacoco" / "jacoco.xml"
    jacoco_report.parent.mkdir(parents=True)
    jacoco_report.write_text("<report />", encoding="utf-8")
    sonar = FakeSonar(_success_metrics())
    pipeline = VerificationPipeline(sonar=sonar)
    monkeypatch.setattr(
        "java_agent.core.verify.quality_gate.shutil.which",
        lambda command: "mvn.cmd" if command == "mvn.cmd" else None,
    )
    monkeypatch.setattr(
        "java_agent.core.verify.quality_gate.CompilerCheck.run",
        lambda self, root: CompilationResult(True, ["mvn"], "ok", 0),
    )
    monkeypatch.setattr(
        "java_agent.core.verify.quality_gate.TestRunner.run",
        lambda self, root: MavenTestResult(True, ["mvn"], "ok", 0),
    )

    def fake_run(command, cwd, capture_output, text, timeout):
        report_dir = tmp_path / "target/sonar"
        report_dir.mkdir(parents=True)
        (report_dir / "report-task.txt").write_text(
            "serverUrl=http://sonar\nceTaskId=ce-task-42\n", encoding="utf-8"
        )
        return SimpleNamespace(returncode=0, stdout="scanner ok", stderr="")

    monkeypatch.setattr("java_agent.core.verify.quality_gate.subprocess.run", fake_run)
    report = pipeline.run(
        str(tmp_path),
        "after",
        {
            "cyclomatic_complexity": 4,
            "cognitive_complexity": 4,
            "code_smells_count": 1,
            "sqale_index_minutes": 2,
            "test_coverage_pct": 90,
            "duplicated_lines_density": 0,
        },
        component="after:src/Foo.java",
    )

    assert sonar.events == [
        ("wait", "ce-task-42"),
        ("measures", "after:src/Foo.java"),
    ]
    assert report.sonar_success is True
    assert report.net_code_smells_removed == 1


def test_verifier_skips_sonar_when_jacoco_report_is_missing(tmp_path, monkeypatch):
    sonar = FakeSonar(_success_metrics())
    pipeline = VerificationPipeline(sonar=sonar)
    monkeypatch.setattr(
        "java_agent.core.verify.quality_gate.CompilerCheck.run",
        lambda self, root: CompilationResult(True, ["mvn"], "ok", 0),
    )
    monkeypatch.setattr(
        "java_agent.core.verify.quality_gate.TestRunner.run",
        lambda self, root: MavenTestResult(True, ["mvn"], "ok", 0),
    )
    monkeypatch.setattr(
        pipeline,
        "_scan",
        lambda project_root, project_key: pytest.fail("Sonar no debe ejecutarse sin informe JaCoCo"),
    )

    report = pipeline.run(
        str(tmp_path),
        "after",
        {
            "cyclomatic_complexity": 4,
            "cognitive_complexity": 4,
            "code_smells_count": 1,
            "sqale_index_minutes": 2,
            "test_coverage_pct": 90,
            "duplicated_lines_density": 0,
        },
    )

    assert report.approved is False
    assert report.compile_success is True
    assert report.tests_success is True
    assert report.sonar_success is False
    assert report.reasons == ["informe JaCoCo ausente"]
    assert sonar.events == []


def test_scan_requires_a_new_report_task(tmp_path):
    report_path = tmp_path / "target/sonar/report-task.txt"
    report_path.parent.mkdir(parents=True)
    stale_report = "ceTaskId=old-task\n"
    report_path.write_text(stale_report, encoding="utf-8")

    result = VerificationPipeline._new_report_task(
        (report_path,),
        {report_path: stale_report},
    )

    assert result is None


@pytest.mark.parametrize(
    ("measures", "expected_reason"),
    [
        (RuntimeError("SonarQube no encontró el componente 'after:src/Foo.java'."), "no encontró el componente"),
        ({}, "no devolvió las métricas requeridas"),
    ],
)
def test_verifier_reports_sonar_failure_for_missing_component_or_measures(
    tmp_path, monkeypatch, measures, expected_reason
):
    jacoco_report = tmp_path / "target" / "site" / "jacoco" / "jacoco.xml"
    jacoco_report.parent.mkdir(parents=True)
    jacoco_report.write_text("<report />", encoding="utf-8")
    sonar = FakeSonar(measures)
    pipeline = VerificationPipeline(sonar=sonar)
    monkeypatch.setattr(
        "java_agent.core.verify.quality_gate.CompilerCheck.run",
        lambda self, root: CompilationResult(True, ["mvn"], "ok", 0),
    )
    monkeypatch.setattr(
        "java_agent.core.verify.quality_gate.TestRunner.run",
        lambda self, root: MavenTestResult(True, ["mvn"], "ok", 0),
    )
    monkeypatch.setattr(pipeline, "_scan", lambda project_root, project_key: (True, "scan ok"))

    report = pipeline.run(
        str(tmp_path),
        "after",
        {
            "cyclomatic_complexity": 4,
            "cognitive_complexity": 4,
            "code_smells_count": 1,
            "sqale_index_minutes": 2,
            "test_coverage_pct": 90,
            "duplicated_lines_density": 0,
        },
        component="after:src/Foo.java",
    )

    assert report.approved is False
    assert report.sonar_success is False
    assert expected_reason in report.reasons[0]
    assert report.metrics == {}


def _deltas(
    *,
    cc=0,
    cognitive=0,
    smells=0,
    debt=0,
    coverage=0,
    duplication=0,
):
    values = {
        "cyclomatic_complexity": cc,
        "cognitive_complexity": cognitive,
        "code_smells_count": smells,
        "sqale_index_minutes": debt,
        "test_coverage_pct": coverage,
        "duplicated_lines_density": duplication,
    }
    return {
        name: MetricDelta(before=0, after=delta, delta=delta)
        for name, delta in values.items()
    }


def test_gate_approves_primary_improvement_without_cc_regression():
    category, approved, reasons = VerificationPipeline._classify(
        _deltas(cc=0, cognitive=-1, debt=-2),
        None,
        None,
    )

    assert category == "approved"
    assert approved is True
    assert reasons == []


def test_gate_accepts_category_three_tradeoff_at_boundaries():
    category, approved, reasons = VerificationPipeline._classify(
        _deltas(cc=4, debt=-10),
        None,
        None,
    )

    assert category == "category_3_tradeoff"
    assert approved is True
    assert reasons


@pytest.mark.parametrize(
    ("deltas", "expected_category"),
    [
        (_deltas(cc=1, debt=0, cognitive=0), "category_1_ai_error"),
        (_deltas(), "category_4_no_improvement"),
        (_deltas(cc=1, cognitive=-1), "category_2_review"),
        (_deltas(cc=5, debt=-10), "category_2_review"),
    ],
)
def test_gate_classifies_rejected_outcomes(deltas, expected_category):
    category, approved, reasons = VerificationPipeline._classify(
        deltas,
        None,
        None,
    )

    assert category == expected_category
    assert approved is False
    assert reasons


@pytest.mark.parametrize(
    "regression",
    [
        _deltas(cc=4, debt=-10, coverage=-0.1),
        _deltas(cc=4, debt=-10, smells=1),
        _deltas(cc=4, debt=-10, duplication=0.1),
    ],
)
def test_quality_regressions_override_category_three(regression):
    category, approved, reasons = VerificationPipeline._classify(
        regression,
        None,
        None,
    )

    assert category == "category_2_review"
    assert approved is False
    assert reasons

# ---------------------------------------------------------------------------
# Cat. 4: condiciones de aprobación de una operación de API
# ---------------------------------------------------------------------------

def _api_failures(deltas, *, miner_status="completed", operations=("Remove Parameter",),
                  protected_loss=0.0, before_rating=None, after_rating=None):
    return VerificationPipeline._api_rewrite_failures(
        deltas, before_rating, after_rating, miner_status,
        [{"type": name} for name in operations], protected_loss,
    )


@pytest.mark.parametrize("operation", [
    "Remove Parameter", "Add Parameter", "Change Parameter Type",
    "Reorder Parameter", "Change Return Type", "Rename Method",
])
def test_api_rewrite_accepts_each_expected_operation(operation):
    assert _api_failures(_deltas(), operations=(operation,)) == []


@pytest.mark.parametrize("operation", ["Rename Parameter", "Change Method Signature"])
def test_api_rewrite_rejects_operations_that_do_not_change_the_public_signature(operation):
    failures = _api_failures(_deltas(), operations=(operation,))
    assert any("RefactoringMiner no confirmó" in failure for failure in failures)


@pytest.mark.parametrize(
    ("kwargs", "fragment"),
    [
        ({"operations": ()}, "RefactoringMiner no confirmó"),
        ({"operations": ("Extract Method",)}, "RefactoringMiner no confirmó"),
        ({"miner_status": "error"}, "RefactoringMiner no confirmó"),
        ({"before_rating": "1.0", "after_rating": "2.0"}, "rating"),
    ],
)
def test_api_rewrite_reports_each_failed_condition(kwargs, fragment):
    failures = _api_failures(_deltas(), **kwargs)

    assert any(fragment in failure for failure in failures)


@pytest.mark.parametrize(
    ("regression", "fragment"),
    [
        (_deltas(cc=1), "ciclomática"),
        (_deltas(cognitive=1), "cognitiva"),
        (_deltas(smells=1), "smells"),
        (_deltas(duplication=0.1), "duplicación"),
    ],
)
def test_api_rewrite_rejects_each_metric_regression(regression, fragment):
    failures = _api_failures(regression)

    assert any(fragment in failure for failure in failures)


def test_api_rewrite_coverage_drop_must_be_explained_by_protected_code():
    assert _api_failures(_deltas(coverage=-2.6), protected_loss=2.63) == []
    assert _api_failures(_deltas(coverage=-5.0), protected_loss=2.63)
    assert _api_failures(_deltas(coverage=-0.5), protected_loss=0.0)
