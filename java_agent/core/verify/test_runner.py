from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class TestResult:
    success: bool
    command: list[str]
    output: str
    return_code: int


class TestRunner:
    def run(self, project_root: str | Path, timeout: int = 180) -> TestResult:
        root = Path(project_root)
        maven = shutil.which("mvn.cmd") or shutil.which("mvn")
        if (root / "pom.xml").exists() and maven:
            command = [maven, "-q", "clean", "verify"]
        elif (root / "gradlew").exists():
            command = [str(root / "gradlew"), "test"]
        elif (root / "build.gradle").exists() and shutil.which("gradle"):
            command = ["gradle", "test"]
        else:
            return TestResult(False, [], "No se encontró una configuración Maven o Gradle", -1)
        try:
            completed = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as error:
            return TestResult(False, command, str(error), -1)
        return TestResult(completed.returncode == 0, command, completed.stdout + completed.stderr, completed.returncode)
