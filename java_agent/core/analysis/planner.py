from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from java_agent.core.analysis.dependency_graph import (DependencyGraph,
                                                       build_dependency_graph)
from java_agent.core.analysis.java_ast import (AstAnalysis, analyze_source,
                                               method_name_at_line)
from java_agent.core.io.file_hashes import compute_test_file_hashes
from java_agent.core.io.file_loader import JavaFileLoader
from java_agent.tools.schemas import (STRUCTURAL_CATEGORIES, BaselineMetrics,
                                      RefactoringContract, RefactoringPlan,
                                      RefactoringStep)

LCOM4_DECOMPOSITION_THRESHOLD = 2
MAX_CONTEXT_FILES = 20
PARAMETER_OBJECT_TECHNIQUE = "Introduce Parameter Object"
UNUSED_PARAMETER_TECHNIQUE = "Remove Unused Parameter"
SIGNATURE_CHANGE_TECHNIQUES = (PARAMETER_OBJECT_TECHNIQUE, UNUSED_PARAMETER_TECHNIQUE)
_IDENTIFIER = re.compile(r"[A-Za-z_]\w*")
_METHOD_IN_SIGNATURE = re.compile(r"#([^(\s]+)\(")

SONAR_BASELINE_METRICS = (
    ("complexity", "cyclomatic_complexity"),
    ("cognitive_complexity", "cognitive_complexity"),
    ("code_smells", "code_smells_count"),
    ("sqale_index", "sqale_index_minutes"),
    ("coverage", "test_coverage_pct"),
    ("duplicated_lines_density", "duplicated_lines_density"),
)


def _text(issue: dict[str, Any]) -> str:
    return " ".join(str(issue.get(key, "")) for key in ("message", "rule", "ruleKey")).lower()


def _method_of_issue(issue: dict[str, Any], source: str | None) -> str | None:
    """Método que contiene el issue, si hay código fuente y el issue trae ``line``."""
    line = issue.get("line")
    if source is None or not isinstance(line, int):
        return None
    return method_name_at_line(source, line)


def build_refactoring_plan(path: str, report: dict[str, Any], source: str | None = None) -> RefactoringPlan:
    """Mapea hallazgos de SonarQube a técnicas simples y ejecutables."""
    raw = report.get("metrics", {})
    missing = [
        plan_name
        for sonar_name, plan_name in SONAR_BASELINE_METRICS
        if raw.get(sonar_name) is None
    ]
    if missing:
        raise RuntimeError(f"baseline incompleto: faltan {', '.join(missing)}")
    metrics = BaselineMetrics(
        cyclomatic_complexity=raw["complexity"],
        cognitive_complexity=raw["cognitive_complexity"],
        code_smells_count=int(raw["code_smells"]),
        sqale_index_minutes=raw["sqale_index"],
        test_coverage_pct=raw["coverage"],
        maintainability_rating=str(raw.get("sqale_rating")) if raw.get("sqale_rating") is not None else None,
        duplicated_lines_density=raw["duplicated_lines_density"],
    )
    steps: list[RefactoringStep] = []
    issues = report.get("issues", [])
    next_step = 1

    if metrics.cyclomatic_complexity >= 10 or metrics.cognitive_complexity >= 15:
        steps.append(RefactoringStep(
            step=next_step,
            technique="Extract Function",
            target_location=f"{Path(path).name} -> método reportado por SonarQube",
            justification="Reducir la complejidad ciclomática o cognitiva del método.",
            preservation_rules=["Conservar la firma pública y el manejo de excepciones."],
        ))
        next_step += 1

    rules = [
        (("unused method parameter", "unused parameter"), UNUSED_PARAMETER_TECHNIQUE, "Eliminar un parámetro que el método no usa."),
        (("parameter", "argument", "too many"), "Introduce Parameter Object", "Agrupar parámetros relacionados sin cambiar el comportamiento."),
        (("magic number", "long condition", "expression"), "Extract Variable", "Nombrar la condición o constante para hacer explícita su intención."),
        (("delegat", "middle man", "unused"), "Inline Function", "Eliminar una indirección que no aporta comportamiento."),
        (("public field", "direct access"), "Encapsulate Variable", "Proteger el estado público detrás de una API estable."),
        (("rename", "naming", "name"), "Rename Variable", "Usar un nombre que comunique el dominio."),
    ]
    for issue in issues:
        issue_text = _text(issue)
        for needles, technique, justification in rules:
            if any(needle in issue_text for needle in needles):
                message = issue.get("message", "hallazgo SonarQube")
                location = f"{Path(path).name} -> {message}"
                if technique == UNUSED_PARAMETER_TECHNIQUE:
                    method = _method_of_issue(issue, source)
                    if method is not None:
                        location = f"{Path(path).name} -> {method} -> {message}"
                steps.append(RefactoringStep(
                    step=next_step,
                    technique=technique,
                    target_location=location,
                    justification=justification,
                    preservation_rules=["Modificar únicamente la zona indicada por el plan.", "No eliminar lógica, anotaciones ni aserciones."],
                ))
                next_step += 1
                break
    return RefactoringPlan(target_file=path, baseline_metrics=metrics, refactoring_plan=steps)


