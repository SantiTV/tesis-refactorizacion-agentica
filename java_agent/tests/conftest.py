from pathlib import Path
from zipfile import ZipFile

import pytest


@pytest.fixture
def project_root(tmp_path: Path) -> Path:
    fixture_zip = Path(__file__).parent / "fixtures" / "test_project_java.zip"
    with ZipFile(fixture_zip) as archive:
        archive.extractall(tmp_path)
    return tmp_path / "test_project_java"
