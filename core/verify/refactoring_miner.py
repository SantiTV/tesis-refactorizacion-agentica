from __future__ import annotations

import difflib
import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class RefactoringMinerResult:
    status: str
    operations: list[dict[str, Any]]
    churn_added_lines: int
    churn_deleted_lines: int
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class RefactoringMiner:
    def __init__(self, timeout: int = 180) -> None:
        self.timeout = timeout

    def analyze(
        self,
        project_root: str | Path,
        source_changes: dict[str, tuple[str, str]] | None,
    ) -> RefactoringMinerResult:
        changes = source_changes or {}
        added, deleted = self._churn(changes)
        if not changes:
            return RefactoringMinerResult("skipped", [], added, deleted)

        executable, command_error = self._executable()
        if executable is None:
            return RefactoringMinerResult(
                "unavailable", [], added, deleted, command_error
            )

        try:
            with tempfile.TemporaryDirectory(prefix="java-agent-refminer-") as temp:
                repository = Path(temp) / "repository"
                output_path = Path(temp) / "refactorings.json"
                self._write_snapshot(Path(project_root).resolve(), repository, changes, before=True)
                self._git(repository, "init")
                self._git(repository, "config", "user.name", "Java Agent")
                self._git(repository, "config", "user.email", "java-agent@localhost")
                self._git(repository, "add", "--all")
                self._git(repository, "commit", "-m", "before refactoring")
                before_commit = self._git(repository, "rev-parse", "HEAD")

                for relative, (_, after) in changes.items():
                    destination = self._safe_destination(repository, relative)
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_text(after, encoding="utf-8")
                self._git(repository, "add", "--all")
                self._git(repository, "commit", "-m", "after refactoring")
                after_commit = self._git(repository, "rev-parse", "HEAD")

                command = [
                    *executable,
                    "-bc",
                    str(repository),
                    before_commit,
                    after_commit,
                    "-json",
                    str(output_path),
                ]
                self._run(command, cwd=repository)
                if not output_path.is_file():
                    raise RuntimeError("RefactoringMiner no generó el archivo JSON solicitado.")
                payload = json.loads(output_path.read_text(encoding="utf-8"))
                operations = self._operations(payload)
        except (
            OSError,
            RuntimeError,
            subprocess.SubprocessError,
            json.JSONDecodeError,
            ValueError,
        ) as error:
            return RefactoringMinerResult(
                "error", [], added, deleted, f"{type(error).__name__}: {error}"
            )
        return RefactoringMinerResult("completed", operations, added, deleted)

    @staticmethod
    def _churn(changes: dict[str, tuple[str, str]]) -> tuple[int, int]:
        added = 0
        deleted = 0
        for before, after in changes.values():
            diff = difflib.unified_diff(
                before.splitlines(),
                after.splitlines(),
                lineterm="",
            )
            for line in diff:
                if line.startswith("+++") or line.startswith("---"):
                    continue
                if line.startswith("+"):
                    added += 1
                elif line.startswith("-"):
                    deleted += 1
        return added, deleted

    @staticmethod
    def _safe_destination(repository: Path, relative: str) -> Path:
        path = Path(relative)
        if path.is_absolute() or ".." in path.parts or path.suffix != ".java":
            raise ValueError(f"Ruta Java inválida para RefactoringMiner: {relative}")
        destination = (repository / path).resolve()
        if not destination.is_relative_to(repository.resolve()):
            raise ValueError(f"Ruta fuera del repositorio temporal: {relative}")
        return destination

    @classmethod
    def _write_snapshot(
        cls,
        project_root: Path,
        repository: Path,
        changes: dict[str, tuple[str, str]],
        *,
        before: bool,
    ) -> None:
        ignored_parts = {
            ".git",
            ".java_agent_backups",
            ".venv",
            "build",
            "editor_raw",
            "node_modules",
            "rejected",
            "target",
        }
        for source in project_root.rglob("*.java"):
            relative = source.relative_to(project_root)
            if ignored_parts.intersection(relative.parts):
                continue
            destination = cls._safe_destination(repository, relative.as_posix())
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(source.read_bytes())
        for relative, contents in changes.items():
            destination = cls._safe_destination(repository, relative)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(contents[0] if before else contents[1], encoding="utf-8")

    def _git(self, repository: Path, *arguments: str) -> str:
        return self._run(["git", *arguments], cwd=repository)

    def _run(self, command: list[str], cwd: Path) -> str:
        if os.name == "nt" and Path(command[0]).suffix.lower() in {".bat", ".cmd"}:
            command = [
                os.getenv("COMSPEC", "cmd.exe"),
                "/d",
                "/c",
                subprocess.list2cmdline(command),
            ]
        try:
            completed = subprocess.run(
                command,
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=self.timeout,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise RuntimeError(f"No se pudo ejecutar '{command[0]}': {error}") from error
        output = (completed.stdout or "") + (completed.stderr or "")
        if completed.returncode:
            raise RuntimeError(
                f"El comando terminó con código {completed.returncode}: {output.strip()}"
            )
        return (completed.stdout or "").strip()

    @staticmethod
    def _executable() -> tuple[list[str] | None, str | None]:
        configured = os.getenv("REFACTORING_MINER_PATH")
        if not configured:
            return None, "REFACTORING_MINER_PATH no está configurado."

        path = Path(configured).expanduser()
        if path.is_dir():
            launcher = next(
                (
                    candidate
                    for candidate in (
                        path / "RefactoringMiner",
                        path / "RefactoringMiner.bat",
                        path / "RefactoringMiner.cmd",
                        path / "bin" / "RefactoringMiner",
                        path / "bin" / "RefactoringMiner.bat",
                        path / "bin" / "RefactoringMiner.cmd",
                    )
                    if candidate.is_file()
                ),
                None,
            )
            if launcher is None:
                return None, f"No se encontró el ejecutable RefactoringMiner en '{path}'."
            path = launcher

        if path.suffix.lower() == ".jar":
            java = shutil.which("java")
            if java is None:
                return None, "No se encontró Java para ejecutar el JAR de RefactoringMiner."
            if not path.is_file():
                return None, f"No existe el JAR configurado: '{path}'."
            return [java, "-jar", str(path.resolve())], None

        resolved = str(path.resolve()) if path.is_file() else shutil.which(configured)
        if not resolved:
            return None, f"No se encontró el ejecutable configurado: '{configured}'."
        return [resolved], None

    @staticmethod
    def _operations(payload: Any) -> list[dict[str, Any]]:
        if not isinstance(payload, dict) or not isinstance(payload.get("commits"), list):
            raise ValueError("El JSON de RefactoringMiner no contiene una lista 'commits'.")
        operations: list[dict[str, Any]] = []
        for commit in payload["commits"]:
            if not isinstance(commit, dict):
                continue
            refactorings = commit.get("refactorings", [])
            if not isinstance(refactorings, list):
                continue
            for item in refactorings:
                if isinstance(item, dict):
                    operations.append({
                        "type": item.get("type"),
                        "description": item.get("description"),
                        "leftSideLocations": item.get("leftSideLocations", []),
                        "rightSideLocations": item.get("rightSideLocations", []),
                    })
        return operations
