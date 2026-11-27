"""Huellas SHA-256 por archivo del árbol de pruebas, para detectar su modificación."""
from __future__ import annotations

import hashlib
from pathlib import Path

TESTS_ROOT = Path("src") / "test"
TESTS_MODIFIED_REASON = (
    "Rechazado por modificación ilegítima de pruebas unitarias (SHA-256 Mismatch)"
)


def compute_test_file_hashes(project_root: str | Path) -> dict[str, str]:
    """SHA-256 de cada archivo bajo ``src/test`` (código y recursos), clave relativa POSIX.

    Se hashea todo ``src/test`` y no solo ``src/test/java``: los tests también dependen de
    sus recursos, y cambiarlos altera la verificación igual que cambiar el código.
    """
    root = Path(project_root)
    tests_root = root / TESTS_ROOT
    if not tests_root.is_dir():
        return {}
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(item for item in tests_root.rglob("*") if item.is_file())
    }


def find_modified_tests(
    project_root: str | Path,
    expected: dict[str, str],
) -> list[str]:
    """Rutas de pruebas modificadas, eliminadas o añadidas respecto a ``expected``."""
    current = compute_test_file_hashes(project_root)
    changed = {
        path for path in expected.keys() | current.keys()
        if expected.get(path) != current.get(path)
    }
    return sorted(changed)
