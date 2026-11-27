from __future__ import annotations

import json
import inspect
from pathlib import Path
from collections.abc import Callable
from time import perf_counter
from typing import Any

from openai import OpenAI

from java_agent.config import (DEFAULT_MODEL, OPENROUTER_API_KEY,
                               OPENROUTER_BASE_URL)
from java_agent.core.refactor.editor import (EDITOR_SYSTEM_PROMPT,
                                             EditorOutputInvalidError,
                                             build_multi_file_editor_prompt,
                                             parse_single_file_editor_output,
                                             parse_multi_file_editor_output,
                                             validate_editor_output)
from java_agent.tools.analysis_tools import (analyze_file, fetch_sonar_metrics,
                                             generate_refactoring_plan,
                                             list_java_files, read_java_file)
from java_agent.tools.refactor_tools import (apply_refactor, editor_prompt,
                                             propose_refactor)
from java_agent.tools.schemas import TOOLS, RefactoringContract, RefactoringPlan
from java_agent.tools.verify_tools import (compile_project, run_tests,
                                           verify_refactoring)
from java_agent.agent.run_trace import sanitize_text, sanitize_value

from .prompts.system_prompt import SYSTEM_PROMPT

EDITOR_TEMPERATURE = 0
DEFAULT_SDK_MAX_RETRIES = int(
    inspect.signature(OpenAI.__init__).parameters["max_retries"].default
)

TOOL_FUNCTIONS: dict[str, Callable[..., Any]] = {
    "list_java_files": list_java_files,
    "read_java_file": read_java_file,
    "analyze_file": analyze_file,
    "fetch_sonar_metrics": fetch_sonar_metrics,
    "generate_refactoring_plan": generate_refactoring_plan,
    "build_editor_prompt": editor_prompt,
    "propose_refactor": propose_refactor,
    "apply_refactor": apply_refactor,
    "compile_project": compile_project,
    "run_tests": run_tests,
    "verify_refactoring": verify_refactoring,
}


