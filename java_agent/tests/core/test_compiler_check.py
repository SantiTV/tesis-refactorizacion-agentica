from java_agent.core.verify import CompilerCheck


def test_compiler_returns_structured_result(project_root):
    result = CompilerCheck().run(project_root)
    assert isinstance(result.success, bool)
    assert result.command
    assert isinstance(result.output, str)
