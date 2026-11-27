from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from java_agent.core.io import JavaFileLoader


@dataclass(frozen=True)
class CompilationResult:
    success: bool
    command: list[str]
    output: str
    return_code: int


class CompilerCheck:
    def run(self, project_root: str | Path, timeout: int = 120) -> CompilationResult:
        root = Path(project_root)
        maven = shutil.which("mvn.cmd") or shutil.which("mvn")
        if (root / "pom.xml").exists() and maven:
            command = [maven, "-q", "-DskipTests", "compile"]
        elif (root / "gradlew").exists():
            command = [str(root / "gradlew"), "compileJava"]
        elif (root / "build.gradle").exists() and shutil.which("gradle"):
            command = ["gradle", "compileJava"]
        else:
            java_files = JavaFileLoader().find_java_files(root)
            javac = shutil.which("javac") or "javac"
            command = [javac, "-encoding", "windows-1252", *[str(path.relative_to(root)) for path in java_files]]
        try:
            completed = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as error:
            return CompilationResult(False, command, str(error), -1)
        return CompilationResult(completed.returncode == 0, command, completed.stdout + completed.stderr, completed.returncode)
