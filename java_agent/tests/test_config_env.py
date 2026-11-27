import os

from java_agent import config


def test_empty_env_value_does_not_override_environment(tmp_path, monkeypatch):
	env_file = tmp_path / ".env"
	env_file.write_text("JAVA_HOME=\nOPENROUTER_MODEL=modelo-nuevo\n", encoding="utf-8")
	monkeypatch.setenv("JAVA_HOME", "C:/jdk-17")
	monkeypatch.setenv("OPENROUTER_MODEL", "modelo-viejo")

	config.load_project_env(env_file)

	assert os.environ["JAVA_HOME"] == "C:/jdk-17"


def test_non_empty_env_value_overrides_environment(tmp_path, monkeypatch):
	env_file = tmp_path / ".env"
	env_file.write_text("JAVA_HOME=\nOPENROUTER_MODEL=modelo-nuevo\n", encoding="utf-8")
	monkeypatch.setenv("OPENROUTER_MODEL", "modelo-viejo")

	config.load_project_env(env_file)

	assert os.environ["OPENROUTER_MODEL"] == "modelo-nuevo"


def test_empty_env_value_leaves_unset_variable_unset(tmp_path, monkeypatch):
	env_file = tmp_path / ".env"
	env_file.write_text("JAVA_HOME=\n", encoding="utf-8")
	monkeypatch.delenv("JAVA_HOME", raising=False)

	config.load_project_env(env_file)

	assert "JAVA_HOME" not in os.environ
