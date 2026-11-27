from java_agent.tools.verify_tools import compile_project, run_tests


def test_verify_tools(project_root):
    compile_result = compile_project(str(project_root))
    assert "success" in compile_result
    test_result = run_tests(str(project_root))
    assert "success" in test_result
