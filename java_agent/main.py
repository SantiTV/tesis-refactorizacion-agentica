from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from zipfile import ZipFile

from java_agent.agent.orchestrator import AgentOrchestrator, DEFAULT_SDK_MAX_RETRIES
from java_agent.agent.pipeline import MultiAgentPipeline
from java_agent.config import available_models
from java_agent.core.refactor.editor import EDITOR_SYSTEM_PROMPT
from java_agent.tools.analysis_tools import (analyze_file, analyze_project,
                                             fetch_sonar_metrics,
                                             generate_refactoring_plan,
                                             list_java_files)
from java_agent.tools.verify_tools import (compile_project, run_tests,
                                           verify_refactoring)


def resolve_project_root(project_root: str) -> str:
    """Usa un fixture ZIP hermano cuando todavía no está extraído."""
    root = Path(project_root)
    if root.is_dir():
        return str(root)
    archive = root.with_suffix(".zip")
    if archive.is_file():
        root.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(archive) as zip_file:
            zip_file.extractall(root.parent)
        if root.is_dir():
            return str(root)
    raise NotADirectoryError(root)


def _project_root_for_source(path: str) -> Path:
    source_path = Path(path).resolve()
    start = source_path.parent if source_path.is_file() else source_path
    for candidate in (start, *start.parents):
        if (candidate / "pom.xml").is_file():
            return candidate
    return Path.cwd().resolve()


def _temperature(value: str) -> float:
    try:
        parsed = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("temperature debe ser un número entre 0 y 2") from error
    if not math.isfinite(parsed) or not 0 <= parsed <= 2:
        raise argparse.ArgumentTypeError("temperature debe estar entre 0 y 2")
    return parsed


def _positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("max-tokens debe ser un entero mayor que 0") from error
    if parsed <= 0:
        raise argparse.ArgumentTypeError("max-tokens debe ser un entero mayor que 0")
    return parsed


def _nonnegative_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("max-retries debe ser un entero mayor o igual que 0") from error
    if parsed < 0:
        raise argparse.ArgumentTypeError("max-retries debe ser un entero mayor o igual que 0")
    return parsed


def _extra_body_json(value: str) -> dict:
    raw = value
    if value.startswith("@"):
        path = Path(value[1:])
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError as error:
            raise argparse.ArgumentTypeError(f"No se pudo leer extra-body-json '{path}': {error}") from error
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as error:
        raise argparse.ArgumentTypeError(f"extra-body-json no es JSON válido: {error.msg}") from error
    if not isinstance(parsed, dict):
        raise argparse.ArgumentTypeError("extra-body-json debe ser un objeto JSON")
    return parsed


