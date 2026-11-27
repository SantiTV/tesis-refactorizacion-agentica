from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

IGNORED_DIR_NAMES = {
    "test", "tests", "target", "build", "out", ".git", ".idea", ".vscode",
    "node_modules", "generated", "generated-sources", "vendor", "libs", "lib",
}


@dataclass(frozen=True)
class LoadedJavaFile:
    path: Path
    content: str


class JavaFileLoader:
    """Descubre y carga fuentes Java respetando límites de seguridad."""

    def __init__(self, max_file_size_bytes: int = 200_000) -> None:
        self.max_file_size_bytes = max_file_size_bytes

    def should_ignore(self, path: Path, root: Path | None = None) -> bool:
        candidate = path.relative_to(root) if root is not None and path.is_relative_to(root) else path
        return any(part.lower() in IGNORED_DIR_NAMES for part in candidate.parts)

    def find_java_files(self, root_dir: str | Path) -> list[Path]:
        root = Path(root_dir)
        if not root.is_dir():
            raise NotADirectoryError(root)
        return sorted(path for path in root.rglob("*.java") if not self.should_ignore(path, root))

    def read_java_file(self, path: str | Path) -> str | None:
        file_path = Path(path)
        if file_path.stat().st_size > self.max_file_size_bytes:
            return None
        for encoding in ("utf-8", "utf-8-sig", "latin-1", "cp1252"):
            try:
                return file_path.read_text(encoding=encoding)
            except UnicodeDecodeError:
                continue
        return None

    def load_project(self, root_dir: str | Path) -> list[LoadedJavaFile]:
        return [
            LoadedJavaFile(path, content)
            for path in self.find_java_files(root_dir)
            if (content := self.read_java_file(path)) is not None
        ]
