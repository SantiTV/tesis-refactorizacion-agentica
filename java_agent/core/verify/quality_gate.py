from __future__ import annotations

import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ElementTree
from pathlib import Path
from typing import Any

from java_agent.core.analysis.sonarqube import SonarQubeClient
from java_agent.core.io.file_hashes import (TESTS_MODIFIED_REASON,
                                            find_modified_tests)
from java_agent.core.verify.compiler_check import CompilerCheck
from java_agent.core.verify.refactoring_miner import RefactoringMiner
from java_agent.core.verify.test_runner import TestRunner
from java_agent.tools.schemas import (STRUCTURAL_CATEGORIES, BaselineMetrics,
                                      MetricDelta, VerificationReport)

# v3: se rechaza antes de compilar si cambia el SHA-256 de algún archivo de src/test.
# v4: en corridas Cat. 4 se aprueba la operación de API bien hecha (ver _api_rewrite_failures).
GATE_VERSION = "4"

CAT4_LABEL = STRUCTURAL_CATEGORIES[3]
CAT4_API_OPERATIONS = (
    "Remove Parameter",
    "Add Parameter",
    "Change Parameter Type",
    "Reorder Parameter",
    "Change Return Type",
    "Rename Method",
)
# SonarQube redondea a un decimal; cada medida puede errar hasta 0.1 y el delta resta dos.
COVERAGE_ROUNDING_TOLERANCE = 0.1


