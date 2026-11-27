import os
from pathlib import Path

try:
	from dotenv import dotenv_values
except ImportError:  # Permite usar la CLI determinista sin instalar extras de entorno.
	def dotenv_values(*args, **kwargs):
		return {}

PROJECT_ROOT = Path(__file__).resolve().parent


def load_project_env(env_file: Path) -> None:
	"""Carga el .env del proyecto. Los valores vacíos no sobrescriben el entorno (p. ej. JAVA_HOME)."""
	# The project-local file must win over stale shell variables left by previous runs.
	for key, value in dotenv_values(env_file).items():
		if value:
			os.environ[key] = value


load_project_env(PROJECT_ROOT / ".env")
MAX_FILE_SIZE_BYTES = 200_000
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
DEFAULT_MODEL = os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini")
DEFAULT_TIMEOUT_SECONDS = 120


def available_models() -> list[str]:
	"""Devuelve modelos configurados como lista separada por comas."""
	configured = os.getenv("OPENROUTER_MODELS", DEFAULT_MODEL)
	return [model.strip() for model in configured.split(",") if model.strip()]
