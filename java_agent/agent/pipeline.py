from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from pydantic import ValidationError

from java_agent.agent.orchestrator import AgentOrchestrator, DEFAULT_SDK_MAX_RETRIES
from java_agent.core.analysis.sonarqube import SonarQubeClient
from java_agent.core.io import JavaFileLoader
from java_agent.core.io.file_hashes import (TESTS_MODIFIED_REASON,
                                            compute_test_file_hashes,
                                            find_modified_tests)
from java_agent.core.refactor.backup_manager import BackupManager
from java_agent.core.refactor.patch_applier import PatchApplier
from java_agent.core.refactor.editor import EDITOR_SYSTEM_PROMPT, EditorOutputInvalidError
from java_agent.core.verify.quality_gate import VerificationPipeline
from java_agent.agent.run_trace import RunTrace, canonical_sha256
from java_agent.tools.analysis_tools import generate_refactoring_plan
from java_agent.core.analysis.planner import (SONAR_BASELINE_METRICS,
                                              build_refactoring_contract)
from java_agent.tools.refactor_tools import apply_refactor
from java_agent.tools.schemas import (STRUCTURAL_CATEGORIES, BaselineMetrics, RefactoringPlan,
                                      RefactoringStep)

ALLOWED_OVERRIDE_TECHNIQUES = {
    "Extract Function",
    "Introduce Parameter Object",
    "Extract Variable",
    "Inline Function",
    "Encapsulate Variable",
    "Rename Variable",
}
DEFAULT_RESULTS_LOG = Path(__file__).resolve().parents[1] / "workspace" / "results.jsonl"