# ---------------------------------------------------------------------------
# Contrato multiarchivo v2.0-final
# ---------------------------------------------------------------------------

def _signature_change_steps(plan: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        step
        for step in plan.get("refactoring_plan", [])
        if step.get("technique") in SIGNATURE_CHANGE_TECHNIQUES
    ]


def _method_of(signature: str) -> str | None:
    found = _METHOD_IN_SIGNATURE.search(signature)
    if found is None or found.group(1) == "<init>":
        return None
    return found.group(1)


def _public_methods_named(analysis: AstAnalysis, steps: list[dict[str, Any]]) -> set[str]:
    """Métodos públicos del archivo que algún paso de cambio de firma nombra en ``target_location``."""
    named: set[str] = set()
    for step in steps:
        named.update(_IDENTIFIER.findall(str(step.get("target_location", ""))))
    methods = {_method_of(signature) for signature in analysis.public_signatures}
    return {method for method in methods if method is not None and method in named}


def _withdraw_blocked_signature_steps(
    analyses: dict[str, AstAnalysis],
    file_plans: dict[str, dict[str, Any]],
    read_only_callers: Sequence[str],
) -> list[str]:
    """Quita de ``file_plans`` (en su sitio) los pasos de cambio de firma bloqueados por llamadores de solo lectura.

    Así el plan que recibe el Editor y ``plan.json`` no piden un cambio que el contrato prohíbe.
    Devuelve las advertencias de los pasos retirados.
    """
    warnings: list[str] = []
    if not read_only_callers:
        return warnings
    for relative, analysis in analyses.items():
        plan = file_plans.get(relative)
        if plan is None:
            continue
        blocked = _public_methods_named(analysis, _signature_change_steps(plan))
        if not blocked:
            continue
        kept: list[dict[str, Any]] = []
        withdrawn: list[str] = []
        for step in plan.get("refactoring_plan", []):
            names = set(_IDENTIFIER.findall(str(step.get("target_location", ""))))
            if step.get("technique") in SIGNATURE_CHANGE_TECHNIQUES and names & blocked:
                withdrawn.append(str(step.get("target_location", "")))
            else:
                kept.append(step)
        plan["refactoring_plan"] = kept
        warnings.append(
            f"{relative}: se retiró del plan el paso de cambio de firma ({'; '.join(withdrawn)}) "
            f"porque {', '.join(sorted(blocked))} tiene llamadores fuera del alcance editable: "
            f"{', '.join(read_only_callers)}."
        )
    return warnings


