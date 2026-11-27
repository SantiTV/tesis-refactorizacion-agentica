from __future__ import annotations

import os
import time
from typing import Any

import requests

DEFAULT_METRICS = (
    "complexity,cognitive_complexity,code_smells,sqale_rating,sqale_index,"
    "duplicated_lines_density,coverage"
)


class SonarQubeClient:
    """Cliente pequeño para las APIs de medidas e issues de SonarQube."""

    def __init__(self, base_url: str | None = None, token: str | None = None, session: Any = None) -> None:
        self.base_url = (base_url or os.getenv("SONAR_HOST_URL", "http://localhost:9000")).rstrip("/")
        self.token = token if token is not None else os.getenv("SONAR_TOKEN")
        self.session = session or requests.Session()

    def _get(self, endpoint: str, **params: Any) -> dict[str, Any]:
        try:
            response = self.session.get(
                f"{self.base_url}{endpoint}",
                params=params,
                auth=(self.token, "") if self.token else None,
                timeout=30,
            )
        except requests.exceptions.ConnectionError as error:
            raise RuntimeError(
                f"No se recibió una respuesta HTTP válida de SonarQube en {self.base_url}. "
                "Verifica que SonarQube esté iniciado y que esa URL/puerto no pertenezca "
                "a otro proceso. En Docker, revisa `docker compose ps` y el mapeo 9000:9000."
            ) from error
        if getattr(response, "status_code", None) == 401:
            raise RuntimeError(
                "SonarQube rechazó la autenticación (401). "
                "Comprueba que SONAR_TOKEN esté definido en java_agent/.env "
                "como SONAR_TOKEN=valor, sin 'set', y que el token siga vigente."
            )
        if getattr(response, "status_code", None) == 403:
            raise RuntimeError(
                "SonarQube autenticó el token, pero lo rechazó por permisos (403). "
                "El usuario propietario de SONAR_TOKEN necesita Browse sobre el proyecto "
                "y el proyecto debe existir con la misma projectKey. Genera un token del "
                "mismo usuario que puede abrir el proyecto en SonarQube y actualiza java_agent/.env."
            )
        if getattr(response, "status_code", None) == 404:
            raise RuntimeError(
                "SonarQube no encontró el proyecto o archivo solicitado (404). "
                "Ejecuta primero un análisis con la misma projectKey y verifica la ruta "
                "componentKey=projectKey:ruta/relativa/al/proyecto."
            )
        response.raise_for_status()
        return response.json()

    def measures(self, project_key: str, component: str | None = None) -> dict[str, float | str]:
        component_key = component or project_key
        payload = self._get(
            "/api/measures/component",
            component=component_key,
            metricKeys=DEFAULT_METRICS,
        )
        component_data = payload.get("component")
        if not component_data:
            raise RuntimeError(f"SonarQube no encontró el componente '{component_key}'.")
        raw_measures = component_data.get("measures") or []
        if not raw_measures:
            raise RuntimeError(f"SonarQube no devolvió medidas para el componente '{component_key}'.")
        values: dict[str, float | str] = {}
        for measure in raw_measures:
            value = measure.get("value")
            if value is None:
                continue
            try:
                values[measure["metric"]] = float(value)
            except (TypeError, ValueError):
                values[measure["metric"]] = value
        return values

    def wait_for_task(
        self,
        task_id: str,
        timeout: float = 300,
        poll_interval: float = 2,
    ) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        while True:
            payload = self._get("/api/ce/task", id=task_id)
            task = payload.get("task")
            if not task:
                raise RuntimeError(f"SonarQube no devolvió la tarea Compute Engine '{task_id}'.")
            status = task.get("status")
            if status == "SUCCESS":
                return task
            if status in {"FAILED", "CANCELED"}:
                details = task.get("errorMessage") or task.get("errorStacktrace") or "sin detalles"
                raise RuntimeError(
                    f"La tarea Compute Engine '{task_id}' terminó con estado {status}: {details}"
                )
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(
                    f"Timeout esperando la tarea Compute Engine '{task_id}' después de {timeout:g} s "
                    f"(último estado: {status or 'desconocido'})."
                )
            time.sleep(min(poll_interval, remaining))

    def issues(self, project_key: str, component: str | None = None) -> list[dict[str, Any]]:
        payload = self._get(
            "/api/issues/search",
            componentKeys=component or project_key,
            types="CODE_SMELL",
            ps=500,
        )
        return payload.get("issues", [])

    def report(self, project_key: str, component: str | None = None) -> dict[str, Any]:
        return {"metrics": self.measures(project_key, component), "issues": self.issues(project_key, component)}