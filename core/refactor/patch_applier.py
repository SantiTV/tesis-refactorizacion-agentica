from __future__ import annotations

import re
from pathlib import Path

from .backup_manager import BackupManager


class PatchApplier:
    def __init__(self, backup_manager: BackupManager | None = None) -> None:
        self.backup_manager = backup_manager or BackupManager()

    def apply_text(self, path: str | Path, new_content: str, project_root: str | Path | None = None) -> Path:
        target = Path(path)
        old_content = target.read_text(encoding="utf-8")
        backup = self.backup_manager.create_backup(target, project_root)
        try:
            target.write_text(new_content, encoding="utf-8")
        except Exception:
            self.backup_manager.restore(backup, target)
            raise
        return backup

    def apply_unified_diff(self, path: str | Path, patch: str, project_root: str | Path | None = None) -> Path:
        target = Path(path)
        if not patch.startswith("--- "):
            raise ValueError("Se requiere un diff unificado generado para un solo archivo")
        original = target.read_text(encoding="utf-8").splitlines(keepends=True)
        source_lines = patch.splitlines(keepends=True)
        output: list[str] = []
        cursor = 0
        index = 2
        while index < len(source_lines):
            header = source_lines[index]
            if not header.startswith("@@"):
                index += 1
                continue
            match = re.match(r"@@ -(\d+)(?:,\d+)? \+\d+(?:,\d+)? @@", header)
            if match is None:
                raise ValueError(f"Cabecera de hunk inválida: {header!r}")
            old_start = int(match.group(1)) - 1
            output.extend(original[cursor:old_start])
            cursor = old_start
            index += 1
            while index < len(source_lines) and not source_lines[index].startswith("@@"):
                line = source_lines[index]
                if line.startswith(" "):
                    output.append(original[cursor])
                    cursor += 1
                elif line.startswith("-"):
                    cursor += 1
                elif line.startswith("+"):
                    output.append(line[1:])
                elif not line.startswith("\\"):
                    raise ValueError(f"Línea de diff inválida: {line!r}")
                index += 1
        output.extend(original[cursor:])
        return self.apply_text(target, "".join(output), project_root)
