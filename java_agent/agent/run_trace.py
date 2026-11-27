from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import requests

from java_agent.config import OPENROUTER_API_KEY, OPENROUTER_BASE_URL
from java_agent.core.verify.quality_gate import GATE_VERSION, VerificationPipeline


def canonical_sha256(value: Any) -> str:
    canonical = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def text_sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def tests_tree_sha256(project_root: Path) -> str | None:
    tests_root = project_root / "src" / "test"
    if not tests_root.is_dir():
        return None
    digest = hashlib.sha256()
    for path in sorted(item for item in tests_root.rglob("*") if item.is_file()):
        relative = path.relative_to(project_root).as_posix().encode("utf-8")
        digest.update(relative)
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def sanitize_text(value: str) -> str:
    secrets = {
        secret.strip()
        for secret in (OPENROUTER_API_KEY, os.getenv("SONAR_TOKEN"))
        if secret and len(secret.strip()) >= 4
    }
    for secret in secrets:
        value = value.replace(secret, "[REDACTED]")
    value = re.sub(
        r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*",
        "[REDACTED_AUTH]",
        re.sub(
            r"\b(?:sk-or-v1-|sk-|github_pat_|gh[pousr]_)[A-Za-z0-9_-]{8,}",
            "[REDACTED_KEY]",
            value,
        ),
    )
    return re.sub(r"(?i)\bBearer\b", "[REDACTED_AUTH]", value)


def sanitize_value(value: Any) -> Any:
    if isinstance(value, dict):
        sanitized = {}
        for key, item in value.items():
            if re.search(r"(?i)(api[_-]?key|authorization|secret|access[_-]?token)", str(key)):
                sanitized[key] = "[REDACTED]"
            else:
                sanitized[key] = sanitize_value(item)
        return sanitized
    if isinstance(value, list):
        return [sanitize_value(item) for item in value]
    if isinstance(value, str):
        return sanitize_text(value)
    return value