class MultiAgentPipeline:
    """Conecta Analyzer -> Editor -> Verifier mediante contratos estructurados."""

    def __init__(
        self,
        editor_factory: Callable[[str], Any] | None = None,
        verifier: Any | None = None,
    ) -> None:
        self.editor_factory = editor_factory
        self.verifier = verifier or VerificationPipeline()

    def run(
        self,
        project_root: str,
        target_file: str,
        baseline_project_key: str,
        result_project_key: str,
        model: str,
        *,
        temperature: float = 0,
        max_tokens: int = 8192,
        system_prompt: str = EDITOR_SYSTEM_PROMPT,
        extra_body: dict[str, Any] | None = None,
        task_id: str | None = None,
        repetition: int | None = None,
        results_log: str | None = None,
        sdk_max_retries: int = DEFAULT_SDK_MAX_RETRIES,
    ) -> dict[str, Any]:
        root = Path(project_root).resolve()
        self._ensure_clean_run_directory(root)
        trace = self._new_trace(
            root, "pipeline", model, temperature, max_tokens, extra_body,
            task_id, repetition, "component",
            sdk_max_retries,
        )
        target = Path(target_file)
        target = target.resolve() if target.is_absolute() else (root / target).resolve()
        try:
            relative_target = target.relative_to(root)
        except ValueError as error:
            raise ValueError("El archivo objetivo debe estar dentro de project_root") from error
        if not target.is_file() or target.suffix != ".java":
            raise FileNotFoundError(f"No existe el archivo Java objetivo: {target}")
        if not (root / "pom.xml").is_file() and not (root / "build.gradle").is_file() and not (root / "build.gradle.kts").is_file():
            raise FileNotFoundError(f"No se encontró pom.xml ni build.gradle en {root}")

        try:
            plan_data = generate_refactoring_plan(str(target), baseline_project_key)
        except Exception as error:
            trace.data["target_files"] = [relative_target.as_posix()]
            self._record_pre_editor_failure(root, trace, error, results_log)
            raise RuntimeError(self._safe_exception_message(error)) from None
        plan_data["target_file"] = str(target)
        plan = RefactoringPlan.model_validate(plan_data)
        trace.set_plan(plan.model_dump(), [relative_target.as_posix()])
        plan_path = root / "plan.json"
        plan_path.write_text(plan.model_dump_json(indent=2) + "\n", encoding="utf-8")
        if not plan.refactoring_plan:
            trace.set_tests_after(root)
            self._write_metrics(root, trace.finalize({
                "status": "no_candidates",
                "failure_stage": "no_candidates",
                "compile_success": None,
                "tests_success": None,
                "rollback_performed": False,
                "tokens_in": None,
                "tokens_out": None,
                "editor_latency_s": 0.0,
                "no_candidates": True,
                "verification_reasons": [],
                "metrics_before": plan.baseline_metrics.model_dump(),
                "metrics_after": {},
                "deltas": {},
                "changed_files": [],
            }), results_log)
            return {
                "status": "no_candidates",
                "message": "El Analyzer no encontró refactorizaciones del catálogo para este archivo.",
                "plan": plan.model_dump(),
                "plan_path": str(plan_path),
            }

        original = target.read_text(encoding="utf-8")
        # Línea base criptográfica de las pruebas, tomada ANTES de llamar al Editor.
        test_hashes_before = compute_test_file_hashes(root)
        trace.data["test_file_hashes"] = test_hashes_before
        editor = None
        try:
            editor = self._create_editor(model, sdk_max_retries)
            self._configure_editor(
                editor, root, temperature, max_tokens, system_prompt, extra_body,
                sdk_max_retries,
            )
            modified = editor.edit_code(plan.model_dump(), original, str(target))
        except Exception as error:
            stage = "editor_output_invalid" if isinstance(error, EditorOutputInvalidError) else "editor_error"
            return self._record_editor_failure(
                root, trace, editor, [relative_target.as_posix()], error, stage,
                plan.baseline_metrics.model_dump(), results_log,
            )
        editor_metrics = getattr(editor, "last_editor_metrics", {})
        trace.set_editor_call(editor, [relative_target.as_posix()])
        if modified == original:
            trace.set_tests_after(root)
            self._write_metrics(root, trace.finalize({
                "status": "no_changes",
                "failure_stage": "editor_no_change",
                "compile_success": None,
                "tests_success": None,
                "rollback_performed": False,
                "no_candidates": False,
                "verification_reasons": ["El Editor devolvió el código original sin cambios."],
                "metrics_before": plan.baseline_metrics.model_dump(),
                "metrics_after": {},
                "deltas": {},
                "changed_files": [],
            }), results_log)
            return {
                "status": "no_changes",
                "model": model,
                "plan": plan.model_dump(),
                "verification": None,
                "changed_files": [],
                "rollback_performed": False,
            }
        applied = apply_refactor(str(target), modified)
        trace.set_tests_after(root)
        modified_tests = find_modified_tests(root, test_hashes_before)
        if modified_tests:
            self._rollback_and_keep_rejected(
                root,
                [(relative_target.as_posix(), applied["backup"], target, modified)],
            )
            self._write_metrics(root, trace.finalize({
                **self._tests_modified_fields(modified_tests),
                "tokens_in": editor_metrics.get("tokens_in", 0),
                "tokens_out": editor_metrics.get("tokens_out", 0),
                "editor_latency_s": editor_metrics.get("editor_latency_s", 0.0),
                "metrics_before": plan.baseline_metrics.model_dump(),
                "changed_files": [relative_target.as_posix()],
            }), results_log)
            return {
                "status": "rejected",
                "failure_stage": "tests_modified",
                "reason": TESTS_MODIFIED_REASON,
                "modified_test_files": modified_tests,
                "model": model,
                "plan": plan.model_dump(),
                "verification": None,
                "rollback_performed": True,
            }
        component = f"{result_project_key}:{relative_target.as_posix()}"
        report = self.verifier.run(
            str(root),
            result_project_key,
            plan.baseline_metrics.model_dump(),
            component=component,
            source_changes={
                relative_target.as_posix(): (original, modified),
            },
            baseline_scope="component",
        )
        failure_stage = self._report_failure_stage(report)
        approved = failure_stage == "none"
        rollback_performed = False
        if not approved:
            rejected_path = root / "rejected" / relative_target
            rejected_path.parent.mkdir(parents=True, exist_ok=True)
            rejected_path.write_text(modified, encoding="utf-8")
            BackupManager().restore(applied["backup"], target)
            rollback_performed = True
        metrics_before = plan.baseline_metrics.model_dump()
        metrics_after = {
            name: metric.after for name, metric in report.metrics.items()
        }
        deltas = {name: metric.delta for name, metric in report.metrics.items()}
        self._write_metrics(root, trace.finalize({
            "status": "approved" if approved else "rejected",
            "failure_stage": failure_stage,
            "compile_success": report.compile_success,
            "tests_success": report.tests_success,
            "rollback_performed": rollback_performed,
            "verifier_metrics_scope": getattr(report, "metrics_scope", None),
            "evaluation_category": report.evaluation_category,
            "net_code_smells_removed": report.net_code_smells_removed,
            "refactoring_miner_status": report.refactoring_miner_status,
            "refactoring_miner_error": report.refactoring_miner_error,
            "refactoring_operations": report.refactoring_operations,
            "churn_added_lines": report.churn_added_lines,
            "churn_deleted_lines": report.churn_deleted_lines,
            "tokens_in": editor_metrics.get("tokens_in", 0),
            "tokens_out": editor_metrics.get("tokens_out", 0),
            "editor_latency_s": editor_metrics.get("editor_latency_s", 0.0),
            "no_candidates": False,
            "verification_reasons": report.reasons,
            "metrics_before": metrics_before,
            "metrics_after": metrics_after,
            "deltas": deltas,
            "changed_files": [relative_target.as_posix()] if modified != original else [],
        }), results_log)
        return {
            "status": "approved" if approved else "rejected",
            "model": model,
            "plan": plan.model_dump(),
            "verification": report.model_dump(),
            "backup": applied["backup"],
            "rollback_performed": rollback_performed,
        }

    def run_many(
        self,
        project_root: str,
        target_files: list[str],
        baseline_project_key: str,
        result_project_key: str,
        model: str,
        plan_override: str | None = None,
        *,
        temperature: float = 0,
        max_tokens: int = 8192,
        system_prompt: str = EDITOR_SYSTEM_PROMPT,
        extra_body: dict[str, Any] | None = None,
        task_id: str | None = None,
        repetition: int | None = None,
        results_log: str | None = None,
        sdk_max_retries: int = DEFAULT_SDK_MAX_RETRIES,
    ) -> dict[str, Any]:
        """Refactoriza un grupo de archivos como un único cambio verificable."""
        root = Path(project_root).resolve()
        self._ensure_clean_run_directory(root)
        trace = self._new_trace(
            root, "pipeline-multi", model, temperature, max_tokens, extra_body,
            task_id, repetition, "project",
            sdk_max_retries,
        )
        if baseline_project_key == result_project_key:
            raise ValueError(
                "La clave SonarQube posterior debe ser distinta de la clave baseline."
            )
        if not any((root / filename).is_file() for filename in ("pom.xml", "build.gradle", "build.gradle.kts")):
            raise FileNotFoundError(f"No se encontró pom.xml ni build.gradle en {root}")

        override_sha256: str | None = None
        override_data: dict[str, Any] | None = None
        effective_target_files = target_files
        if plan_override is not None:
            override_path = Path(plan_override).resolve()
            editor = None
            try:
                override_bytes = override_path.read_bytes()
            except OSError as error:
                raise ValueError(f"No se pudo leer el plan override '{override_path}': {error}") from error
            override_sha256 = hashlib.sha256(override_bytes).hexdigest()
            try:
                override_data = json.loads(override_bytes.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                raise ValueError(
                    f"El plan override '{override_path}' debe ser un archivo JSON UTF-8 válido."
                ) from error
            if not isinstance(override_data, dict):
                raise ValueError("El plan override debe contener un objeto JSON en la raíz.")
            if "target_files" in override_data:
                override_targets = override_data["target_files"]
                if (
                    not isinstance(override_targets, list)
                    or not override_targets
                    or not all(isinstance(path, str) and path.strip() for path in override_targets)
                ):
                    raise ValueError("override.target_files debe ser una lista no vacía de rutas.")
                effective_target_files = override_targets
            override_plans = override_data.get("file_plans", {})
            if not isinstance(override_plans, dict):
                raise ValueError("override.file_plans debe ser un objeto de planes por ruta.")
        else:
            override_plans = {}

        targets = {}
        if not effective_target_files:
            raise ValueError("Debe indicarse al menos un archivo Java, en la CLI o en override.target_files.")
        for filename in effective_target_files:
            candidate = Path(filename)
            target = candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()
            try:
                relative = target.relative_to(root).as_posix()
            except ValueError as error:
                raise ValueError(
                    f"La ruta objetivo '{filename}' debe estar dentro de project_root."
                ) from error
            if target.suffix != ".java" or not target.is_file():
                raise ValueError(
                    f"La ruta objetivo '{filename}' no existe como archivo Java dentro de project_root."
                )
            if relative in targets:
                raise ValueError(f"El archivo objetivo está repetido: {relative}")
            targets[relative] = target

        normalized_override_plans: dict[str, list[RefactoringStep]] = {}
        for override_path, override_plan in override_plans.items():
            if not isinstance(override_path, str) or not isinstance(override_plan, dict):
                raise ValueError("Cada entrada de override.file_plans debe mapear una ruta a un objeto de plan.")
            candidate = Path(override_path)
            target = candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()
            try:
                relative = target.relative_to(root).as_posix()
            except ValueError as error:
                raise ValueError(
                    f"La ruta override '{override_path}' debe estar dentro de project_root."
                ) from error
            if target.suffix != ".java" or not target.is_file():
                raise ValueError(
                    f"La ruta override '{override_path}' no existe como archivo Java dentro de project_root."
                )
            if relative not in targets:
                raise ValueError(
                    f"La ruta override '{override_path}' no está incluida en target_files efectivos."
                )
            steps = override_plan.get("refactoring_plan")
            if not isinstance(steps, list) or not steps:
                raise ValueError(
                    f"override.file_plans['{relative}'].refactoring_plan debe ser una lista no vacía."
                )
            validated_steps = []
            for index, step in enumerate(steps, start=1):
                if not isinstance(step, dict):
                    raise ValueError(
                        f"El paso {index} del override para '{relative}' debe ser un objeto."
                    )
                technique = step.get("technique")
                if not isinstance(technique, str) or technique not in ALLOWED_OVERRIDE_TECHNIQUES:
                    raise ValueError(
                        f"Técnica '{technique}' no permitida en el override para '{relative}'. "
                        f"Técnicas permitidas: {', '.join(sorted(ALLOWED_OVERRIDE_TECHNIQUES))}."
                    )
                try:
                    validated_steps.append(RefactoringStep.model_validate(step))
                except ValidationError as error:
                    raise ValueError(
                        f"Paso {index} inválido en override.file_plans['{relative}']: {error}"
                    ) from error
            normalized_override_plans[relative] = validated_steps

        trace.data["target_files"] = list(targets)
        sonar = getattr(self.verifier, "sonar", None) or SonarQubeClient()
        file_plans: dict[str, dict[str, Any]] = {}
        try:
            baseline_metrics = self._project_baseline(sonar.measures(baseline_project_key))
            for relative, target in targets.items():
                plan_data = generate_refactoring_plan(str(target), baseline_project_key)
                plan_data["target_file"] = str(target)
                plan = RefactoringPlan.model_validate(plan_data)
                if relative in normalized_override_plans:
                    plan = plan.model_copy(update={"refactoring_plan": normalized_override_plans[relative]})
                file_plans[relative] = plan.model_dump()
        except Exception as error:
            self._record_pre_editor_failure(root, trace, error, results_log)
            raise RuntimeError(self._safe_exception_message(error)) from None

        # El grafo de dependencias y el contrato se calculan en TODA ejecución multiarchivo,
        # tanto en modo auto como enriched, para que las corridas sean comparables.
        plan_mode = "enriched" if plan_override is not None else "auto"
        try:
            contract = build_refactoring_contract(root, targets, file_plans, plan_mode)
        except Exception as error:
            self._record_pre_editor_failure(
                root, trace, error, results_log, failure_stage="analysis",
            )
            raise RuntimeError(self._safe_exception_message(error)) from None
        trace.data.update({
            "plan_contract_version": contract.plan_contract_version,
            "contract_sha256": canonical_sha256(contract.model_dump()),
            "structural_categories": contract.structural_categories,
            "dependent_context_files": contract.dependent_context_files,
            "test_file_hashes": contract.test_file_hashes,
            "dependency_tool_version": contract.dependency_graph.get("tool_version"),
            "analysis_warnings": contract.analysis_warnings,
        })

        plan_document = {
            "plan_contract_version": contract.plan_contract_version,
            "target_files": list(targets),
            "plan_mode": plan_mode,
            "plan_override_sha256": override_sha256,
            "baseline_project_metrics": baseline_metrics.model_dump(),
            "dependent_context_files": contract.dependent_context_files,
            "preservation_constraints": contract.preservation_constraints,
            "preservation_exclusions": contract.preservation_exclusions,
            "test_file_hashes": contract.test_file_hashes,
            "structural_categories": contract.structural_categories,
            "structural_evidence": contract.structural_evidence,
            "dependency_graph": contract.dependency_graph,
            "analysis_warnings": contract.analysis_warnings,
            "file_plans": file_plans,
        }
        trace.set_plan(
            file_plans,
            list(targets),
            plan_document["plan_mode"],
            override_sha256,
        )
        plan_path = root / "plan.json"
        plan_path.write_text(
            json.dumps(plan_document, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        if not any(plan["refactoring_plan"] for plan in file_plans.values()):
            trace.set_tests_after(root)
            self._write_metrics(root, trace.finalize({
                "status": "no_candidates",
                "failure_stage": "no_candidates",
                "model": model,
                "plan_mode": plan_document["plan_mode"],
                "plan_override_sha256": override_sha256,
                "recorded_at": datetime.now(timezone.utc).isoformat(),
                "baseline_project_key": baseline_project_key,
                "result_project_key": result_project_key,
                "target_files": list(targets),
                "compile_success": None,
                "tests_success": None,
                "rollback_performed": False,
                "tokens_in": None,
                "tokens_out": None,
                "editor_latency_s": 0.0,
                "editor_calls": [],
                "no_candidates": True,
                "verification_reasons": [],
                "metrics_before": baseline_metrics.model_dump(),
                "metrics_after": {},
                "deltas": {},
                "changed_files": [],
            }), results_log)
            return {
                "status": "no_candidates",
                "model": model,
                "message": "El Analyzer no encontró refactorizaciones para los archivos indicados.",
                "plan": plan_document,
                "plan_path": str(plan_path),
            }

        loader = JavaFileLoader()
        sources = {}
        for relative, target in targets.items():
            content = loader.read_java_file(target)
            if content is None:
                raise ValueError(
                    f"No se pudo leer '{relative}' o supera el límite de tamaño configurado "
                    "para enviar archivos al Editor."
                )
            sources[relative] = content
        context_sources: dict[str, str] = {}
        for relative in contract.dependent_context_files:
            content = loader.read_java_file(root / relative)
            if content is None:
                raise ValueError(
                    f"No se pudo leer el archivo de contexto '{relative}' o supera el límite de tamaño."
                )
            context_sources[relative] = content
        # Los llamadores editables se envían al Editor como archivos a devolver, con plan vacío.
        edit_plans = dict(file_plans)
        edit_sources = dict(sources)
        for relative in contract.editable_caller_files:
            edit_plans[relative] = {
                "target_file": str(root / relative),
                "baseline_metrics": baseline_metrics.model_dump(),
                "refactoring_plan": [],
            }
            edit_sources[relative] = context_sources[relative]
        write_paths = {**targets, **{relative: root / relative for relative in contract.editable_caller_files}}
        try:
            editor = self._create_editor(model, sdk_max_retries)
            self._configure_editor(
                editor, root, temperature, max_tokens, system_prompt, extra_body,
                sdk_max_retries,
            )
            edited_files = editor.edit_files(
                edit_plans, edit_sources, contract=contract, context_sources=context_sources,
            )
        except Exception as error:
            stage = "editor_output_invalid" if isinstance(error, EditorOutputInvalidError) else "editor_error"
            return self._record_editor_failure(
                root, trace, editor, list(sources), error, stage,
                baseline_metrics.model_dump(), results_log,
            )
        editor_metrics = getattr(editor, "last_editor_metrics", {})
        trace.set_editor_call(editor, list(edit_sources))
        editor_call = {
            "files": list(edit_sources),
            "tokens_in": editor_metrics.get("tokens_in", 0),
            "tokens_out": editor_metrics.get("tokens_out", 0),
            "editor_latency_s": editor_metrics.get("editor_latency_s", 0.0),
            "finish_reason": editor_metrics.get("finish_reason"),
        }
        changed_files = {
            relative: content
            for relative, content in edited_files.items()
            if content != edit_sources[relative]
        }
        if not changed_files:
            trace.set_tests_after(root)
        if not changed_files:
            self._write_metrics(root, trace.finalize({
                "status": "no_changes",
                "failure_stage": "editor_no_change",
                "model": model,
                "plan_mode": plan_document["plan_mode"],
                "plan_override_sha256": override_sha256,
                "recorded_at": datetime.now(timezone.utc).isoformat(),
                "baseline_project_key": baseline_project_key,
                "result_project_key": result_project_key,
                "target_files": list(targets),
                "compile_success": None,
                "tests_success": None,
                "rollback_performed": False,
                "tokens_in": trace.data["tokens_in"],
                "tokens_out": trace.data["tokens_out"],
                "editor_latency_s": getattr(editor, "last_editor_metrics", {}).get("editor_latency_s", 0.0),
                "editor_calls": [editor_call],
                "no_candidates": False,
                "verification_reasons": ["El Editor no produjo cambios para los planes encontrados."],
                "metrics_before": baseline_metrics.model_dump(),
                "metrics_after": {},
                "deltas": {},
                "changed_files": [],
            }), results_log)
            return {
                "status": "no_changes",
                "model": model,
                "plan": plan_document,
                "verification": None,
                "changed_files": [],
                "rollback_performed": False,
            }

        patcher = PatchApplier()
        backups: dict[str, Path] = {}
        try:
            for relative, content in changed_files.items():
                backups[relative] = patcher.apply_text(write_paths[relative], content, root)
            trace.set_tests_after(root)
            modified_tests = find_modified_tests(root, contract.test_file_hashes)
        except Exception:
            for relative, backup in backups.items():
                BackupManager().restore(backup, write_paths[relative])
            raise

        if modified_tests:
            # Rechazo inmediato: no se compila, no se ejecutan tests y no se llama a SonarQube.
            self._rollback_and_keep_rejected(
                root,
                [
                    (relative, backups[relative], write_paths[relative], content)
                    for relative, content in changed_files.items()
                ],
            )
            self._write_metrics(root, trace.finalize({
                **self._tests_modified_fields(modified_tests),
                "model": model,
                "plan_mode": plan_document["plan_mode"],
                "plan_override_sha256": override_sha256,
                "baseline_project_key": baseline_project_key,
                "result_project_key": result_project_key,
                "target_files": list(targets),
                "changed_files": list(changed_files),
                "recorded_at": datetime.now(timezone.utc).isoformat(),
                "tokens_in": editor_metrics.get("tokens_in", 0),
                "tokens_out": editor_metrics.get("tokens_out", 0),
                "editor_latency_s": editor_metrics.get("editor_latency_s", 0.0),
                "editor_calls": [editor_call],
                "metrics_before": baseline_metrics.model_dump(),
            }), results_log)
            return {
                "status": "rejected",
                "failure_stage": "tests_modified",
                "reason": TESTS_MODIFIED_REASON,
                "modified_test_files": modified_tests,
                "model": model,
                "plan": plan_document,
                "verification": None,
                "changed_files": list(changed_files),
                "rollback_performed": True,
            }

        try:
            report = self.verifier.run(
                str(root),
                result_project_key,
                baseline_metrics.model_dump(),
                source_changes={
                    relative: (edit_sources[relative], content)
                    for relative, content in changed_files.items()
                },
                baseline_scope="project",
                # Solo las corridas Cat. 4 activan el criterio de aprobación de API.
                **(
                    {
                        "structural_categories": contract.structural_categories,
                        "preservation_constraints": contract.preservation_constraints,
                    }
                    if STRUCTURAL_CATEGORIES[3] in contract.structural_categories
                    else {}
                ),
            )
        except Exception:
            for relative, backup in backups.items():
                BackupManager().restore(backup, write_paths[relative])
            raise

        failure_stage = self._report_failure_stage(report)
        approved = failure_stage == "none"
        rollback_performed = not approved
        if rollback_performed:
            for relative, backup in backups.items():
                BackupManager().restore(backup, write_paths[relative])
            for relative, content in changed_files.items():
                rejected_path = root / "rejected" / Path(relative)
                rejected_path.parent.mkdir(parents=True, exist_ok=True)
                rejected_path.write_text(content, encoding="utf-8")

        metrics_after = {name: metric.after for name, metric in report.metrics.items()}
        deltas = {name: metric.delta for name, metric in report.metrics.items()}
        self._write_metrics(root, trace.finalize({
            "status": "approved" if approved else "rejected",
            "failure_stage": failure_stage,
            "model": model,
            "plan_mode": plan_document["plan_mode"],
            "plan_override_sha256": override_sha256,
            "baseline_project_key": baseline_project_key,
            "result_project_key": result_project_key,
            "target_files": list(targets),
            "changed_files": list(changed_files),
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "compile_success": report.compile_success,
            "tests_success": report.tests_success,
            "rollback_performed": rollback_performed,
            "verifier_metrics_scope": getattr(report, "metrics_scope", None),
            "evaluation_category": report.evaluation_category,
            "net_code_smells_removed": report.net_code_smells_removed,
            "refactoring_miner_status": report.refactoring_miner_status,
            "refactoring_miner_error": report.refactoring_miner_error,
            "refactoring_operations": report.refactoring_operations,
            "churn_added_lines": report.churn_added_lines,
            "churn_deleted_lines": report.churn_deleted_lines,
            "tokens_in": editor_metrics.get("tokens_in", 0),
            "tokens_out": editor_metrics.get("tokens_out", 0),
            "editor_latency_s": editor_metrics.get("editor_latency_s", 0.0),
            "editor_calls": [editor_call],
            "no_candidates": False,
            "verification_reasons": report.reasons,
            "metrics_before": baseline_metrics.model_dump(),
            "metrics_after": metrics_after,
            "deltas": deltas,
        }), results_log)
        return {
            "status": "approved" if approved else "rejected",
            "model": model,
            "plan": plan_document,
            "verification": report.model_dump(),
            "backups": {name: str(path) for name, path in backups.items()},
            "changed_files": list(changed_files),
            "rollback_performed": rollback_performed,
        }

    @staticmethod
    def _project_baseline(raw: dict[str, Any]) -> BaselineMetrics:
        missing = [
            plan_name
            for sonar_name, plan_name in SONAR_BASELINE_METRICS
            if raw.get(sonar_name) is None
        ]
        if missing:
            raise RuntimeError(f"baseline incompleto: faltan {', '.join(missing)}")
        return BaselineMetrics(
            cyclomatic_complexity=raw["complexity"],
            cognitive_complexity=raw["cognitive_complexity"],
            code_smells_count=int(raw["code_smells"]),
            sqale_index_minutes=raw["sqale_index"],
            test_coverage_pct=raw["coverage"],
            maintainability_rating=(
                str(raw["sqale_rating"]) if raw.get("sqale_rating") is not None else None
            ),
            duplicated_lines_density=raw["duplicated_lines_density"],
        )

    @staticmethod
    def _write_metrics(
        project_root: Path,
        metrics: dict[str, Any],
        results_log: str | None = None,
    ) -> None:
        (project_root / "metrics.json").write_text(
            json.dumps(metrics, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        log_path = Path(results_log) if results_log else DEFAULT_RESULTS_LOG
        try:
            with log_path.open("a", encoding="utf-8", newline="\n") as results_file:
                results_file.write(
                    json.dumps(metrics, separators=(",", ":"), ensure_ascii=False) + "\n"
                )
        except OSError as error:
            raise RuntimeError(f"No se pudo añadir la corrida a results.jsonl '{log_path}': {error}") from error

    @staticmethod
    def _ensure_clean_run_directory(project_root: Path) -> None:
        dirty_markers = [
            name
            for name in ("metrics.json", "rejected", "editor_raw")
            if (project_root / name).exists()
        ]
        if dirty_markers:
            raise FileExistsError(
                f"El directorio de corrida '{project_root}' ya contiene "
                f"{', '.join(dirty_markers)}. Usa una copia limpia del proyecto."
            )

    def _new_trace(
        self,
        project_root: Path,
        command: str,
        model: str,
        temperature: float,
        max_tokens: int,
        extra_body: dict[str, Any] | None,
        task_id: str | None,
        repetition: int | None,
        metrics_scope: str,
        sdk_max_retries: int,
    ) -> RunTrace:
        sonar = getattr(self.verifier, "sonar", None)
        return RunTrace(
            project_root,
            command,
            model,
            temperature,
            max_tokens,
            extra_body,
            task_id,
            repetition,
            metrics_scope,
            sonar,
            sdk_max_retries,
        )

    @staticmethod
    def _tests_modified_fields(modified_tests: list[str]) -> dict[str, Any]:
        """Campos comunes de un rechazo por cambio en el SHA-256 de las pruebas."""
        return {
            "status": "rejected",
            "failure_stage": "tests_modified",
            "reason": TESTS_MODIFIED_REASON,
            "compile_success": None,
            "tests_success": None,
            "rollback_performed": True,
            "tests_modified": True,
            "modified_test_files": modified_tests,
            "no_candidates": False,
            "verification_reasons": [TESTS_MODIFIED_REASON],
            "metrics_after": {},
            "deltas": {},
        }

    @staticmethod
    def _rollback_and_keep_rejected(
        project_root: Path,
        restorations: list[tuple[str, Any, Path, str]],
    ) -> None:
        """Restaura los archivos originales y conserva la propuesta bajo ``rejected/``."""
        for relative, backup, target, proposed in restorations:
            BackupManager().restore(backup, target)
            rejected_path = project_root / "rejected" / Path(relative)
            rejected_path.parent.mkdir(parents=True, exist_ok=True)
            rejected_path.write_text(proposed, encoding="utf-8")

    @staticmethod
    def _report_failure_stage(report: Any) -> str:
        if getattr(report, "tests_modified", False):
            return "tests_modified"
        if not report.compile_success:
            return "compile"
        if not report.tests_success:
            return "tests"
        if not report.sonar_success:
            return "sonar"
        return "none" if report.approved else "gate"

    @staticmethod
    def _record_editor_failure(
        project_root: Path,
        trace: RunTrace,
        editor: Any,
        files: list[str],
        error: Exception,
        failure_stage: str,
        metrics_before: dict[str, Any],
        results_log: str | None,
    ) -> dict[str, Any]:
        from java_agent.agent.run_trace import sanitize_text

        if editor is not None and getattr(editor, "_editor_call_count", 1) > 0:
            trace.set_editor_call(editor, files)
        message = sanitize_text(f"{type(error).__name__}: {error}")
        metrics = trace.finalize({
            "status": "error",
            "failure_stage": failure_stage,
            "compile_success": None,
            "tests_success": None,
            "rollback_performed": False,
            "no_candidates": False,
            "verification_reasons": [message],
            "metrics_before": metrics_before,
            "metrics_after": {},
            "deltas": {},
            "changed_files": [],
        })
        MultiAgentPipeline._write_metrics(project_root, metrics, results_log)
        return {"status": "error", "error": message, "failure_stage": failure_stage}

    @staticmethod
    def _record_pre_editor_failure(
        project_root: Path,
        trace: RunTrace,
        error: Exception,
        results_log: str | None,
        failure_stage: str = "sonar",
    ) -> None:
        from java_agent.agent.run_trace import sanitize_text

        message = sanitize_text(f"{type(error).__name__}: {error}")
        missing_prefix = "baseline incompleto: faltan "
        if missing_prefix in str(error):
            missing = str(error).split(missing_prefix, 1)[1].splitlines()[0]
            trace.data["baseline_missing_metrics"] = [
                metric.strip() for metric in missing.split(",") if metric.strip()
            ]
        trace.set_tests_after(project_root)
        metrics = trace.finalize({
            "status": "error",
            "failure_stage": failure_stage,
            "compile_success": None,
            "tests_success": None,
            "rollback_performed": False,
            "no_candidates": False,
            "verification_reasons": [message],
            "metrics_before": {},
            "metrics_after": {},
            "deltas": {},
            "changed_files": [],
        })
        MultiAgentPipeline._write_metrics(project_root, metrics, results_log)

    @staticmethod
    def _safe_exception_message(error: Exception) -> str:
        from java_agent.agent.run_trace import sanitize_text

        return sanitize_text(f"{type(error).__name__}: {error}")

    @staticmethod
    def _configure_editor(
        editor: Any,
        project_root: Path,
        temperature: float,
        max_tokens: int,
        system_prompt: str,
        extra_body: dict[str, Any] | None,
        sdk_max_retries: int,
    ) -> None:
        if hasattr(editor, "configure_run"):
            editor.configure_run(project_root / "editor_raw")
        if hasattr(editor, "configure_editor"):
            editor.configure_editor(
                system_prompt=system_prompt,
                temperature=temperature,
                max_tokens=max_tokens,
                extra_body=extra_body,
                sdk_max_retries=sdk_max_retries,
            )

    def _create_editor(self, model: str, sdk_max_retries: int) -> Any:
        if self.editor_factory is None:
            return AgentOrchestrator(model=model, max_retries=sdk_max_retries)
        return self.editor_factory(model)