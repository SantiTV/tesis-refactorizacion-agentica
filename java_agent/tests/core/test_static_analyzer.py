from java_agent.core.analysis import JavaStaticAnalyzer


def test_analyzer_reports_metrics_and_smells(project_root):
    path = next(project_root.rglob("Calculadora.java"))
    result = JavaStaticAnalyzer().analyze(path)
    assert result.classes == 1
    assert result.methods >= 1
    assert result.lines > 0
    assert isinstance(result.code_smells, list)