def _best_effort(command: list[str], cwd: Path) -> str | None:
    try:
        completed = subprocess.run(
            command,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return (completed.stdout or completed.stderr).strip()


def _git_value(root: Path, *arguments: str) -> str | None:
    return _best_effort(["git", *arguments], root)


def _host(value: str | None) -> str | None:
    if not value:
        return None
    parsed = urlsplit(value if "://" in value else f"//{value}")
    return parsed.hostname


def _sonar_version(sonar: Any) -> str | None:
    base_url = getattr(sonar, "base_url", None)
    if not base_url:
        return None
    parsed = urlsplit(base_url)
    if not parsed.hostname:
        return None
    netloc = parsed.hostname
    if parsed.port:
        netloc = f"{netloc}:{parsed.port}"
    scheme = parsed.scheme or "http"
    path = f"{parsed.path.rstrip('/')}/api/server/version"
    url = urlunsplit((scheme, netloc, path, "", ""))
    token = getattr(sonar, "token", None)
    session = getattr(sonar, "session", requests)
    try:
        response = session.get(
            url,
            auth=(token, "") if token else None,
            timeout=10,
        )
        response.raise_for_status()
        return response.text.strip() or None
    except (OSError, requests.RequestException):
        return None


def _maven_jdk_version(output: str | None) -> str | None:
    if not output:
        return None
    match = re.search(r"(?m)^Java version:\s*([^,\s]+)", output)
    return match.group(1) if match else None


def _status_excluding_run(root: Path, run_dir: Path, *prefix: str) -> str | None:
    """git status --porcelain ignoring the run's own folder and its stdout log."""
    run = run_dir.resolve().as_posix()
    return _git_value(
        root, *prefix, "status", "--porcelain",
        "--", ":/", f":(exclude){run}", f":(exclude){run}-stdout.json",
    )


class RunTrace:
    def __init__(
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
        sonar: Any,
        sdk_max_retries: int,
    ) -> None:
        started = datetime.now(timezone.utc)
        self.started_at = started.isoformat()
        fixture_commit = _git_value(project_root, "rev-parse", "HEAD")
        dirty_status = _status_excluding_run(project_root, project_root)
        agent_root = Path(__file__).resolve().parents[1]
        agent_commit = _git_value(agent_root, "-C", str(agent_root), "rev-parse", "HEAD")
        agent_dirty_status = _status_excluding_run(
            agent_root, project_root, "-C", str(agent_root)
        )
        maven_executable = (
            VerificationPipeline.maven_executable()
            if (project_root / "pom.xml").is_file()
            else None
        )
        maven_output = (
            _best_effort([maven_executable, "-version"], project_root)
            if maven_executable
            else None
        )
        provider_host = _host(OPENROUTER_BASE_URL)
        self.data: dict[str, Any] = {
            "schema_version": 2,
            "run_id": str(uuid.uuid4()),
            "started_at": self.started_at,
            "finished_at": None,
            "command": command,
            "task_id": task_id,
            "repetition": repetition,
            "plan_mode": "auto",
            "plan_override_sha256": None,
            "plan_sha256": None,
            "target_files": [],
            "baseline_missing_metrics": [],
            "model": model,
            "model_returned": None,
            "provider_host": provider_host,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "extra_body": sanitize_value(extra_body),
            "finish_reasons": [],
            "truncated": False,
            "usage_available": False,
            "tokens_in": None,
            "tokens_out": None,
            "reasoning_tokens": None,
            "editor_latency_s": 0.0,
            "editor_calls": [],
            "system_prompt_sha256": None,
            "user_prompt_sha256": None,
            "fixture_commit": fixture_commit,
            "fixture_dirty_at_start": bool(dirty_status),
            "agent_commit": agent_commit,
            "agent_dirty": bool(agent_dirty_status) if agent_commit is not None else None,
            "gate_version": GATE_VERSION,
            "metrics_scope": metrics_scope,
            "sdk_max_retries": sdk_max_retries,
            "sonar_version": _sonar_version(sonar),
            "jdk_version": _maven_jdk_version(maven_output),
            "maven_version": sanitize_text(maven_output) if maven_output else None,
            "python_version": sys.version.split()[0],
            "tests_tree_sha256_before": tests_tree_sha256(project_root),
            "tests_tree_sha256_after": None,
            "tests_modified": None,
        }

    def set_plan(self, plan: Any, target_files: list[str], mode: str = "auto", override_sha256: str | None = None) -> None:
        self.data["plan_sha256"] = canonical_sha256(plan)
        self.data["target_files"] = target_files
        self.data["plan_mode"] = mode
        self.data["plan_override_sha256"] = override_sha256

    def set_editor_call(self, editor: Any, files: list[str]) -> None:
        call_metrics = getattr(editor, "last_editor_metrics", {})
        request = getattr(editor, "last_editor_request", {})
        messages = request.get("messages", [])
        system_text = next(
            (message.get("content", "") for message in messages if message.get("role") == "system"),
            "",
        )
        user_text = next(
            (message.get("content", "") for message in messages if message.get("role") == "user"),
            "",
        )
        finish_reason = call_metrics.get("finish_reason")
        self.data["finish_reasons"] = [finish_reason]
        self.data["truncated"] = finish_reason == "length"
        self.data["model_returned"] = call_metrics.get("model_returned")
        usage_available = call_metrics.get(
            "usage_available",
            call_metrics.get("tokens_in") is not None and call_metrics.get("tokens_out") is not None,
        )
        self.data["usage_available"] = bool(usage_available)
        self.data["tokens_in"] = call_metrics.get("tokens_in") if self.data["usage_available"] else None
        self.data["tokens_out"] = call_metrics.get("tokens_out") if self.data["usage_available"] else None
        self.data["reasoning_tokens"] = call_metrics.get("reasoning_tokens")
        self.data["editor_latency_s"] = call_metrics.get("editor_latency_s", 0.0)
        self.data["system_prompt_sha256"] = text_sha256(system_text) if messages else None
        self.data["user_prompt_sha256"] = text_sha256(user_text) if messages else None
        self.data["editor_calls"] = [{
            "files": files,
            "tokens_in": self.data["tokens_in"],
            "tokens_out": self.data["tokens_out"],
            "editor_latency_s": self.data["editor_latency_s"],
            "finish_reason": finish_reason,
        }]

    def set_tests_after(self, project_root: Path) -> None:
        after = tests_tree_sha256(project_root)
        self.data["tests_tree_sha256_after"] = after
        before = self.data["tests_tree_sha256_before"]
        self.data["tests_modified"] = before != after if before is not None and after is not None else None

    def finalize(self, values: dict[str, Any]) -> dict[str, Any]:
        self.data.update(values)
        self.data["finished_at"] = datetime.now(timezone.utc).isoformat()
        return sanitize_value(self.data)
