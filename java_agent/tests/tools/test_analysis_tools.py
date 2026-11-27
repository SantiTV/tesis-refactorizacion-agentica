from java_agent.tools.analysis_tools import analyze_file, list_java_files


def test_analysis_tools(project_root):
    paths = list_java_files(str(project_root))
    assert paths
    assert analyze_file(paths[0])["path"] == paths[0]
