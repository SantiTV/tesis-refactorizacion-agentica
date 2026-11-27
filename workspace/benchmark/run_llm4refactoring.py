from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import re
import shutil
import sys
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any
from urllib.parse import urlsplit

from java_agent.agent.orchestrator import (
    DEFAULT_SDK_MAX_RETRIES,
    AgentOrchestrator,
)
from java_agent.agent.pipeline import MultiAgentPipeline
from java_agent.agent.run_trace import sanitize_text, sanitize_value
from java_agent.config import DEFAULT_MODEL, OPENROUTER_BASE_URL
from java_agent.core.analysis.sonarqube import SonarQubeClient
from java_agent.core.refactor.editor import (
    EDITOR_SYSTEM_PROMPT,
    EditorOutputInvalidError,
    parse_single_file_editor_output,
)
from java_agent.core.verify.quality_gate import VerificationPipeline

DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parents[1] / "experiments" / "llm4refactoring"
REFAC_TYPES = (
    "Extract Class",
    "Extract Method",
    "Extract Variable",
    "Inline Method",
    "Inline Variable",
    "Rename Attribute",
    "Rename Method",
    "Rename Parameter",
    "Rename Variable",
)


@dataclass(frozen=True)
class BenchmarkCase:
    category: str
    identifier: str
    before_path: Path
    after_path: Path
    test_path: Path | None

    @property
    def key(self) -> str:
        return f"{self.category}/{self.identifier}"


def discover_cases(dataset_root: Path) -> list[BenchmarkCase]:
    data_root = dataset_root / "data"
    dataset_dir = data_root / "dataset"
    if not dataset_dir.is_dir():
        raise ValueError(
            f"No se encontró '{dataset_dir}'. Se espera la raíz del checkout de LLM4Refactoring."
        )

    cases: list[BenchmarkCase] = []
    for category_dir in sorted(
        (path for path in dataset_dir.iterdir() if path.is_dir()),
        key=lambda path: path.name.casefold(),
    ):
        for case_dir in sorted(
            (path for path in category_dir.iterdir() if path.is_dir()),
            key=lambda path: (not path.name.isdigit(), int(path.name) if path.name.isdigit() else path.name),
        ):
            before_path = case_dir / "before.java"
            after_path = case_dir / "after.java"
            if not before_path.is_file() or not after_path.is_file():
                continue
            test_path = data_root / "tests" / category_dir.name / case_dir.name / "test.java"
            cases.append(
                BenchmarkCase(
                    category=category_dir.name,
                    identifier=case_dir.name,
                    before_path=before_path,
                    after_path=after_path,
                    test_path=test_path if test_path.is_file() else None,
                )
            )
    return cases


def select_pilot(cases: list[BenchmarkCase], limit: int = 9) -> list[BenchmarkCase]:
    if limit < 1 or limit > 10:
        raise ValueError("--limit debe estar entre 1 y 10.")
    by_category: dict[str, list[BenchmarkCase]] = {}
    for case in cases:
        by_category.setdefault(case.category, []).append(case)

    selected: list[BenchmarkCase] = []
    categories = [name for name in REFAC_TYPES if name in by_category]
    categories.extend(sorted(set(by_category) - set(categories), key=str.casefold))
    for category in categories:
        if len(selected) >= limit:
            break
        candidates = by_category[category]
        selected.append(next((case for case in candidates if case.test_path), candidates[0]))
    cursor = {category: 1 for category in categories}
    while len(selected) < limit:
        added = False
        for category in categories:
            index = cursor[category]
            if index >= len(by_category[category]):
                continue
            cursor[category] += 1
            selected.append(by_category[category][index])
            added = True
            if len(selected) >= limit:
                break
        if not added:
            break
    return selected


def _read_extra_body(value: str | None) -> dict[str, Any] | None:
    if value is None:
        return None
    try:
        text = Path(value[1:]).read_text(encoding="utf-8") if value.startswith("@") else value
        parsed = json.loads(text)
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(f"--extra-body-json no es JSON válido o no se pudo leer: {error}") from error
    if not isinstance(parsed, dict):
        raise ValueError("--extra-body-json debe ser un objeto JSON.")
    return parsed


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _normalize_newlines(value: str) -> str:
    return value.replace("\r\n", "\n").replace("\r", "\n")


