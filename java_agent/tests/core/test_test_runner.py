from types import SimpleNamespace

from java_agent.core.verify.test_runner import TestRunner


def test_maven_test_runner_runs_clean_verify(tmp_path, monkeypatch):
    (tmp_path / "pom.xml").write_text("<project />", encoding="utf-8")
    monkeypatch.setattr(
        "java_agent.core.verify.test_runner.shutil.which",
        lambda command: "mvn.cmd" if command == "mvn.cmd" else None,
    )
    calls = []

    def fake_run(command, cwd, capture_output, text, timeout):
        calls.append(command)
        return SimpleNamespace(returncode=0, stdout="ok", stderr="")

    monkeypatch.setattr("java_agent.core.verify.test_runner.subprocess.run", fake_run)

    result = TestRunner().run(tmp_path)

    assert result.success is True
    assert calls == [["mvn.cmd", "-q", "clean", "verify"]]