def build_preservation_constraints(
    analyses: dict[str, AstAnalysis],
    file_plans: dict[str, dict[str, Any]],
    read_only_callers: Sequence[str] = (),
) -> tuple[list[str], list[str], list[str]]:
    """Firmas públicas a preservar, las excluidas por el plan y las advertencias.

    Una firma queda excluida solo si un paso ``Introduce Parameter Object`` o
    ``Remove Unused Parameter`` del mismo archivo nombra su método en ``target_location``.
    Si el paso no nombra ningún método del archivo, no se relaja nada y se emite una advertencia.
    Si hay ``read_only_callers`` (llamadores fuera del alcance editable, es decir, que no caben en
    el contexto del Editor), esa firma no se excluye: esos llamadores no se pueden actualizar, así que
    la firma se preserva.
    """
    constraints: list[str] = []
    excluded: list[str] = []
    warnings: list[str] = []
    for relative, analysis in analyses.items():
        steps = _signature_change_steps(file_plans.get(relative, {}))
        named = _public_methods_named(analysis, steps)
        blocked: list[str] = []
        for signature in analysis.public_signatures:
            method = _method_of(signature)
            if method in named and not read_only_callers:
                excluded.append(signature)
            else:
                constraints.append(signature)
                if method in named:
                    blocked.append(method)
        if steps and not named:
            warnings.append(
                f"{relative}: el paso de cambio de firma no nombra un método "
                "público del archivo; no se excluyó ninguna firma de preservation_constraints."
            )
        if blocked:
            warnings.append(
                f"{relative}: no se libera la firma de {', '.join(blocked)} porque hay llamadores "
                f"fuera del alcance editable: {', '.join(read_only_callers)}."
            )
    return constraints, excluded, warnings


def _module_of(path: str) -> str:
    return path.split("/src/main/java", 1)[0] if "/src/main/java" in path else "."


def classify_structure(
    analyses: dict[str, AstAnalysis],
    graph: DependencyGraph,
    callers: list[str],
    context_analyses: dict[str, AstAnalysis],
) -> tuple[list[str], dict[str, list[str]]]:
    """Etiquetas estructurales del escenario (para análisis posterior) y su evidencia."""
    cat1, cat2, cat3, cat4 = STRUCTURAL_CATEGORIES
    evidence: dict[str, list[str]] = {label: [] for label in STRUCTURAL_CATEGORIES}
    targets = list(analyses)

    target_names = {
        info.qualified_name.rsplit(".", 1)[-1]
        for analysis in analyses.values()
        for info in analysis.types
    }
    for analysis in analyses.values():
        for info in analysis.types:
            if info.superclass:
                evidence[cat1].append(f"{info.qualified_name} extends {info.superclass}")
            for parent in info.interfaces:
                evidence[cat1].append(f"{info.qualified_name} implementa/extiende {parent}")
            if info.kind == "interface" or info.is_abstract:
                evidence[cat1].append(f"{info.qualified_name} es interfaz o abstracta")
    for relative, analysis in context_analyses.items():
        for info in analysis.types:
            parents = ([info.superclass] if info.superclass else []) + list(info.interfaces)
            for parent in parents:
                base = re.sub(r"<.*>", "", parent).rsplit(".", 1)[-1]
                if base in target_names:
                    evidence[cat1].append(
                        f"{info.qualified_name} ({relative}) hereda de o implementa {parent}"
                    )

    for source, target in graph.edges_among(targets):
        evidence[cat2].append(f"{source} -> {target}")

    for analysis in analyses.values():
        for info in analysis.types:
            if info.lcom4 is not None and info.lcom4 >= LCOM4_DECOMPOSITION_THRESHOLD:
                evidence[cat3].append(f"{info.qualified_name}: LCOM4={info.lcom4}")
            for field in info.public_mutable_fields:
                evidence[cat3].append(f"{field}: campo público mutable")

    exposes_api = any(
        info.member_signatures
        for analysis in analyses.values()
        for info in analysis.types
    )
    if callers and exposes_api:
        target_set = set(targets)
        for caller in callers:
            used = sorted(graph.file_edges.get(caller, frozenset()) & target_set)
            note = (
                " [módulo distinto]"
                if any(_module_of(caller) != _module_of(item) for item in used)
                else ""
            )
            evidence[cat4].append(f"{caller} -> {', '.join(used)}{note}")

    categories = [label for label in STRUCTURAL_CATEGORIES if evidence[label]]
    return categories, {label: evidence[label] for label in categories}


