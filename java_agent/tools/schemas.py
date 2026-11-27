from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

PLAN_CONTRACT_VERSION = "v2.0-final"
STRUCTURAL_CATEGORIES = (
    "Cat. 1: Jerarquía y Herencia",
    "Cat. 2: Reubicación y Acoplamiento",
    "Cat. 3: Descomposición y Encapsulamiento",
    "Cat. 4: Reescritura de API Cross-Module",
)


class BaselineMetrics(BaseModel):
    """Métricas comparables devueltas por SonarQube."""

    model_config = ConfigDict(extra="ignore")

    cyclomatic_complexity: float = 0
    cognitive_complexity: float = 0
    code_smells_count: int = 0
    sqale_index_minutes: float = 0
    test_coverage_pct: float = 0
    maintainability_rating: str | None = None
    duplicated_lines_density: float = 0


class RefactoringStep(BaseModel):
    step: int = Field(ge=1)
    technique: str
    target_location: str
    justification: str
    preservation_rules: list[str] = Field(default_factory=list)


class RefactoringPlan(BaseModel):
    target_file: str
    baseline_metrics: BaselineMetrics
    refactoring_plan: list[RefactoringStep] = Field(default_factory=list)


class RefactoringContract(BaseModel):
    """Contrato multiarchivo que recibe el Editor (v2.0-final).

    ``dependent_context_files`` es el contexto que ve el Editor. Salvo los ``editable_caller_files``,
    son de solo lectura: el Editor no debe devolverlos.
    ``editable_caller_files`` son llamadores de los objetivos dentro del alcance del cambio. El Editor
    puede modificarlos para adaptar sus llamadas a las firmas cambiadas.
    ``preservation_constraints`` son firmas públicas extraídas del AST que deben conservarse.
    Las categorías estructurales son etiquetas para el análisis posterior de resultados y
    no condicionan qué técnicas puede aplicar el Editor.
    """

    plan_contract_version: Literal["v2.0-final"] = PLAN_CONTRACT_VERSION
    plan_mode: str = "auto"
    target_files: list[str]
    dependent_context_files: list[str] = Field(default_factory=list)
    editable_caller_files: list[str] = Field(default_factory=list)
    preservation_constraints: list[str] = Field(default_factory=list)
    preservation_exclusions: list[str] = Field(default_factory=list)
    test_file_hashes: dict[str, str] = Field(default_factory=dict)
    structural_categories: list[str] = Field(default_factory=list)
    structural_evidence: dict[str, list[str]] = Field(default_factory=dict)
    dependency_graph: dict[str, Any] = Field(default_factory=dict)
    analysis_warnings: list[str] = Field(default_factory=list)


class MetricDelta(BaseModel):
    before: float
    after: float
    delta: float


class VerificationReport(BaseModel):
    approved: bool
    compile_success: bool
    tests_success: bool
    sonar_success: bool
    tests_modified: bool = False
    modified_test_files: list[str] = Field(default_factory=list)
    metrics_scope: str | None = None
    evaluation_category: str = "not_evaluated"
    net_code_smells_removed: int | None = None
    refactoring_miner_status: str = "not_run"
    refactoring_miner_error: str | None = None
    refactoring_operations: list[dict[str, Any]] = Field(default_factory=list)
    churn_added_lines: int = 0
    churn_deleted_lines: int = 0
    metrics: dict[str, MetricDelta] = Field(default_factory=dict)
    reasons: list[str] = Field(default_factory=list)
    compile_output: str = ""
    test_output: str = ""
    sonar_output: str = ""


_TOOL_DEFINITIONS = [
    ("list_java_files", "Lista archivos Java del proyecto.", {"project_root": {"type": "string"}}, ["project_root"]),
    ("read_java_file", "Lee un archivo Java.", {"path": {"type": "string"}}, ["path"]),
    ("analyze_file", "Calcula métricas y code smells.", {"path": {"type": "string"}}, ["path"]),
    ("fetch_sonar_metrics", "Obtiene métricas e issues desde SonarQube.", {"project_key": {"type": "string"}, "base_url": {"type": "string"}}, ["project_key"]),
    ("generate_refactoring_plan", "Genera un plan Pydantic a partir de SonarQube.", {"path": {"type": "string"}, "project_key": {"type": "string"}}, ["path", "project_key"]),
    ("build_editor_prompt", "Construye contexto mínimo y guardrails para el Editor.", {"plan": {"type": "object"}, "source": {"type": "string"}}, ["plan", "source"]),
    ("propose_refactor", "Devuelve un plan sin modificar archivos.", {"path": {"type": "string"}, "goal": {"type": "string"}}, ["path", "goal"]),
    ("apply_refactor", "Aplica contenido nuevo y crea respaldo.", {"path": {"type": "string"}, "new_content": {"type": "string"}}, ["path", "new_content"]),
    ("compile_project", "Compila el proyecto Java.", {"project_root": {"type": "string"}}, ["project_root"]),
    ("run_tests", "Ejecuta las pruebas del proyecto Java.", {"project_root": {"type": "string"}}, ["project_root"]),
    ("verify_refactoring", "Compila, prueba, escanea y evalúa deltas.", {"project_root": {"type": "string"}, "before_metrics": {"type": "object"}}, ["project_root", "before_metrics"]),
]

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }
    for name, description, properties, required in _TOOL_DEFINITIONS
]
