from java_agent.tools.refactor_tools import apply_refactor, propose_refactor


def test_refactor_tools(tmp_path):
    path = tmp_path / "Example.java"
    path.write_text("class Example {}\n", encoding="utf-8")
    assert propose_refactor(str(path), "add field")["status"] == "proposal_only"
    result = apply_refactor(str(path), "class Example { int value; }\n")
    assert result["status"] == "applied"
    assert ".java_agent_backups" in result["backup"]