def _slug(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-") or "model"


def _prompt(case: BenchmarkCase, source: str) -> str:
    return (
        "Realiza una refactorización Java de la categoría indicada. "
        "Usa únicamente el código fuente incluido aquí; conserva el comportamiento observable, "
        "las firmas públicas y las dependencias existentes. Devuelve el archivo Java completo, "
        "sin Markdown ni explicación. Si no puedes aplicar una refactorización segura, "
        "devuelve el código original sin cambios.\n\n"
        f"Categoría de refactorización: {case.category}\n"
        f"Identificador del caso: {case.identifier}\n\n"
        "Código fuente de entrada:\n"
        "```java\n"
        f"{source}\n"
        "```"
    )


def _usage_value(value: Any, key: str) -> Any:
    return value.get(key) if isinstance(value, dict) else getattr(value, key, None)


def _response_metrics(response: Any, elapsed: float) -> dict[str, Any]:
    choices = getattr(response, "choices", None) or []
    choice = choices[0] if choices else None
    usage = getattr(response, "usage", None)
    completion_details = _usage_value(usage, "completion_tokens_details")
    prompt_tokens = _usage_value(usage, "prompt_tokens")
    completion_tokens = _usage_value(usage, "completion_tokens")
    return {
        "model_returned": getattr(response, "model", None),
        "finish_reason": getattr(choice, "finish_reason", None),
        "usage_available": prompt_tokens is not None and completion_tokens is not None,
        "tokens_in": prompt_tokens,
        "tokens_out": completion_tokens,
        "reasoning_tokens": _usage_value(completion_details, "reasoning_tokens"),
        "editor_latency_s": elapsed,
    }


def _message_content(response: Any) -> str:
    choices = getattr(response, "choices", None) or []
    if not choices:
        return ""
    message = getattr(choices[0], "message", None)
    content = getattr(message, "content", None)
    return content if isinstance(content, str) else ""


def _load_context_manifest(path: Path | None) -> dict[str, dict[str, str]]:
    if path is None:
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("El manifiesto de contexto debe ser un objeto JSON.")
    contexts: dict[str, dict[str, str]] = {}
    required = {
        "project_root",
        "target_file",
        "baseline_project_key",
        "result_project_key",
    }
    for key, value in payload.items():
        if not isinstance(value, dict) or required - set(value):
            raise ValueError(
                f"El contexto '{key}' debe definir: {', '.join(sorted(required))}."
            )
        if value["baseline_project_key"] == value["result_project_key"]:
            raise ValueError(
                f"El contexto '{key}' debe usar project keys baseline y result distintas."
            )
        if any(not isinstance(value[name], str) or not value[name].strip() for name in required):
            raise ValueError(f"El contexto '{key}' debe usar valores de texto no vacíos.")
        contexts[str(key)] = {name: str(value[name]) for name in required}
    return contexts


def _component_key(project_key: str, target_file: str) -> str:
    """Clave de componente SonarQube del archivo objetivo (ruta relativa POSIX)."""
    return f"{project_key}:{Path(target_file).as_posix()}"


def _prepare_project_context(
    context: dict[str, str],
    case: BenchmarkCase,
    run_dir: Path,
) -> tuple[Path, Path, dict[str, Any] | None, str | None]:
    source_root = Path(context["project_root"]).resolve()
    if not source_root.is_dir():
        raise FileNotFoundError(f"No existe project_root del contexto: {source_root}")
    relative_target = Path(context["target_file"])
    if relative_target.is_absolute() or ".." in relative_target.parts:
        raise ValueError("target_file del contexto debe ser una ruta relativa segura.")
    if not any((source_root / name).is_file() for name in ("pom.xml", "build.gradle", "build.gradle.kts")):
        raise ValueError(f"El contexto no tiene pom.xml ni build.gradle: {source_root}")

    copied_root = run_dir / "project"
    shutil.copytree(
        source_root,
        copied_root,
        ignore=shutil.ignore_patterns(".git", "target", "build", "out", ".idea"),
    )
    target = copied_root / relative_target
    if not target.is_file() or target.suffix != ".java":
        raise FileNotFoundError(f"No existe target_file Java en el contexto: {target}")
    target.write_text(case.before_path.read_text(encoding="utf-8"), encoding="utf-8")

    baseline: dict[str, Any] | None = None
    baseline_error: str | None = None
    try:
        sonar = SonarQubeClient()
        # Caso de archivo único: la baseline se mide a nivel de componente (el archivo
        # objetivo), con el mismo ámbito que luego usa el Verifier.
        raw = sonar.measures(
            context["baseline_project_key"],
            component=_component_key(context["baseline_project_key"], context["target_file"]),
        )
        baseline = MultiAgentPipeline._project_baseline(raw).model_dump()
    except Exception as error:
        baseline_error = sanitize_text(str(error))
    return copied_root, target, baseline, baseline_error


class LLM4RefactoringHarness:
    def __init__(
        self,
        model: str,
        client: Any = None,
        *,
        temperature: float = 0,
        max_tokens: int = 8192,
        system_prompt: str = EDITOR_SYSTEM_PROMPT,
        extra_body: dict[str, Any] | None = None,
        max_retries: int = DEFAULT_SDK_MAX_RETRIES,
    ) -> None:
        self.orchestrator = AgentOrchestrator(
            client=client,
            model=model,
            max_retries=max_retries,
        )
        self.orchestrator.configure_editor(
            system_prompt=system_prompt,
            temperature=temperature,
            max_tokens=max_tokens,
            extra_body=extra_body,
            sdk_max_retries=max_retries,
        )
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.extra_body = extra_body
        self.max_retries = max_retries

    def run_case(
        self,
        case: BenchmarkCase,
        run_dir: Path,
        *,
        task_id: str | None = None,
        repetition: int = 1,
        context: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        if run_dir.exists():
            raise FileExistsError(f"El directorio de caso ya existe: {run_dir}")
        source = case.before_path.read_text(encoding="utf-8")
        oracle = case.after_path.read_text(encoding="utf-8")
        test_source = case.test_path.read_text(encoding="utf-8") if case.test_path else None
        run_dir.mkdir(parents=True)
        started_at = datetime.now(timezone.utc).isoformat()
        project_root: Path | None = None
        target: Path | None = None
        baseline: dict[str, Any] | None = None
        baseline_error: str | None = None
        context_error: str | None = None
        if context is not None:
            try:
                project_root, target, baseline, baseline_error = _prepare_project_context(
                    context, case, run_dir
                )
            except (OSError, ValueError) as error:
                context_error = sanitize_text(str(error))

        user_prompt = _prompt(case, source)
        messages = [
            {"role": "system", "content": self.orchestrator.system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        parameters = {
            "model": self.model,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "extra_body": self.extra_body,
        }
        request_record = sanitize_value({"messages": messages, "parameters": parameters})
        (run_dir / "editor.request.json").write_text(
            json.dumps(request_record, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

        api_arguments: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        if self.extra_body is not None:
            api_arguments["extra_body"] = self.extra_body

        failure_stage = "none"
        generated: str | None = None
        raw_output = ""
        editor_metrics: dict[str, Any] = {
            "model_returned": None,
            "finish_reason": None,
            "usage_available": False,
            "tokens_in": None,
            "tokens_out": None,
            "reasoning_tokens": None,
            "editor_latency_s": 0.0,
        }
        request_started = perf_counter()
        try:
            response = self.orchestrator.client.chat.completions.create(**api_arguments)
            elapsed = perf_counter() - request_started
            editor_metrics = _response_metrics(response, elapsed)
            raw_output = _message_content(response)
            (run_dir / "editor.response.txt").write_text(
                sanitize_text(raw_output),
                encoding="utf-8",
            )
            generated, _ = parse_single_file_editor_output(raw_output)
            if not generated.strip():
                failure_stage = "editor_output_invalid"
            else:
                (run_dir / "generated.java").write_text(generated, encoding="utf-8")
                if target is not None:
                    target.write_text(generated, encoding="utf-8")
        except EditorOutputInvalidError as error:
            failure_stage = "editor_output_invalid"
            editor_metrics["editor_latency_s"] = perf_counter() - request_started
            editor_error = sanitize_text(str(error))
        except Exception as error:
            failure_stage = "editor_error"
            editor_metrics["editor_latency_s"] = perf_counter() - request_started
            editor_error = sanitize_text(str(error))
        else:
            editor_error = None

        verifier_result: dict[str, Any] = {
            "status": "not_run",
            "reason": (
                context_error
                or ("El Editor no produjo código utilizable." if generated is None else None)
                or "El caso del dataset es un fragmento aislado; el Verifier necesita un proyecto "
                   "Maven/Gradle, JaCoCo y una baseline SonarQube real. Configura un contexto "
                   "por caso en --context-manifest para habilitarlo."
            ),
            "compile_success": None,
            "tests_success": None,
            "metrics_before": None,
            "metrics_after": None,
            "deltas": None,
            "verification_reasons": [],
        }
        if (
            project_root is not None
            and target is not None
            and generated is not None
            and generated.strip()
        ):
            if baseline_error:
                verifier_result["status"] = "baseline_error"
                verifier_result["reason"] = baseline_error
            elif baseline is not None and context is not None:
                try:
                    sonar = SonarQubeClient()
                    report = VerificationPipeline(sonar=sonar).run(
                        str(project_root),
                        context["result_project_key"],
                        baseline,
                        component=_component_key(
                            context["result_project_key"], context["target_file"]
                        ),
                        baseline_scope="component",
                    )
                    verifier_result = {
                        "status": (
                            "approved"
                            if report.approved
                            else MultiAgentPipeline._report_failure_stage(report)
                        ),
                        "reason": None,
                        "approved": report.approved,
                        "metrics_scope": getattr(report, "metrics_scope", None),
                        "compile_success": report.compile_success,
                        "tests_success": report.tests_success,
                        "metrics_before": baseline,
                        "metrics_after": {
                            name: metric.after for name, metric in report.metrics.items()
                        },
                        "deltas": {
                            name: metric.delta for name, metric in report.metrics.items()
                        },
                        "verification_reasons": report.reasons,
                    }
                except Exception as error:
                    verifier_result["status"] = "verifier_error"
                    verifier_result["reason"] = sanitize_text(str(error))

        normalized_generated = _normalize_newlines(generated or "")
        normalized_oracle = _normalize_newlines(oracle).strip()
        has_generated_output = generated is not None and bool(generated.strip())
        result = {
            "schema_version": 1,
            "run_id": str(uuid.uuid4()),
            "started_at": started_at,
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "task_id": task_id,
            "repetition": repetition,
            "case_id": case.key,
            "category": case.category,
            "model": self.model,
            "model_returned": editor_metrics["model_returned"],
            "provider_host": urlsplit(OPENROUTER_BASE_URL).hostname,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "sdk_max_retries": self.max_retries,
            "extra_body": sanitize_value(self.extra_body),
            "input_sha256": _sha256_text(source),
            "oracle_sha256": _sha256_text(oracle),
            "test_sha256": _sha256_text(test_source) if test_source is not None else None,
            "test_file_available": test_source is not None,
            "user_prompt_sha256": _sha256_text(user_prompt),
            "finish_reason": editor_metrics["finish_reason"],
            "truncated": editor_metrics["finish_reason"] == "length",
            "usage_available": editor_metrics["usage_available"],
            "tokens_in": editor_metrics["tokens_in"] if editor_metrics["usage_available"] else None,
            "tokens_out": editor_metrics["tokens_out"] if editor_metrics["usage_available"] else None,
            "reasoning_tokens": editor_metrics["reasoning_tokens"],
            "editor_latency_s": editor_metrics["editor_latency_s"],
            "failure_stage": failure_stage,
            "status": (
                "editor_error"
                if failure_stage == "editor_error"
                else "editor_output_invalid"
                if failure_stage == "editor_output_invalid"
                else "generated"
            ),
            "editor_error": editor_error,
            "changed_from_input": (
                has_generated_output
                and _normalize_newlines(generated) != _normalize_newlines(source)
            ),
            "exact_match": (
                normalized_generated.strip() == normalized_oracle
                if has_generated_output
                else None
            ),
            "similarity_ratio": (
                difflib.SequenceMatcher(
                    None, normalized_generated.strip(), normalized_oracle
                ).ratio()
                if has_generated_output
                else None
            ),
            "verifier": verifier_result,
            "output_dir": str(run_dir),
        }
        safe_result = sanitize_value(result)
        (run_dir / "metrics.json").write_text(
            json.dumps(safe_result, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return safe_result


def _write_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(sanitize_value(record), ensure_ascii=False, separators=(",", ":")))
        stream.write("\n")
        stream.flush()


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Ejecuta un piloto del Editor con casos del benchmark LLM4Refactoring."
    )
    parser.add_argument("--dataset-root", required=True, type=Path)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--results-log", type=Path, default=None)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--limit", type=int, default=9)
    parser.add_argument("--case", action="append", default=None, help="Categoría/ID; se puede repetir.")
    parser.add_argument("--task-id", default="LLM4Refactoring-pilot")
    parser.add_argument("--repetition", type=int, default=1)
    parser.add_argument("--temperature", type=float, default=0)
    parser.add_argument("--max-tokens", type=int, default=8192)
    parser.add_argument("--max-retries", type=int, default=DEFAULT_SDK_MAX_RETRIES)
    parser.add_argument("--system-prompt-file", type=Path, default=None)
    parser.add_argument("--extra-body-json", default=None)
    parser.add_argument("--context-manifest", type=Path, default=None)
    args = parser.parse_args()
    if not 0 <= args.temperature <= 2:
        parser.error("--temperature debe estar entre 0 y 2.")
    if args.max_tokens <= 0:
        parser.error("--max-tokens debe ser mayor que 0.")
    if args.max_retries < 0:
        parser.error("--max-retries no puede ser negativo.")
    if args.limit < 1 or args.limit > 10:
        parser.error("--limit debe estar entre 1 y 10.")
    if args.repetition < 1:
        parser.error("--repetition debe ser mayor que 0.")
    if args.system_prompt_file is not None:
        try:
            args.system_prompt = args.system_prompt_file.read_text(encoding="utf-8")
        except OSError as error:
            parser.error(f"No se pudo leer el prompt: {error}")
    else:
        args.system_prompt = EDITOR_SYSTEM_PROMPT
    try:
        args.extra_body = _read_extra_body(args.extra_body_json)
    except ValueError as error:
        parser.error(str(error))
    return args


def main() -> int:
    args = _parse_args()
    try:
        cases = discover_cases(args.dataset_root.resolve())
        if args.case:
            cases_by_key = {case.key: case for case in cases}
            unknown = sorted(set(args.case) - set(cases_by_key))
            if unknown:
                raise ValueError(f"Casos inexistentes: {', '.join(unknown)}")
            selected = [cases_by_key[key] for key in args.case]
        else:
            selected = select_pilot(cases, args.limit)
        if not selected:
            raise ValueError("No se encontraron casos before.java/after.java válidos.")
        contexts = _load_context_manifest(args.context_manifest)
        model_dir = args.output_dir.resolve() / _slug(args.model)
        run_dirs = [
            model_dir / _slug(case.category) / _slug(case.identifier) / f"r{args.repetition}"
            for case in selected
        ]
        collisions = [directory for directory in run_dirs if directory.exists()]
        if collisions:
            raise FileExistsError(
                f"Ya existen carpetas de corrida; usa otro output-dir o repetition: {collisions[0]}"
            )
        results_log = (
            args.results_log.resolve()
            if args.results_log
            else args.output_dir.resolve() / "results.jsonl"
        )
        runner = LLM4RefactoringHarness(
            args.model,
            temperature=args.temperature,
            max_tokens=args.max_tokens,
            system_prompt=args.system_prompt,
            extra_body=args.extra_body,
            max_retries=args.max_retries,
        )
        failures = 0
        print(f"Casos seleccionados: {len(selected)}")
        for case, run_dir in zip(selected, run_dirs):
            record = runner.run_case(
                case,
                run_dir,
                task_id=args.task_id,
                repetition=args.repetition,
                context=contexts.get(case.key),
            )
            try:
                _write_jsonl(results_log, record)
            except OSError as error:
                print(f"ERROR escribiendo {results_log}: {error}", file=sys.stderr)
                return 1
            if record["failure_stage"] != "none":
                failures += 1
            print(
                f"{case.key}: failure_stage={record['failure_stage']}, "
                f"exact_match={record['exact_match']}, "
                f"verifier={record['verifier']['status']}"
            )
        print(f"Resultados append-only: {results_log}")
        return 1 if failures else 0
    except (OSError, ValueError, FileExistsError) as error:
        print(f"ERROR: {sanitize_text(str(error))}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