class VerificationPipeline:
    def __init__(self, sonar: SonarQubeClient | None = None) -> None:
        self.sonar = sonar or SonarQubeClient()

    def run(
        self,
        project_root: str,
        project_key: str,
        before: BaselineMetrics | dict[str, Any],
        component: str | None = None,
        source_changes: dict[str, tuple[str, str]] | None = None,
        test_file_hashes: dict[str, str] | None = None,
        baseline_scope: str | None = None,
        structural_categories: list[str] | None = None,
        preservation_constraints: list[str] | None = None,
    ) -> VerificationReport:
        """Verifica el cambio y compara métricas ANTES/DESPUÉS en un único ámbito.

        El ámbito es ``component`` (archivo/clase) cuando se recibe ``component`` y
        ``project`` en caso contrario. Si el llamador declara el ámbito de la baseline con
        ``baseline_scope`` y no coincide, se aborta: comparar una baseline de componente con
        métricas de proyecto (o al revés) produciría deltas sin sentido.
        """
        scope = "component" if component else "project"
        if baseline_scope is not None and baseline_scope != scope:
            raise ValueError(
                f"Alcance de métricas desalineado: la baseline es de ámbito '{baseline_scope}' "
                f"pero la verificación evalúa el ámbito '{scope}'. Compara componente con "
                "componente (archivo único) o proyecto con proyecto (multiarchivo)."
            )
        report = self._run(
            project_root, project_key, before, component, source_changes, test_file_hashes,
            structural_categories, preservation_constraints,
        )
        return report.model_copy(update={"metrics_scope": scope})

    def _run(
        self,
        project_root: str,
        project_key: str,
        before: BaselineMetrics | dict[str, Any],
        component: str | None = None,
        source_changes: dict[str, tuple[str, str]] | None = None,
        test_file_hashes: dict[str, str] | None = None,
        structural_categories: list[str] | None = None,
        preservation_constraints: list[str] | None = None,
    ) -> VerificationReport:
        baseline = before if isinstance(before, BaselineMetrics) else BaselineMetrics.model_validate(before)
        if test_file_hashes is not None:
            modified_tests = find_modified_tests(project_root, test_file_hashes)
            if modified_tests:
                # Nada se compila, ejecuta ni escanea: los indicadores quedan en False
                # porque no se verificaron, no porque hayan fallado.
                return VerificationReport(
                    approved=False, compile_success=False, tests_success=False, sonar_success=False,
                    tests_modified=True, modified_test_files=modified_tests,
                    evaluation_category="tests_modified",
                    reasons=[TESTS_MODIFIED_REASON],
                )
        compilation = CompilerCheck().run(project_root)
        if not compilation.success:
            return VerificationReport(
                approved=False, compile_success=False, tests_success=False, sonar_success=False,
                reasons=["La compilación falló; no se ejecutan tests ni SonarQube."],
                compile_output=compilation.output,
            )
        tests = TestRunner().run(project_root)
        if not tests.success:
            return VerificationReport(
                approved=False, compile_success=True, tests_success=False, sonar_success=False,
                reasons=["La suite de pruebas falló."], compile_output=compilation.output, test_output=tests.output,
            )
        jacoco_report = Path(project_root) / "target" / "site" / "jacoco" / "jacoco.xml"
        if not jacoco_report.is_file():
            return VerificationReport(
                approved=False, compile_success=True, tests_success=True, sonar_success=False,
                reasons=["informe JaCoCo ausente"],
                compile_output=compilation.output, test_output=tests.output,
            )
        sonar_success, sonar_output = self._scan(project_root, project_key)
        if not sonar_success:
            return VerificationReport(
                approved=False, compile_success=True, tests_success=True, sonar_success=False,
                reasons=[f"El escaneo/verificación de SonarQube falló: {sonar_output}"],
                compile_output=compilation.output, test_output=tests.output, sonar_output=sonar_output,
            )
        try:
            after_raw = self.sonar.measures(project_key, component=component)
        except Exception as error:
            return VerificationReport(
                approved=False, compile_success=True, tests_success=True, sonar_success=False,
                reasons=[f"No se pudieron obtener métricas SonarQube: {error}"],
                compile_output=compilation.output, test_output=tests.output, sonar_output=sonar_output,
            )
        required_metrics = (
            "complexity",
            "cognitive_complexity",
            "code_smells",
            "sqale_index",
            "coverage",
            "duplicated_lines_density",
        )
        missing_metrics = [name for name in required_metrics if after_raw.get(name) is None]
        if missing_metrics:
            return VerificationReport(
                approved=False, compile_success=True, tests_success=True, sonar_success=False,
                reasons=[
                    "SonarQube no devolvió las métricas requeridas para "
                    f"'{component or project_key}': {', '.join(missing_metrics)}."
                ],
                compile_output=compilation.output, test_output=tests.output, sonar_output=sonar_output,
            )
        after = BaselineMetrics(
            cyclomatic_complexity=after_raw["complexity"],
            cognitive_complexity=after_raw["cognitive_complexity"],
            code_smells_count=int(after_raw["code_smells"]),
            sqale_index_minutes=after_raw["sqale_index"],
            test_coverage_pct=after_raw["coverage"],
            maintainability_rating=str(after_raw.get("sqale_rating")) if after_raw.get("sqale_rating") is not None else None,
            duplicated_lines_density=after_raw["duplicated_lines_density"],
        )
        metrics = {
            name: MetricDelta(before=getattr(baseline, name), after=getattr(after, name), delta=getattr(after, name) - getattr(baseline, name))
            for name in ("cyclomatic_complexity", "cognitive_complexity", "code_smells_count", "sqale_index_minutes", "test_coverage_pct", "duplicated_lines_density")
        }
        miner_result = RefactoringMiner().analyze(project_root, source_changes)
        category, approved, reasons = self._classify(
            metrics,
            baseline.maintainability_rating,
            after.maintainability_rating,
        )
        if CAT4_LABEL in (structural_categories or []) and not approved:
            category, approved, reasons = self._apply_api_rewrite_criterion(
                category, reasons, metrics, baseline.maintainability_rating, after.maintainability_rating,
                miner_result, project_root, preservation_constraints or [], source_changes or {},
            )
        return VerificationReport(
            approved=approved,
            compile_success=True,
            tests_success=True,
            sonar_success=True,
            evaluation_category=category,
            net_code_smells_removed=(
                baseline.code_smells_count - after.code_smells_count
            ),
            refactoring_miner_status=miner_result.status,
            refactoring_miner_error=miner_result.error,
            refactoring_operations=miner_result.operations,
            churn_added_lines=miner_result.churn_added_lines,
            churn_deleted_lines=miner_result.churn_deleted_lines,
            metrics=metrics, reasons=reasons, compile_output=compilation.output,
            test_output=tests.output, sonar_output=sonar_output,
        )

    @staticmethod
    def _classify(
        metrics: dict[str, MetricDelta],
        before_rating: str | None,
        after_rating: str | None,
    ) -> tuple[str, bool, list[str]]:
        cc_delta = metrics["cyclomatic_complexity"].delta
        cognitive_delta = metrics["cognitive_complexity"].delta
        debt_delta = metrics["sqale_index_minutes"].delta
        safety_reasons: list[str] = []
        if metrics["test_coverage_pct"].delta < 0:
            safety_reasons.append("La cobertura de tests disminuyó.")
        if metrics["code_smells_count"].delta > 0:
            safety_reasons.append("Aumentó el número de code smells.")
        if metrics["duplicated_lines_density"].delta > 0:
            safety_reasons.append("Aumentó la duplicación de código.")
        if before_rating and after_rating and after_rating > before_rating:
            safety_reasons.append("El rating de mantenibilidad empeoró.")

        if safety_reasons:
            return (
                "category_2_review",
                False,
                ["La corrida requiere revisión por regresiones de calidad.", *safety_reasons],
            )

        if cc_delta <= 0 and (debt_delta < 0 or cognitive_delta < 0):
            return "approved", True, []

        if debt_delta <= -10 and cc_delta <= 4:
            return (
                "category_3_tradeoff",
                True,
                ["Trade-off aceptado: la deuda bajó al menos 10 minutos y CC no aumentó más de 4."],
            )

        if cc_delta > 0 and debt_delta >= 0 and cognitive_delta >= 0:
            return (
                "category_1_ai_error",
                False,
                ["CC aumentó sin mejora en deuda ni complejidad cognitiva."],
            )

        deltas = [metric.delta for metric in metrics.values()]
        if all(delta == 0 for delta in deltas):
            return "category_4_no_improvement", False, ["No hubo mejora en las métricas SonarQube."]

        return (
            "category_2_review",
            False,
            ["Resultado mixto/no concluyente; requiere revisión."],
        )

    @classmethod
    def _apply_api_rewrite_criterion(
        cls,
        category: str,
        reasons: list[str],
        metrics: dict[str, MetricDelta],
        before_rating: str | None,
        after_rating: str | None,
        miner_result: Any,
        project_root: str,
        constraints: list[str],
        source_changes: dict[str, tuple[str, str]],
    ) -> tuple[str, bool, list[str]]:
        """Cat. 4: aprueba una operación de API correcta aunque no mejore métricas.

        Solo convierte un rechazo de ``_classify`` en aprobación. Si falla alguna condición se
        conserva la categoría original y se añaden las razones que faltan.
        """
        coverage_delta = metrics["test_coverage_pct"].delta
        protected_loss = 0.0
        if coverage_delta < 0:
            protected_loss = cls._protected_coverage_loss(project_root, constraints, source_changes)
        failures = cls._api_rewrite_failures(
            metrics, before_rating, after_rating, miner_result.status, miner_result.operations,
            protected_loss,
        )
        if failures:
            return category, False, [*reasons, *(f"Cat. 4: {failure}" for failure in failures)]
        note = "Cat. 4: operación de API confirmada por RefactoringMiner sin regresiones."
        if coverage_delta < 0:
            note += (
                f" La caída de cobertura ({coverage_delta:.1f}) se debe a código protegido por "
                "preservation_constraints que dejó de usarse."
            )
        return "category_4_api_approved", True, [note]

    @staticmethod
    def _api_rewrite_failures(
        metrics: dict[str, MetricDelta],
        before_rating: str | None,
        after_rating: str | None,
        miner_status: str,
        operations: list[dict[str, Any]],
        protected_loss: float,
    ) -> list[str]:
        failures: list[str] = []
        confirmed = miner_status == "completed" and any(
            operation.get("type") in CAT4_API_OPERATIONS for operation in operations
        )
        if not confirmed:
            expected = ", ".join(CAT4_API_OPERATIONS)
            failures.append(f"RefactoringMiner no confirmó la operación esperada ({expected}).")
        for name, label in (
            ("cyclomatic_complexity", "la complejidad ciclomática"),
            ("cognitive_complexity", "la complejidad cognitiva"),
            ("code_smells_count", "el número de code smells"),
            ("duplicated_lines_density", "la duplicación"),
        ):
            if metrics[name].delta > 0:
                failures.append(f"Empeoró {label}.")
        if before_rating and after_rating and after_rating > before_rating:
            failures.append("El rating de mantenibilidad empeoró.")
        coverage_drop = -metrics["test_coverage_pct"].delta
        if coverage_drop > protected_loss + COVERAGE_ROUNDING_TOLERANCE:
            failures.append(
                f"La cobertura bajó {coverage_drop:.1f} puntos y el código protegido que dejó de "
                f"usarse solo explica {protected_loss:.1f}."
            )
        return failures

    @staticmethod
    def _protected_coverage_loss(
        project_root: str,
        constraints: list[str],
        source_changes: dict[str, tuple[str, str]],
    ) -> float:
        """Puntos de cobertura que explica el código protegido que el cambio dejó sin uso.

        Cuenta las líneas sin cubrir (JaCoCo) de métodos de ``preservation_constraints`` cuyas
        llamadas disminuyeron en los archivos cambiados, sobre líneas + ramas del proyecto (la
        fórmula de SonarQube: (líneas cubiertas + ramas cubiertas) / (líneas + ramas)).
        """
        report = Path(project_root) / "target" / "site" / "jacoco" / "jacoco.xml"
        try:
            root = ElementTree.parse(report).getroot()
        except (OSError, ElementTree.ParseError):
            return 0.0
        totals = {
            counter.get("type"): int(counter.get("missed", 0)) + int(counter.get("covered", 0))
            for counter in root.findall("counter")
        }
        denominator = totals.get("LINE", 0) + totals.get("BRANCH", 0)
        if denominator == 0:
            return 0.0
        missed_lines = 0
        seen: set[tuple[str, str]] = set()
        for constraint in constraints:
            match = re.search(r"([\w.$]+)#(\w+)\(", constraint)
            if not match or match.groups() in seen:
                continue
            class_name, method = match.groups()
            seen.add((class_name, method))
            call = re.compile(rf"\.\s*{re.escape(method)}\s*\(")
            calls_before = sum(len(call.findall(before)) for before, _ in source_changes.values())
            calls_after = sum(len(call.findall(after)) for _, after in source_changes.values())
            if calls_after >= calls_before:
                continue
            internal = class_name.replace(".", "/")
            for class_node in root.iter("class"):
                if class_node.get("name") != internal:
                    continue
                for method_node in class_node.findall("method"):
                    if method_node.get("name") != method:
                        continue
                    for counter in method_node.findall("counter"):
                        if counter.get("type") == "LINE" and int(counter.get("covered", 0)) == 0:
                            missed_lines += int(counter.get("missed", 0))
        return missed_lines / denominator * 100

    def _scan(self, project_root: str, project_key: str) -> tuple[bool, str]:
        root = Path(project_root)
        maven = self.maven_executable()
        if (root / "pom.xml").exists() and maven:
            command = [maven, "-q", "org.sonarsource.scanner.maven:sonar-maven-plugin:5.8.0.7211:sonar", f"-Dsonar.projectKey={project_key}"]
            host_url = os.getenv("SONAR_HOST_URL", "http://localhost:9000")
            token = os.getenv("SONAR_TOKEN")
            command.append(f"-Dsonar.host.url={host_url}")
            if token:
                command.append(f"-Dsonar.login={token}")
        elif shutil.which("sonar-scanner"):
            command = ["sonar-scanner", f"-Dsonar.projectKey={project_key}"]
        else:
            return False, "Sonar Scanner no está instalado"
        report_paths = (root / "target/sonar/report-task.txt", root / ".scannerwork/report-task.txt")
        previous_reports = {
            path: path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None
            for path in report_paths
        }
        try:
            completed = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=300)
        except (OSError, subprocess.TimeoutExpired) as error:
            return False, str(error)
        output = completed.stdout + completed.stderr
        if completed.returncode != 0:
            return False, output
        report_task = self._new_report_task(report_paths, previous_reports)
        if report_task is None:
            return False, output + "\nNo se encontró un report-task.txt nuevo del escaneo."
        task_id = report_task.get("ceTaskId")
        if not task_id:
            return False, output + "\nreport-task.txt no contiene ceTaskId."
        try:
            self.sonar.wait_for_task(task_id)
        except (RuntimeError, TimeoutError) as error:
            return False, output + f"\n{error}"
        return True, output

    @staticmethod
    def maven_executable() -> str | None:
        return shutil.which("mvn.cmd") or shutil.which("mvn")

    @staticmethod
    def _new_report_task(
        report_paths: tuple[Path, ...],
        previous_reports: dict[Path, str | None],
    ) -> dict[str, str] | None:
        candidates = []
        for path in report_paths:
            if not path.is_file():
                continue
            content = path.read_text(encoding="utf-8", errors="replace")
            if content == previous_reports.get(path):
                continue
            properties = {}
            for line in content.splitlines():
                if "=" in line and not line.lstrip().startswith("#"):
                    key, value = line.split("=", 1)
                    properties[key.strip()] = value.strip()
            if properties.get("ceTaskId"):
                candidates.append((path.stat().st_mtime, properties))
        if not candidates:
            return None
        return max(candidates, key=lambda item: item[0])[1]