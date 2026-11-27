from java_agent.core.io import JavaFileLoader


def test_loader_finds_java_sources_and_ignores_tests(project_root):
    files = JavaFileLoader().find_java_files(project_root)
    assert files
    assert all("test" not in {part.lower() for part in path.parts} for path in files)


def test_loader_reads_java_file(project_root):
    path = JavaFileLoader().find_java_files(project_root)[0]
    assert "class" in JavaFileLoader().read_java_file(path)