def _add_pipeline_options(command_parser: argparse.ArgumentParser) -> None:
    command_parser.add_argument("--temperature", type=_temperature, default=0)
    command_parser.add_argument("--max-tokens", type=_positive_int, default=8192)
    command_parser.add_argument(
        "--max-retries",
        type=_nonnegative_int,
        default=DEFAULT_SDK_MAX_RETRIES,
    )
    command_parser.add_argument("--system-prompt-file", default=None)
    command_parser.add_argument("--extra-body-json", type=_extra_body_json, default=None)
    command_parser.add_argument("--task-id", default=None)
    command_parser.add_argument("--repetition", type=int, default=None)
    command_parser.add_argument(
        "--results-log",
        default=str(Path(__file__).resolve().parent / "workspace" / "results.jsonl"),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Agente de análisis y refactorización Java")
    subparsers = parser.add_subparsers(dest="command", required=True)
    files_parser = subparsers.add_parser("list")
    files_parser.add_argument("project_root")
    analyze_parser = subparsers.add_parser("analyze")
    analyze_parser.add_argument("path")
    sonar_parser = subparsers.add_parser("sonar-plan")
    sonar_parser.add_argument("path")
    sonar_parser.add_argument("project_key")
    sonar_parser.add_argument("--sonar-url", default=None)
    sonar_parser.add_argument("--project-root", default=None)
    ask_parser = subparsers.add_parser("ask")
    ask_parser.add_argument("message")
    ask_parser.add_argument("--model", default=None)
    ask_parser.add_argument("--project-root", default=None)
    subparsers.add_parser("models")
    for command in ("compile", "test"):
        command_parser = subparsers.add_parser(command)
        command_parser.add_argument("project_root")
    verify_parser = subparsers.add_parser("verify")
    verify_parser.add_argument("project_root")
    verify_parser.add_argument("project_key")
    verify_parser.add_argument("before_metrics", help="JSON con BaselineMetrics")
    pipeline_parser = subparsers.add_parser("pipeline")
    pipeline_parser.add_argument("project_root")
    pipeline_parser.add_argument("target_file", help="Ruta relativa al proyecto")
    pipeline_parser.add_argument("baseline_project_key")
    pipeline_parser.add_argument("result_project_key")
    pipeline_parser.add_argument("--model", default=None)
    _add_pipeline_options(pipeline_parser)
    multi_pipeline_parser = subparsers.add_parser(
        "pipeline-multi",
        help="Refactoriza y verifica coordinadamente varios archivos Java",
    )
    multi_pipeline_parser.add_argument("project_root")
    multi_pipeline_parser.add_argument("baseline_project_key")
    multi_pipeline_parser.add_argument("result_project_key")
    multi_pipeline_parser.add_argument(
        "target_files",
        nargs="+",
        help="Rutas relativas a project_root de los archivos Java relacionados",
    )
    multi_pipeline_parser.add_argument("--model", default=None)
    _add_pipeline_options(multi_pipeline_parser)
    multi_pipeline_parser.add_argument(
        "--plan-override",
        default=None,
        help="JSON que enriquece o reemplaza los planes automáticos del Analyzer",
    )
    args = parser.parse_args()
    if args.command in {"pipeline", "pipeline-multi"}:
        try:
            system_prompt = (
                Path(args.system_prompt_file).read_text(encoding="utf-8")
                if args.system_prompt_file
                else EDITOR_SYSTEM_PROMPT
            )
        except OSError as error:
            parser.error(f"No se pudo leer --system-prompt-file: {error}")
    if args.command == "list":
        result = list_java_files(resolve_project_root(args.project_root))
    elif args.command == "analyze":
        path = Path(args.path)
        if path.is_dir():
            result = analyze_project(str(path))
        else:
            result = analyze_file(args.path)
    elif args.command == "sonar-plan":
        result = generate_refactoring_plan(args.path, args.project_key, args.sonar_url)
        project_root = Path(args.project_root).resolve() if args.project_root else _project_root_for_source(args.path)
        (project_root / "plan.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    elif args.command == "ask":
        result = AgentOrchestrator(model=args.model) if args.model else AgentOrchestrator()
        message = args.message
        project_root = Path(args.project_root).resolve() if args.project_root else Path.cwd().resolve()
        if args.project_root:
            message = f"Proyecto Java objetivo: {project_root}\n\n{message}"
        plan_file = project_root / "plan.json"
        if plan_file.is_file():
            plan = json.loads(plan_file.read_text(encoding="utf-8"))
            message = (
                f"{message}\n\nPLAN DE REFACTORIZACIÓN (plan.json):\n"
                f"{json.dumps(plan, indent=2, ensure_ascii=False)}"
            )
        result = result.ask(message)
    elif args.command == "models":
        result = available_models()
    elif args.command == "compile":
        result = compile_project(resolve_project_root(args.project_root))
    elif args.command == "verify":
        result = verify_refactoring(
            resolve_project_root(args.project_root),
            json.loads(args.before_metrics),
            args.project_key,
        )
    elif args.command == "pipeline":
        result = MultiAgentPipeline().run(
            project_root=resolve_project_root(args.project_root),
            target_file=args.target_file,
            baseline_project_key=args.baseline_project_key,
            result_project_key=args.result_project_key,
            model=args.model or available_models()[0],
            temperature=args.temperature,
            max_tokens=args.max_tokens,
            system_prompt=system_prompt,
            extra_body=args.extra_body_json,
            task_id=args.task_id,
            repetition=args.repetition,
            results_log=args.results_log,
            sdk_max_retries=args.max_retries,
        )
    elif args.command == "pipeline-multi":
        result = MultiAgentPipeline().run_many(
            project_root=resolve_project_root(args.project_root),
            target_files=args.target_files,
            baseline_project_key=args.baseline_project_key,
            result_project_key=args.result_project_key,
            model=args.model or available_models()[0],
            plan_override=args.plan_override,
            temperature=args.temperature,
            max_tokens=args.max_tokens,
            system_prompt=system_prompt,
            extra_body=args.extra_body_json,
            task_id=args.task_id,
            repetition=args.repetition,
            results_log=args.results_log,
            sdk_max_retries=args.max_retries,
        )
    else:
        result = run_tests(resolve_project_root(args.project_root))
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