class AgentOrchestrator:
    """Loop de agente usando la API compatible de OpenRouter."""

    def __init__(
        self,
        client: Any = None,
        model: str = DEFAULT_MODEL,
        max_retries: int = DEFAULT_SDK_MAX_RETRIES,
    ) -> None:
        self.client = client or self._build_client(max_retries)
        self.model = model
        self.sdk_max_retries = max_retries
        self.system_prompt = EDITOR_SYSTEM_PROMPT
        self.temperature = EDITOR_TEMPERATURE
        self.max_tokens = 8192
        self.extra_body: dict[str, Any] | None = None
        self.raw_output_dir: Path | None = None
        self._editor_call_count = 0
        self.last_editor_request: dict[str, Any] = {}
        self.last_editor_metrics = {
            "tokens_in": 0,
            "tokens_out": 0,
            "editor_latency_s": 0.0,
        }

    def configure_run(self, raw_output_dir: Path) -> None:
        self.raw_output_dir = raw_output_dir
        self._editor_call_count = 0

    def configure_editor(
        self,
        *,
        system_prompt: str,
        temperature: float,
        max_tokens: int,
        extra_body: dict[str, Any] | None,
        sdk_max_retries: int = DEFAULT_SDK_MAX_RETRIES,
    ) -> None:
        if (
            self.sdk_max_retries != sdk_max_retries
            and hasattr(self.client, "with_options")
        ):
            self.client = self.client.with_options(max_retries=sdk_max_retries)
        self.system_prompt = system_prompt
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.extra_body = extra_body
        self.sdk_max_retries = sdk_max_retries

    def _save_editor_request(self, messages: list[dict[str, str]], parameters: dict[str, Any]) -> int:
        self._editor_call_count += 1
        call_number = self._editor_call_count
        self.last_editor_request = {"messages": messages, "parameters": parameters}
        if self.raw_output_dir is not None:
            self.raw_output_dir.mkdir(parents=True, exist_ok=True)
            request = sanitize_value(self.last_editor_request)
            (self.raw_output_dir / f"call-{call_number}.request.json").write_text(
                json.dumps(request, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        return call_number

    def _save_editor_response(self, call_number: int, content: str) -> None:
        if self.raw_output_dir is not None:
            (self.raw_output_dir / f"call-{call_number}.txt").write_text(
                sanitize_text(content),
                encoding="utf-8",
            )

    @staticmethod
    def _build_client(max_retries: int = DEFAULT_SDK_MAX_RETRIES) -> OpenAI:
        api_key = (OPENROUTER_API_KEY or "").strip()
        if not api_key or api_key in {"tu_clave", "your_key", "YOUR_KEY"}:
            raise RuntimeError(
                "OPENROUTER_API_KEY no está configurada. "
                "Define la variable de entorno o agrégala en java_agent/.env."
            )
        return OpenAI(
            api_key=api_key,
            base_url=OPENROUTER_BASE_URL,
            max_retries=max_retries,
            default_headers={
                "Authorization": f"Bearer {api_key}",
                "HTTP-Referer": "http://localhost/java-agent",
                "X-Title": "Java Refactoring Agent",
            },
        )

    def run_tool(self, name: str, **arguments: Any) -> Any:
        try:
            return TOOL_FUNCTIONS[name](**arguments)
        except KeyError as error:
            raise ValueError(f"Herramienta desconocida: {name}") from error

    def ask(self, user_message: str, max_tokens: int = 2048) -> str:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_message},
        ]
        while True:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=TOOLS,
                max_tokens=max_tokens,
            )
            message = response.choices[0].message
            tool_calls = message.tool_calls or []
            messages.append(message.model_dump(exclude_none=True))
            if not tool_calls:
                return message.content or ""
            for tool_call in tool_calls:
                arguments = json.loads(tool_call.function.arguments or "{}")
                try:
                    result = self.run_tool(tool_call.function.name, **arguments)
                except Exception as error:
                    result = {"error": str(error)}
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": json.dumps(result, ensure_ascii=False),
                })

    def edit_code(self, plan: dict[str, Any], source: str, target_file: str) -> str:
        """Editor: recibe el contrato Analyzer y devuelve solo Java validado."""
        refactoring_plan = RefactoringPlan.model_validate(plan).model_copy(
            update={"target_file": target_file}
        )
        prompt = editor_prompt(refactoring_plan.model_dump(), source)
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": prompt},
        ]
        parameters = {
            "model": self.model,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "extra_body": self.extra_body,
        }
        call_number = self._save_editor_request(messages, parameters)
        started_at = perf_counter()
        request_arguments: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
        }
        if self.extra_body is not None:
            request_arguments["extra_body"] = self.extra_body
        try:
            response = self.client.chat.completions.create(**request_arguments)
        except Exception:
            self._record_editor_error(perf_counter() - started_at)
            raise
        editor_latency_s = perf_counter() - started_at
        self._record_editor_metrics(response, editor_latency_s)
        content = self._response_content(response, call_number)
        self._save_editor_response(call_number, content)
        try:
            edited, _ = parse_single_file_editor_output(content)
            validate_editor_output(source, edited, refactoring_plan)
        except ValueError as error:
            if isinstance(error, EditorOutputInvalidError):
                raise
            raise EditorOutputInvalidError(str(error)) from error
        return edited

    def edit_files(
        self,
        plans: dict[str, dict[str, Any]],
        sources: dict[str, str],
        contract: RefactoringContract | None = None,
        context_sources: dict[str, str] | None = None,
    ) -> dict[str, str]:
        """Edita coordinadamente varios archivos y valida las rutas de salida.

        ``contract`` y ``context_sources`` añaden al payload el contrato v2.0-final y los
        archivos de contexto de solo lectura. La salida sigue limitada a los archivos objetivo.
        """
        if not plans or set(plans) != set(sources):
            raise ValueError("Cada archivo objetivo debe tener exactamente un plan y un contenido")
        prompt = build_multi_file_editor_prompt(plans, sources, contract, context_sources)
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": prompt},
        ]
        parameters = {
            "model": self.model,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "extra_body": self.extra_body,
        }
        call_number = self._save_editor_request(messages, parameters)
        started_at = perf_counter()
        request_arguments: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
        }
        if self.extra_body is not None:
            request_arguments["extra_body"] = self.extra_body
        try:
            response = self.client.chat.completions.create(**request_arguments)
        except Exception:
            self._record_editor_error(perf_counter() - started_at)
            raise
        self._record_editor_metrics(response, perf_counter() - started_at)
        content = self._response_content(response, call_number)
        self._save_editor_response(call_number, content)
        try:
            return parse_multi_file_editor_output(content, plans, sources)
        except ValueError as error:
            if isinstance(error, EditorOutputInvalidError):
                raise
            raise EditorOutputInvalidError(str(error)) from error

    def _response_content(self, response: Any, call_number: int) -> str:
        try:
            content = response.choices[0].message.content
        except (AttributeError, IndexError, TypeError) as error:
            self._save_editor_response(call_number, "")
            raise EditorOutputInvalidError(
                "La respuesta del Editor no contiene choices[0].message.content"
            ) from error
        return content if isinstance(content, str) else ""

    def _record_editor_error(self, latency: float) -> None:
        self.last_editor_metrics = {
            "tokens_in": None,
            "tokens_out": None,
            "editor_latency_s": latency,
            "usage_available": False,
            "reasoning_tokens": None,
            "model_returned": None,
            "finish_reason": None,
        }

    def _record_editor_metrics(self, response: Any, latency: float) -> None:
        usage = getattr(response, "usage", None)
        prompt_tokens = getattr(usage, "prompt_tokens", None) if usage is not None else None
        completion_tokens = getattr(usage, "completion_tokens", None) if usage is not None else None
        choice = response.choices[0] if getattr(response, "choices", None) else None
        details = getattr(usage, "completion_tokens_details", None) if usage is not None else None
        reasoning_tokens = (
            details.get("reasoning_tokens")
            if isinstance(details, dict)
            else getattr(details, "reasoning_tokens", None)
        )
        usage_available = prompt_tokens is not None and completion_tokens is not None
        self.last_editor_metrics = {
            "tokens_in": prompt_tokens if usage_available else None,
            "tokens_out": completion_tokens if usage_available else None,
            "editor_latency_s": latency,
            "usage_available": usage_available,
            "reasoning_tokens": reasoning_tokens,
            "model_returned": getattr(response, "model", None),
            "finish_reason": getattr(choice, "finish_reason", None),
        }
