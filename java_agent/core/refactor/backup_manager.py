from __future__ import annotations

import shutil
from pathlib import Path


class BackupManager:
    def __init__(self, backup_dir_name: str = ".java_agent_backups") -> None:
        self.backup_dir_name = backup_dir_name

    def create_backup(self, path: str | Path, project_root: str | Path | None = None) -> Path:
        source = Path(path)
        root = Path(project_root) if project_root else source.parent
        backup_root = root / self.backup_dir_name
        relative = source.relative_to(root) if source.is_relative_to(root) else Path(source.name)
        destination = backup_root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        return destination

    def restore(self, backup_path: str | Path, target_path: str | Path) -> None:
        target = Path(target_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(backup_path, target)
