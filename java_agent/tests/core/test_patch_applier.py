from java_agent.core.refactor import PatchApplier


def test_apply_text_creates_backup(tmp_path):
    path = tmp_path / "Example.java"
    path.write_text("class Example {}\n", encoding="utf-8")
    backup = PatchApplier().apply_text(path, "class Example { int value; }\n", tmp_path)
    assert path.read_text(encoding="utf-8").startswith("class Example")
    assert backup.exists()


def test_apply_unified_diff(tmp_path):
    path = tmp_path / "Example.java"
    path.write_text("class Example {}\n", encoding="utf-8")
    diff = "--- Example.java\n+++ Example.java\n@@ -1 +1 @@\n-class Example {}\n+class Example { int value; }\n"
    PatchApplier().apply_unified_diff(path, diff, tmp_path)
    assert "int value" in path.read_text(encoding="utf-8")