def build_refactoring_contract(
    project_root: str | Path,
    targets: dict[str, Path],
    file_plans: dict[str, dict[str, Any]],
    plan_mode: str,
    *,
    graph: DependencyGraph | None = None,
    max_context_files: int = MAX_CONTEXT_FILES,
) -> RefactoringContract:
    """Empaqueta el contrato v2.0-final. El grafo se calcula en TODA ejecución multiarchivo.

    Compila el proyecto antes de ejecutar ``jdeps`` (salvo que se reciba un ``graph``).
    Quita de ``file_plans`` (en su sitio) los pasos de cambio de firma bloqueados por llamadores fuera del alcance.
    """
    root = Path(project_root).resolve()
    loader = JavaFileLoader()
    warnings: list[str] = []

    analyses: dict[str, AstAnalysis] = {}
    for relative, path in targets.items():
        source = loader.read_java_file(path)
        if source is None:
            raise ValueError(f"No se pudo leer '{relative}' para el análisis AST.")
        analysis = analyze_source(source)
        if analysis.has_syntax_errors:
            warnings.append(
                f"{relative}: tree-sitter reportó errores de sintaxis; firmas y LCOM4 pueden ser incompletos."
            )
        analyses[relative] = analysis

    graph = graph or build_dependency_graph(root)
    mapped_files = set(graph.class_to_file.values())
    for relative in targets:
        if relative not in mapped_files:
            warnings.append(f"{relative}: no aparece en el grafo de dependencias (sin clases compiladas).")
    if graph.unmapped_classes:
        warnings.append(
            "Clases del bytecode sin archivo fuente asociado: " + ", ".join(graph.unmapped_classes[:10])
        )

    target_list = list(targets)
    callers = graph.dependents_of(target_list)
    ordered = callers + [item for item in graph.dependencies_of(target_list) if item not in callers]
    if len(ordered) > max_context_files:
        warnings.append(
            f"Se omitieron {len(ordered) - max_context_files} archivos de contexto por el límite "
            f"de {max_context_files}."
        )
    context_files: list[str] = []
    context_analyses: dict[str, AstAnalysis] = {}
    for relative in ordered[:max_context_files]:
        path = root / relative
        source = loader.read_java_file(path) if path.is_file() else None
        if source is None:
            warnings.append(f"{relative}: ilegible o por encima del límite de tamaño; no se envía como contexto.")
            continue
        context_files.append(relative)
        context_analyses[relative] = analyze_source(source)

    # Un llamador en el contexto del Editor está dentro del alcance y puede actualizarse.
    # Solo los que no caben en el contexto (límite o ilegibles) bloquean la firma.
    editable_callers = [relative for relative in context_files if relative in callers]
    out_of_scope_callers = [relative for relative in callers if relative not in editable_callers]
    constraints, excluded, constraint_warnings = build_preservation_constraints(
        analyses, file_plans, read_only_callers=out_of_scope_callers
    )
    withdrawal_warnings = _withdraw_blocked_signature_steps(analyses, file_plans, out_of_scope_callers)
    categories, evidence = classify_structure(analyses, graph, callers, context_analyses)
    return RefactoringContract(
        plan_mode=plan_mode,
        target_files=target_list,
        dependent_context_files=context_files,
        editable_caller_files=editable_callers,
        preservation_constraints=constraints,
        preservation_exclusions=excluded,
        test_file_hashes=compute_test_file_hashes(root),
        structural_categories=categories,
        structural_evidence=evidence,
        dependency_graph=graph.to_dict(),
        analysis_warnings=[*warnings, *constraint_warnings, *withdrawal_warnings],
    )
